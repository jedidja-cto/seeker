"""Local development entrypoint for the seeker-com FastAPI app."""

from __future__ import annotations

import os

import uvicorn


def main() -> None:
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("backend.api.main:app", host="0.0.0.0", port=port, reload=False)


if __name__ == "__main__":
    main()
