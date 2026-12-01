import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, Clock, Eye, Info } from 'lucide-react';
import { getProjectById } from '../api/projects';
import { EmptyState } from '../components/common/EmptyState';
import { ErrorState } from '../components/common/ErrorState';
import { LoadingState } from '../components/common/LoadingState';
import { StatusBadge } from '../components/common/StatusBadge';
import type { BackendProcessingJob, BackendProject } from '../types';

export function ProcessingPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [project, setProject] = useState<BackendProject | null>(null);
  const [latestJob, setLatestJob] = useState<BackendProcessingJob | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadProject = useCallback(
    async (signal?: AbortSignal) => {
      if (!projectId) {
        setLoading(false);
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const data = await getProjectById(projectId, signal);
        if (!signal?.aborted) {
          setProject(data.project);
          setLatestJob(data.latestJob);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (!signal?.aborted) {
          setError(err instanceof Error ? err.message : 'Failed to load project');
          setProject(null);
          setLatestJob(null);
        }
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [projectId]
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadProject(controller.signal);
    return () => controller.abort();
  }, [loadProject]);

  if (loading) {
    return <LoadingState message="Loading project and job details..." />;
  }

  if (error) {
    return (
      <div className="space-y-4">
        <ErrorState
          title="Unable to Load Processing Details"
          message={error}
          onRetry={() => void loadProject()}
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
          <Link
            to={`/viewer/${project._id}`}
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-500"
          >
            <Eye className="h-4 w-4" />
            Open 3D Viewer
          </Link>
        </div>
      </div>

      {/* Honest NOT IMPLEMENTED notice */}
      <div className="flex items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
        <p className="leading-relaxed">
          AI 3D reconstruction (FFmpeg frame extraction, COLMAP pose estimation, Open3D mesh, and
          Gaussian Splatting) is <strong>NOT IMPLEMENTED yet</strong> (planned for Phases 6–9). Your
          video is safely stored and queued in MongoDB.
        </p>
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
    </div>
  );
}
