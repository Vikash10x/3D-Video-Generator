import { Router } from 'express';
import { getMongoStatus } from '../config/db.js';
import { env } from '../config/env.js';

const router = Router();

async function checkAiServiceHealth() {
  const targetUrl = `${env.aiServiceUrl}/health`;
  try {
    const response = await fetch(targetUrl, {
      signal: AbortSignal.timeout(2500),
    });

    if (!response.ok) {
      return {
        status: 'unhealthy',
        httpStatus: response.status,
        error: `AI service responded with HTTP ${response.status}`,
      };
    }

    const data = await response.json();
    return {
      status: 'healthy',
      computeMode: data.compute_mode ?? 'unknown',
      pythonVersion: data.python_version ?? null,
      dependencies: data.dependencies ?? {},
      pipelines: data.pipelines ?? {},
    };
  } catch (err) {
    return {
      status: 'unreachable',
      error: err.name === 'TimeoutError' ? 'Connection timed out' : err.message,
    };
  }
}

router.get('/', async (_req, res) => {
  const mongodb = getMongoStatus();
  const aiService = await checkAiServiceHealth();

  const allHealthy = mongodb.status === 'connected' && aiService.status === 'healthy';

  res.status(200).json({
    status: allHealthy ? 'ok' : 'degraded',
    service: 'video2reality-backend',
    timestamp: new Date().toISOString(),
    dependencies: {
      mongodb,
      aiService,
    },
  });
});

export default router;
