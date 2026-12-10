"""Run the API for local development from any working directory.

    python scripts/dev_server.py [--port 8000]
"""

import os
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    os.chdir(ROOT)  # .env, ./vc_agent.db and ./chroma_db resolve relative to the repo
    sys.path.insert(0, str(ROOT))
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8000
    uvicorn.run("backend.main:app", host="127.0.0.1", port=port)
