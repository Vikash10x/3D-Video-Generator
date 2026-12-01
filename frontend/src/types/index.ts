export type ProcessingMode = 'object' | 'scene';

export interface AuthUser {
  id: string;
  name: string;
  email: string;
  createdAt?: string;
}

export interface AuthResponse {
  token: string;
  user: AuthUser;
}

export type ProjectStatus =
  | 'uploaded'
  | 'queued'
  | 'processing'
  | 'completed'
  | 'failed';

export interface DependencyHealth {
  status: string;
  version?: string | null;
  detail?: string | null;
}

export interface BackendHealthResponse {
  status: 'ok' | 'degraded';
  service: string;
  timestamp: string;
  dependencies: {
    mongodb: {
      status: string;
      readyState: number;
      error: string | null;
    };
    aiService: {
      status: string;
      computeMode?: string;
      pythonVersion?: string | null;
      dependencies?: Record<string, DependencyHealth>;
      pipelines?: Record<string, string>;
      error?: string;
    };
  };
}

export interface ProjectOutputFile {
  format: 'glb' | 'obj' | 'ply' | 'splat';
  fileName: string;
  sizeLabel: string;
}

export interface ProjectItem {
  id: string;
  projectName: string;
  processingMode: ProcessingMode;
  status: ProjectStatus;
  progress: number;
  currentStage: string;
  createdAt: string;
  videoFileName: string;
  videoDurationSec: number;
  outputFiles: ProjectOutputFile[];
  errorMessage?: string;
  isDemo: true;
}

export interface ProcessingStage {
  id: string;
  label: string;
  description: string;
  status: 'pending' | 'active' | 'completed' | 'failed';
}
