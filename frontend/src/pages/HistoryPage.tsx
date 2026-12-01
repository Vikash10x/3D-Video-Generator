import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, Eye, Pencil, Plus, Search, Trash2, X } from 'lucide-react';
import { ApiError } from '../api/client';
import { deleteProject, getProjects, updateProject } from '../api/projects';
import { EmptyState } from '../components/common/EmptyState';
import { ErrorState } from '../components/common/ErrorState';
import { LoadingState } from '../components/common/LoadingState';
import { StatusBadge } from '../components/common/StatusBadge';
import type { BackendProject, ProcessingMode, ProjectStatus } from '../types';

export function HistoryPage() {
  const [projects, setProjects] = useState<BackendProject[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [modeFilter, setModeFilter] = useState<'all' | ProcessingMode>('all');
  const [statusFilter, setStatusFilter] = useState<'all' | ProjectStatus>('all');

  // Rename state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingName, setEditingName] = useState('');
  const [savingId, setSavingId] = useState<string | null>(null);

  // Delete confirmation state
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const loadProjects = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const filters = {
        ...(modeFilter !== 'all' ? { processingMode: modeFilter } : {}),
        ...(statusFilter !== 'all' ? { status: statusFilter } : {}),
      };
      const data = await getProjects(filters, signal);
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
  }, [modeFilter, statusFilter]);

  useEffect(() => {
    const controller = new AbortController();
    void loadProjects(controller.signal);
    return () => controller.abort();
  }, [loadProjects]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return projects;
    return projects.filter(
      (p) =>
        p.projectName.toLowerCase().includes(q) ||
        p.inputVideo.originalName.toLowerCase().includes(q)
    );
  }, [projects, search]);

  const startRename = (project: BackendProject) => {
    setActionError(null);
    setConfirmDeleteId(null);
    setEditingId(project._id);
    setEditingName(project.projectName);
  };

  const cancelRename = () => {
    setEditingId(null);
    setEditingName('');
  };

  const saveRename = async (id: string) => {
    const trimmed = editingName.trim();
    if (trimmed.length < 2 || trimmed.length > 160) {
      setActionError('Project name must be between 2 and 160 characters.');
      return;
    }

    setSavingId(id);
    setActionError(null);
    try {
      const updated = await updateProject(id, trimmed);
      setProjects((prev) => prev.map((p) => (p._id === id ? updated : p)));
      setEditingId(null);
      setEditingName('');
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Failed to rename project');
    } finally {
      setSavingId(null);
    }
  };

  const handleDelete = async (id: string) => {
    setDeletingId(id);
    setActionError(null);
    try {
      await deleteProject(id);
      setProjects((prev) => prev.filter((p) => p._id !== id));
      setConfirmDeleteId(null);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Failed to delete project');
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Project History</h1>
          <p className="mt-1 text-sm text-slate-400">
            Search, filter, rename, or delete your uploaded 3D reconstruction projects.
          </p>
        </div>

        <Link
          to="/upload"
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-500"
        >
          <Plus className="h-4 w-4" />
          New Upload
        </Link>
      </div>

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
          <option value="uploaded">Uploaded</option>
          <option value="queued">Queued</option>
          <option value="processing">Processing</option>
          <option value="completed">Completed</option>
          <option value="failed">Failed</option>
        </select>
      </div>

      {actionError && (
        <ErrorState title="Action Failed" message={actionError} />
      )}

      {loading ? (
        <LoadingState message="Loading project history..." />
      ) : error ? (
        <ErrorState
          title="Unable to Load History"
          message={error}
          onRetry={() => void loadProjects()}
        />
      ) : filtered.length === 0 ? (
        <EmptyState
          title="No Projects Found"
          description={
            projects.length === 0
              ? 'You have not uploaded any videos yet.'
              : 'No projects matched your current search or filter criteria.'
          }
          action={
            projects.length === 0 ? (
              <Link
                to="/upload"
                className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-500"
              >
                Upload Video
              </Link>
            ) : (
              <button
                type="button"
                onClick={() => {
                  setSearch('');
                  setModeFilter('all');
                  setStatusFilter('all');
                }}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-500"
              >
                Clear Filters
              </button>
            )
          }
        />
      ) : (
        <div className="divide-y divide-slate-800/80 rounded-xl border border-slate-800 bg-slate-900/50">
          {filtered.map((project) => {
            const isEditing = editingId === project._id;
            const isConfirmingDelete = confirmDeleteId === project._id;

            return (
              <div
                key={project._id}
                className="flex flex-col justify-between gap-4 p-5 sm:flex-row sm:items-center"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  {isEditing ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        value={editingName}
                        onChange={(e) => setEditingName(e.target.value)}
                        className="w-full max-w-xs rounded-lg border border-indigo-500 bg-slate-950 px-3 py-1.5 text-xs text-white focus:outline-none"
                      />
                      <button
                        type="button"
                        disabled={savingId === project._id}
                        onClick={() => void saveRename(project._id)}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
                      >
                        <Check className="h-3.5 w-3.5" />
                        Save
                      </button>
                      <button
                        type="button"
                        onClick={cancelRename}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
                      >
                        <X className="h-3.5 w-3.5" />
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-semibold text-white">
                        {project.projectName}
                      </span>
                      <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] uppercase text-slate-300">
                        {project.processingMode}
                      </span>
                      <StatusBadge status={project.status} />
                    </div>
                  )}

                  <p className="text-xs text-slate-400">
                    {project.inputVideo.originalName} •{' '}
                    {(project.inputVideo.sizeBytes / (1024 * 1024)).toFixed(2)} MB •{' '}
                    {new Date(project.createdAt).toLocaleString()}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    to={`/processing/${project._id}`}
                    className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-800"
                  >
                    Pipeline
                  </Link>
                  <Link
                    to={`/viewer/${project._id}`}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600/20 px-3 py-1.5 text-xs font-medium text-indigo-300 hover:bg-indigo-600/30"
                  >
                    <Eye className="h-3.5 w-3.5" />
                    Viewer
                  </Link>
                  {!isEditing && (
                    <button
                      type="button"
                      onClick={() => startRename(project)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
                    >
                      <Pencil className="h-3.5 w-3.5" />
                      Rename
                    </button>
                  )}

                  {isConfirmingDelete ? (
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={deletingId === project._id}
                        onClick={() => void handleDelete(project._id)}
                        className="rounded-lg bg-rose-600 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-rose-500 disabled:opacity-50"
                      >
                        {deletingId === project._id ? 'Deleting...' : 'Confirm'}
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteId(null)}
                        className="rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => {
                        cancelRename();
                        setConfirmDeleteId(project._id);
                      }}
                      className="inline-flex items-center gap-1 rounded-lg border border-rose-500/30 bg-rose-500/10 px-2.5 py-1.5 text-xs text-rose-300 hover:bg-rose-500/20"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      Delete
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
