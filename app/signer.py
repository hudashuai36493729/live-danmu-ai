from __future__ import annotations

import json
import threading

from .paths import assets_dir

_LOCK = threading.Lock()
_CONTEXT = None

_SHIM = r"""
globalThis.global = globalThis;
globalThis.setTimeout = function (fn, t) { return 0; };
globalThis.clearTimeout = function () {};
globalThis.setInterval = function (fn, t) { return 0; };
globalThis.clearInterval = function () {};
globalThis.XMLHttpRequest = function () {};
globalThis.fetch = function () { return {}; };
globalThis.console = { log: function () {}, warn: function () {}, error: function () {}, info: function () {} };
"""


def _get_context():
    global _CONTEXT
    if _CONTEXT is None:
        import quickjs

        js_path = assets_dir() / "sign.js"
        source = js_path.read_text(encoding="utf-8")
        ctx = quickjs.Context()
        ctx.eval(_SHIM)
        ctx.eval(source)
        _CONTEXT = ctx
    return _CONTEXT


def make_sign(s: str) -> str:
    """调用签名脚本，把 s 换成请求签名。"""
    with _LOCK:
        ctx = _get_context()
        value = ctx.eval(f"get_sign({json.dumps(s)})")
    if not isinstance(value, str) or not value:
        raise RuntimeError("签名生成失败")
    return value
