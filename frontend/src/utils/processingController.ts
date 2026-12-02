import type {
  BackendProcessingJob,
  BackendProject,
  CancelProjectResponse,
  ProjectDetailResponse,
  ProjectStatus,
  StartProjectResponse,
} from '../types/index.ts';

export interface ProcessingApiDeps {
  getProjectById: (id: string, signal?: AbortSignal) => Promise<ProjectDetailResponse>;
  startProject: (id: string, signal?: AbortSignal) => Promise<StartProjectResponse>;
  cancelProject: (id: string) => Promise<CancelProjectResponse>;
}

export interface ProcessingViewState {
  project: BackendProject | null;
  latestJob: BackendProcessingJob | null;
  loading: boolean;
  starting: boolean;
  cancelling: boolean;
  error: string | null;
  actionError: string | null;
  transientWarning: string | null;
}

export interface ModeBannerInfo {
  tone: 'info' | 'success' | 'warning' | 'error';
  title: string;
  message: string;
}

// Module-level deduplication for in-flight /start calls across StrictMode remounts
const inFlightStarts = new Map<string, Promise<StartProjectResponse>>();

export function isActiveStatus(status?: ProjectStatus | string | null): boolean {
  return status === 'queued' || status === 'processing';
}

export function isTerminalStatus(status?: ProjectStatus | string | null): boolean {
  return status === 'completed' || status === 'failed' || status === 'cancelled';
}

export function canRetryStatus(status?: ProjectStatus | string | null): boolean {
  return status === 'failed' || status === 'cancelled';
}

export function canOpenViewer(project: BackendProject | null): boolean {
  if (!project || project.status !== 'completed') return false;
  if (!Array.isArray(project.outputFiles) || project.outputFiles.length === 0) return false;
  return project.outputFiles.some(
    (file) =>
      Boolean(file?.format && (file.fileName || file.relativePath)) &&
      (file.sizeBytes === undefined || file.sizeBytes > 0)
  );
}

export function getModeBanner(project: BackendProject): ModeBannerInfo {
  if (project.processingMode === 'scene') {
    if (project.status === 'failed') {
      return {
        tone: 'error',
        title: 'Scene SfM Failed',
        message: project.errorMessage || 'Scene preprocessing failed.',
      };
    }
    if (project.status === 'cancelled') {
      return {
        tone: 'warning',
        title: 'Scene Job Cancelled',
        message: 'Scene processing was cancelled before completion.',
      };
    }
    return {
      tone: 'warning',
      title: 'Scene Mode: COLMAP SfM Only (Gaussian Splatting Planned for Phase 9)',
      message:
        'COLMAP camera pose estimation is active, but Gaussian Splatting (.splat/.ply) is not implemented yet. No navigable 3D Gaussian Splat scene is generated in this phase.',
    };
  }

  // Object mode
  if (project.status === 'completed') {
    if (canOpenViewer(project)) {
      return {
        tone: 'success',
        title: '3D Mesh Reconstruction Complete',
        message:
          'FFmpeg frame extraction, COLMAP SfM, and Open3D Poisson mesh export completed. Output files are ready.',
      };
    }
    return {
      tone: 'warning',
      title: 'Completed Without Valid Output Files',
      message:
        'The job finished, but no valid 3D output files were recorded. Viewer remains disabled.',
    };
  }

  if (project.status === 'failed') {
    return {
      tone: 'error',
      title: 'Object Reconstruction Failed',
      message: project.errorMessage || 'Object mesh reconstruction failed.',
    };
  }

  if (project.status === 'cancelled') {
    return {
      tone: 'warning',
      title: 'Reconstruction Cancelled',
      message: 'Object reconstruction was cancelled. You can retry whenever ready.',
    };
  }

  return {
    tone: 'info',
    title: 'Object Mode Reconstruction Active',
    message:
      'Running real FFmpeg frame extraction, COLMAP CPU SfM, and Open3D mesh reconstruction.',
  };
}

function getErrorStatus(err: unknown): number | undefined {
  if (err && typeof err === 'object' && 'status' in err) {
    const s = (err as { status?: unknown }).status;
    if (typeof s === 'number') return s;
  }
  return undefined;
}

function isAbortError(err: unknown): boolean {
  return Boolean(
    err &&
      typeof err === 'object' &&
      'name' in err &&
      (err as { name?: unknown }).name === 'AbortError'
  );
}

export class ProcessingController {
  private readonly projectId: string;
  private readonly api: ProcessingApiDeps;
  private readonly pollIntervalMs: number;
  private readonly maxConsecutivePollErrors: number;
  private readonly onStateChange: (state: ProcessingViewState) => void;

  private state: ProcessingViewState = {
    project: null,
    latestJob: null,
    loading: true,
    starting: false,
    cancelling: false,
    error: null,
    actionError: null,
    transientWarning: null,
  };

  private disposed = false;
  private autoStartAttempted = false;
  private pollingInFlight = false;
  private consecutivePollErrors = 0;
  private pollTimer: ReturnType<typeof setInterval> | null = null;
  private abortController: AbortController | null = null;

  constructor(options: {
    projectId: string;
    api: ProcessingApiDeps;
    onStateChange: (state: ProcessingViewState) => void;
    pollIntervalMs?: number;
    maxConsecutivePollErrors?: number;
  }) {
    this.projectId = options.projectId;
    this.onStateChange = options.onStateChange;
    this.api = options.api;
    this.pollIntervalMs = options.pollIntervalMs ?? 2500;
    this.maxConsecutivePollErrors = options.maxConsecutivePollErrors ?? 5;
  }

  getState(): ProcessingViewState {
    return this.state;
  }

  private emit(patch: Partial<ProcessingViewState>): void {
    if (this.disposed) return;
    this.state = { ...this.state, ...patch };
    this.onStateChange(this.state);
  }

  private stopPolling(): void {
    if (this.pollTimer !== null) {
      clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
  }

  private startPolling(): void {
    if (this.disposed || this.pollTimer !== null) return;
    this.pollTimer = setInterval(() => {
      void this.pollOnce();
    }, this.pollIntervalMs);
  }

  private async runStartWithDedup(signal?: AbortSignal): Promise<StartProjectResponse> {
    const existing = inFlightStarts.get(this.projectId);
    if (existing) {
      return existing;
    }
    const promise = this.api.startProject(this.projectId, signal).finally(() => {
      inFlightStarts.delete(this.projectId);
    });
    inFlightStarts.set(this.projectId, promise);
    return promise;
  }

  async init(): Promise<void> {
    if (this.disposed) return;
    this.abortController?.abort();
    this.abortController = new AbortController();
    const { signal } = this.abortController;

    this.emit({ loading: true, error: null, actionError: null, transientWarning: null });

    try {
      const detail = await this.api.getProjectById(this.projectId, signal);
      if (this.disposed || signal.aborted) return;

      this.emit({
        project: detail.project,
        latestJob: detail.latestJob,
        loading: false,
      });

      if (detail.project.status === 'uploaded' && !this.autoStartAttempted) {
        this.autoStartAttempted = true;
        await this.dispatchStart(signal);
        return;
      }

      if (isActiveStatus(detail.project.status)) {
        this.startPolling();
      }
    } catch (err) {
      if (isAbortError(err) || this.disposed) return;
      this.emit({
        loading: false,
        error: err instanceof Error ? err.message : 'Failed to load project',
      });
    }
  }

  private async dispatchStart(signal?: AbortSignal): Promise<void> {
    if (this.disposed) return;
    this.emit({ starting: true, actionError: null });

    try {
      const started = await this.runStartWithDedup(signal);
      if (this.disposed || signal?.aborted) return;

      this.emit({
        project: started.project,
        latestJob: started.job,
        starting: false,
        transientWarning: null,
      });

      if (isActiveStatus(started.project.status)) {
        this.startPolling();
      }
    } catch (err) {
      if (isAbortError(err) || this.disposed) return;

      // 409 Conflict means another tab/render already queued/started it: fetch latest state
      if (getErrorStatus(err) === 409) {
        try {
          const latest = await this.api.getProjectById(this.projectId, signal);
          if (this.disposed || signal?.aborted) return;
          this.emit({
            project: latest.project,
            latestJob: latest.latestJob,
            starting: false,
            actionError: null,
          });
          if (isActiveStatus(latest.project.status)) {
            this.startPolling();
          }
          return;
        } catch (refreshErr) {
          if (isAbortError(refreshErr) || this.disposed) return;
        }
      }

      this.emit({
        starting: false,
        actionError: err instanceof Error ? err.message : 'Failed to start reconstruction',
      });
    }
  }

  async pollOnce(): Promise<void> {
    if (this.disposed || this.pollingInFlight) return;
    this.pollingInFlight = true;

    try {
      const detail = await this.api.getProjectById(
        this.projectId,
        this.abortController?.signal
      );
      if (this.disposed) return;

      this.consecutivePollErrors = 0;
      this.emit({
        project: detail.project,
        latestJob: detail.latestJob,
        transientWarning: null,
      });

      if (isTerminalStatus(detail.project.status)) {
        this.stopPolling();
      }
    } catch (err) {
      if (isAbortError(err) || this.disposed) return;

      this.consecutivePollErrors += 1;
      const msg = err instanceof Error ? err.message : 'Network error';
      if (this.consecutivePollErrors >= this.maxConsecutivePollErrors) {
        this.stopPolling();
        this.emit({
          transientWarning: `Live status updates paused after ${this.consecutivePollErrors} failed attempts (${msg}).`,
        });
      } else {
        this.emit({
          transientWarning: `Temporary network issue while refreshing status (${msg}). Retrying...`,
        });
      }
    } finally {
      this.pollingInFlight = false;
    }
  }

  async cancel(): Promise<void> {
    if (this.disposed || this.state.cancelling) return;
    if (!this.state.project || !isActiveStatus(this.state.project.status)) return;

    this.emit({ cancelling: true, actionError: null });

    try {
      const res = await this.api.cancelProject(this.projectId);
      if (this.disposed) return;

      this.stopPolling();
      this.emit({
        project: res.project,
        latestJob: res.job,
        cancelling: false,
        transientWarning: null,
      });
    } catch (err) {
      if (this.disposed) return;
      this.emit({
        cancelling: false,
        actionError: err instanceof Error ? err.message : 'Failed to cancel reconstruction',
      });
    }
  }

  async retry(): Promise<void> {
    if (this.disposed || this.state.starting || this.state.cancelling) return;
    if (!this.state.project || !canRetryStatus(this.state.project.status)) return;

    await this.dispatchStart(this.abortController?.signal);
  }

  dispose(): void {
    this.disposed = true;
    this.stopPolling();
    this.abortController?.abort();
    this.abortController = null;
  }
}
