import multer from 'multer';
import { env } from '../config/env.js';

/**
 * Centralized Express error handler.
 */
export function errorHandler(err, _req, res, _next) {
  if (err instanceof multer.MulterError) {
    if (err.code === 'LIMIT_FILE_SIZE') {
      return res.status(413).json({
        error: `Uploaded file exceeds maximum allowed size of ${env.maxUploadSizeMb} MB`,
      });
    }
    return res.status(400).json({ error: `Upload error: ${err.message}` });
  }

  if (err.name === 'ValidationError') {
    const messages = Object.values(err.errors || {}).map((e) => e.message);
    return res.status(400).json({
      error: messages.join('; ') || 'Validation error',
    });
  }

  if (err.name === 'CastError') {
    return res.status(400).json({ error: 'Invalid identifier format' });
  }

  if (err.code === 11000) {
    const field = Object.keys(err.keyPattern || {})[0] || 'field';
    return res.status(409).json({
      error: `Duplicate value for ${field}`,
    });
  }

  const status = err.statusCode || err.status || 500;
  const message =
    status >= 500 && env.nodeEnv === 'production'
      ? 'Internal server error'
      : err.message || 'Internal server error';

  if (status >= 500) {
    console.error('[Error]', env.nodeEnv === 'production' ? err.message : err);
  }

  return res.status(status).json({ error: message });
}
