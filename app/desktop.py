from __future__ import annotations

import argparse
import json
import logging
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import APP_NAME, APP_TITLE, __version__
from .paths import appdata_dir, log_file

log = logging.getLogger("livedanmu")


def _setup_logging() -> None:
    handlers: list[logging.Handler] = []
    try:
        handler = RotatingFileHandler(
            str(log_file()), maxBytes=1_000_000, backupCount=2, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        handlers.append(handler)
    except Exception:
        pass
    if sys.stderr is not None:
        stream = logging.StreamHandler()
        stream.setFormatter(logging.Formatter("%(asctime)s %(levelname)s: %(message)s", "%H:%M:%S"))
        handlers.append(stream)
    logging.basicConfig(level=logging.INFO, handlers=handlers or None)
    for name in ("waitress", "websocket", "urllib3", "requests"):
        logging.getLogger(name).setLevel(logging.WARNING)


def _probe(host: str, port: int) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/health", timeout=0.8) as response:
            data = json.loads(response.read().decode("utf-8"))
        if isinstance(data, dict) and data.get("name") == APP_NAME:
            return data
    except Exception:
        return None
    return None


def _port_free(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def _open_browser_later(url: str) -> None:
    for _ in range(40):
        time.sleep(0.25)
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=0.5) as response:
                if response.status == 200:
                    break
        except Exception:
            continue
    try:
        webbrowser.open_new_tab(url)
    except Exception:
        log.exception("打开浏览器失败")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="LiveDanmuAI", description=APP_TITLE)
    parser.add_argument("--port", type=int, default=8765, help="本地服务端口，默认 8765")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认 127.0.0.1")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    parser.add_argument("--version", action="store_true", help="显示版本号")
    args = parser.parse_args(argv)

    if args.version:
        print(f"{APP_TITLE} {__version__}")
        return 0

    _setup_logging()
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_NAME)
        except Exception:
            pass

    host = args.host
    display_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    port = args.port
    if not _port_free(host, port):
        existing = _probe(display_host, port)
        if existing:
            url = f"http://{display_host}:{port}"
            log.info("检测到已有实例在运行：%s", url)
            if not args.no_browser:
                webbrowser.open_new_tab(url)
            return 0
        found = False
        for candidate in range(port + 1, port + 31):
            if _port_free(host, candidate):
                port = candidate
                found = True
                break
        if not found:
            log.error("没有找到可用的本地端口")
            return 1

    url = f"http://{display_host}:{port}"
    from .web import create_app
    from waitress import serve

    app = create_app()
    log.info("%s %s 已启动：%s", APP_TITLE, __version__, url)
    if not args.no_browser:
        threading.Thread(target=_open_browser_later, args=(url,), daemon=True).start()
    try:
        serve(app, host=host, port=port, threads=8)
    except KeyboardInterrupt:
        log.info("收到退出信号")
    except Exception:
        log.exception("服务启动失败")
        return 1
    finally:
        try:
            (appdata_dir() / "last_port.txt").write_text(str(port), encoding="utf-8")
        except Exception:
            pass
    return 0
