"""Smoke test: environment and package layout are sane."""
import sys


def test_python_version():
    assert sys.version_info >= (3, 11)


def test_imports():
    import pandas, numpy, scipy, yaml  # noqa: F401
    import src.simulation, src.reporting  # noqa: F401
