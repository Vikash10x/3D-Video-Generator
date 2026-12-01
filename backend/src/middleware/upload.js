import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import multer from 'multer';
import { env } from '../config/env.js';

export const ALLOWED_VIDEO_EXTENSIONS = new Set(['.mp4', '.mov', '.avi', '.mkv', '.webm']);
export const ALLOWED_VIDEO_MIMES = new Set([
  'video/mp4',
  'video/quicktime',
  'video/x-msvideo',
  'video/x-matroska',
  'video/webm',
]);

export function getResolvedUploadDir() {
  const dir = path.resolve(process.cwd(), env.uploadDir);
  fs.mkdirSync(dir, { recursive: true });
  return dir;
}

/**
 * Resolve a stored filename inside a base directory and block path traversal.
 */
export function resolveSafeStoragePath(baseDir, fileName) {
  const resolvedBase = path.resolve(baseDir);
  const safeName = path.basename(String(fileName || ''));
  if (!safeName || safeName === '.' || safeName === '..') {
    const err = new Error('Invalid storage filename');
    err.statusCode = 400;
    throw err;
  }
  const target = path.resolve(resolvedBase, safeName);
  if (!target.startsWith(resolvedBase + path.sep)) {
    const err = new Error('Unsafe file path rejected');
    err.statusCode = 400;
    throw err;
  }
  return target;
}

/**
 * Safely delete a file without crashing if it is already missing.
 */
export async function safeUnlink(filePath) {
  if (!filePath) return;
  try {
    await fs.promises.unlink(filePath);
  } catch (err) {
    if (err.code !== 'ENOENT') {
      console.warn(`[Storage] Failed to clean up file: ${err.message}`);
    }
  }
}

const storage = multer.diskStorage({
  destination(_req, _file, cb) {
    try {
      cb(null, getResolvedUploadDir());
    } catch (err) {
      cb(err);
    }
  },
  filename(_req, file, cb) {
    const ext = path.extname(file.originalname || '').toLowerCase();
    const safeExt = ALLOWED_VIDEO_EXTENSIONS.has(ext) ? ext : '.mp4';
    const serverFileName = `${Date.now()}-${crypto.randomUUID()}${safeExt}`;
    cb(null, serverFileName);
  },
});

function videoFileFilter(_req, file, cb) {
  const ext = path.extname(file.originalname || '').toLowerCase();
  const mime = String(file.mimetype || '').toLowerCase();

  if (!ALLOWED_VIDEO_EXTENSIONS.has(ext) || !ALLOWED_VIDEO_MIMES.has(mime)) {
    const err = new Error(
      'Invalid video file. Allowed formats: MP4, MOV, AVI, MKV, WebM with matching video MIME type.'
    );
    err.statusCode = 400;
    return cb(err);
  }

  return cb(null, true);
}

export const uploadVideoMiddleware = multer({
  storage,
  fileFilter: videoFileFilter,
  limits: {
    fileSize: env.maxUploadSizeMb * 1024 * 1024,
    files: 1,
  },
});
