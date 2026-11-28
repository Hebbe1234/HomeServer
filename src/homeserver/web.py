"""Serve the built web app (web/dist) from the hub, with client-side routing fallback."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

# First path segments that belong to the API. They keep FastAPI's JSON 404 for unknown paths and
# must never fall back to the app. `today` is reserved ahead of its endpoint (#157).
API_PREFIXES = frozenset(
    {"health", "weather", "tasks", "events", "sources", "oauth", "mcp", "today", "api", "auth"}
)
ASSET_CACHE = "public, max-age=31536000, immutable"  # names carry a content hash
NO_CACHE = "no-cache"  # a tablet must see a new deploy on its next refresh


def mount_web(app: FastAPI, dist: Path) -> None:
    """Serve `dist` at `/`. Must be called after every API route is registered."""
    root = dist.resolve()
    index = root / "index.html"

    def respond(file: Path, cache: str) -> FileResponse:
        return FileResponse(file, headers={"Cache-Control": cache})

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def web(path: str) -> FileResponse:
        parts = path.split("/")
        if parts[0] in API_PREFIXES:
            raise HTTPException(status_code=404)
        candidate = (root / path).resolve()
        if candidate.is_file() and candidate.is_relative_to(root):
            hashed = parts[0] == "assets"
            return respond(candidate, ASSET_CACHE if hashed else NO_CACHE)
        if parts[0] == "assets":  # a missing asset is a real 404, not the app
            raise HTTPException(status_code=404)
        return respond(index, NO_CACHE)
