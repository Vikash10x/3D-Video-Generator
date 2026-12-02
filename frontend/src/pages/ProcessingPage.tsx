import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Clock,
  Eye,
  Info,
  Loader2,
  RotateCcw,
  XCircle,
} from 'lucide-react';
import { cancelProject, getProjectById, startProject } from '../api/projects';
import { EmptyState } from '../components/common/EmptyState';
import { ErrorState } from '../components/common/ErrorState';
import { LoadingState } from '../components/common/LoadingState';
import { StatusBadge } from '../components/common/StatusBadge';
import {
  canOpenViewer,
  canRetryStatus,
  getModeBanner,
  isActiveStatus,
  ProcessingController,
  type ProcessingViewState,
} from '../utils/processingController';

const INITIAL_STATE: ProcessingViewState = {
  project: null,
  latestJob: null,
  loading: true,
  starting: false,
  cancelling: false,
  error: null,
  actionError: null,
  transientWarning: null,
};

const BANNER_STYLES = {
  info: 'border-indigo-500/30 bg-indigo-500/10 text-indigo-200',
  success: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200',
  warning: 'border-amber-500/30 bg-amber-500/10 text-amber-200',
  error: 'border-rose-500/30 bg-rose-500/10 text-rose-200',
};

export function ProcessingPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [view, setView] = useState<ProcessingViewState>(INITIAL_STATE);
  const controllerRef = useRef<ProcessingController | null>(null);

  useEffect(() => {
    if (!projectId) {
      setView({ ...INITIAL_STATE, loading: false });
      return;
    }

    const controller = new ProcessingController({
      projectId,
      api: { getProjectById, startProject, cancelProject },
      onStateChange: setView,
    });
    controllerRef.current = controller;
    void controller.init();

    return () => {
      controller.dispose();
      if (controllerRef.current === controller) {
        controllerRef.current = null;
      }
    };
  }, [projectId]);

  if (view.loading) {
    return <LoadingState message="Loading project and job details..." />;
  }

  if (view.error) {
    return (
      <div className="space-y-4">
        <ErrorState
          title="Unable to Load Processing Details"
          message={view.error}
          onRetry={() => void controllerRef.current?.init()}
        />
        <Link
          to="/history"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-indigo-400 hover:text-indigo-300"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Project History
        </Link>
      </div>
    );
  }

  const { project, latestJob } = view;
  if (!project) {
    return (
      <EmptyState
        title="Project Not Found"
        description="No project matched the requested ID."
        action={
          <Link
            to="/history"
            className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-500"
          >
            Back to Project History
          </Link>
        }
      />
    );
  }

  const banner = getModeBanner(project);
  const active = isActiveStatus(project.status);
  const retryable = canRetryStatus(project.status);
  const viewerReady = canOpenViewer(project);
  const displayError = project.errorMessage || latestJob?.errorMessage || null;
  const logs = latestJob?.logs ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-bold tracking-tight text-white">
              {project.projectName}
            </h1>
            <span className="rounded bg-slate-800 px-2 py-0.5 text-xs font-medium uppercase text-slate-300">
              {project.processingMode} mode
            </span>
            <StatusBadge status={project.status} />
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Project ID: <code className="text-slate-300">{project._id}</code> • File:{' '}
            {project.inputVideo.originalName} (
            {(project.inputVideo.sizeBytes / (1024 * 1024)).toFixed(2)} MB)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            to="/history"
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-medium text-slate-300 transition hover:bg-slate-800"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            History
          </Link>

          {active && (
            <button
              type="button"
              disabled={view.cancelling}
              onClick={() => void controllerRef.current?.cancel()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2 text-xs font-semibold text-rose-200 transition hover:bg-rose-500/20 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {view.cancelling ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <XCircle className="h-3.5 w-3.5" />
              )}
              {view.cancelling ? 'Cancelling...' : 'Cancel Job'}
            </button>
          )}

          {retryable && (
            <button
              type="button"
              disabled={view.starting}
              onClick={() => void controllerRef.current?.retry()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-500/40 bg-indigo-500/15 px-3.5 py-2 text-xs font-semibold text-indigo-200 transition hover:bg-indigo-500/25 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {view.starting ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <RotateCcw className="h-3.5 w-3.5" />
              )}
              {view.starting ? 'Starting...' : 'Retry'}
            </button>
          )}

          {viewerReady ? (
            <Link
              to={`/viewer/${project._id}`}
              className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-500"
            >
              <Eye className="h-4 w-4" />
              Open 3D Viewer
            </Link>
          ) : (
            <button
              type="button"
              disabled
              title="3D Viewer is enabled only after reconstruction completes with valid output files."
              className="inline-flex cursor-not-allowed items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/60 px-4 py-2 text-xs font-semibold text-slate-400 opacity-60"
            >
              <Eye className="h-4 w-4" />
              Open 3D Viewer
            </button>
          )}
        </div>
      </div>

      {/* Mode-aware real status notice */}
      <div
        className={`flex items-start gap-3 rounded-xl border px-4 py-3 text-xs ${BANNER_STYLES[banner.tone]}`}
      >
        {banner.tone === 'success' ? (
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
        ) : banner.tone === 'error' ? (
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
        ) : (
          <Info className="mt-0.5 h-4 w-4 shrink-0" />
        )}
        <div className="space-y-0.5 leading-relaxed">
          <p className="font-semibold">{banner.title}</p>
          <p className="opacity-90">{banner.message}</p>
        </div>
      </div>

      {view.actionError && (
        <div className="flex items-start gap-2.5 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span>{view.actionError}</span>
        </div>
      )}

      {view.transientWarning && (
        <div className="flex items-start gap-2.5 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <span>{view.transientWarning}</span>
        </div>
      )}

      {/* Live Progress Bar */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
        <div className="flex items-center justify-between text-xs">
          <span className="font-medium text-slate-300">
            Stage: <code className="text-white">{latestJob?.currentStage ?? project.status}</code>
          </span>
          <span className="font-mono font-semibold text-white">{project.progress}%</span>
        </div>
        <div className="mt-2.5 h-2.5 w-full overflow-hidden rounded-full bg-slate-800">
          <div
            className={`h-full transition-all duration-300 ${
              project.status === 'failed'
                ? 'bg-rose-500'
                : project.status === 'completed'
                  ? 'bg-emerald-500'
                  : project.status === 'cancelled'
                    ? 'bg-amber-500'
                    : 'bg-indigo-500'
            }`}
            style={{ width: `${Math.max(0, Math.min(100, project.progress))}%` }}
          />
        </div>
        {displayError && (
          <p className="mt-3 text-xs text-rose-300">
            Error: <span className="font-mono">{displayError}</span>
          </p>
        )}
      </div>

      {/* Real Project & Latest Job Info */}
      <div className="grid gap-6 md:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
          <h2 className="text-sm font-semibold text-white">Project Record</h2>
          <dl className="mt-4 space-y-2.5 text-xs">
            <div className="flex justify-between gap-2">
              <dt className="text-slate-400">Status</dt>
              <dd className="font-mono text-slate-200">{project.status}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-400">Mode</dt>
              <dd className="font-mono text-slate-200">{project.processingMode}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-400">Progress</dt>
              <dd className="font-mono text-slate-200">{project.progress}%</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-400">Output Files</dt>
              <dd className="font-mono text-slate-200">
                {project.outputFiles?.length
                  ? project.outputFiles.map((f) => f.format.toUpperCase()).join(', ')
                  : 'None'}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-400">Uploaded</dt>
              <dd className="text-slate-200">
                {new Date(project.createdAt).toLocaleString()}
              </dd>
            </div>
          </dl>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">Latest Processing Job</h2>
            {latestJob && <StatusBadge status={latestJob.status} />}
          </div>
          {latestJob ? (
            <dl className="mt-4 space-y-2.5 text-xs">
              <div className="flex justify-between gap-2">
                <dt className="text-slate-400">Job ID</dt>
                <dd className="font-mono text-slate-200">{latestJob.jobId}</dd>
              </div>
              {latestJob.aiJobId && (
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-400">AI Job ID</dt>
                  <dd className="font-mono text-slate-200">{latestJob.aiJobId}</dd>
                </div>
              )}
              <div className="flex justify-between gap-2">
                <dt className="text-slate-400">Current Stage</dt>
                <dd className="inline-flex items-center gap-1 font-mono text-slate-200">
                  <Clock className="h-3 w-3 text-slate-400" />
                  {latestJob.currentStage}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-400">Job Progress</dt>
                <dd className="font-mono text-slate-200">{latestJob.progress}%</dd>
              </div>
            </dl>
          ) : (
            <p className="mt-4 text-xs text-slate-400">No processing job record found.</p>
          )}
        </div>
      </div>

      {/* Latest Job Logs */}
      {logs.length > 0 && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
          <h2 className="text-sm font-semibold text-white">Processing Logs</h2>
          <ul className="mt-3 max-h-56 space-y-1.5 overflow-y-auto font-mono text-[11px]">
            {logs.slice(-20).map((entry, idx) => (
              <li
                key={`${entry.timestamp}-${idx}`}
                className={`flex gap-2 ${
                  entry.level === 'error' ? 'text-rose-300' : 'text-slate-300'
                }`}
              >
                <span className="shrink-0 text-slate-500">
                  {new Date(entry.timestamp).toLocaleTimeString()}
                </span>
                <span className="break-all">{entry.message}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
