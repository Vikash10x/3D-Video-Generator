import type { ProcessingStage, ProjectItem } from '../types';

export const DEMO_PROJECTS: ProjectItem[] = [
  {
    id: 'demo-obj-1',
    projectName: 'Running Shoe Scan (Demo)',
    processingMode: 'object',
    status: 'completed',
    progress: 100,
    currentStage: 'Completed',
    createdAt: '2026-11-29T14:20:00Z',
    videoFileName: 'sneaker_turntable_1080p.mp4',
    videoDurationSec: 18,
    outputFiles: [
      { format: 'glb', fileName: 'sneaker_mesh.glb', sizeLabel: '4.2 MB' },
      { format: 'obj', fileName: 'sneaker_mesh.obj', sizeLabel: '6.8 MB' },
      { format: 'ply', fileName: 'sneaker_dense.ply', sizeLabel: '11.4 MB' },
    ],
    isDemo: true,
  },
  {
    id: 'demo-scene-1',
    projectName: 'Studio Office Walkthrough (Demo)',
    processingMode: 'scene',
    status: 'completed',
    progress: 100,
    currentStage: 'Completed',
    createdAt: '2026-11-29T11:05:00Z',
    videoFileName: 'office_walkthrough.mov',
    videoDurationSec: 32,
    outputFiles: [
      { format: 'splat', fileName: 'studio_office.splat', sizeLabel: '28.5 MB' },
      { format: 'ply', fileName: 'studio_office_gaussians.ply', sizeLabel: '42.1 MB' },
    ],
    isDemo: true,
  },
  {
    id: 'demo-obj-2',
    projectName: 'Ceramic Mug Orbit (Demo)',
    processingMode: 'object',
    status: 'processing',
    progress: 62,
    currentStage: 'COLMAP Pose Estimation',
    createdAt: '2026-11-30T09:15:00Z',
    videoFileName: 'ceramic_mug_orbit.mp4',
    videoDurationSec: 14,
    outputFiles: [],
    isDemo: true,
  },
  {
    id: 'demo-scene-2',
    projectName: 'Outdoor Courtyard Pan (Demo)',
    processingMode: 'scene',
    status: 'failed',
    progress: 35,
    currentStage: 'Frame Filtering',
    createdAt: '2026-11-28T17:40:00Z',
    videoFileName: 'courtyard_fast_pan.mp4',
    videoDurationSec: 9,
    outputFiles: [],
    errorMessage: 'Insufficient overlapping keyframes due to rapid camera motion (Demo error).',
    isDemo: true,
  },
];

export function getDemoStagesForProject(project: ProjectItem): ProcessingStage[] {
  const isObject = project.processingMode === 'object';
  const finalStageLabel = isObject
    ? 'Open3D Mesh & Texture Export (GLB / OBJ / PLY)'
    : 'Gaussian Splatting Training & Export (.splat / .ply)';

  const base = [
    { id: 'upload', label: 'Video Validation & Storage', description: 'Verify codec, resolution, and duration.' },
    { id: 'ffmpeg', label: 'FFmpeg Frame Extraction', description: 'Extract and filter sharp keyframes.' },
    { id: 'colmap', label: 'COLMAP Pose Estimation', description: 'Estimate camera intrinsics and 3D poses.' },
    {
      id: 'reconstruct',
      label: isObject ? 'Object-to-Mesh Reconstruction' : 'Scene-to-Gaussian-Splatting',
      description: finalStageLabel,
    },
  ];

  return base.map((stage, idx) => {
    if (project.status === 'completed') {
      return { ...stage, status: 'completed' };
    }
    if (project.status === 'failed') {
      if (idx === 0) return { ...stage, status: 'completed' };
      if (idx === 1) return { ...stage, status: 'failed' };
      return { ...stage, status: 'pending' };
    }
    if (project.status === 'processing') {
      if (idx < 2) return { ...stage, status: 'completed' };
      if (idx === 2) return { ...stage, status: 'active' };
      return { ...stage, status: 'pending' };
    }
    return { ...stage, status: 'pending' };
  });
}
