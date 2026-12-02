import { API_BASE_URL, ApiError, apiRequest, getStoredToken } from './client';
import type {
  BackendProject,
  CancelProjectResponse,
  DeleteProjectResponse,
  ProcessingMode,
  ProjectDetailResponse,
  ProjectListResponse,
  ProjectStatus,
  StartProjectResponse,
  UploadProjectResponse,
} from '../types';

export interface ProjectFilters {
  status?: ProjectStatus;
  processingMode?: ProcessingMode;
}

export interface UploadProjectParams {
  video: File;
  projectName: string;
  processingMode: ProcessingMode;
  onProgress?: (percent: number) => void;
}

/**
 * Upload a video file via XMLHttpRequest so real upload progress (%) is tracked.
 */
export function uploadProject({
  video,
  projectName,
  processingMode,
  onProgress,
}: UploadProjectParams): Promise<UploadProjectResponse> {
  return new Promise((resolve, reject) => {
    const token = getStoredToken();
    if (!token) {
      reject(new ApiError('Authentication required', 401));
      return;
    }

    const formData = new FormData();
    formData.append('video', video);
    formData.append('projectName', projectName);
    formData.append('processingMode', processingMode);

    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${API_BASE_URL}/projects/upload`);
    xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    xhr.setRequestHeader('Accept', 'application/json');

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) {
        const percent = Math.min(100, Math.round((event.loaded / event.total) * 100));
        onProgress(percent);
      }
    };

    xhr.onload = () => {
      let payload: unknown = null;
      try {
        payload = JSON.parse(xhr.responseText);
      } catch {
        payload = null;
      }

      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(payload as UploadProjectResponse);
        return;
      }

      const message =
        payload && typeof payload === 'object' && 'error' in payload
          ? String((payload as { error: unknown }).error)
          : `Upload failed with HTTP ${xhr.status}`;
      reject(new ApiError(message, xhr.status));
    };

    xhr.onerror = () => {
      reject(new ApiError('Network error while uploading video', 0));
    };

    xhr.onabort = () => {
      reject(new ApiError('Upload cancelled', 0));
    };

    xhr.send(formData);
  });
}

export async function getProjects(
  filters?: ProjectFilters,
  signal?: AbortSignal
): Promise<ProjectListResponse> {
  const params = new URLSearchParams();
  if (filters?.status) params.set('status', filters.status);
  if (filters?.processingMode) params.set('processingMode', filters.processingMode);
  const qs = params.toString();

  return apiRequest<ProjectListResponse>(`/projects${qs ? `?${qs}` : ''}`, {
    method: 'GET',
    auth: true,
    signal,
  });
}

export async function getProjectById(
  id: string,
  signal?: AbortSignal
): Promise<ProjectDetailResponse> {
  return apiRequest<ProjectDetailResponse>(`/projects/${encodeURIComponent(id)}`, {
    method: 'GET',
    auth: true,
    signal,
  });
}

export async function updateProject(
  id: string,
  projectName: string
): Promise<BackendProject> {
  const data = await apiRequest<{ project: BackendProject }>(
    `/projects/${encodeURIComponent(id)}`,
    {
      method: 'PATCH',
      auth: true,
      body: { projectName },
    }
  );
  return data.project;
}

export async function deleteProject(id: string): Promise<DeleteProjectResponse> {
  return apiRequest<DeleteProjectResponse>(`/projects/${encodeURIComponent(id)}`, {
    method: 'DELETE',
    auth: true,
  });
}

export async function startProject(
  id: string,
  signal?: AbortSignal
): Promise<StartProjectResponse> {
  return apiRequest<StartProjectResponse>(`/projects/${encodeURIComponent(id)}/start`, {
    method: 'POST',
    auth: true,
    signal,
  });
}

export async function cancelProject(id: string): Promise<CancelProjectResponse> {
  return apiRequest<CancelProjectResponse>(`/projects/${encodeURIComponent(id)}/cancel`, {
    method: 'POST',
    auth: true,
  });
}
