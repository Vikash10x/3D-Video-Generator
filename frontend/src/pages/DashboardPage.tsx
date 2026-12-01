import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  Box,
  CheckCircle2,
  Clock,
  FolderKanban,
  Layers,
  Plus,
} from 'lucide-react';
import { getProjects } from '../api/projects';
import { EmptyState } from '../components/common/EmptyState';
import { ErrorState } from '../components/common/ErrorState';
import { LoadingState } from '../components/common/LoadingState';
import { StatusBadge } from '../components/common/StatusBadge';
import { OverviewCard } from '../components/dashboard/OverviewCard';
import { SystemStatusPanel } from '../components/dashboard/SystemStatusPanel';
import type { BackendProject } from '../types';

export function DashboardPage() {
  const [projects, setProjects] = useState<BackendProject[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadProjects = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const data = await getProjects(undefined, signal);
      if (!signal?.aborted) {
        setProjects(data.projects);
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (!signal?.aborted) {
        setError(err instanceof Error ? err.message : 'Failed to load projects');
      }
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadProjects(controller.signal);
    return () => controller.abort();
  }, [loadProjects]);

  const totalProjects = projects.length;
  const completedCount = projects.filter((p) => p.status === 'completed').length;
  const activeCount = projects.filter(
    (p) => p.status === 'uploaded' || p.status === 'queued' || p.status === 'processing'
  ).length;
  const failedCount = projects.filter((p) => p.status === 'failed').length;
  const objectCount = projects.filter((p) => p.processingMode === 'object').length;
  const sceneCount = projects.filter((p) => p.processingMode === 'scene').length;
  const recentProjects = projects.slice(0, 5);

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Dashboard</h1>
          <p className="mt-1 text-sm text-slate-400">
            Monitor system health and manage your 3D reconstruction projects.
          </p>
        </div>

        <Link
          to="/upload"
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white transition hover:bg-indigo-500"
        >
          <Plus className="h-4 w-4" />
          New Video Upload
        </Link>
      </div>

      {/* Live System Status */}
      <SystemStatusPanel />

      {/* Real Project Metrics */}
      {loading ? (
        <LoadingState message="Loading your projects from MongoDB..." />
      ) : error ? (
        <ErrorState
          title="Unable to Load Projects"
          message={error}
          onRetry={() => void loadProjects()}
        />
      ) : (
        <>
          <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <OverviewCard
              title="Total Projects"
              value={totalProjects}
              subtitle={`${objectCount} Object • ${sceneCount} Scene`}
              icon={FolderKanban}
            />
            <OverviewCard
              title="Completed"
              value={completedCount}
              subtitle="Ready for 3D preview"
              icon={CheckCircle2}
              accentClass="text-emerald-400 bg-emerald-500/10 border-emerald-500/20"
            />
            <OverviewCard
              title="Uploaded / Queued"
              value={activeCount}
              subtitle="Awaiting reconstruction"
              icon={Clock}
              accentClass="text-sky-400 bg-sky-500/10 border-sky-500/20"
            />
            <OverviewCard
              title="Failed"
              value={failedCount}
              subtitle="Requires attention"
              icon={AlertCircle}
              accentClass="text-rose-400 bg-rose-500/10 border-rose-500/20"
            />
          </section>

          <section className="rounded-xl border border-slate-800 bg-slate-900/50">
            <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
              <div>
                <h2 className="text-base font-semibold text-white">Recent Projects</h2>
                <p className="text-xs text-slate-400">
                  Live records from MongoDB ({totalProjects} total).
                </p>
              </div>
              <Link
                to="/history"
                className="text-xs font-medium text-indigo-400 hover:text-indigo-300"
              >
                View all →
              </Link>
            </div>

            {recentProjects.length === 0 ? (
              <div className="p-5">
                <EmptyState
                  title="No Projects Yet"
                  description="Upload your first object or scene video to create a project."
                  action={
                    <Link
                      to="/upload"
                      className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-500"
                    >
                      Upload Video
                    </Link>
                  }
                />
              </div>
            ) : (
              <div className="divide-y divide-slate-800/80">
                {recentProjects.map((project) => (
                  <div
                    key={project._id}
                    className="flex flex-col justify-between gap-4 px-5 py-4 sm:flex-row sm:items-center"
                  >
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2.5">
                        <span className="inline-flex items-center gap-1.5 text-sm font-medium text-white">
                          {project.processingMode === 'object' ? (
                            <Box className="h-3.5 w-3.5 text-indigo-400" />
                          ) : (
                            <Layers className="h-3.5 w-3.5 text-purple-400" />
                          )}
                          {project.projectName}
                        </span>
                        <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] font-medium uppercase text-slate-300">
                          {project.processingMode}
                        </span>
                        <StatusBadge status={project.status} />
                      </div>
                      <p className="text-xs text-slate-400">
                        {project.inputVideo.originalName} •{' '}
                        {(project.inputVideo.sizeBytes / (1024 * 1024)).toFixed(2)} MB •{' '}
                        {new Date(project.createdAt).toLocaleString()}
                      </p>
                    </div>

                    <div className="flex items-center gap-2">
                      <Link
                        to={`/processing/${project._id}`}
                        className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-300 transition hover:bg-slate-800"
                      >
                        Pipeline
                      </Link>
                      <Link
                        to={`/viewer/${project._id}`}
                        className="rounded-lg bg-indigo-600/20 px-3 py-1.5 text-xs font-medium text-indigo-300 transition hover:bg-indigo-600/30"
                      >
                        Viewer
                      </Link>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
