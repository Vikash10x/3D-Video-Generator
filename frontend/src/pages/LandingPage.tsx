import { Link } from 'react-router-dom';
import {
  ArrowRight,
  Box,
  Cpu,
  Film,
  Layers,
  Sparkles,
  Upload,
} from 'lucide-react';
import { PublicFooter } from '../components/layout/PublicFooter';
import { PublicNavbar } from '../components/layout/PublicNavbar';

const STEPS = [
  {
    step: '01',
    title: 'Upload Ordinary Video',
    description: 'Record a 360° orbit of an object or a slow walkthrough of a room in MP4 or MOV.',
    icon: Upload,
  },
  {
    step: '02',
    title: 'FFmpeg Frame Extraction',
    description: 'Extract sharp, non-redundant keyframes at a controlled frame rate.',
    icon: Film,
  },
  {
    step: '03',
    title: 'COLMAP Camera Poses',
    description: 'Structure-from-Motion estimates accurate camera intrinsics and 3D positions.',
    icon: Cpu,
  },
  {
    step: '04',
    title: '3D Mesh or Gaussian Splat',
    description: 'Export textured GLB/OBJ/PLY meshes for objects or interactive Splats for scenes.',
    icon: Box,
  },
];

const FAQS = [
  {
    q: 'What is the difference between Object Mode and Scene Mode?',
    a: 'Object Mode uses Open3D to reconstruct a watertight textured mesh (GLB/OBJ/PLY) for physical objects. Scene Mode uses Gaussian Splatting (.splat/.ply) for photorealistic rooms and environments.',
  },
  {
    q: 'Does it require an NVIDIA GPU?',
    a: 'Development runs in CPU-only mode with small sample videos. GPU acceleration (CUDA) is optional for faster cloud or production processing.',
  },
  {
    q: 'Which video formats are supported?',
    a: 'MP4, MOV, AVI, MKV, and WebM are supported. Short 10–30 second clips with steady lighting and slow camera movement produce the best results.',
  },
];

export function LandingPage() {
  return (
    <div className="flex min-h-screen flex-col bg-slate-950 text-slate-100">
      <PublicNavbar />

      <main className="flex-1">
        {/* Hero */}
        <section className="relative overflow-hidden border-b border-slate-800/80 px-4 py-20 sm:px-6 lg:py-28">
          <div className="mx-auto max-w-5xl text-center">
            <span className="inline-flex items-center gap-2 rounded-full border border-indigo-500/30 bg-indigo-500/10 px-3.5 py-1 text-xs font-medium text-indigo-300">
              <Sparkles className="h-3.5 w-3.5" />
              Open-Source Video-to-3D Reconstruction
            </span>

            <h1 className="mt-6 text-4xl font-bold tracking-tight text-white sm:text-6xl">
              Turn Ordinary Videos into{' '}
              <span className="bg-gradient-to-r from-indigo-400 to-purple-400 bg-clip-text text-transparent">
                Interactive 3D Reality
              </span>
            </h1>

            <p className="mx-auto mt-6 max-w-2xl text-base leading-relaxed text-slate-400 sm:text-lg">
              Video2Reality AI converts standard handheld videos into textured 3D meshes for
              objects or photorealistic Gaussian Splat scenes for rooms and environments.
            </p>

            <div className="mt-10 flex flex-wrap items-center justify-center gap-4">
              <Link
                to="/dashboard"
                className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-6 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500"
              >
                Get Started
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                to="/upload"
                className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-6 py-3 text-sm font-semibold text-slate-200 transition hover:bg-slate-800"
              >
                Try Upload UI
              </Link>
            </div>
          </div>
        </section>

        {/* How It Works */}
        <section id="how-it-works" className="mx-auto max-w-7xl px-4 py-16 sm:px-6">
          <div className="text-center">
            <h2 className="text-2xl font-bold text-white sm:text-3xl">How It Works</h2>
            <p className="mt-2 text-sm text-slate-400">
              A modular pipeline powered by FFmpeg, COLMAP, Open3D, and Gaussian Splatting.
            </p>
          </div>

          <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {STEPS.map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.step}
                  className="rounded-xl border border-slate-800 bg-slate-900/50 p-6"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-400">
                      <Icon className="h-5 w-5" />
                    </div>
                    <span className="font-mono text-xs text-slate-500">{item.step}</span>
                  </div>
                  <h3 className="mt-4 text-base font-semibold text-white">{item.title}</h3>
                  <p className="mt-2 text-xs leading-relaxed text-slate-400">{item.description}</p>
                </div>
              );
            })}
          </div>
        </section>

        {/* Two Separate Pipelines */}
        <section
          id="modes"
          className="border-y border-slate-800/80 bg-slate-900/30 px-4 py-16 sm:px-6"
        >
          <div className="mx-auto max-w-7xl">
            <div className="text-center">
              <h2 className="text-2xl font-bold text-white sm:text-3xl">
                Two Dedicated 3D Pipelines
              </h2>
              <p className="mt-2 text-sm text-slate-400">
                Mesh reconstruction and Gaussian Splatting are kept strictly separate for optimal
                output quality.
              </p>
            </div>

            <div className="mt-10 grid gap-6 md:grid-cols-2">
              <div className="rounded-2xl border border-indigo-500/30 bg-slate-900/70 p-7">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-indigo-500/20 text-indigo-300">
                    <Box className="h-5 w-5" />
                  </div>
                  <div>
                    <h3 className="text-lg font-semibold text-white">Object Mode</h3>
                    <p className="text-xs text-indigo-300">Video → Textured 3D Mesh</p>
                  </div>
                </div>
                <p className="mt-4 text-sm leading-relaxed text-slate-300">
                  Best for shoes, bottles, chairs, sculptures, and standalone physical objects.
                  Generates a dense point cloud and reconstructs clean mesh geometry via Open3D.
                </p>
                <div className="mt-5 flex flex-wrap gap-2 text-xs">
                  <span className="rounded-md bg-slate-800 px-2.5 py-1 font-mono text-slate-200">
                    .GLB
                  </span>
                  <span className="rounded-md bg-slate-800 px-2.5 py-1 font-mono text-slate-200">
                    .OBJ
                  </span>
                  <span className="rounded-md bg-slate-800 px-2.5 py-1 font-mono text-slate-200">
                    .PLY
                  </span>
                </div>
              </div>

              <div className="rounded-2xl border border-purple-500/30 bg-slate-900/70 p-7">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-purple-500/20 text-purple-300">
                    <Layers className="h-5 w-5" />
                  </div>
                  <div>
                    <h3 className="text-lg font-semibold text-white">Scene Mode</h3>
                    <p className="text-xs text-purple-300">Video → 3D Gaussian Splatting</p>
                  </div>
                </div>
                <p className="mt-4 text-sm leading-relaxed text-slate-300">
                  Best for rooms, buildings, and outdoor environments. Estimates camera poses and
                  reconstructs photorealistic radiance fields using Gaussian Splatting.
                </p>
                <div className="mt-5 flex flex-wrap gap-2 text-xs">
                  <span className="rounded-md bg-slate-800 px-2.5 py-1 font-mono text-slate-200">
                    .SPLAT
                  </span>
                  <span className="rounded-md bg-slate-800 px-2.5 py-1 font-mono text-slate-200">
                    .PLY (Gaussians)
                  </span>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Formats & FAQ */}
        <section id="formats" className="mx-auto max-w-4xl px-4 py-16 sm:px-6">
          <h2 className="text-center text-2xl font-bold text-white sm:text-3xl">
            Frequently Asked Questions
          </h2>
          <div className="mt-8 space-y-4">
            {FAQS.map((item) => (
              <div
                key={item.q}
                className="rounded-xl border border-slate-800 bg-slate-900/50 p-5"
              >
                <h3 className="text-sm font-semibold text-white">{item.q}</h3>
                <p className="mt-2 text-xs leading-relaxed text-slate-400">{item.a}</p>
              </div>
            ))}
          </div>
        </section>
      </main>

      <PublicFooter />
    </div>
  );
}
