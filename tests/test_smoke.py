"""Smoke test: revops_core must be importable."""

import revops_core


def test_revops_core_imports():
    assert revops_core.__version__
