import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import path from 'node:path';
import { Router } from 'express';
import { requireAuth } from '../middleware/auth.js';
import {
  getResolvedUploadDir,
  resolveSafeStoragePath,
  safeUnlink,
  uploadVideoMiddleware,
} from '../middleware/upload.js';
import {
  validateObjectId,
  validateProjectUpdate,
  validateProjectUploadFields,
} from '../middleware/validate.js';
import { ProcessingJob } from '../models/ProcessingJob.js';
import { Project } from '../models/Project.js';
import { cancelAiJob, dispatchReconstructionJob } from '../services/aiServiceClient.js';

const router = Router();

const VALID_STATUSES = new Set([
  'uploaded',
  'queued',
  'processing',
  'completed',
  'failed',
  'cancelled',
]);
const VALID_MODES = new Set(['object', 'scene']);

// All project endpoints require authentication
router.use(requireAuth);

/**
 * POST /api/projects/upload
 * Upload a video file and create a Project + queued ProcessingJob (does NOT start reconstruction).
 */
router.post(
  '/upload',
  uploadVideoMiddleware.single('video'),
  validateProjectUploadFields,
  async (req, res, next) => {
    let createdProject = null;
    try {
      const { projectName, processingMode } = req.body;
      const file = req.file;

      createdProject = await Project.create({
        userId: req.user.id,
        projectName,
        processingMode,
        status: 'uploaded',
        progress: 0,
        inputVideo: {
          originalName: path.basename(file.originalname || file.filename),
          storedName: file.filename,
          relativePath: `uploads/${file.filename}`,
          mimeType: file.mimetype,
          sizeBytes: file.size,
        },
      });

      const job = await ProcessingJob.create({
        projectId: createdProject._id,
        userId: req.user.id,
        jobId: `job_${crypto.randomUUID()}`,
        processingMode,
        status: 'queued',
        currentStage: 'uploaded',
        progress: 0,
        logs: [
          {
            level: 'info',
            message: 'Video uploaded and queued (3D reconstruction not started).',
          },
        ],
      });

      return res.status(201).json({
        project: createdProject,
        job: {
          id: job._id,
          jobId: job.jobId,
          projectId: job.projectId,
          userId: job.userId,
          processingMode: job.processingMode,
          status: job.status,
          currentStage: job.currentStage,
          progress: job.progress,
        },
      });
    } catch (err) {
      if (createdProject?._id) {
        await Project.deleteOne({ _id: createdProject._id }).catch(() => {});
      }
      if (req.file?.path) {
        await safeUnlink(req.file.path);
      }
      return next(err);
    }
  }
);

/**
 * GET /api/projects
 * List authenticated user's projects (supports ?status= & ?processingMode=).
 */
router.get('/', async (req, res, next) => {
  try {
    const query = { userId: req.user.id };

    if (req.query.status !== undefined) {
      const status = String(req.query.status);
      if (!VALID_STATUSES.has(status)) {
        return res.status(400).json({ error: 'Invalid status filter' });
      }
      query.status = status;
    }

    if (req.query.processingMode !== undefined) {
      const mode = String(req.query.processingMode);
      if (!VALID_MODES.has(mode)) {
        return res.status(400).json({ error: 'Invalid processingMode filter' });
      }
      query.processingMode = mode;
    }

    const projects = await Project.find(query).sort({ createdAt: -1 }).select('-__v');

    return res.status(200).json({
      count: projects.length,
      projects,
    });
  } catch (err) {
    return next(err);
  }
});

/**
 * GET /api/projects/:id
 * Fetch a single owned project and its latest ProcessingJob.
 */
router.get('/:id', validateObjectId('id'), async (req, res, next) => {
  try {
    const project = await Project.findOne({
      _id: req.params.id,
      userId: req.user.id,
    }).select('-__v');

    if (!project) {
      return res.status(404).json({ error: 'Project not found' });
    }

    const latestJob = await ProcessingJob.findOne({
      projectId: project._id,
      userId: req.user.id,
    })
      .sort({ _id: -1 })
      .select('-__v');

    return res.status(200).json({
      project,
      latestJob,
    });
  } catch (err) {
    return next(err);
  }
});

/**
 * PATCH /api/projects/:id
 * Update projectName only for an owned project.
 */
router.patch('/:id', validateObjectId('id'), validateProjectUpdate, async (req, res, next) => {
  try {
    const project = await Project.findOneAndUpdate(
      { _id: req.params.id, userId: req.user.id },
      { $set: { projectName: req.body.projectName } },
      { new: true, runValidators: true }
    ).select('-__v');

    if (!project) {
      return res.status(404).json({ error: 'Project not found' });
    }

    return res.status(200).json({ project });
  } catch (err) {
    return next(err);
  }
});

/**
 * DELETE /api/projects/:id
 * Delete an owned project, its ProcessingJob records, and its uploaded video file.
 */
router.delete('/:id', validateObjectId('id'), async (req, res, next) => {
  try {
    const project = await Project.findOne({
      _id: req.params.id,
      userId: req.user.id,
    });

    if (!project) {
      return res.status(404).json({ error: 'Project not found' });
    }

    await ProcessingJob.deleteMany({
      projectId: project._id,
      userId: req.user.id,
    });

    await Project.deleteOne({
      _id: project._id,
      userId: req.user.id,
    });

    if (project.inputVideo?.storedName) {
      const safePath = resolveSafeStoragePath(
        getResolvedUploadDir(),
        project.inputVideo.storedName
      );
      await safeUnlink(safePath);
    }

    return res.status(200).json({
      message: 'Project deleted successfully',
      deletedProjectId: project._id.toString(),
    });
  } catch (err) {
    return next(err);
  }
});

/**
 * POST /api/projects/:id/start
 * Dispatch an owned project's uploaded video to the FastAPI AI service.
 */
router.post('/:id/start', validateObjectId('id'), async (req, res, next) => {
  try {
    const project = await Project.findOneAndUpdate(
      {
        _id: req.params.id,
        userId: req.user.id,
        status: { $in: ['uploaded', 'failed', 'cancelled'] },
      },
      {
        $set: {
          status: 'queued',
          progress: 0,
          errorMessage: null,
        },
      },
      { new: true }
    );

    if (!project) {
      const existing = await Project.findOne({
        _id: req.params.id,
        userId: req.user.id,
      }).select('status');
      if (!existing) {
        return res.status(404).json({ error: 'Project not found' });
      }
      if (existing.status === 'completed') {
        return res.status(400).json({ error: 'Project reconstruction is already completed' });
      }
      return res.status(409).json({ error: 'Reconstruction job is already queued or running' });
    }

    // Verify input video exists in shared upload storage
    let videoExists = false;
    try {
      const safePath = resolveSafeStoragePath(
        getResolvedUploadDir(),
        project.inputVideo?.storedName
      );
      await fs.access(safePath);
      videoExists = true;
    } catch {
      videoExists = false;
    }

    if (!videoExists) {
      await Project.updateOne(
        { _id: project._id },
        { $set: { status: 'failed', errorMessage: 'Input video file is missing from storage.' } }
      );
      return res.status(404).json({ error: 'Input video file is missing from storage.' });
    }

    // Reuse initial un-dispatched queued job or create a new ProcessingJob before calling AI service
    let job = await ProcessingJob.findOneAndUpdate(
      {
        projectId: project._id,
        userId: req.user.id,
        status: 'queued',
        aiJobId: null,
      },
      {
        $set: {
          currentStage: 'queued',
          progress: 0,
          errorMessage: null,
          cancelRequested: false,
        },
        $push: {
          logs: {
            timestamp: new Date(),
            level: 'info',
            message: `Dispatching ${project.processingMode} reconstruction job to AI service.`,
          },
        },
      },
      { sort: { _id: -1 }, new: true }
    );

    if (!job) {
      job = await ProcessingJob.create({
        projectId: project._id,
        userId: req.user.id,
        jobId: `job_${crypto.randomUUID()}`,
        aiJobId: null,
        processingMode: project.processingMode,
        status: 'queued',
        currentStage: 'queued',
        progress: 0,
        logs: [
          {
            level: 'info',
            message: `Dispatching ${project.processingMode} reconstruction job to AI service.`,
          },
        ],
      });
    }

    try {
      const aiResponse = await dispatchReconstructionJob({
        mode: project.processingMode,
        filePath: project.inputVideo.relativePath,
        projectId: project._id.toString(),
        userId: req.user.id,
      });

      const updatedJob =
        (await ProcessingJob.findOneAndUpdate(
          { _id: job._id, aiJobId: null },
          {
            $set: { aiJobId: aiResponse.job_id },
            $push: {
              logs: {
                timestamp: new Date(),
                level: 'info',
                message: `AI service accepted job_id=${aiResponse.job_id}`,
              },
            },
          },
          { new: true }
        )) || (await ProcessingJob.findById(job._id));

      const refreshedProject = await Project.findById(project._id).select('-__v');

      return res.status(202).json({
        project: refreshedProject,
        job: updatedJob,
        aiService: {
          jobId: aiResponse.job_id,
          status: aiResponse.status,
          message: aiResponse.message,
        },
      });
    } catch (dispatchErr) {
      const errMsg = dispatchErr?.message || 'Failed to dispatch job to AI service';
      const now = new Date();

      await ProcessingJob.updateOne(
        { _id: job._id },
        {
          $set: {
            status: 'failed',
            errorMessage: errMsg,
            completedAt: now,
          },
          $push: {
            logs: {
              timestamp: now,
              level: 'error',
              message: `AI dispatch failed: ${errMsg}`,
            },
          },
        }
      );
      await Project.updateOne(
        { _id: project._id },
        { $set: { status: 'failed', errorMessage: errMsg } }
      );

      return res.status(dispatchErr?.statusCode || 502).json({ error: errMsg });
    }
  } catch (err) {
    return next(err);
  }
});

/**
 * POST /api/projects/:id/cancel
 * Request cooperative cancellation of an active reconstruction job on the AI service.
 */
router.post('/:id/cancel', validateObjectId('id'), async (req, res, next) => {
  try {
    const project = await Project.findOne({
      _id: req.params.id,
      userId: req.user.id,
    });
    if (!project) {
      return res.status(404).json({ error: 'Project not found' });
    }

    const latestJob = await ProcessingJob.findOne({
      projectId: project._id,
      userId: req.user.id,
    }).sort({ _id: -1 });

    if (!latestJob || !['queued', 'running'].includes(latestJob.status)) {
      return res.status(409).json({
        error: `Cannot cancel project in '${project.status}' state`,
      });
    }

    if (latestJob.aiJobId) {
      try {
        await cancelAiJob(latestJob.aiJobId);
      } catch (cancelErr) {
        return res
          .status(cancelErr?.statusCode || 502)
          .json({ error: cancelErr?.message || 'Failed to cancel AI job' });
      }
    }

    const now = new Date();
    const updatedJob = await ProcessingJob.findByIdAndUpdate(
      latestJob._id,
      {
        $set: {
          status: 'cancelled',
          cancelRequested: true,
          errorMessage: 'Cancelled by user',
          completedAt: latestJob.completedAt || now,
        },
        $push: {
          logs: {
            timestamp: now,
            level: 'info',
            message: 'Job cancelled by user request.',
          },
        },
      },
      { new: true }
    );

    const updatedProject = await Project.findByIdAndUpdate(
      project._id,
      {
        $set: {
          status: 'cancelled',
          errorMessage: 'Cancelled by user',
        },
      },
      { new: true }
    ).select('-__v');

    return res.status(200).json({
      project: updatedProject,
      job: updatedJob,
    });
  } catch (err) {
    return next(err);
  }
});

export default router;
