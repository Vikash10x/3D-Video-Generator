"""
Video2Reality AI — Python Environment Verification Script
Run this after all packages are installed to confirm the environment is ready.

Usage:
  .venv\Scripts\python.exe verify_env.py
"""

import sys
import importlib
import subprocess
from pathlib import Path

REQUIRED = [
    # (import_name, display_name, min_version)
    ("fastapi",          "FastAPI",          "0.115"),
    ("uvicorn",          "Uvicorn",          "0.32"),
    ("pydantic",         "Pydantic",         "2.9"),
    ("PIL",              "Pillow",           "10.4"),
    ("ffmpeg",           "ffmpeg-python",    "0.2"),
    ("loguru",           "Loguru",           "0.7"),
    ("aiofiles",         "aiofiles",         "24.1"),
    ("psutil",           "psutil",           "6.1"),
    ("numpy",            "NumPy",            "1.26"),
    ("scipy",            "SciPy",            "1.13"),
    ("open3d",           "Open3D",           "0.18"),
    ("httpx",            "HTTPX",            "0.27"),
    ("dotenv",           "python-dotenv",    "1.0"),
    ("jose",             "python-jose",      "3.3"),
]

OPTIONAL = [
    ("celery",  "Celery",  "5.4"),
    ("redis",   "Redis",   "5.2"),
]

PASS = "✅"
FAIL = "❌"
WARN = "⚠️ "

def check_package(import_name, display_name, min_version):
    try:
        mod = importlib.import_module(import_name)
        ver = getattr(mod, "__version__", "unknown")
        return PASS, f"{display_name} {ver}"
    except ImportError as e:
        return FAIL, f"{display_name} — NOT FOUND ({e})"

def check_binary(cmd, display_name):
    try:
        result = subprocess.run([cmd, "-version"], capture_output=True, text=True, timeout=5)
        first_line = (result.stdout or result.stderr).split("\n")[0].strip()
        return PASS, f"{display_name}: {first_line[:60]}"
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return FAIL, f"{display_name} — binary not found on PATH"

def main():
    print("=" * 60)
    print("Video2Reality AI — Environment Check")
    print(f"Python: {sys.version}")
    print(f"Executable: {sys.executable}")
    print("=" * 60)

    all_ok = True

    print("\n── Required Packages ─────────────────────────")
    for import_name, display, min_ver in REQUIRED:
        status, msg = check_package(import_name, display, min_ver)
        if status == FAIL:
            all_ok = False
        print(f"  {status}  {msg}")

    print("\n── Optional Packages ─────────────────────────")
    for import_name, display, min_ver in OPTIONAL:
        status, msg = check_package(import_name, display, min_ver)
        # Optional = warn not fail
        if status == FAIL:
            print(f"  {WARN} {msg} (optional)")
        else:
            print(f"  {status}  {msg}")

    print("\n── System Binaries ───────────────────────────")
    for cmd, name in [("ffmpeg", "FFmpeg"), ("ffprobe", "FFprobe")]:
        status, msg = check_binary(cmd, name)
        if status == FAIL:
            all_ok = False
        print(f"  {status}  {msg}")

    print("\n── Open3D Functional Test ────────────────────")
    try:
        import open3d as o3d
        import numpy as np
        pcd = o3d.geometry.PointCloud()
        pcd.points = o3d.utility.Vector3dVector(np.random.rand(500, 3))
        pcd.estimate_normals()
        mesh, _ = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(pcd, depth=5)
        print(f"  {PASS}  Poisson mesh: {len(mesh.vertices)} verts, {len(mesh.triangles)} tris")
    except Exception as e:
        print(f"  {FAIL}  Open3D Poisson test failed: {e}")
        all_ok = False

    print("\n── FFmpeg Frame Extraction Test ──────────────")
    try:
        import ffmpeg, tempfile, os
        with tempfile.TemporaryDirectory() as tmp:
            test_vid = os.path.join(tmp, "test.mp4")
            out_pat  = os.path.join(tmp, "frame_%03d.jpg")
            # Generate a 2-second synthetic video
            (
                ffmpeg
                .input("color=c=blue:s=320x240:r=24", f="lavfi", t=2)
                .output(test_vid, vcodec="libx264", pix_fmt="yuv420p")
                .overwrite_output()
                .run(quiet=True)
            )
            # Extract 1 fps
            (
                ffmpeg
                .input(test_vid)
                .filter("fps", fps=1)
                .output(out_pat)
                .overwrite_output()
                .run(quiet=True)
            )
            frames = list(Path(tmp).glob("frame_*.jpg"))
            print(f"  {PASS}  Extracted {len(frames)} frames from synthetic video")
    except Exception as e:
        print(f"  {FAIL}  FFmpeg pipeline test failed: {e}")
        all_ok = False

    print("\n" + "=" * 60)
    if all_ok:
        print("🎉  ENVIRONMENT READY — All checks passed.")
    else:
        print("⚠️   SOME CHECKS FAILED — See above for details.")
    print("=" * 60)

if __name__ == "__main__":
    main()
