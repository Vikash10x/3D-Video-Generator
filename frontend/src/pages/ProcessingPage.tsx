import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  CheckCircle2,
  Circle,
  Clock,
  Eye,
  Info,
  Loader2,
  XCircle,
} from 'lucide-react';
import { DemoDataBanner } from '../components/common/DemoDataBanner';
import { EmptyState } from '../components/common/EmptyState';
import { ErrorState } from '../components/common/ErrorState';
import { StatusBadge } from '../components/common/StatusBadge';
import { DEMO_PROJECTS, getDemoStagesForProject } from '../data/demoProjects';

export function ProcessingPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [retryNotice, setRetryNotice] = useState<string | null>(null);
  const project = DEMO_PROJECTS.find((p) => p.id === projectId);

  if (!project) {
    return (
      <div className="space-y-6">
        <DemoDataBanner />
        <EmptyState
          title="Project Not Found"
          description={`No demo project matched ID "${projectId ?? 'unknown'}".`}
          action={
            <Link
              to="/history"
              className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-500"
            >
              Browse Demo Projects
            </Link>
          }
        />
      </div>
    );
  }

  const stages = getDemoStagesForProject(project);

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
            Project ID: <code className="text-slate-300">{project.id}</code> • Source:{' '}
            {project.videoFileName} ({project.videoDurationSec}s)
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
            to={`/viewer/${project.id}`}
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-500"
          >
            <Eye className="h-4 w-4" />
            Open 3D Viewer
          </Link>
        </div>
      </div>

      <DemoDataBanner message="Demo Processing View: Stage progress below reflects sample project states. Real FFmpeg, COLMAP, Open3D, and Gaussian Splatting execution will be connected in Phases 6–9." />

      {project.status === 'failed' && project.errorMessage && (
        <ErrorState
          title="Pipeline Failed (Demo State)"
          message={project.errorMessage}
          onRetry={() =>
            setRetryNotice(
              'Demo Retry Triggered: Real job retry API (POST /api/processing/:projectId/retry) will be implemented in Phase 6.'
            )
          }
        />
      )}

      {retryNotice && (
        <div className="flex items-start gap-2.5 rounded-xl border border-indigo-500/30 bg-indigo-500/10 p-4 text-xs text-indigo-200">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-indigo-400" />
          <span>{retryNotice}</span>
        </div>
      )}

      {/* Overall Progress */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
        <div className="flex items-center justify-between text-xs">
          <span className="font-medium text-slate-300">
            Current Stage: <span className="text-white">{project.currentStage}</span>
          </span>
          <span className="font-mono text-indigo-300">{project.progress}%</span>
        </div>
        <div className="mt-3 h-2.5 w-full overflow-hidden rounded-full bg-slate-800">
          <div
            className={`h-full rounded-full transition-all ${
              project.status === 'failed'
                ? 'bg-rose-500'
                : project.status === 'completed'
                  ? 'bg-emerald-500'
                  : 'bg-indigo-500'
            }`}
            style={{ width: `${project.progress}%` }}
          />
        </div>
      </div>

      {/* Pipeline Stage Tracker */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-6">
        <h2 className="text-base font-semibold text-white">Pipeline Stages</h2>
        <p className="mt-1 text-xs text-slate-400">
          {project.processingMode === 'object'
            ? 'Object Mode: Video Frames → COLMAP → Open3D Mesh'
            : 'Scene Mode: Video Frames → COLMAP → Gaussian Splatting'}
        </p>

        <div className="mt-6 space-y-4">
          {stages.map((stage, index) => {
            const Icon =
              stage.status === 'completed'
                ? CheckCircle2
                : stage.status === 'active'
                  ? Loader2
                  : stage.status === 'failed'
                    ? XCircle
                    : Circle;

            const iconColor =
              stage.status === 'completed'
                ? 'text-emerald-400'
                : stage.status === 'active'
                  ? 'text-indigo-400 animate-spin'
                  : stage.status === 'failed'
                    ? 'text-rose-400'
                    : 'text-slate-600';

            return (
              <div
                key={stage.id}
                className="flex items-start gap-4 rounded-xl border border-slate-800/80 bg-slate-950/60 p-4"
              >
                <Icon className={`mt-0.5 h-5 w-5 shrink-0 ${iconColor}`} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-sm font-medium text-white">
                      {index + 1}. {stage.label}
                    </p>
                    <span className="inline-flex items-center gap-1 text-[11px] uppercase text-slate-400">
                      <Clock className="h-3 w-3" />
                      {stage.status}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-400">{stage.description}</p>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
