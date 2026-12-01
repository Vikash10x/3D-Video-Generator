import { Link } from 'react-router-dom';
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  FolderKanban,
  Plus,
} from 'lucide-react';
import { DemoDataBanner } from '../components/common/DemoDataBanner';
import { StatusBadge } from '../components/common/StatusBadge';
import { OverviewCard } from '../components/dashboard/OverviewCard';
import { SystemStatusPanel } from '../components/dashboard/SystemStatusPanel';
import { DEMO_PROJECTS } from '../data/demoProjects';

export function DashboardPage() {
  const totalProjects = DEMO_PROJECTS.length;
  const completedCount = DEMO_PROJECTS.filter((p) => p.status === 'completed').length;
  const processingCount = DEMO_PROJECTS.filter((p) => p.status === 'processing').length;
  const failedCount = DEMO_PROJECTS.filter((p) => p.status === 'failed').length;

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Dashboard</h1>
          <p className="mt-1 text-sm text-slate-400">
            Monitor system health and inspect recent 3D reconstruction projects.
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

      {/* Live System Status (Real API Data) */}
      <SystemStatusPanel />

      {/* Demo Data Notice */}
      <DemoDataBanner />

      {/* Overview Cards (Demo Metrics) */}
      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <OverviewCard
          title="Total Projects"
          value={totalProjects}
          subtitle="Demo records"
          icon={FolderKanban}
        />
        <OverviewCard
          title="Completed"
          value={completedCount}
          subtitle="Ready for preview"
          icon={CheckCircle2}
          accentClass="text-emerald-400 bg-emerald-500/10 border-emerald-500/20"
        />
        <OverviewCard
          title="Processing"
          value={processingCount}
          subtitle="Active pipeline jobs"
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

      {/* Recent Uploads (Demo Data) */}
      <section className="rounded-xl border border-slate-800 bg-slate-900/50">
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
          <div>
            <h2 className="text-base font-semibold text-white">Recent Projects (Demo)</h2>
            <p className="text-xs text-slate-400">
              Sample Object Mode and Scene Mode entries.
            </p>
          </div>
          <Link to="/history" className="text-xs font-medium text-indigo-400 hover:text-indigo-300">
            View all →
          </Link>
        </div>

        <div className="divide-y divide-slate-800/80">
          {DEMO_PROJECTS.map((project) => (
            <div
              key={project.id}
              className="flex flex-col justify-between gap-4 px-5 py-4 sm:flex-row sm:items-center"
            >
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2.5">
                  <span className="text-sm font-medium text-white">{project.projectName}</span>
                  <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] font-medium uppercase text-slate-300">
                    {project.processingMode}
                  </span>
                  <StatusBadge status={project.status} />
                </div>
                <p className="text-xs text-slate-400">
                  {project.videoFileName} • {project.videoDurationSec}s • Stage:{' '}
                  {project.currentStage}
                </p>
              </div>

              <div className="flex items-center gap-2">
                <Link
                  to={`/processing/${project.id}`}
                  className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-300 transition hover:bg-slate-800"
                >
                  Pipeline
                </Link>
                <Link
                  to={`/viewer/${project.id}`}
                  className="rounded-lg bg-indigo-600/20 px-3 py-1.5 text-xs font-medium text-indigo-300 transition hover:bg-indigo-600/30"
                >
                  Viewer
                </Link>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
