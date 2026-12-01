import app from './app.js';
import { connectDatabase } from './config/db.js';
import { env } from './config/env.js';

async function startServer() {
  // Attempt MongoDB connection; server starts even if MongoDB is offline
  await connectDatabase();

  app.listen(env.port, () => {
    console.log(`[Backend] Listening on http://127.0.0.1:${env.port}`);
    console.log(`[Backend] Health check: http://127.0.0.1:${env.port}/api/health`);
  });
}

startServer();
