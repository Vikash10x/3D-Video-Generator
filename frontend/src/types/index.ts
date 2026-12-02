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
  | 'failed'
  | 'cancelled';

export type JobStatus =
  | 'queued'
  | 'running'
  | 'completed'
  | 'failed'
  | 'cancelled';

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

export interface ProjectInputVideo {
  originalName: string;
  storedName: string;
  relativePath: string;
  mimeType: string;
  sizeBytes: number;
  durationSeconds?: number | null;
}

export interface ProjectOutputFile {
  format: string;
  fileName: string;
  relativePath?: string;
  sizeBytes?: number;
  vertexColored?: boolean;
  uvTextured?: boolean;
}

export interface BackendProject {
  _id: string;
  userId: string;
  projectName: string;
  inputVideo: ProjectInputVideo;
  processingMode: ProcessingMode;
  status: ProjectStatus;
  progress: number;
  outputFiles: ProjectOutputFile[];
  errorMessage: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface ProcessingJobLog {
  timestamp: string;
  level: string;
  message: string;
}

export interface BackendProcessingJob {
  _id?: string;
  id?: string;
  projectId: string;
  userId: string;
  jobId: string;
  aiJobId?: string | null;
  cancelRequested?: boolean;
  processingMode: ProcessingMode;
  currentStage: string;
  status: JobStatus;
  progress: number;
  errorMessage?: string | null;
  logs?: ProcessingJobLog[];
  startedAt?: string | null;
  completedAt?: string | null;
}

export interface UploadProjectResponse {
  project: BackendProject;
  job: BackendProcessingJob;
}

export interface ProjectListResponse {
  count: number;
  projects: BackendProject[];
}

export interface ProjectDetailResponse {
  project: BackendProject;
  latestJob: BackendProcessingJob | null;
}

export interface DeleteProjectResponse {
  message: string;
  deletedProjectId: string;
}

export interface StartProjectResponse {
  project: BackendProject;
  job: BackendProcessingJob;
  aiService?: {
    jobId: string;
    status: string;
    message?: string;
  };
}

export interface CancelProjectResponse {
  project: BackendProject;
  job: BackendProcessingJob;
}
