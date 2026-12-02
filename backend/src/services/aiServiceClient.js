import crypto from 'node:crypto';
import path from 'node:path';
import { env } from '../config/env.js';

const SAFE_OUTPUT_REL_RE = /^outputs\/[A-Za-z0-9_-]{4,64}\/[A-Za-z0-9._-]+$/;
const ALLOWED_OUTPUT_FORMATS = new Set(['glb', 'obj', 'ply', 'splat']);

/**
 * Constant-time verification of X-Internal-Token against AI_SERVICE_INTERNAL_TOKEN.
 */
export function verifyInternalToken(providedToken) {
  const secret = (env.aiServiceInternalToken || '').trim();
  if (!secret) {
    return {
      ok: false,
      statusCode: 503,
      error: 'Internal service authentication is not configured.',
    };
  }

  if (typeof providedToken !== 'string' || !providedToken) {
    return {
      ok: false,
      statusCode: 401,
      error: 'Unauthorized internal service request.',
    };
  }

  const a = Buffer.from(providedToken, 'utf8');
  const b = Buffer.from(secret, 'utf8');
  if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) {
    return {
      ok: false,
      statusCode: 401,
      error: 'Unauthorized internal service request.',
    };
  }

  return { ok: true };
}

/**
 * Validate and sanitize output_files reported by the AI service callback.
 * Rejects traversal, absolute paths, backslashes, or unsupported formats.
 */
export function validateSafeOutputFiles(rawFiles) {
  if (rawFiles === undefined || rawFiles === null) {
    return [];
  }
  if (!Array.isArray(rawFiles)) {
    const err = new Error('output_files must be an array');
    err.statusCode = 400;
    throw err;
  }

  const sanitized = [];
  for (const item of rawFiles) {
    if (!item || typeof item !== 'object') {
      const err = new Error('Invalid output file entry');
      err.statusCode = 400;
      throw err;
    }

    const rel = String(item.relative_path ?? item.relativePath ?? '').trim();
    const format = String(item.format ?? '').trim().toLowerCase();
    const sizeBytes = Number(item.size_bytes ?? item.sizeBytes ?? 0);

    if (
      !rel ||
      rel.includes('..') ||
      rel.includes('\\') ||
      path.posix.isAbsolute(rel) ||
      !SAFE_OUTPUT_REL_RE.test(rel)
    ) {
      const err = new Error('Unsafe output file relative path rejected');
      err.statusCode = 400;
      throw err;
    }

    const ext = path.posix.extname(rel).slice(1).toLowerCase();
    if (!ALLOWED_OUTPUT_FORMATS.has(format) || ext !== format) {
      const err = new Error('Unsupported or mismatched output file format');
      err.statusCode = 400;
      throw err;
    }

    if (!Number.isFinite(sizeBytes) || sizeBytes < 0) {
      const err = new Error('Invalid output file sizeBytes');
      err.statusCode = 400;
      throw err;
    }

    sanitized.push({
      format,
      fileName: path.posix.basename(rel),
      relativePath: rel,
      sizeBytes: Math.trunc(sizeBytes),
      vertexColored: Boolean(item.vertex_colored ?? item.vertexColored ?? false),
      uvTextured: Boolean(item.uv_textured ?? item.uvTextured ?? false),
    });
  }

  return sanitized;
}

function buildServiceError(message, statusCode) {
  const err = new Error(message);
  err.statusCode = statusCode;
  return err;
}

async function callAiService(endpointPath, method, bodyObj = null) {
  const token = (env.aiServiceInternalToken || '').trim();
  if (!token) {
    throw buildServiceError('AI_SERVICE_INTERNAL_TOKEN is not configured on backend.', 503);
  }

  const url = `${env.aiServiceUrl}${endpointPath}`;
  const headers = {
    'X-Internal-Token': token,
    Accept: 'application/json',
  };
  const init = {
    method,
    headers,
    signal: AbortSignal.timeout(env.aiServiceTimeoutMs),
  };

  if (bodyObj !== null) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(bodyObj);
  }

  let response;
  try {
    response = await fetch(url, init);
  } catch (err) {
    const isTimeout = err?.name === 'TimeoutError' || err?.name === 'AbortError';
    throw buildServiceError(
      isTimeout ? 'AI service request timed out' : 'AI service is unavailable',
      503
    );
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const detail = data?.detail || data?.error || `AI service returned HTTP ${response.status}`;
    const mappedStatus = response.status >= 500 ? 502 : response.status;
    throw buildServiceError(String(detail), mappedStatus);
  }

  return data;
}

export async function dispatchReconstructionJob({ mode, filePath, projectId, userId }) {
  const endpoint = mode === 'scene' ? '/process/scene' : '/process/object';
  return callAiService(endpoint, 'POST', {
    file_path: filePath,
    project_id: projectId,
    user_id: userId,
  });
}

export async function cancelAiJob(aiJobId) {
  return callAiService(`/jobs/${encodeURIComponent(aiJobId)}/cancel`, 'POST');
}
