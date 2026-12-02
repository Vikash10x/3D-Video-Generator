import dotenv from 'dotenv';

dotenv.config();

const jwtSecret = process.env.JWT_SECRET;
if (!jwtSecret || jwtSecret.trim().length < 16) {
  throw new Error(
    '[Config] JWT_SECRET is missing or too short. Set a strong JWT_SECRET in backend/.env.'
  );
}

export const env = {
  nodeEnv: process.env.NODE_ENV || 'development',
  port: Number(process.env.PORT || 3000),
  mongoUri: process.env.MONGO_URI || 'mongodb://127.0.0.1:27017/video2reality',
  jwtSecret,
  jwtExpiresIn: process.env.JWT_EXPIRES_IN || '7d',
  corsOrigin: process.env.CORS_ORIGIN || 'http://localhost:5173,http://127.0.0.1:5173',
  aiServiceUrl: (process.env.AI_SERVICE_URL || 'http://127.0.0.1:8000').replace(/\/$/, ''),
  aiServiceInternalToken: (process.env.AI_SERVICE_INTERNAL_TOKEN || '').trim(),
  aiServiceTimeoutMs: Number(process.env.AI_SERVICE_TIMEOUT_MS || 15000),
  uploadDir: process.env.UPLOAD_DIR || '../storage/uploads',
  jobsDir: process.env.JOBS_DIR || '../storage/jobs',
  outputDir: process.env.OUTPUT_DIR || '../storage/outputs',
  maxUploadSizeMb: Number(process.env.MAX_UPLOAD_SIZE_MB || 500),
};
