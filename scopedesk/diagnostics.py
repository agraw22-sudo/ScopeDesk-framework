"""Dependency checks and installed plugin metadata. Never load plugins here."""
from importlib import metadata
import platform
import sqlite3
import sys

from . import plugins


def check():
    packages = {}
    for name in ("textual", "rich", "reportlab", "cryptography", "cvss", "pypdf"):
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            packages[name] = "missing"
    return {"python": platform.python_version(), "executable": sys.executable,
            "platform": platform.system(), "sqlite": sqlite3.sqlite_version,
            "vault support": hasattr(sqlite3.Connection, "serialize"), "packages": packages,
            "install missing extras": 'python -m pip install ".[full]"',
            "installed plugins": [{"name": name, "entry point": point.value,
                                   "distribution": point.dist.name if point.dist else "unknown"}
                                  for name, point in plugins.available().items()]}
