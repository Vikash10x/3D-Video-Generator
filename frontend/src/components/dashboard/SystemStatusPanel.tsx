import { RefreshCw } from 'lucide-react';
import { useSystemHealth } from '../../hooks/useSystemHealth';
import { ServiceStatusCard } from '../ServiceStatusCard';
import { ErrorState } from '../common/ErrorState';
import { LoadingState } from '../common/LoadingState';

export function SystemStatusPanel() {
  const { health, loading, error, refresh } = useSystemHealth();

  const aiDeps = health?.dependencies.aiService.dependencies ?? {};

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-white">Live System Health</h2>
          <p className="text-xs text-slate-400">
            Real-time status from Backend (<code className="text-slate-300">/api/health</code>),
            MongoDB, and Python AI Service.
          </p>
        </div>

        <button
          type="button"
          onClick={refresh}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          {loading ? 'Checking...' : 'Refresh Status'}
        </button>
      </div>

      {loading && !health && <LoadingState message="Checking backend, MongoDB, and AI service..." />}

      {error && (
        <ErrorState
          title="Backend API Unreachable"
          message={`${error}. Make sure the Node.js backend is running on port 3000.`}
          onRetry={refresh}
        />
      )}

      {health && (
        <div className="grid gap-4 md:grid-cols-3">
          <ServiceStatusCard
            title="Backend API"
            status={health.status}
            subtitle="Node.js + Express"
            details={[
              {
                label: 'Last Checked',
                value: new Date(health.timestamp).toLocaleTimeString(),
              },
            ]}
          />

          <ServiceStatusCard
            title="MongoDB"
            status={health.dependencies.mongodb.status}
            subtitle="Mongoose Persistence"
            details={
              health.dependencies.mongodb.error
                ? [{ label: 'Error', value: health.dependencies.mongodb.error }]
                : [{ label: 'Ready State', value: String(health.dependencies.mongodb.readyState) }]
            }
          />

          <ServiceStatusCard
            title="AI Service"
            status={health.dependencies.aiService.status}
            subtitle="Python 3.11 + FastAPI"
            details={
              health.dependencies.aiService.status === 'healthy'
                ? [
                    {
                      label: 'Compute Mode',
                      value: (health.dependencies.aiService.computeMode ?? 'cpu').toUpperCase(),
                    },
                    {
                      label: 'Python',
                      value: health.dependencies.aiService.pythonVersion ?? '-',
                    },
                    {
                      label: 'FFmpeg',
                      value: aiDeps.ffmpeg?.status ?? 'unknown',
                    },
                    {
                      label: 'Open3D',
                      value: aiDeps.open3d?.status ?? 'not installed',
                    },
                    {
                      label: 'COLMAP',
                      value: aiDeps.colmap?.status ?? 'not installed',
                    },
                  ]
                : health.dependencies.aiService.error
                  ? [{ label: 'Error', value: health.dependencies.aiService.error }]
                  : []
            }
          />
        </div>
      )}
    </section>
  );
}
