"""Run this checkout with an installed Python, even if a Windows venv moved.

Usage: python tools/run_openparkcad.py solve site.json --joint-search
Only this process's search path changes. An activated environment wins.
"""
from __future__ import annotations

from pathlib import Path
import sys


def run() -> int:
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    if sys.platform == "win32" and sys.prefix == sys.base_prefix:
        config = root / ".venv/pyvenv.cfg"
        packages = root / ".venv/Lib/site-packages"
        if config.is_file() and packages.is_dir():
            fields = dict(line.split(" = ", 1) for line in config.read_text(encoding="utf-8-sig").splitlines()
                          if " = " in line)
            version = ".".join(fields.get("version", "").split(".")[:2])
            if version == f"{sys.version_info.major}.{sys.version_info.minor}":
                # Only load packages from a matching Python ABI. The old
                # environment's launchers and editable .pth files can point
                # to an unrelated checkout after moving disks.
                sys.path.insert(1, str(packages))
    from openparkcad.cli import main

    return main()


if __name__ == "__main__":
    raise SystemExit(run())
