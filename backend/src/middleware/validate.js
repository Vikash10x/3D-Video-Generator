import mongoose from 'mongoose';
import { safeUnlink } from './upload.js';

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const VALID_MODES = new Set(['object', 'scene']);

export function validateObjectId(paramName = 'id') {
  return (req, res, next) => {
    const value = req.params[paramName];
    if (!mongoose.Types.ObjectId.isValid(value)) {
      return res.status(400).json({ error: `Invalid ${paramName} format` });
    }
    return next();
  };
}

export function validateRegisterInput(req, res, next) {
  const { name, email, password } = req.body || {};

  if (typeof name !== 'string' || name.trim().length < 2 || name.trim().length > 100) {
    return res.status(400).json({ error: 'Name must be between 2 and 100 characters' });
  }
  if (typeof email !== 'string' || !EMAIL_REGEX.test(email.trim())) {
    return res.status(400).json({ error: 'Valid email address is required' });
  }
  if (typeof password !== 'string' || password.length < 8 || password.length > 128) {
    return res.status(400).json({ error: 'Password must be between 8 and 128 characters' });
  }

  req.body.name = name.trim();
  req.body.email = email.trim().toLowerCase();
  return next();
}

export function validateLoginInput(req, res, next) {
  const { email, password } = req.body || {};

  if (typeof email !== 'string' || !EMAIL_REGEX.test(email.trim())) {
    return res.status(400).json({ error: 'Valid email address is required' });
  }
  if (typeof password !== 'string' || password.length === 0) {
    return res.status(400).json({ error: 'Password is required' });
  }

  req.body.email = email.trim().toLowerCase();
  return next();
}

export async function validateProjectUploadFields(req, res, next) {
  const { projectName, processingMode } = req.body || {};

  const reject = async (message) => {
    if (req.file?.path) {
      await safeUnlink(req.file.path);
    }
    return res.status(400).json({ error: message });
  };

  if (!req.file) {
    return reject('Video file is required (field name: "video")');
  }

  if (
    typeof projectName !== 'string' ||
    projectName.trim().length < 2 ||
    projectName.trim().length > 160
  ) {
    return reject('projectName must be between 2 and 160 characters');
  }

  if (typeof processingMode !== 'string' || !VALID_MODES.has(processingMode.trim())) {
    return reject('processingMode must be either "object" or "scene"');
  }

  req.body.projectName = projectName.trim();
  req.body.processingMode = processingMode.trim();
  return next();
}

export function validateProjectUpdate(req, res, next) {
  const body = req.body || {};
  const keys = Object.keys(body);
  const disallowed = keys.filter((k) => k !== 'projectName');

  if (disallowed.length > 0) {
    return res.status(400).json({
      error: `Cannot update protected fields: ${disallowed.join(', ')}`,
    });
  }

  const { projectName } = body;
  if (
    typeof projectName !== 'string' ||
    projectName.trim().length < 2 ||
    projectName.trim().length > 160
  ) {
    return res.status(400).json({ error: 'projectName must be between 2 and 160 characters' });
  }

  req.body.projectName = projectName.trim();
  return next();
}
