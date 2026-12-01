import type { LucideIcon } from 'lucide-react';

interface OverviewCardProps {
  title: string;
  value: number;
  subtitle: string;
  icon: LucideIcon;
  accentClass?: string;
}

export function OverviewCard({
  title,
  value,
  subtitle,
  icon: Icon,
  accentClass = 'text-indigo-400 bg-indigo-500/10 border-indigo-500/20',
}: OverviewCardProps) {
  return (
    <div className="rounded-xl border border-slate-800/90 bg-slate-900/60 p-5 transition hover:border-slate-700">
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
          {title}
        </span>
        <div className={`flex h-9 w-9 items-center justify-center rounded-lg border ${accentClass}`}>
          <Icon className="h-4 w-4" />
        </div>
      </div>
      <p className="mt-3 text-3xl font-bold tracking-tight text-white">{value}</p>
      <p className="mt-1 text-xs text-slate-400">{subtitle}</p>
    </div>
  );
}
