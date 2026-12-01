import { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Box,
  CheckCircle2,
  Film,
  Layers,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import { DemoDataBanner } from '../components/common/DemoDataBanner';
import type { ProcessingMode } from '../types';

const ALLOWED_EXTENSIONS = ['mp4', 'mov', 'avi', 'mkv', 'webm'];
const MAX_FILE_SIZE_BYTES = 500 * 1024 * 1024; // 500 MB

function formatBytes(bytes: number): string {
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function UploadPage() {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [projectName, setProjectName] = useState('');
  const [mode, setMode] = useState<ProcessingMode>('object');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [submitNotice, setSubmitNotice] = useState<string | null>(null);

  useEffect(() => {
    return () => {
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
      }
    };
  }, [previewUrl]);

  const validateAndSelectFile = (file: File | null) => {
    setValidationError(null);
    setSubmitNotice(null);

    if (!file) return;

    const ext = file.name.split('.').pop()?.toLowerCase() ?? '';
    if (!ALLOWED_EXTENSIONS.includes(ext)) {
      setValidationError(
        `Unsupported format ".${ext || 'unknown'}". Allowed formats: ${ALLOWED_EXTENSIONS.map((e) => e.toUpperCase()).join(', ')}.`
      );
      return;
    }

    if (file.size === 0) {
      setValidationError('Selected video file is empty.');
      return;
    }

    if (file.size > MAX_FILE_SIZE_BYTES) {
      setValidationError(
        `File size (${formatBytes(file.size)}) exceeds the 500 MB upload limit.`
      );
      return;
    }

    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
    }

    const objectUrl = URL.createObjectURL(file);
    setSelectedFile(file);
    setPreviewUrl(objectUrl);

    if (!projectName.trim()) {
      const baseName = file.name.replace(/\.[^/.]+$/, '').replace(/[_-]+/g, ' ');
      setProjectName(baseName);
    }
  };

  const clearSelectedFile = () => {
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
    }
    setSelectedFile(null);
    setPreviewUrl(null);
    setValidationError(null);
    setSubmitNotice(null);
    if (inputRef.current) {
      inputRef.current.value = '';
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) {
      setValidationError('Please select a valid video file first.');
      return;
    }
    setSubmitNotice(
      `Local validation passed for "${selectedFile.name}" (${mode === 'object' ? 'Object Mode' : 'Scene Mode'}). Actual backend upload & storage will be implemented in Phase 5.`
    );
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white">Upload Video</h1>
        <p className="mt-1 text-sm text-slate-400">
          Select a video file, validate format &amp; size locally, and choose a 3D reconstruction
          mode.
        </p>
      </div>

      <DemoDataBanner message="Phase 3 Local Preview Only: Drag-and-drop, file validation, and video playback run locally in your browser. Backend upload and job creation will be wired in Phase 5." />

      <form onSubmit={handleSubmit} className="grid gap-6 lg:grid-cols-3">
        {/* Left 2 columns: File picker + Mode selector */}
        <div className="space-y-6 lg:col-span-2">
          {/* Project Name */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
            <label htmlFor="projectName" className="block text-xs font-medium text-slate-300">
              Project Name
            </label>
            <input
              id="projectName"
              type="text"
              value={projectName}
              onChange={(e) => setProjectName(e.target.value)}
              placeholder="e.g., Vintage Sneaker Scan or Living Room Walkthrough"
              className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          {/* Mode Selection */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
            <h2 className="text-sm font-semibold text-white">Select Reconstruction Mode</h2>
            <p className="mt-1 text-xs text-slate-400">
              Object Mode and Scene Mode use separate reconstruction pipelines.
            </p>

            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              <button
                type="button"
                onClick={() => setMode('object')}
                className={`flex flex-col items-start rounded-xl border p-4 text-left transition ${
                  mode === 'object'
                    ? 'border-indigo-500 bg-indigo-500/15'
                    : 'border-slate-800 bg-slate-950/60 hover:border-slate-700'
                }`}
              >
                <div className="flex w-full items-center justify-between">
                  <Box className="h-5 w-5 text-indigo-400" />
                  <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[10px] text-slate-300">
                    GLB / OBJ / PLY
                  </span>
                </div>
                <span className="mt-3 text-sm font-semibold text-white">Object Mode</span>
                <span className="mt-1 text-xs text-slate-400">
                  Video to 3D Mesh via Open3D. Ideal for shoes, bottles, chairs, and standalone
                  objects.
                </span>
              </button>

              <button
                type="button"
                onClick={() => setMode('scene')}
                className={`flex flex-col items-start rounded-xl border p-4 text-left transition ${
                  mode === 'scene'
                    ? 'border-purple-500 bg-purple-500/15'
                    : 'border-slate-800 bg-slate-950/60 hover:border-slate-700'
                }`}
              >
                <div className="flex w-full items-center justify-between">
                  <Layers className="h-5 w-5 text-purple-400" />
                  <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[10px] text-slate-300">
                    .SPLAT / .PLY
                  </span>
                </div>
                <span className="mt-3 text-sm font-semibold text-white">Scene Mode</span>
                <span className="mt-1 text-xs text-slate-400">
                  Video to 3D Environment via Gaussian Splatting. Ideal for rooms and outdoor
                  spaces.
                </span>
              </button>
            </div>
          </div>

          {/* Drag and Drop Zone */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
            <input
              ref={inputRef}
              type="file"
              accept=".mp4,.mov,.avi,.mkv,.webm,video/*"
              onChange={(e) => validateAndSelectFile(e.target.files?.[0] ?? null)}
              className="hidden"
            />

            <div
              onDragOver={(e) => {
                e.preventDefault();
                setIsDragging(true);
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setIsDragging(false);
                validateAndSelectFile(e.dataTransfer.files?.[0] ?? null);
              }}
              className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition ${
                isDragging
                  ? 'border-indigo-400 bg-indigo-500/10'
                  : 'border-slate-700 bg-slate-950/60 hover:border-slate-600'
              }`}
            >
              <UploadCloud className="h-10 w-10 text-indigo-400" />
              <p className="mt-3 text-sm font-medium text-white">
                Drag and drop your video file here
              </p>
              <p className="mt-1 text-xs text-slate-400">
                Supported: MP4, MOV, AVI, MKV, WebM (Max 500 MB)
              </p>
              <button
                type="button"
                onClick={() => inputRef.current?.click()}
                className="mt-4 rounded-lg bg-slate-800 px-4 py-2 text-xs font-medium text-slate-200 transition hover:bg-slate-700"
              >
                Browse Files
              </button>
            </div>

            {validationError && (
              <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                <span>{validationError}</span>
              </div>
            )}

            {selectedFile && previewUrl && (
              <div className="mt-5 space-y-3 rounded-xl border border-slate-800 bg-slate-950 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs text-slate-300">
                    <Film className="h-4 w-4 text-indigo-400" />
                    <span className="font-medium text-white">{selectedFile.name}</span>
                    <span className="text-slate-400">({formatBytes(selectedFile.size)})</span>
                  </div>
                  <button
                    type="button"
                    onClick={clearSelectedFile}
                    className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-rose-300 hover:bg-rose-500/10"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Remove
                  </button>
                </div>

                <video
                  src={previewUrl}
                  controls
                  className="max-h-72 w-full rounded-lg bg-black object-contain"
                />
              </div>
            )}
          </div>

          {submitNotice && (
            <div className="flex items-start gap-2.5 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4 text-xs text-emerald-200">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <span>{submitNotice}</span>
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={!selectedFile}
              className="rounded-xl bg-indigo-600 px-6 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Validate &amp; Prepare Upload
            </button>
          </div>
        </div>

        {/* Right column: Requirements & Guidance */}
        <aside className="space-y-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
            <h3 className="text-sm font-semibold text-white">Video Requirements</h3>
            <ul className="mt-3 space-y-2 text-xs text-slate-400">
              <li>• Formats: MP4, MOV, AVI, MKV, WebM</li>
              <li>• Max File Size: 500 MB</li>
              <li>• Recommended Length: 10–30 seconds (CPU dev mode)</li>
              <li>• Resolution: 720p or 1080p</li>
            </ul>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
            <h3 className="text-sm font-semibold text-white">Capture Tips</h3>
            <ul className="mt-3 space-y-2 text-xs text-slate-400">
              <li>• Move slowly to avoid motion blur.</li>
              <li>• Keep even, diffuse lighting without harsh glare.</li>
              <li>• Maintain 70%+ visual overlap between consecutive frames.</li>
              <li>• Avoid reflective mirrors or plain blank walls.</li>
            </ul>
          </div>
        </aside>
      </form>
    </div>
  );
}
