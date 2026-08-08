"""Vercel Python serverless entrypoint.

Vercel's Python runtime looks for an ASGI/WSGI `app` object in a file under
`api/`. `vercel.json` rewrites every request here, so this just re-exports the
real FastAPI app unchanged — all routing still happens inside `app.main`.
"""

import sys
from pathlib import Path

# Vercel's Python builder usually sets cwd to the project root already, but this
# makes `import app` resolve regardless of how the function is invoked.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app  # noqa: E402

__all__ = ["app"]
