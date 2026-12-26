"""Hugging Face Spaces (Gradio + ZeroGPU) entrypoint for Sabzi Wala Backend + Worker."""

from __future__ import annotations

import atexit
import os
import signal
import subprocess
import sys

try:
    import spaces

    gpu_decorator = spaces.GPU(duration=5)
except Exception:
    def gpu_decorator(fn):  # type: ignore[misc]
        return fn

import gradio as gr
import uvicorn

from app.main import app as fastapi_app

_worker_proc: subprocess.Popen[bytes] | None = None


def _start_worker() -> None:
    global _worker_proc
    if _worker_proc is not None and _worker_proc.poll() is None:
        return
    print("[space_app] Starting Sabzi Wala background worker...", flush=True)
    _worker_proc = subprocess.Popen([sys.executable, "-m", "app.worker"])


def _stop_worker(*_args: object) -> None:
    global _worker_proc
    if _worker_proc is not None and _worker_proc.poll() is None:
        print("[space_app] Stopping Sabzi Wala background worker...", flush=True)
        _worker_proc.terminate()
        try:
            _worker_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _worker_proc.kill()
    _worker_proc = None


atexit.register(_stop_worker)
for _sig in (signal.SIGINT, signal.SIGTERM):
    try:
        signal.signal(_sig, _stop_worker)
    except Exception:
        pass


def _is_worker_lock_held() -> bool:
    lock_path = os.environ.get("WORKER_LOCKFILE_PATH", "/tmp/sabziwala_worker.lock")
    if not os.path.exists(lock_path):
        return False
    try:
        import fcntl

        with open(lock_path, "a+") as fh:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                return False
            except BlockingIOError:
                return True
    except Exception:
        return True


@gpu_decorator
def ping_status() -> str:
    worker_alive = _is_worker_lock_held()
    return (
        "Sabzi Wala API is running.\n"
        f"Background worker active: {worker_alive}\n"
        "Health endpoints: /health and /health/db\n"
        "API base path: /api/v1"
    )


with gr.Blocks(title="Sabzi Wala API") as demo:
    gr.Markdown(
        "# Sabzi Wala API\n"
        "FastAPI backend + background worker running on Hugging Face Spaces.\n\n"
        "- Health: `/health`\n"
        "- DB Health: `/health/db`\n"
        "- API Docs: `/docs`\n"
        "- API Base: `/api/v1`"
    )
    status_out = gr.Textbox(label="Service Status", value="Ready", interactive=False)
    ping_btn = gr.Button("Check Status", variant="primary")
    ping_btn.click(fn=ping_status, inputs=[], outputs=[status_out])


app = gr.mount_gradio_app(fastapi_app, demo, path="/")

if __name__ == "__main__":
    _start_worker()
    port = int(os.environ.get("PORT", "7860"))
    print(f"[space_app] Starting Sabzi Wala FastAPI + Gradio on 0.0.0.0:{port}...", flush=True)
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=port,
        proxy_headers=True,
        forwarded_allow_ips="*",
    )
