"""SNXLinux — Gerenciador gráfico nativo de VPN Check Point para Linux."""

from __future__ import annotations

import sys
from pathlib import Path

__version__ = "1.5.0"
APP_NAME = "SNXLinux"
APP_ID = "snxlinux"


def resolve_app_asset(filename: str) -> Path:
    """Resolve caminho de assets em desenvolvimento, PyInstaller (_MEIPASS) ou sistema."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / filename)
    candidates.append(Path(__file__).resolve().parent.parent / "assets" / filename)
    candidates.append(Path("/opt/snxlinux/assets") / filename)
    candidates.append(Path("/usr/share/icons/hicolor/512x512/apps") / filename)
    candidates.append(Path("/usr/share/icons/hicolor/scalable/apps") / filename)
    for path in candidates:
        if path.is_file():
            return path
    return candidates[0]


__all__ = ["APP_ID", "APP_NAME", "__version__", "resolve_app_asset"]
