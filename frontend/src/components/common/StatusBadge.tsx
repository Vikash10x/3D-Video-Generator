import type { ProjectStatus } from '../../types';

interface StatusBadgeProps {
  status: ProjectStatus | string;
}

const STATUS_STYLES: Record<string, string> = {
  completed: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  ok: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  healthy: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  connected: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  available: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  installed: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  processing: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30',
  running: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30',
  queued: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  uploaded: 'bg-slate-500/15 text-slate-300 border-slate-500/30',
  cancelled: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  degraded: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  failed: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  unreachable: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  disconnected: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
};

export function StatusBadge({ status }: StatusBadgeProps) {
  const key = status.toLowerCase();
  const style = STATUS_STYLES[key] ?? 'bg-slate-700/40 text-slate-300 border-slate-700';

  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-medium uppercase tracking-wide ${style}`}
    >
      {status}
    </span>
  );
}
