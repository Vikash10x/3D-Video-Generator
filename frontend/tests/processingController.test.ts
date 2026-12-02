import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  canOpenViewer,
  getModeBanner,
  ProcessingController,
  type ProcessingApiDeps,
  type ProcessingViewState,
} from '../src/utils/processingController.ts';
import type {
  BackendProcessingJob,
  BackendProject,
  ProjectStatus,
} from '../src/types/index.ts';

function makeProject(overrides: Partial<BackendProject> = {}): BackendProject {
  return {
    _id: 'proj_123',
    userId: 'user_1',
    projectName: 'Sample Object',
    inputVideo: {
      originalName: 'sample.mp4',
      storedName: 'sample.mp4',
      relativePath: 'uploads/sample.mp4',
      mimeType: 'video/mp4',
      sizeBytes: 1024 * 1024,
    },
    processingMode: 'object',
    status: 'uploaded',
    progress: 0,
    outputFiles: [],
    errorMessage: null,
    createdAt: '2026-12-01T10:00:00.000Z',
    updatedAt: '2026-12-01T10:00:00.000Z',
    ...overrides,
  };
}

function makeJob(overrides: Partial<BackendProcessingJob> = {}): BackendProcessingJob {
  return {
    projectId: 'proj_123',
    userId: 'user_1',
    jobId: 'job_local_1',
    aiJobId: null,
    processingMode: 'object',
    currentStage: 'uploaded',
    status: 'queued',
    progress: 0,
    errorMessage: null,
    logs: [],
    ...overrides,
  };
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

describe('ProcessingController & Frontend Integration', () => {
  it('1. uploaded project automatically starts via POST /start', async () => {
    let startCalls = 0;
    const states: ProcessingViewState[] = [];
    const api: ProcessingApiDeps = {
      getProjectById: async () => ({ project: makeProject({ status: 'uploaded' }), latestJob: makeJob() }),
      startProject: async () => {
        startCalls += 1;
        return {
          project: makeProject({ status: 'queued', progress: 0 }),
          job: makeJob({ aiJobId: 'job_ai_1', status: 'queued', currentStage: 'queued' }),
        };
      },
      cancelProject: async () => {
        throw new Error('unexpected cancel');
      },
    };

    const ctrl = new ProcessingController({
      projectId: 'proj_1',
      api,
      pollIntervalMs: 5000,
      onStateChange: (s) => states.push(s),
    });

    await ctrl.init();
    ctrl.dispose();

    assert.equal(startCalls, 1);
    assert.equal(states.at(-1)?.project?.status, 'queued');
    assert.equal(states.at(-1)?.latestJob?.aiJobId, 'job_ai_1');
  });

  it('2. existing queued job does not start twice, and 409 conflict recovers latest state', async () => {
    let startCalls = 0;
    const apiQueued: ProcessingApiDeps = {
      getProjectById: async () => ({
        project: makeProject({ status: 'queued' }),
        latestJob: makeJob({ status: 'queued', aiJobId: 'job_ai_q' }),
      }),
      startProject: async () => {
        startCalls += 1;
        throw new Error('should not start');
      },
      cancelProject: async () => {
        throw new Error('unexpected');
      },
    };

    const ctrl1 = new ProcessingController({
      projectId: 'proj_q',
      api: apiQueued,
      pollIntervalMs: 5000,
      onStateChange: () => {},
    });
    await ctrl1.init();
    ctrl1.dispose();
    assert.equal(startCalls, 0);

    // Also verify 409 Conflict recovery when starting
    let getCalls = 0;
    const api409: ProcessingApiDeps = {
      getProjectById: async () => {
        getCalls += 1;
        return {
          project: makeProject({ status: getCalls === 1 ? 'uploaded' : 'processing', progress: getCalls === 1 ? 0 : 25 }),
          latestJob: makeJob({ status: getCalls === 1 ? 'queued' : 'running', progress: getCalls === 1 ? 0 : 25 }),
        };
      },
      startProject: async () => {
        const err = new Error('Already queued') as Error & { status: number };
        err.status = 409;
        throw err;
      },
      cancelProject: async () => {
        throw new Error('unexpected');
      },
    };

    const ctrl2 = new ProcessingController({
      projectId: 'proj_409',
      api: api409,
      pollIntervalMs: 5000,
      onStateChange: () => {},
    });
    await ctrl2.init();
    assert.equal(ctrl2.getState().project?.status, 'processing');
    assert.equal(ctrl2.getState().project?.progress, 25);
    ctrl2.dispose();
  });

  it('3 & 4 & 5. processing job resumes polling, updates progress/stage, and stops on completion', async () => {
    const snapshots: Array<{ status: ProjectStatus; stage: string; progress: number; outputs?: number }> = [
      { status: 'processing', stage: 'extracting_frames', progress: 25 },
      { status: 'processing', stage: 'reconstructing', progress: 68 },
      { status: 'completed', stage: 'completed', progress: 100, outputs: 2 },
    ];
    let idx = 0;
    let pollCount = 0;

    const api: ProcessingApiDeps = {
      getProjectById: async () => {
        pollCount += 1;
        const snap = snapshots[Math.min(idx, snapshots.length - 1)];
        idx += 1;
        return {
          project: makeProject({
            status: snap.status,
            progress: snap.progress,
            outputFiles: snap.outputs
              ? [{ format: 'glb', fileName: 'model.glb', sizeBytes: 12000 }]
              : [],
          }),
          latestJob: makeJob({
            status: snap.status === 'processing' ? 'running' : 'completed',
            currentStage: snap.stage,
            progress: snap.progress,
          }),
        };
      },
      startProject: async () => {
        throw new Error('should not start');
      },
      cancelProject: async () => {
        throw new Error('unexpected');
      },
    };

    const ctrl = new ProcessingController({
      projectId: 'proj_poll',
      api,
      pollIntervalMs: 25,
      onStateChange: () => {},
    });

    await ctrl.init();
    await sleep(140);
    const countAfterComplete = pollCount;
    await sleep(80);
    ctrl.dispose();

    assert.equal(ctrl.getState().project?.status, 'completed');
    assert.equal(ctrl.getState().project?.progress, 100);
    assert.equal(ctrl.getState().latestJob?.currentStage, 'completed');
    assert.equal(pollCount, countAfterComplete);
    assert.equal(pollCount, 3);
  });

  it('6. failed job displays its actual error and stops polling', async () => {
    const api: ProcessingApiDeps = {
      getProjectById: async () => ({
        project: makeProject({
          status: 'failed',
          progress: 88,
          errorMessage: 'Point cloud is fragmented into 4 disconnected components',
        }),
        latestJob: makeJob({
          status: 'failed',
          currentStage: 'generating_output',
          progress: 88,
          errorMessage: 'Point cloud is fragmented into 4 disconnected components',
        }),
      }),
      startProject: async () => {
        throw new Error('should not start');
      },
      cancelProject: async () => {
        throw new Error('unexpected');
      },
    };

    const ctrl = new ProcessingController({
      projectId: 'proj_fail',
      api,
      pollIntervalMs: 25,
      onStateChange: () => {},
    });

    await ctrl.init();
    ctrl.dispose();

    const banner = getModeBanner(ctrl.getState().project!);
    assert.equal(banner.tone, 'error');
    assert.match(banner.message, /fragmented into 4 disconnected components/);
  });

  it('7. cancellation works and prevents repeated requests', async () => {
    let cancelCalls = 0;
    const api: ProcessingApiDeps = {
      getProjectById: async () => ({
        project: makeProject({ status: 'processing', progress: 40 }),
        latestJob: makeJob({ status: 'running', currentStage: 'extracting_frames', progress: 40 }),
      }),
      startProject: async () => {
        throw new Error('should not start');
      },
      cancelProject: async () => {
        cancelCalls += 1;
        await sleep(30);
        return {
          project: makeProject({ status: 'cancelled', progress: 40, errorMessage: 'Cancelled by user' }),
          job: makeJob({ status: 'cancelled', cancelRequested: true, progress: 40 }),
        };
      },
    };

    const ctrl = new ProcessingController({
      projectId: 'proj_cancel',
      api,
      pollIntervalMs: 5000,
      onStateChange: () => {},
    });
    await ctrl.init();
    await Promise.all([ctrl.cancel(), ctrl.cancel()]);
    ctrl.dispose();

    assert.equal(cancelCalls, 1);
    assert.equal(ctrl.getState().project?.status, 'cancelled');
  });

  it('8. retry works for failed and cancelled projects', async () => {
    let startCalls = 0;
    const api: ProcessingApiDeps = {
      getProjectById: async () => ({
        project: makeProject({ status: 'failed', errorMessage: 'Previous error' }),
        latestJob: makeJob({ status: 'failed' }),
      }),
      startProject: async () => {
        startCalls += 1;
        return {
          project: makeProject({ status: 'queued', progress: 0, errorMessage: null }),
          job: makeJob({ status: 'queued', aiJobId: 'job_ai_retry', progress: 0 }),
        };
      },
      cancelProject: async () => {
        throw new Error('unexpected');
      },
    };

    const ctrl = new ProcessingController({
      projectId: 'proj_retry',
      api,
      pollIntervalMs: 5000,
      onStateChange: () => {},
    });
    await ctrl.init();
    assert.equal(startCalls, 0);
    await ctrl.retry();
    ctrl.dispose();

    assert.equal(startCalls, 1);
    assert.equal(ctrl.getState().project?.status, 'queued');
  });

  it('9. transient network failures preserve current project state and retry polling', async () => {
    let calls = 0;
    const api: ProcessingApiDeps = {
      getProjectById: async () => {
        calls += 1;
        if (calls === 1) {
          return {
            project: makeProject({ status: 'processing', progress: 35 }),
            latestJob: makeJob({ status: 'running', currentStage: 'extracting_frames', progress: 35 }),
          };
        }
        if (calls === 2) {
          throw new Error('Network timeout');
        }
        return {
          project: makeProject({
            status: 'completed',
            progress: 100,
            outputFiles: [{ format: 'glb', fileName: 'model.glb', sizeBytes: 5000 }],
          }),
          latestJob: makeJob({ status: 'completed', currentStage: 'completed', progress: 100 }),
        };
      },
      startProject: async () => {
        throw new Error('unexpected');
      },
      cancelProject: async () => {
        throw new Error('unexpected');
      },
    };

    const ctrl = new ProcessingController({
      projectId: 'proj_net',
      api,
      pollIntervalMs: 25,
      onStateChange: () => {},
    });
    await ctrl.init();
    await ctrl.pollOnce();
    assert.equal(ctrl.getState().project?.progress, 35);
    assert.match(ctrl.getState().transientWarning ?? '', /Network timeout/);

    await ctrl.pollOnce();
    ctrl.dispose();
    assert.equal(ctrl.getState().project?.status, 'completed');
    assert.equal(ctrl.getState().transientWarning, null);
  });

  it('10. viewer remains disabled without valid outputs', () => {
    assert.equal(canOpenViewer(null), false);
    assert.equal(canOpenViewer(makeProject({ status: 'processing', outputFiles: [] })), false);
    assert.equal(canOpenViewer(makeProject({ status: 'completed', outputFiles: [] })), false);
    assert.equal(
      canOpenViewer(
        makeProject({
          status: 'completed',
          outputFiles: [{ format: 'glb', fileName: 'model.glb', sizeBytes: 0 }],
        })
      ),
      false
    );
    assert.equal(
      canOpenViewer(
        makeProject({
          status: 'completed',
          outputFiles: [{ format: 'glb', fileName: 'model.glb', sizeBytes: 12450 }],
        })
      ),
      true
    );
  });

  it('11. scene mode displays the honest Phase 9 Gaussian Splatting limitation', () => {
    const sceneProj = makeProject({
      processingMode: 'scene',
      status: 'completed',
      progress: 100,
      outputFiles: [],
    });
    const banner = getModeBanner(sceneProj);
    assert.equal(banner.tone, 'warning');
    assert.match(banner.title, /COLMAP SfM Only/i);
    assert.match(banner.message, /Gaussian Splatting.*not implemented yet/i);
    assert.equal(canOpenViewer(sceneProj), false);
  });
});
