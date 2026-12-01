import crypto from 'node:crypto';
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

const router = Router();

const VALID_STATUSES = new Set(['uploaded', 'queued', 'processing', 'completed', 'failed']);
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

export default router;
