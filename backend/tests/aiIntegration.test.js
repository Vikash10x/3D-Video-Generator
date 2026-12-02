import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { after, before, beforeEach, describe, it } from 'node:test';
import jwt from 'jsonwebtoken';
import mongoose from 'mongoose';

const TEST_DB_NAME = `v2r_ai_integration_test_${process.pid}`;
const TEST_INTERNAL_TOKEN = 'test-internal-secret-token-123456';
const TEST_JWT_SECRET = 'test-jwt-secret-key-at-least-32-chars-long';

let tmpUploadDir;
let mockAiServer;
let mockAiPort;
let mockAiHandler;
let backendServer;
let backendBaseUrl;
let env;
let Project;
let ProcessingJob;
let User;
let authToken;
let testUser;

function makeAuthHeader() {
  return { Authorization: `Bearer ${authToken}` };
}

async function createSampleProject({ mode = 'object', status = 'uploaded', createFile = true } = {}) {
  const storedName = `test_${Date.now()}_${Math.random().toString(16).slice(2)}.mp4`;
  if (createFile) {
    await fs.writeFile(path.join(tmpUploadDir, storedName), Buffer.from('fake-mp4-bytes'));
  }

  const project = await Project.create({
    userId: testUser._id,
    projectName: `Test ${mode} project`,
    processingMode: mode,
    status,
    progress: 0,
    inputVideo: {
      originalName: 'sample.mp4',
      storedName,
      relativePath: `uploads/${storedName}`,
      mimeType: 'video/mp4',
      sizeBytes: 14,
    },
  });

  const job = await ProcessingJob.create({
    projectId: project._id,
    userId: testUser._id,
    jobId: `job_local_${Date.now()}_${Math.random().toString(16).slice(2)}`,
    processingMode: mode,
    status: 'queued',
    currentStage: 'uploaded',
    progress: 0,
  });

  return { project, job };
}

describe('Backend <-> AI Service Integration', () => {
  before(async () => {
    tmpUploadDir = await fs.mkdtemp(path.join(os.tmpdir(), 'v2r-backend-test-'));

    // Start mock AI service HTTP server
    mockAiHandler = async (_req, res) => {
      res.writeHead(404).end();
    };
    mockAiServer = http.createServer(async (req, res) => {
      let body = '';
      for await (const chunk of req) {
        body += chunk;
      }
      req.parsedBody = body ? JSON.parse(body) : {};
      await mockAiHandler(req, res);
    });
    await new Promise((resolve) => mockAiServer.listen(0, '127.0.0.1', resolve));
    mockAiPort = mockAiServer.address().port;

    // Set environment before importing backend modules
    process.env.NODE_ENV = 'test';
    process.env.MONGO_URI = `mongodb://127.0.0.1:27017/${TEST_DB_NAME}`;
    process.env.JWT_SECRET = TEST_JWT_SECRET;
    process.env.AI_SERVICE_URL = `http://127.0.0.1:${mockAiPort}`;
    process.env.AI_SERVICE_INTERNAL_TOKEN = TEST_INTERNAL_TOKEN;
    process.env.AI_SERVICE_TIMEOUT_MS = '3000';
    process.env.UPLOAD_DIR = tmpUploadDir;

    const envMod = await import('../src/config/env.js');
    env = envMod.env;
    env.aiServiceUrl = `http://127.0.0.1:${mockAiPort}`;
    env.aiServiceInternalToken = TEST_INTERNAL_TOKEN;
    env.uploadDir = tmpUploadDir;

    await mongoose.connect(process.env.MONGO_URI);

    ({ Project } = await import('../src/models/Project.js'));
    ({ ProcessingJob } = await import('../src/models/ProcessingJob.js'));
    ({ User } = await import('../src/models/User.js'));
    const { default: app } = await import('../src/app.js');

    testUser = await User.create({
      name: 'Integration Tester',
      email: `tester_${process.pid}@example.com`,
      passwordHash: 'hashed_password_placeholder',
    });
    authToken = jwt.sign(
      { sub: testUser._id.toString(), email: testUser.email, name: testUser.name },
      TEST_JWT_SECRET,
      { expiresIn: '1h' }
    );

    backendServer = app.listen(0, '127.0.0.1');
    await new Promise((resolve) => backendServer.once('listening', resolve));
    backendBaseUrl = `http://127.0.0.1:${backendServer.address().port}`;
  });

  beforeEach(async () => {
    await Project.deleteMany({});
    await ProcessingJob.deleteMany({});
    env.aiServiceUrl = `http://127.0.0.1:${mockAiPort}`;
    env.aiServiceInternalToken = TEST_INTERNAL_TOKEN;
  });

  after(async () => {
    if (backendServer) {
      await new Promise((resolve) => backendServer.close(resolve));
    }
    if (mockAiServer) {
      await new Promise((resolve) => mockAiServer.close(resolve));
    }
    if (mongoose.connection.readyState === 1) {
      await mongoose.connection.dropDatabase();
      await mongoose.disconnect();
    }
    if (tmpUploadDir) {
      await fs.rm(tmpUploadDir, { recursive: true, force: true });
    }
  });

  it('1. dispatches object and scene jobs to AI service with X-Internal-Token and persists aiJobId', async () => {
    const received = [];
    mockAiHandler = async (req, res) => {
      received.push({
        url: req.url,
        token: req.headers['x-internal-token'],
        body: req.parsedBody,
      });
      res.writeHead(202, { 'Content-Type': 'application/json' });
      res.end(
        JSON.stringify({
          job_id: `job_ai_${received.length}`,
          status: 'queued',
          message: 'Queued',
        })
      );
    };

    const { project: objProj } = await createSampleProject({ mode: 'object' });
    const resObj = await fetch(`${backendBaseUrl}/api/projects/${objProj._id}/start`, {
      method: 'POST',
      headers: makeAuthHeader(),
    });
    assert.equal(resObj.status, 202);
    const dataObj = await resObj.json();
    assert.equal(dataObj.project.status, 'queued');
    assert.equal(dataObj.job.aiJobId, 'job_ai_1');
    assert.equal(received[0].url, '/process/object');
    assert.equal(received[0].token, TEST_INTERNAL_TOKEN);

    const { project: scnProj } = await createSampleProject({ mode: 'scene' });
    const resScn = await fetch(`${backendBaseUrl}/api/projects/${scnProj._id}/start`, {
      method: 'POST',
      headers: makeAuthHeader(),
    });
    assert.equal(resScn.status, 202);
    const dataScn = await resScn.json();
    assert.equal(dataScn.job.aiJobId, 'job_ai_2');
    assert.equal(received[1].url, '/process/scene');
  });

  it('2. handles invalid internal token rejected by AI service without leaving job stuck in queued', async () => {
    mockAiHandler = async (_req, res) => {
      res.writeHead(401, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ detail: 'Unauthorized internal service request.' }));
    };

    const { project, job } = await createSampleProject({ mode: 'object' });
    const res = await fetch(`${backendBaseUrl}/api/projects/${project._id}/start`, {
      method: 'POST',
      headers: makeAuthHeader(),
    });
    assert.equal(res.status, 401);

    const pDb = await Project.findById(project._id);
    const jDb = await ProcessingJob.findById(job._id);
    assert.equal(pDb.status, 'failed');
    assert.equal(jDb.status, 'failed');
    assert.match(jDb.errorMessage, /Unauthorized/);
  });

  it('3. handles AI service unavailable (503) and marks job/project failed', async () => {
    env.aiServiceUrl = 'http://127.0.0.1:1';
    const { project, job } = await createSampleProject({ mode: 'object' });

    const res = await fetch(`${backendBaseUrl}/api/projects/${project._id}/start`, {
      method: 'POST',
      headers: makeAuthHeader(),
    });
    assert.equal(res.status, 503);

    const pDb = await Project.findById(project._id);
    const jDb = await ProcessingJob.findById(job._id);
    assert.equal(pDb.status, 'failed');
    assert.equal(jDb.status, 'failed');
  });

  it('4. prevents duplicate dispatch when project is already queued or processing', async () => {
    mockAiHandler = async (_req, res) => {
      res.writeHead(202, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ job_id: 'job_ai_dup', status: 'queued', message: 'Queued' }));
    };

    const { project } = await createSampleProject({ mode: 'object' });
    const first = await fetch(`${backendBaseUrl}/api/projects/${project._id}/start`, {
      method: 'POST',
      headers: makeAuthHeader(),
    });
    assert.equal(first.status, 202);

    const second = await fetch(`${backendBaseUrl}/api/projects/${project._id}/start`, {
      method: 'POST',
      headers: makeAuthHeader(),
    });
    assert.equal(second.status, 409);
  });

  it('5. rejects callback with missing or invalid X-Internal-Token', async () => {
    const resMissing = await fetch(`${backendBaseUrl}/api/internal/jobs/callback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ job_id: 'job_x', status: 'running', progress: 20 }),
    });
    assert.equal(resMissing.status, 401);

    const resWrong = await fetch(`${backendBaseUrl}/api/internal/jobs/callback`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Internal-Token': 'wrong-token',
      },
      body: JSON.stringify({ job_id: 'job_x', status: 'running', progress: 20 }),
    });
    assert.equal(resWrong.status, 401);
  });

  it('6. synchronizes progress and completion with validated outputFiles', async () => {
    mockAiHandler = async (_req, res) => {
      res.writeHead(202, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ job_id: 'job_ai_sync', status: 'queued', message: 'Queued' }));
    };

    const { project, job } = await createSampleProject({ mode: 'object' });
    await fetch(`${backendBaseUrl}/api/projects/${project._id}/start`, {
      method: 'POST',
      headers: makeAuthHeader(),
    });

    const cbRunning = await fetch(`${backendBaseUrl}/api/internal/jobs/callback`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Internal-Token': TEST_INTERNAL_TOKEN,
      },
      body: JSON.stringify({
        job_id: 'job_ai_sync',
        project_id: project._id.toString(),
        status: 'running',
        current_stage: 'reconstructing',
        progress: 68,
      }),
    });
    assert.equal(cbRunning.status, 200);

    let pDb = await Project.findById(project._id);
    let jDb = await ProcessingJob.findById(job._id);
    assert.equal(pDb.status, 'processing');
    assert.equal(pDb.progress, 68);
    assert.equal(jDb.status, 'running');
    assert.equal(jDb.currentStage, 'reconstructing');

    const cbDone = await fetch(`${backendBaseUrl}/api/internal/jobs/callback`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Internal-Token': TEST_INTERNAL_TOKEN,
      },
      body: JSON.stringify({
        job_id: 'job_ai_sync',
        project_id: project._id.toString(),
        status: 'completed',
        current_stage: 'completed',
        progress: 100,
        output_files: [
          {
            format: 'glb',
            relative_path: 'outputs/job_ai_sync/model.glb',
            size_bytes: 24500,
            vertex_colored: true,
            uv_textured: false,
          },
          {
            format: 'obj',
            relative_path: 'outputs/job_ai_sync/model.obj',
            size_bytes: 18200,
            vertex_colored: false,
            uv_textured: false,
          },
        ],
      }),
    });
    assert.equal(cbDone.status, 200);

    pDb = await Project.findById(project._id);
    jDb = await ProcessingJob.findById(job._id);
    assert.equal(pDb.status, 'completed');
    assert.equal(pDb.progress, 100);
    assert.equal(pDb.outputFiles.length, 2);
    assert.equal(pDb.outputFiles[0].relativePath, 'outputs/job_ai_sync/model.glb');
    assert.equal(pDb.outputFiles[0].vertexColored, true);
    assert.equal(jDb.status, 'completed');
  });

  it('7. synchronizes failed and cancelled callbacks', async () => {
    const { project: pFail, job: jFail } = await createSampleProject({ mode: 'object', status: 'queued' });
    jFail.aiJobId = 'job_ai_fail';
    await jFail.save();

    const resFail = await fetch(`${backendBaseUrl}/api/internal/jobs/callback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Internal-Token': TEST_INTERNAL_TOKEN },
      body: JSON.stringify({
        job_id: 'job_ai_fail',
        status: 'failed',
        current_stage: 'generating_output',
        progress: 88,
        error_message: 'Point cloud degenerate',
      }),
    });
    assert.equal(resFail.status, 200);
    assert.equal((await Project.findById(pFail._id)).status, 'failed');
    assert.equal((await ProcessingJob.findById(jFail._id)).errorMessage, 'Point cloud degenerate');

    const { project: pCan, job: jCan } = await createSampleProject({ mode: 'object', status: 'queued' });
    jCan.aiJobId = 'job_ai_cancel_cb';
    await jCan.save();

    const resCan = await fetch(`${backendBaseUrl}/api/internal/jobs/callback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Internal-Token': TEST_INTERNAL_TOKEN },
      body: JSON.stringify({
        job_id: 'job_ai_cancel_cb',
        status: 'cancelled',
        current_stage: 'reconstructing',
        progress: 60,
      }),
    });
    assert.equal(resCan.status, 200);
    assert.equal((await Project.findById(pCan._id)).status, 'cancelled');
    assert.equal((await ProcessingJob.findById(jCan._id)).cancelRequested, true);
  });

  it('8. rejects unsafe output paths in completion callback', async () => {
    const { project, job } = await createSampleProject({ mode: 'object', status: 'queued' });
    job.aiJobId = 'job_ai_unsafe';
    await job.save();

    for (const badPath of ['../secret.glb', '/etc/passwd.glb', 'outputs/job_ai_unsafe\\model.glb']) {
      const res = await fetch(`${backendBaseUrl}/api/internal/jobs/callback`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Internal-Token': TEST_INTERNAL_TOKEN },
        body: JSON.stringify({
          job_id: 'job_ai_unsafe',
          status: 'completed',
          current_stage: 'completed',
          progress: 100,
          output_files: [{ format: 'glb', relative_path: badPath, size_bytes: 100 }],
        }),
      });
      assert.equal(res.status, 400);
    }

    const pDb = await Project.findById(project._id);
    assert.equal(pDb.outputFiles.length, 0);
  });

  it('9. handles callback arriving before dispatch response persists aiJobId', async () => {
    const { project, job } = await createSampleProject({ mode: 'object' });

    mockAiHandler = async (_req, res) => {
      // Simulate AI service firing an early callback BEFORE returning HTTP 202
      const earlyCb = await fetch(`${backendBaseUrl}/api/internal/jobs/callback`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Internal-Token': TEST_INTERNAL_TOKEN },
        body: JSON.stringify({
          job_id: 'job_ai_early',
          project_id: project._id.toString(),
          status: 'running',
          current_stage: 'validating',
          progress: 15,
        }),
      });
      assert.equal(earlyCb.status, 200);

      res.writeHead(202, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ job_id: 'job_ai_early', status: 'queued', message: 'Queued' }));
    };

    const startRes = await fetch(`${backendBaseUrl}/api/projects/${project._id}/start`, {
      method: 'POST',
      headers: makeAuthHeader(),
    });
    assert.equal(startRes.status, 202);

    const pDb = await Project.findById(project._id);
    const jDb = await ProcessingJob.findById(job._id);
    assert.equal(jDb.aiJobId, 'job_ai_early');
    assert.equal(jDb.status, 'running');
    assert.equal(pDb.status, 'processing');
    assert.equal(pDb.progress, 15);
  });

  it('10. forwards cancellation to AI service and synchronizes cancelled status', async () => {
    let cancelledAiId = null;
    mockAiHandler = async (req, res) => {
      if (req.url === '/process/object') {
        res.writeHead(202, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ job_id: 'job_ai_to_cancel', status: 'queued', message: 'Queued' }));
        return;
      }
      if (req.url === '/jobs/job_ai_to_cancel/cancel') {
        cancelledAiId = 'job_ai_to_cancel';
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ job_id: 'job_ai_to_cancel', status: 'cancelled' }));
        return;
      }
      res.writeHead(404).end();
    };

    const { project } = await createSampleProject({ mode: 'object' });
    await fetch(`${backendBaseUrl}/api/projects/${project._id}/start`, {
      method: 'POST',
      headers: makeAuthHeader(),
    });

    const cancelRes = await fetch(`${backendBaseUrl}/api/projects/${project._id}/cancel`, {
      method: 'POST',
      headers: makeAuthHeader(),
    });
    assert.equal(cancelRes.status, 200);
    const body = await cancelRes.json();
    assert.equal(cancelledAiId, 'job_ai_to_cancel');
    assert.equal(body.project.status, 'cancelled');
    assert.equal(body.job.status, 'cancelled');
    assert.equal(body.job.cancelRequested, true);
  });
});
