# Lightweight CPU-only Python 3.11.9 FastAPI image for Phase 2
# Heavy AI dependencies (COLMAP, Open3D, Nerfstudio, PyTorch) are NOT installed here yet.
FROM python:3.11.9-slim

WORKDIR /app

# Install only FFmpeg for basic video inspection/health checks
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Install lightweight FastAPI runtime dependencies only
RUN pip install --no-cache-dir \
    fastapi==0.115.5 \
    uvicorn[standard]==0.32.1 \
    python-multipart==0.0.12 \
    pydantic==2.9.2 \
    pydantic-settings==2.6.1 \
    httpx==0.27.2 \
    python-dotenv==1.0.1 \
    loguru==0.7.2

COPY app ./app

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
