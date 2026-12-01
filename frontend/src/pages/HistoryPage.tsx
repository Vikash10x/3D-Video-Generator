import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Eye, RotateCcw, Search, Trash2 } from 'lucide-react';
import { DemoDataBanner } from '../components/common/DemoDataBanner';
import { EmptyState } from '../components/common/EmptyState';
import { StatusBadge } from '../components/common/StatusBadge';
import { DEMO_PROJECTS } from '../data/demoProjects';
import type { ProcessingMode, ProjectItem, ProjectStatus } from '../types';

export function HistoryPage() {
  const [projects, setProjects] = useState<ProjectItem[]>(DEMO_PROJECTS);
  const [search, setSearch] = useState('');
  const [modeFilter, setModeFilter] = useState<'all' | ProcessingMode>('all');
  const [statusFilter, setStatusFilter] = useState<'all' | ProjectStatus>('all');

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return projects.filter((p) => {
      const matchesSearch =
        !q ||
        p.projectName.toLowerCase().includes(q) ||
        p.videoFileName.toLowerCase().includes(q);
      const matchesMode = modeFilter === 'all' || p.processingMode === modeFilter;
      const matchesStatus = statusFilter === 'all' || p.status === statusFilter;
      return matchesSearch && matchesMode && matchesStatus;
    });
  }, [projects, search, modeFilter, statusFilter]);

  const handleLocalDelete = (id: string) => {
    setProjects((prev) => prev.filter((item) => item.id !== id));
  };

  const handleResetDemo = () => {
    setProjects(DEMO_PROJECTS);
    setSearch('');
    setModeFilter('all');
    setStatusFilter('all');
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Project History</h1>
          <p className="mt-1 text-sm text-slate-400">
            Search and filter sample Object Mode and Scene Mode reconstructions.
          </p>
        </div>

        {projects.length !== DEMO_PROJECTS.length && (
          <button
            type="button"
            onClick={handleResetDemo}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset Demo List
          </button>
        )}
      </div>

      <DemoDataBanner message="Demo Data Only: Deleting an item here updates local browser state only. Real MongoDB persistence and deletion APIs will be added in Phase 4." />

      {/* Search & Filters */}
      <div className="grid gap-3 rounded-xl border border-slate-800 bg-slate-900/50 p-4 sm:grid-cols-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search projects or videos..."
            className="w-full rounded-lg border border-slate-700 bg-slate-950 py-2 pl-9 pr-3 text-xs text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
          />
        </div>

        <select
          value={modeFilter}
          onChange={(e) => setModeFilter(e.target.value as 'all' | ProcessingMode)}
          aria-label="Filter by mode"
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
        >
          <option value="all">All Modes</option>
          <option value="object">Object Mode (Mesh)</option>
          <option value="scene">Scene Mode (Gaussian Splat)</option>
        </select>

        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as 'all' | ProjectStatus)}
          aria-label="Filter by status"
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
        >
          <option value="all">All Statuses</option>
          <option value="completed">Completed</option>
          <option value="processing">Processing</option>
          <option value="failed">Failed</option>
        </select>
      </div>

      {/* Results */}
      {filtered.length === 0 ? (
        <EmptyState
          title="No Matching Projects"
          description="Try clearing your search query or resetting the demo project list."
          action={
            <button
              type="button"
              onClick={handleResetDemo}
              className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-500"
            >
              Reset Filters &amp; Demo Data
            </button>
          }
        />
      ) : (
        <div className="divide-y divide-slate-800/80 rounded-xl border border-slate-800 bg-slate-900/50">
          {filtered.map((project) => (
            <div
              key={project.id}
              className="flex flex-col justify-between gap-4 p-5 sm:flex-row sm:items-center"
            >
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-white">{project.projectName}</span>
                  <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] uppercase text-slate-300">
                    {project.processingMode}
                  </span>
                  <StatusBadge status={project.status} />
                </div>
                <p className="text-xs text-slate-400">
                  {project.videoFileName} • {new Date(project.createdAt).toLocaleDateString()} •{' '}
                  {project.outputFiles.length > 0
                    ? `Formats: ${project.outputFiles.map((f) => f.format.toUpperCase()).join(', ')}`
                    : `Stage: ${project.currentStage}`}
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <Link
                  to={`/processing/${project.id}`}
                  className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-800"
                >
                  Pipeline
                </Link>
                <Link
                  to={`/viewer/${project.id}`}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600/20 px-3 py-1.5 text-xs font-medium text-indigo-300 hover:bg-indigo-600/30"
                >
                  <Eye className="h-3.5 w-3.5" />
                  Preview
                </Link>
                <button
                  type="button"
                  onClick={() => handleLocalDelete(project.id)}
                  title="Remove from local demo list"
                  className="inline-flex items-center gap-1 rounded-lg border border-rose-500/30 bg-rose-500/10 px-2.5 py-1.5 text-xs text-rose-300 hover:bg-rose-500/20"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Remove
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
