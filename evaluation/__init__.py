"""Checkpoint 4 evaluation harness (Track B ablation). See evaluation/README.md.

Importing this package makes the production backend (`app.*`) and the shared test
fixtures (`tests.fakes`) importable without installing anything or touching app code.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "app" / "backend"
APP_DIR = REPO_ROOT / "app"
STUDY_DIR = REPO_ROOT / "docs" / "study_materials"
RESULTS_DIR = Path(__file__).resolve().parent / "results"

for p in (str(BACKEND_DIR), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)
