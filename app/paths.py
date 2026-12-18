from __future__ import annotations

import os
import sys
from pathlib import Path

from . import APP_NAME


def resource_root() -> Path:
    """应用资源根目录。源码运行时是项目根目录，打包后是 PyInstaller 的临时解包目录。"""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def app_resource(*parts: str) -> Path:
    if getattr(sys, "frozen", False):
        return resource_root().joinpath("app", *parts)
    return resource_root().joinpath("app", *parts)


def web_dir() -> Path:
    return app_resource("web_ui")


def assets_dir() -> Path:
    return app_resource("assets")


def data_dir() -> Path:
    """数据目录：可用环境变量覆盖；安装版存到 %APPDATA%\\LiveDanmuAI\\data。"""
    override = os.environ.get("LIVE_DANMU_DATA_DIR")
    if override:
        path = Path(override)
    elif getattr(sys, "frozen", False):
        base = os.environ.get("APPDATA") or str(Path.home())
        path = Path(base) / APP_NAME / "data"
    else:
        path = resource_root() / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def appdata_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_file() -> Path:
    return appdata_dir() / "app.log"
