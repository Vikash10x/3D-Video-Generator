import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, Box, Download, Info, Layers, Maximize2, Move3d } from 'lucide-react';
import { getProjectById } from '../api/projects';
import { EmptyState } from '../components/common/EmptyState';
import { ErrorState } from '../components/common/ErrorState';
import { LoadingState } from '../components/common/LoadingState';
import { StatusBadge } from '../components/common/StatusBadge';
import type { BackendProject, ProcessingMode } from '../types';

export function ViewerPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [project, setProject] = useState<BackendProject | null>(null);
  const [activeTab, setActiveTab] = useState<ProcessingMode>('object');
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
          setActiveTab(data.project.processingMode);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (!signal?.aborted) {
          setError(err instanceof Error ? err.message : 'Failed to load project');
          setProject(null);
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
    return <LoadingState message="Loading project metadata..." />;
  }

  if (error) {
    return (
      <div className="space-y-4">
        <ErrorState
          title="Unable to Load Project"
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
            <StatusBadge status={project.status} />
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Project ID: <code className="text-slate-300">{project._id}</code> • Mode:{' '}
            {project.processingMode} • Source: {project.inputVideo.originalName}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            to={`/processing/${project._id}`}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-slate-800"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Pipeline
          </Link>
          <button
            type="button"
            disabled
            title="Planned for Phase 10"
            className="inline-flex cursor-not-allowed items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-400 opacity-60"
          >
            <Maximize2 className="h-3.5 w-3.5" />
            Fullscreen
          </button>
          <button
            type="button"
            disabled
            title="Planned for Phase 10"
            className="inline-flex cursor-not-allowed items-center gap-1.5 rounded-lg bg-indigo-600/40 px-3 py-2 text-xs font-medium text-indigo-200 opacity-60"
          >
            <Download className="h-3.5 w-3.5" />
            Download (Phase 10)
          </button>
        </div>
      </div>

      <div className="flex items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
        <p className="leading-relaxed">
          3D Rendering is <strong>NOT IMPLEMENTED Yet</strong>. Real Three.js Mesh (GLB/OBJ/PLY) and
          Gaussian Splatting (.splat/.ply) viewers will be integrated in Phase 10 once
          reconstruction outputs are generated.
        </p>
      </div>

      <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-3">
        <button
          type="button"
          onClick={() => setActiveTab('object')}
          className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-semibold transition ${
            activeTab === 'object'
              ? 'bg-indigo-600/20 text-indigo-300 border border-indigo-500/40'
              : 'border border-slate-800 bg-slate-900/60 text-slate-400 hover:text-slate-200'
          }`}
        >
          <Box className="h-4 w-4" />
          Mesh Viewer (Object Mode)
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('scene')}
          className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-semibold transition ${
            activeTab === 'scene'
              ? 'bg-purple-600/20 text-purple-300 border border-purple-500/40'
              : 'border border-slate-800 bg-slate-900/60 text-slate-400 hover:text-slate-200'
          }`}
        >
          <Layers className="h-4 w-4" />
          Gaussian Splat Viewer (Scene Mode)
        </button>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="flex min-h-[380px] flex-col items-center justify-center rounded-2xl border border-dashed border-slate-700 bg-slate-900/40 p-8 text-center lg:col-span-2">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-slate-800/80 text-indigo-400">
            <Move3d className="h-7 w-7" />
          </div>
          <span className="mt-4 rounded-full border border-amber-500/30 bg-amber-500/10 px-3 py-1 text-[11px] font-semibold uppercase tracking-wide text-amber-300">
            NOT IMPLEMENTED — Planned Phase 10
          </span>
          <h2 className="mt-3 text-lg font-semibold text-white">
            {activeTab === 'object'
              ? 'Three.js Mesh Viewport (GLB / OBJ / PLY)'
              : 'Three.js Gaussian Splat Viewport (.SPLAT / .PLY)'}
          </h2>
          <p className="mt-2 max-w-md text-xs leading-relaxed text-slate-400">
            {activeTab === 'object'
              ? 'Will mount Three.js OrbitControls, PBR lighting, wireframe toggle, and GLTFLoader/OBJLoader for reconstructed object meshes.'
              : 'Will mount a dedicated Three.js-compatible Gaussian Splat renderer for scene radiance fields.'}
          </p>
        </div>

        <aside className="space-y-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
            <h3 className="text-sm font-semibold text-white">Planned Export Formats</h3>
            <div className="mt-3 space-y-2 text-xs">
              {activeTab === 'object' ? (
                <>
                  <div className="flex justify-between rounded-lg bg-slate-950 px-3 py-2">
                    <span className="font-mono text-indigo-300">.GLB</span>
                    <span className="text-slate-400">Binary glTF (Textured)</span>
                  </div>
                  <div className="flex justify-between rounded-lg bg-slate-950 px-3 py-2">
                    <span className="font-mono text-indigo-300">.OBJ</span>
                    <span className="text-slate-400">Wavefront + MTL</span>
                  </div>
                  <div className="flex justify-between rounded-lg bg-slate-950 px-3 py-2">
                    <span className="font-mono text-indigo-300">.PLY</span>
                    <span className="text-slate-400">Dense Point Cloud / Mesh</span>
                  </div>
                </>
              ) : (
                <>
                  <div className="flex justify-between rounded-lg bg-slate-950 px-3 py-2">
                    <span className="font-mono text-purple-300">.SPLAT</span>
                    <span className="text-slate-400">Compressed Web Splat</span>
                  </div>
                  <div className="flex justify-between rounded-lg bg-slate-950 px-3 py-2">
                    <span className="font-mono text-purple-300">.PLY</span>
                    <span className="text-slate-400">3D Gaussian Splatting PLY</span>
                  </div>
                </>
              )}
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
}
