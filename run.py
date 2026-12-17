"""Run the local API and supervise a single background worker."""

import os
import subprocess
import sys
from pathlib import Path

import uvicorn
from dotenv import load_dotenv


def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    load_dotenv()
    if not (root / "web/dist/index.html").exists():
        raise SystemExit("Build the interface first: cd web && npm ci && npm run build")

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    config = uvicorn.Config("app:app", host=host, port=port)
    # Reserve the API port before launching another worker.
    try:
        listener = config.bind_socket()
    except SystemExit as exc:
        raise SystemExit(
            f"Could not open port {port}. If SalesCoach is already running, "
            f"open http://127.0.0.1:{port} or stop the previous launch with Ctrl+C."
        ) from exc

    with listener:
        worker = subprocess.Popen(
            [sys.executable, "worker.py", "--supervised"], stdin=subprocess.PIPE
        )
        try:
            uvicorn.Server(config).run(sockets=[listener])
        finally:
            worker.stdin.close()
            try:
                worker.wait(timeout=5)
            except subprocess.TimeoutExpired:
                worker.terminate()
                worker.wait()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
