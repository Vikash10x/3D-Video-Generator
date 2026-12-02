import mongoose from 'mongoose';

const processingJobSchema = new mongoose.Schema({
  projectId: {
    type: mongoose.Schema.Types.ObjectId,
    ref: 'Project',
    required: true,
    index: true,
  },
  userId: {
    type: mongoose.Schema.Types.ObjectId,
    ref: 'User',
    required: true,
    index: true,
  },
  jobId: {
    type: String,
    required: true,
    unique: true,
  },
  aiJobId: {
    type: String,
    default: null,
    index: true,
  },
  cancelRequested: {
    type: Boolean,
    default: false,
  },
  processingMode: {
    type: String,
    enum: ['object', 'scene'],
    required: true,
  },
  currentStage: {
    type: String,
    default: 'uploaded',
  },
  status: {
    type: String,
    enum: ['queued', 'running', 'completed', 'failed', 'cancelled'],
    default: 'queued',
  },
  progress: {
    type: Number,
    min: 0,
    max: 100,
    default: 0,
  },
  errorMessage: {
    type: String,
    default: null,
  },
  logs: [
    {
      timestamp: { type: Date, default: Date.now },
      level: { type: String, default: 'info' },
      message: { type: String },
    },
  ],
  startedAt: {
    type: Date,
    default: null,
  },
  completedAt: {
    type: Date,
    default: null,
  },
});

export const ProcessingJob = mongoose.model('ProcessingJob', processingJobSchema);
