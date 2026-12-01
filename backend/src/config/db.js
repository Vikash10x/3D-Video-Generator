import mongoose from 'mongoose';
import { env } from './env.js';

let lastDbError = null;

export function getLastDbError() {
  return lastDbError;
}

export function getMongoStatus() {
  const states = {
    0: 'disconnected',
    1: 'connected',
    2: 'connecting',
    3: 'disconnecting',
  };
  const state = states[mongoose.connection.readyState] || 'unknown';
  return {
    status: state,
    readyState: mongoose.connection.readyState,
    error: state === 'connected' ? null : lastDbError,
  };
}

/**
 * Attempt to connect to MongoDB without crashing the Express server if
 * MongoDB is temporarily offline (e.g., during local dev before Docker starts).
 */
export async function connectDatabase() {
  mongoose.connection.on('connected', () => {
    lastDbError = null;
    console.log('[MongoDB] Connected successfully');
  });

  mongoose.connection.on('error', (err) => {
    lastDbError = err.message;
    console.warn(`[MongoDB] Connection error: ${err.message}`);
  });

  mongoose.connection.on('disconnected', () => {
    console.warn('[MongoDB] Disconnected');
  });

  try {
    await mongoose.connect(env.mongoUri, {
      serverSelectionTimeoutMS: 3000,
    });
  } catch (err) {
    lastDbError = err.message;
    console.warn(`[MongoDB] Initial connection failed (server stays up): ${err.message}`);
  }
}
