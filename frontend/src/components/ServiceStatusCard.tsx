interface ServiceStatusCardProps {
  title: string;
  status: string;
  subtitle?: string;
  details?: Array<{ label: string; value: string }>;
}

export function ServiceStatusCard({
  title,
  status,
  subtitle,
  details = [],
}: ServiceStatusCardProps) {
  const isHealthy = ['ok', 'healthy', 'connected', 'available', 'installed'].includes(
    status.toLowerCase()
  );
  const isDegraded = status.toLowerCase() === 'degraded';

  const badgeClass = isHealthy
    ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
    : isDegraded
      ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
      : 'bg-rose-500/15 text-rose-300 border-rose-500/30';

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-slate-100">{title}</h3>
          {subtitle && <p className="mt-1 text-xs text-slate-400">{subtitle}</p>}
        </div>
        <span
          className={`rounded-full border px-2.5 py-0.5 text-xs font-medium uppercase ${badgeClass}`}
        >
          {status}
        </span>
      </div>

      {details.length > 0 && (
        <dl className="mt-4 space-y-1.5 border-t border-slate-800 pt-3 text-xs">
          {details.map((item) => (
            <div key={item.label} className="flex justify-between gap-2">
              <dt className="text-slate-400">{item.label}</dt>
              <dd className="font-mono text-slate-200">{item.value}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}
