# -*- coding: utf-8 -*-
"""一键构建 Windows 版本：应用图标、单文件 exe、免安装压缩包和安装程序。

用法：
    python tools/build_all.py            # 构建全部产物到 dist/
    python tools/build_all.py --portable # 只构建免安装 exe 与压缩包，跳过安装程序
需要：
    pip install pyinstaller
    Inno Setup 6.3+（仅构建安装程序时需要，ISCC.exe 需在 PATH 或默认安装目录）
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
TOOLS = ROOT / "tools"
INSTALLER_DIR = TOOLS / "installer"
APP_NAME = "LiveDanmuAI"


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print("\n$ " + " ".join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, cwd=str(cwd or ROOT), check=True)


def app_version() -> str:
    sys.path.insert(0, str(ROOT))
    from app import __version__
    return __version__


def build_icon() -> None:
    run([sys.executable, str(TOOLS / "make_icon.py")])


def build_exe(version: str) -> Path:
    icon = ROOT / "app" / "web_ui" / "icon.ico"
    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", APP_NAME,
        "--icon", str(icon),
        "--paths", str(ROOT),
        "--add-data", f"{ROOT / 'app' / 'web_ui'};app/web_ui",
        "--add-data", f"{ROOT / 'app' / 'assets'};app/assets",
        "--hidden-import", "quickjs",
        "--exclude-module", "tkinter",
        "--exclude-module", "numpy",
        "--exclude-module", "pandas",
        "--exclude-module", "PIL",
        "--exclude-module", "matplotlib",
        str(ROOT / "launcher.py"),
    ]
    run(command)
    exe = DIST / f"{APP_NAME}.exe"
    if not exe.exists():
        raise SystemExit("PyInstaller 没有生成 " + str(exe))
    print(f"[ok] {exe.name} {exe.stat().st_size / 1024 / 1024:.1f} MB")
    return exe


def build_portable(exe: Path, version: str) -> Path:
    target = DIST / f"{APP_NAME}-{version}-portable.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.write(exe, exe.name)
        archive.write(INSTALLER_DIR / "使用说明.txt", "使用说明.txt")
    print(f"[ok] {target.name} {target.stat().st_size / 1024 / 1024:.1f} MB")
    return target


def find_iscc() -> str:
    candidates = [
        os.environ.get("ISCC_PATH", ""),
        shutil.which("ISCC.exe") or "",
        shutil.which("ISCC") or "",
        str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe"),
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        r"C:\Program Files\Inno Setup 6\ISCC.exe",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    raise SystemExit(
        "没有找到 Inno Setup 编译器（ISCC.exe）。\n"
        "请先安装 Inno Setup 6.3 或更高版本：winget install JRSoftware.InnoSetup\n"
        "或者只构建免安装版：python tools/build_all.py --portable"
    )


def build_installer(version: str) -> Path:
    iscc = find_iscc()
    iss = INSTALLER_DIR / "LiveDanmuAI.iss"
    command = [iscc, f"/DMyAppVersion={version}", f"/O{DIST}", str(iss)]
    run(command)
    target = DIST / f"{APP_NAME}-Setup-{version}.exe"
    if not target.exists():
        raise SystemExit("Inno Setup 没有生成 " + str(target))
    print(f"[ok] {target.name} {target.stat().st_size / 1024 / 1024:.1f} MB")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="构建直播弹幕智能采集回复系统的 Windows 发布包")
    parser.add_argument("--portable", action="store_true", help="只构建免安装版，不调用 Inno Setup")
    args = parser.parse_args()

    version = app_version()
    DIST.mkdir(parents=True, exist_ok=True)
    print(f"构建版本：{version}")
    build_icon()
    exe = build_exe(version)
    build_portable(exe, version)
    if not args.portable:
        build_installer(version)

    print("\n构建完成：")
    for path in sorted(DIST.glob(f"{APP_NAME}*{version}*")):
        print(f"  {path}  ({path.stat().st_size / 1024 / 1024:.1f} MB)")
    print(f"  {exe}  ({exe.stat().st_size / 1024 / 1024:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
