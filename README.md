# Video2Reality AI

An open-source, full-stack **Video-to-3D Reconstruction Platform** supporting two strictly separated reconstruction pipelines:

1. **Object Mode (Object-to-Mesh):** Reconstructs physical objects (shoes, chairs, bottles, etc.) into textured 3D meshes (`GLB`, `OBJ`, `PLY`) using FFmpeg, COLMAP, and Open3D.
2. **Scene Mode (Scene-to-Gaussian-Splat):** Reconstructs rooms, buildings, and environments into interactive 3D Gaussian Splat scenes (`.ply` / `.splat`) using FFmpeg, COLMAP, and Gaussian Splatting.

> **Current Status:** Phase 2 (Project Initialization). Health checks, base schemas, and monorepo scaffolding are set up. Reconstruction pipelines (`video_frames`, `colmap_runner`, `object_mesh`, `scene_splat`) are explicitly marked **NOT IMPLEMENTED** and will be built in Phases 7–9.

---

## Architecture (CPU-Only Development Mode)

```text
Browser (React + Vite + TypeScript + Tailwind + Three.js) :5173
   │
   ▼  (or via Nginx reverse proxy :80)
Node.js + Express Backend :3000  ──▶ MongoDB :27017 (persistent volume)
   │
   ▼
Python 3.11 + FastAPI AI Service :8000
   ├── Object Pipeline (Phase 8: FFmpeg -> COLMAP -> Open3D Mesh) [NOT IMPLEMENTED]
   └── Scene Pipeline  (Phase 9: FFmpeg -> COLMAP -> Gaussian Splat) [NOT IMPLEMENTED]
```

### Hardware & GPU Strategy
- **Development Mode (`USE_GPU=false`):** Designed to run on CPU-only machines (e.g., Windows 11 + Intel Integrated Graphics + 16 GB RAM) using small, low-resolution sample videos.
- **Production / Cloud Mode (`USE_GPU=true`):** NVIDIA Container Toolkit and CUDA-accelerated COLMAP / Nerfstudio / 3DGS can be enabled optionally in later deployment phases without changing the API contract.

---

## Folder Structure

- `frontend/` — React + Vite + TypeScript + Tailwind CSS web dashboard
- `backend/` — Node.js + Express REST API + Mongoose models (`User`, `Project`, `ProcessingJob`)
- `ai-service/` — Python 3.11 FastAPI service (uses `ai-service/.venv`)
- `nginx/` — Nginx reverse proxy configuration
- `storage/` — Local persistent storage (`uploads/`, `jobs/`, `outputs/`)
- `samples/` — Small sample videos for CPU testing
- `docker-compose.yml` — Lightweight CPU-only multi-service orchestration

---

## Quick Start (Local Development — Windows PowerShell)

### 1. Python AI Service (`:8000`)
```powershell
cd ai-service
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
Verify: `http://127.0.0.1:8000/health`

### 2. Node.js Backend (`:3000`)
```powershell
cd backend
copy .env.example .env
npm install
npm run dev
```
Verify: `http://127.0.0.1:3000/api/health`
*(Reports MongoDB and AI service status independently without crashing if a dependency is offline.)*

### 3. React Frontend (`:5173`)
```powershell
cd frontend
npm install
npm run dev
```
Verify: `http://localhost:5173`

### WSL2 Ubuntu Equivalent
```bash
# Inside WSL2 Ubuntu (if running services from Linux shell)
docker compose config
docker compose up -d mongodb
```

---

## Development Checklist

- [x] **Phase 1:** System inspection, FFmpeg 9.1, Python 3.11.9 venv, Docker & WSL2 verification
- [x] **Phase 2:** Monorepo initialization, Express/FastAPI/React scaffolding, MongoDB models, Docker Compose (CPU-only)
- [ ] **Phase 3:** React frontend pages & dashboard UI
- [ ] **Phase 4:** Node.js authentication (JWT) & project CRUD APIs
- [ ] **Phase 5:** Video upload, validation & secure storage
- [ ] **Phase 6:** Python FastAPI async job runner
- [ ] **Phase 7:** FFmpeg frame extraction & COLMAP pose estimation
- [ ] **Phase 8:** Object-to-3D mesh reconstruction (Open3D)
- [ ] **Phase 9:** Scene-to-3D Gaussian Splatting reconstruction
- [ ] **Phase 10:** Three.js mesh & Gaussian Splat viewers
- [ ] **Phase 11:** End-to-end integration
- [ ] **Phase 12:** Full Dockerization & automated testing
- [ ] **Phase 13:** Deployment & documentation
