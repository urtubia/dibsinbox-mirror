"""Importing app.models first keeps model registration free of import cycles."""

import app.models  # noqa: F401
