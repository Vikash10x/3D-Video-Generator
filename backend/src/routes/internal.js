import mongoose from 'mongoose';
import { Router } from 'express';
import { ProcessingJob } from '../models/ProcessingJob.js';
import { Project } from '../models/Project.js';
import { validateSafeOutputFiles, verifyInternalToken } from '../services/aiServiceClient.js';

const router = Router();

const VALID_AI_STATUSES = new Set(['queued', 'running', 'completed', 'failed', 'cancelled']);
const TERMINAL_JOB_STATUSES = new Set(['completed', 'failed', 'cancelled']);

function mapAiStatusToProjectStatus(aiStatus) {
  if (aiStatus === 'running') return 'processing';
  return aiStatus;
}

/**
 * POST /api/internal/jobs/callback
 * Internal endpoint authenticated via X-Internal-Token to synchronize AI job progress & results.
 */
router.post('/jobs/callback', async (req, res, next) => {
  try {
    const authCheck = verifyInternalToken(req.header('X-Internal-Token'));
    if (!authCheck.ok) {
      return res.status(authCheck.statusCode).json({ error: authCheck.error });
    }

    const {
      job_id: aiJobId,
      project_id: projectId,
      status: aiStatus,
      current_stage: currentStage,
      progress,
      error_message: errorMessage,
      output_files: rawOutputFiles,
    } = req.body || {};

    if (typeof aiJobId !== 'string' || !aiJobId.trim()) {
      return res.status(400).json({ error: 'job_id is required' });
    }
    if (typeof aiStatus !== 'string' || !VALID_AI_STATUSES.has(aiStatus)) {
      return res.status(400).json({ error: 'Invalid job status' });
    }

    const numericProgress = Number(progress);
    if (!Number.isFinite(numericProgress) || numericProgress < 0 || numericProgress > 100) {
      return res.status(400).json({ error: 'progress must be between 0 and 100' });
    }
    const clampedProgress = Math.round(numericProgress);

    let sanitizedOutputs = [];
    if (aiStatus === 'completed') {
      sanitizedOutputs = validateSafeOutputFiles(rawOutputFiles);
    }

    // 1. Primary lookup by aiJobId
    let job = await ProcessingJob.findOne({ aiJobId: aiJobId.trim() });

    // 2. Fallback lookup if callback arrived before dispatch response persisted aiJobId
    if (!job && typeof projectId === 'string' && mongoose.Types.ObjectId.isValid(projectId)) {
      job = await ProcessingJob.findOneAndUpdate(
        {
          projectId,
          $or: [{ aiJobId: null }, { aiJobId: aiJobId.trim() }],
        },
        { $set: { aiJobId: aiJobId.trim() } },
        { sort: { _id: -1 }, new: true }
      );
    }

    if (!job) {
      return res.status(404).json({ error: 'Matching ProcessingJob not found' });
    }

    // Never regress out of a terminal status on delayed/out-of-order callbacks
    if (TERMINAL_JOB_STATUSES.has(job.status) && !TERMINAL_JOB_STATUSES.has(aiStatus)) {
      return res.status(200).json({ ok: true, ignored: true, status: job.status });
    }

    const now = new Date();
    const stageStr = typeof currentStage === 'string' && currentStage.trim() ? currentStage.trim() : aiStatus;
    const errMsgStr =
      typeof errorMessage === 'string' && errorMessage.trim() ? errorMessage.trim() : null;

    job.status = aiStatus;
    job.currentStage = stageStr;
    job.progress = clampedProgress;
    if (aiStatus === 'running' && !job.startedAt) {
      job.startedAt = now;
    }
    if (TERMINAL_JOB_STATUSES.has(aiStatus)) {
      job.completedAt = job.completedAt || now;
    }
    if (aiStatus === 'failed') {
      job.errorMessage = errMsgStr || 'AI reconstruction failed';
    } else if (aiStatus === 'cancelled') {
      job.cancelRequested = true;
      job.errorMessage = errMsgStr || 'Job cancelled';
    } else {
      job.errorMessage = null;
    }

    job.logs.push({
      timestamp: now,
      level: aiStatus === 'failed' ? 'error' : 'info',
      message: `AI stage=${stageStr} status=${aiStatus} progress=${clampedProgress}%${errMsgStr ? ` (${errMsgStr})` : ''}`,
    });
    await job.save();

    const projectUpdate = {
      status: mapAiStatusToProjectStatus(aiStatus),
      progress: clampedProgress,
      errorMessage:
        aiStatus === 'failed'
          ? job.errorMessage
          : aiStatus === 'cancelled'
            ? job.errorMessage
            : null,
    };
    if (aiStatus === 'completed') {
      projectUpdate.outputFiles = sanitizedOutputs;
    }

    await Project.updateOne({ _id: job.projectId }, { $set: projectUpdate });

    return res.status(200).json({
      ok: true,
      jobId: job.jobId,
      aiJobId: job.aiJobId,
      status: job.status,
      progress: job.progress,
    });
  } catch (err) {
    return next(err);
  }
});

export default router;
