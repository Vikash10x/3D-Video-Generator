import { Link } from 'react-router-dom';
import { Box } from 'lucide-react';

export function PublicFooter() {
  return (
    <footer className="border-t border-slate-800/80 bg-slate-950 py-10">
      <div className="mx-auto flex max-w-7xl flex-col items-start justify-between gap-6 px-4 sm:flex-row sm:items-center sm:px-6">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-purple-600 text-white">
            <Box className="h-4 w-4" />
          </div>
          <div>
            <p className="text-sm font-semibold text-white">Video2Reality AI</p>
            <p className="text-xs text-slate-400">
              Open-source Video-to-3D Mesh &amp; Gaussian Splatting Platform
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-5 text-xs text-slate-400">
          <Link to="/dashboard" className="hover:text-slate-200">
            Dashboard
          </Link>
          <Link to="/upload" className="hover:text-slate-200">
            Upload
          </Link>
          <Link to="/history" className="hover:text-slate-200">
            Projects
          </Link>
          <span>CPU-Only Dev Mode</span>
        </div>
      </div>
    </footer>
  );
}
