"""Fixed locations inside the repository. Everything else is read from config/."""
from __future__ import annotations

import os
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"
SNAPSHOT = DATA / "snapshot"
SNAPSHOT_META = SNAPSHOT / "meta"
SCHEMA = DATA / "schema"
QUESTIONS = DATA / "questions"
RESULTS = ROOT / "results"
# Held-out material lives outside git (see .gitignore); override with MYFINSQL_PRIVATE.
PRIVATE = Path(os.environ.get("MYFINSQL_PRIVATE", ROOT / "private"))


def load_toml(name: str) -> dict:
    """Read config/<name>.toml."""
    with open(CONFIG / f"{name}.toml", "rb") as fh:
        return tomllib.load(fh)
