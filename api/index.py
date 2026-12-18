"""Vercel serverless entrypoint.

Vercel imports ``app`` from this module and exposes the FastAPI application.
The frontend is served from web/dist via rewrites; API routes are handled here.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from app import app  # noqa: E402,F401
