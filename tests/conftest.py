"""
Pytest configuration and shared fixtures.
Ensures model artifacts are built automatically if running tests from a fresh clone
where `models/` has not been generated yet.
"""

import os

import pytest

from model import HASH_FILE, METRICS_FILE, MODELS_FILE
from train import train_pipeline


@pytest.fixture(scope="session", autouse=True)
def ensure_model_artifacts():
    """Build model artifacts on demand so tests pass from a fresh clone."""
    required = (MODELS_FILE, METRICS_FILE, HASH_FILE)
    if not all(os.path.exists(p) for p in required):
        train_pipeline(force=True)
