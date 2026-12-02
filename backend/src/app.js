import express from 'express';
import cors from 'cors';
import helmet from 'helmet';
import morgan from 'morgan';

import { env } from './config/env.js';
import authRouter from './routes/auth.js';
import healthRouter from './routes/health.js';
import internalRouter from './routes/internal.js';
import projectsRouter from './routes/projects.js';
import { errorHandler } from './middleware/errorHandler.js';

const app = express();

const allowedOrigins = env.corsOrigin
  .split(',')
  .map((origin) => origin.trim())
  .filter(Boolean);

app.use(helmet());
app.use(
  cors({
    origin: allowedOrigins,
    credentials: true,
  })
);
app.use(morgan('dev'));
app.use(express.json());

app.get('/', (_req, res) => {
  res.json({
    service: 'video2reality-backend',
    status: 'running',
    health: '/api/health',
  });
});

app.use('/api/health', healthRouter);
app.use('/api/auth', authRouter);
app.use('/api/projects', projectsRouter);
app.use('/api/internal', internalRouter);

app.use(errorHandler);

export default app;
