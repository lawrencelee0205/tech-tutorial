"""Shared pytest setup: tests load exercise/ by default, solution/ with --solution."""

import importlib.util
from pathlib import Path

import pytest


def pytest_addoption(parser):
    parser.addoption("--solution", action="store_true", help="test solution/ instead of exercise/")


@pytest.fixture
def load(request):
    """load("name") imports <lesson>/exercise/name.py, or <lesson>/solution/name.py with --solution."""
    folder = "solution" if request.config.getoption("--solution") else "exercise"
    lesson_dir = Path(request.path).parent

    def _load(name):
        path = lesson_dir / folder / f"{name}.py"
        spec = importlib.util.spec_from_file_location(f"{lesson_dir.name}.{folder}.{name}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    return _load
