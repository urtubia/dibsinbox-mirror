#!/bin/sh
# Writes the backend's OpenAPI schema for the TypeScript client generator.
set -e
cd "$(dirname "$0")/../backend"
uv run python -c "import json; from app.main import app; print(json.dumps(app.openapi(), indent=1))" > ../frontend/openapi.json
