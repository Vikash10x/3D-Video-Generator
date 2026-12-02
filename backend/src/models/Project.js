import mongoose from 'mongoose';

const projectSchema = new mongoose.Schema(
  {
    userId: {
      type: mongoose.Schema.Types.ObjectId,
      ref: 'User',
      required: true,
      index: true,
    },
    projectName: {
      type: String,
      required: true,
      trim: true,
      maxlength: 160,
    },
    inputVideo: {
      originalName: { type: String, required: true },
      storedName: { type: String, required: true },
      relativePath: { type: String, required: true },
      mimeType: { type: String, required: true },
      sizeBytes: { type: Number, required: true },
      durationSeconds: { type: Number, default: null },
    },
    processingMode: {
      type: String,
      enum: ['object', 'scene'],
      required: true,
    },
    status: {
      type: String,
      enum: ['uploaded', 'queued', 'processing', 'completed', 'failed', 'cancelled'],
      default: 'uploaded',
      index: true,
    },
    progress: {
      type: Number,
      min: 0,
      max: 100,
      default: 0,
    },
    outputFiles: [
      {
        format: { type: String }, // e.g., glb, obj, ply, splat
        fileName: { type: String },
        relativePath: { type: String },
        sizeBytes: { type: Number },
        vertexColored: { type: Boolean },
        uvTextured: { type: Boolean },
      },
    ],
    errorMessage: {
      type: String,
      default: null,
    },
  },
  {
    timestamps: true,
  }
);

export const Project = mongoose.model('Project', projectSchema);
