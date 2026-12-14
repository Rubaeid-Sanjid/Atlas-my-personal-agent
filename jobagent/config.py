from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROFILE = ROOT / "config" / "profile.yaml"
DEFAULT_DB = ROOT / "data" / "jobs.db"
SECRETS_DIR = ROOT / "secrets"
REPORTS_DIR = ROOT / "reports"
CVS_DIR = ROOT / "cvs"
CV_MASTER = ROOT / "config" / "cv_master.yaml"


def load_profile(path: Path | str | None = None) -> dict:
    with open(path or DEFAULT_PROFILE, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_env(path: Path | None = None) -> None:
    """Tiny .env loader (no extra dependency). Existing environment variables win."""
    path = path or ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
