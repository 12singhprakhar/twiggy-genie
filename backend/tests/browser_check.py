"""Explicitly invoked browser check. Real Uvicorn and ephemeral PostgreSQL schema."""

import os
import subprocess
from pathlib import Path

from test_mcp_http import live as live  # noqa: PLC0414 - shared live server fixture


def test_browser(live):
    base, _settings = live
    subprocess.run(
        ["node", "tests/browser.mjs"],
        cwd=Path(__file__).resolve().parents[2] / "frontend",
        env={**os.environ, "VITE_API_URL": base, "TWIGGY_BROWSER_TEST": "isolated"},
        check=True,
        timeout=420,
    )
