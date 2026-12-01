import { Info } from 'lucide-react';

interface DemoDataBannerProps {
  message?: string;
}

export function DemoDataBanner({
  message = 'Demo Data Mode: Project records and pipeline previews below use local sample data. Live backend project APIs will be connected in Phases 4–5.',
}: DemoDataBannerProps) {
  return (
    <div className="flex items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
      <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
      <p className="leading-relaxed">{message}</p>
    </div>
  );
}
