import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Box, Menu, X } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

export function PublicNavbar() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const { isAuthenticated } = useAuth();

  return (
    <header className="sticky top-0 z-40 border-b border-slate-800/80 bg-slate-950/85 backdrop-blur-md">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3.5 sm:px-6">
        <Link to="/" className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-purple-600 text-white shadow-sm">
            <Box className="h-5 w-5" />
          </div>
          <div>
            <span className="text-base font-bold tracking-tight text-white">
              Video2Reality AI
            </span>
          </div>
        </Link>

        <nav className="hidden items-center gap-7 text-sm text-slate-300 md:flex">
          <a href="#how-it-works" className="transition hover:text-white">
            How It Works
          </a>
          <a href="#modes" className="transition hover:text-white">
            Object &amp; Scene Modes
          </a>
          <a href="#formats" className="transition hover:text-white">
            Formats
          </a>
          <Link to="/dashboard" className="transition hover:text-white">
            Dashboard
          </Link>
        </nav>

        <div className="hidden items-center gap-3 md:flex">
          {isAuthenticated ? (
            <Link
              to="/dashboard"
              className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-indigo-500"
            >
              Open Dashboard
            </Link>
          ) : (
            <>
              <Link
                to="/login"
                className="rounded-lg border border-slate-800 px-4 py-2 text-sm font-medium text-slate-200 transition hover:bg-slate-900"
              >
                Sign In
              </Link>
              <Link
                to="/register"
                className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-indigo-500"
              >
                Get Started
              </Link>
            </>
          )}
        </div>

        <button
          type="button"
          onClick={() => setMobileOpen((prev) => !prev)}
          className="rounded-lg border border-slate-800 p-2 text-slate-300 md:hidden"
          aria-label="Toggle navigation menu"
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      {mobileOpen && (
        <div className="border-t border-slate-800 bg-slate-950 px-4 py-4 md:hidden">
          <div className="flex flex-col gap-3 text-sm text-slate-300">
            <a
              href="#how-it-works"
              onClick={() => setMobileOpen(false)}
              className="py-1 hover:text-white"
            >
              How It Works
            </a>
            <a
              href="#modes"
              onClick={() => setMobileOpen(false)}
              className="py-1 hover:text-white"
            >
              Object &amp; Scene Modes
            </a>
            <a
              href="#formats"
              onClick={() => setMobileOpen(false)}
              className="py-1 hover:text-white"
            >
              Formats
            </a>
            <Link
              to="/dashboard"
              onClick={() => setMobileOpen(false)}
              className="mt-2 rounded-lg bg-indigo-600 px-4 py-2 text-center font-medium text-white"
            >
              Open Dashboard
            </Link>
          </div>
        </div>
      )}
    </header>
  );
}
