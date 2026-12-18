from __future__ import annotations

import copy
import hmac
import logging
import os
import sys
import threading
import time
from datetime import datetime

from flask import Flask, jsonify, request, send_from_directory

from . import APP_NAME, APP_TITLE, __version__
from .ai_engine import AIError, test_ai
from .douyin_live import DouYinCollector, parse_room_input
from .paths import data_dir, web_dir
from .pipeline import Pipeline
from .store import LibraryStore, RecordStore, SettingsStore

log = logging.getLogger("livedanmu.web")


def public_settings(settings: dict) -> dict:
    out = copy.deepcopy(settings)
    key = out["ai"].pop("api_key", "")
    out["ai"]["has_api_key"] = bool(key)
    out["ai"]["key_hint"] = key[-4:] if len(key) >= 12 else ""
    return out


class CollectorManager:
    def __init__(self, handle_chat):
        self._handle_chat = handle_chat
        self._lock = threading.RLock()
        self._collector: DouYinCollector | None = None
        self._state = "idle"
        self._message = "还没有开始采集"
        self._room = ""
        self._room_id = ""
        self._started_at: float | None = None
        self._last_event_at: float | None = None

    def status(self) -> dict:
        with self._lock:
            return {
                "state": self._state,
                "message": self._message,
                "room": self._room,
                "room_id": self._room_id,
                "started_at": self._started_at,
                "last_event_at": self._last_event_at,
                "running": self._collector is not None and self._state not in ("stopped", "idle", "ended"),
            }

    def start(self, room_input: str) -> dict:
        parse_room_input(room_input)
        self.stop()
        collector = DouYinCollector(room_input, self._handle_chat, lambda *args: None)
        # 把 collector 本身带进回调，避免旧线程的收尾状态覆盖新会话
        collector.on_status = lambda state, message, room_id, c=collector: self._on_status(c, state, message, room_id)
        with self._lock:
            self._collector = collector
            self._state = "connecting"
            self._message = "正在连接直播间…"
            self._room = room_input
            self._room_id = ""
            self._started_at = time.time()
            self._last_event_at = time.time()
        collector.start()
        return self.status()

    def stop(self) -> dict:
        with self._lock:
            collector = self._collector
            self._collector = None
            if self._state not in ("idle",):
                self._state = "stopped"
                self._message = "已停止采集"
                self._last_event_at = time.time()
        if collector is not None:
            collector.stop()
            collector.join(2.5)
        return self.status()

    def _on_status(self, collector, state: str, message: str, room_id: str) -> None:
        with self._lock:
            if collector is not None and self._collector is not collector:
                return
            self._state = state
            self._message = message or ""
            self._last_event_at = time.time()
            if room_id:
                self._room_id = room_id
            if state in ("stopped", "ended") and collector is self._collector:
                self._collector = None


def create_app() -> Flask:
    app = Flask(
        __name__,
        static_folder=str(web_dir()),
        static_url_path="/static",
        template_folder=str(web_dir()),
    )
    app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
    app.json.ensure_ascii = False
    app.json.sort_keys = False
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

    settings_store = SettingsStore()
    library_store = LibraryStore()
    record_store = RecordStore()
    pipeline = Pipeline(settings_store, library_store, record_store)

    def handle_chat(user: str, content: str, room_id: str = "") -> None:
        try:
            current = collector_manager.status().get("room_id") or ""
            pipeline.process(user, content, via="live", room_id=room_id or current)
        except Exception:
            log.exception("处理直播弹幕失败")

    collector_manager = CollectorManager(handle_chat)

    # ------------------------------------------------------------------ #
    def ok(data=None, **extra):
        body = {"ok": True, "data": data}
        body.update(extra)
        return jsonify(body)

    def fail(message: str, status: int = 400, code: str | None = None):
        body = {"ok": False, "error": message}
        if code:
            body["code"] = code
        return jsonify(body), status

    def runtime_info() -> dict:
        return {
            "version": __version__,
            "name": APP_NAME,
            "title": APP_TITLE,
            "data_dir": str(data_dir()),
            "python": sys.version.split()[0],
        }

    @app.after_request
    def add_headers(response):
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.path.startswith("/api/hook"):
            response.headers["Access-Control-Allow-Origin"] = "*"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Danmu-Token, Authorization"
            response.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
        return response

    @app.errorhandler(404)
    def handle_404(exc):
        if request.path.startswith("/api/"):
            return fail("接口不存在", 404, "not_found")
        return "页面不存在", 404

    @app.errorhandler(405)
    def handle_405(exc):
        if request.path.startswith("/api/"):
            return fail("请求方法不支持", 405, "method_not_allowed")
        return "请求方法不支持", 405

    @app.errorhandler(Exception)
    def handle_error(exc):
        from werkzeug.exceptions import HTTPException

        if isinstance(exc, HTTPException):
            if request.path.startswith("/api/"):
                return fail(exc.description or "请求失败", exc.code or 400)
            return exc
        log.exception("未处理的异常")
        if request.path.startswith("/api/"):
            return fail("服务内部出错了，请稍后再试", 500, "internal_error")
        return "服务内部出错了", 500

    # ------------------------------------------------------------------ #
    @app.get("/")
    def index():
        response = send_from_directory(str(web_dir()), "index.html")
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/favicon.ico")
    def favicon():
        return send_from_directory(str(web_dir()), "favicon.svg", mimetype="image/svg+xml")

    @app.get("/api/health")
    def api_health():
        return jsonify({
            "ok": True,
            "name": APP_NAME,
            "title": APP_TITLE,
            "version": __version__,
            "ai_mode": pipeline.ai_status()["mode"],
        })

    # ---------------------------- 设置 -------------------------------- #
    @app.get("/api/settings")
    def api_get_settings():
        return ok(public_settings(settings_store.get()), runtime=runtime_info())

    @app.put("/api/settings")
    def api_put_settings():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return fail("请求内容格式不正确")
        patch: dict = {}
        for section in ("ai", "host", "filter", "reply", "hook", "collector"):
            value = body.get(section)
            if isinstance(value, dict):
                patch[section] = copy.deepcopy(value)
        if "ai" in patch:
            ai_patch = patch["ai"]
            clear_key = bool(ai_patch.pop("clear_key", False))
            new_key = ai_patch.pop("api_key", None)
            for key in ("has_api_key", "key_hint"):
                ai_patch.pop(key, None)
            if clear_key:
                ai_patch["api_key"] = ""
            elif isinstance(new_key, str) and new_key.strip() and "•" not in new_key:
                ai_patch["api_key"] = new_key.strip()
        try:
            settings = settings_store.update(patch)
        except ValueError as exc:
            return fail(str(exc))
        pipeline.invalidate_cache()
        return ok(public_settings(settings), runtime=runtime_info())

    # ---------------------------- 话术库 ------------------------------ #
    @app.get("/api/library")
    def api_get_library():
        return ok(library_store.get())

    @app.post("/api/library/intents")
    def api_add_intent():
        body = request.get_json(silent=True) or {}
        try:
            library_store.add_intent(body)
        except ValueError as exc:
            return fail(str(exc))
        pipeline.invalidate_cache()
        return ok(library_store.get())

    @app.put("/api/library/intents/<intent_id>")
    def api_update_intent(intent_id: str):
        body = request.get_json(silent=True) or {}
        try:
            library_store.update_intent(intent_id, body)
        except ValueError as exc:
            return fail(str(exc))
        pipeline.invalidate_cache()
        return ok(library_store.get())

    @app.delete("/api/library/intents/<intent_id>")
    def api_delete_intent(intent_id: str):
        try:
            library_store.delete_intent(intent_id)
        except ValueError as exc:
            return fail(str(exc))
        pipeline.invalidate_cache()
        return ok(library_store.get())

    @app.post("/api/library/intents/<intent_id>/scripts")
    def api_add_script(intent_id: str):
        body = request.get_json(silent=True) or {}
        try:
            library_store.add_script(intent_id, body)
        except ValueError as exc:
            return fail(str(exc))
        pipeline.invalidate_cache()
        return ok(library_store.get())

    @app.put("/api/library/scripts/<script_id>")
    def api_update_script(script_id: str):
        body = request.get_json(silent=True) or {}
        try:
            library_store.update_script(script_id, body)
        except ValueError as exc:
            return fail(str(exc))
        pipeline.invalidate_cache()
        return ok(library_store.get())

    @app.delete("/api/library/scripts/<script_id>")
    def api_delete_script(script_id: str):
        try:
            library_store.delete_script(script_id)
        except ValueError as exc:
            return fail(str(exc))
        pipeline.invalidate_cache()
        return ok(library_store.get())

    @app.post("/api/library/import")
    def api_import_library():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return fail("导入内容格式不正确")
        raw = body.get("data")
        if raw is None:
            raw = body.get("library")
        if raw is None:
            raw = body if "intents" in body else None
        if raw is None:
            return fail("没有找到话术库内容")
        mode = "replace" if body.get("mode") == "replace" else "merge"
        try:
            library_store.import_library(raw, mode)
        except ValueError as exc:
            return fail(str(exc))
        pipeline.invalidate_cache()
        return ok(library_store.get())

    @app.get("/api/library/export")
    def api_export_library():
        import json

        text = json.dumps(library_store.get(), ensure_ascii=False, indent=2)
        filename = f"live-danmu-library-{datetime.now().strftime('%Y%m%d')}.json"
        return app.response_class(
            text,
            mimetype="application/json",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.post("/api/library/reset")
    def api_reset_library():
        library_store.reset_default()
        pipeline.invalidate_cache()
        return ok(library_store.get())

    # ---------------------------- AI ---------------------------------- #
    @app.post("/api/ai/test")
    def api_test_ai():
        body = request.get_json(silent=True) or {}
        settings = settings_store.get()
        overrides = body.get("ai") if isinstance(body.get("ai"), dict) else {}
        ai = settings["ai"]
        for key in ("base_url", "model", "enabled", "temperature", "max_tokens", "timeout"):
            if key in overrides:
                ai[key] = overrides[key]
        new_key = overrides.get("api_key")
        if overrides.get("clear_key"):
            ai["api_key"] = ""
        elif isinstance(new_key, str) and new_key.strip() and "•" not in new_key:
            ai["api_key"] = new_key.strip()
        try:
            validated = settings_store._validate(copy.deepcopy(settings))
            if not validated["ai"].get("api_key"):
                return fail("请先填写 API Key")
            result = test_ai(validated)
        except AIError as exc:
            return fail(str(exc))
        except ValueError as exc:
            return fail(str(exc))
        return ok(result)

    # ---------------------------- 弹幕模拟 ----------------------------- #
    @app.post("/api/simulate/message")
    def api_simulate_message():
        body = request.get_json(silent=True) or {}
        content = body.get("content")
        if not isinstance(content, str) or not content.strip():
            return fail("请填写弹幕内容")
        user = body.get("user") or "观众"
        try:
            record = pipeline.process(str(user), content, via="sim", force=bool(body.get("force")))
        except ValueError as exc:
            return fail(str(exc))
        return ok(record)

    # ---------------------------- 记录 -------------------------------- #
    def record_payload(records: list[dict], **extra) -> dict:
        payload = {
            "ok": True,
            "data": records,
            "stats": record_store.stats(),
            "collector": collector_manager.status(),
            "ai": pipeline.ai_status(),
        }
        payload.update(extra)
        return payload

    @app.get("/api/records")
    def api_records():
        since_raw = request.args.get("since_seq")
        if since_raw is not None:
            try:
                since_seq = int(since_raw)
            except ValueError:
                return fail("since_seq 参数不正确")
            records = record_store.since(since_seq, int(request.args.get("limit", 200) or 200))
            return jsonify(record_payload(records, incremental=True))
        include_filtered = request.args.get("include_filtered", "1") not in ("0", "false", "False")
        records = record_store.list(int(request.args.get("limit", 200) or 200), include_filtered=include_filtered)
        return jsonify(record_payload(records))

    @app.post("/api/records/clear")
    def api_clear_records():
        record_store.clear()
        return ok(record_store.stats())

    @app.get("/api/records/export")
    def api_export_records():
        fmt = request.args.get("format", "csv").lower()
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        if fmt == "jsonl":
            text = record_store.export_jsonl()
            return app.response_class(
                text,
                mimetype="application/x-ndjson",
                headers={"Content-Disposition": f'attachment; filename="live-danmu-records-{timestamp}.jsonl"'},
            )
        text = record_store.export_csv()
        return app.response_class(
            text,
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="live-danmu-records-{timestamp}.csv"'},
        )

    # ---------------------------- 采集 -------------------------------- #
    @app.get("/api/collector/status")
    def api_collector_status():
        return ok(collector_manager.status())

    @app.post("/api/collector/start")
    def api_collector_start():
        body = request.get_json(silent=True) or {}
        room = str(body.get("room") or body.get("url") or "").strip()
        if not room:
            return fail("请填写直播间地址或房间号")
        try:
            parse_room_input(room)
        except ValueError as exc:
            return fail(str(exc))
        settings_store.update({"collector": {"room": room}})
        status = collector_manager.start(room)
        return ok(status)

    @app.post("/api/collector/stop")
    def api_collector_stop():
        return ok(collector_manager.stop())

    # ---------------------------- 外部接口 ----------------------------- #
    def read_hook_payload() -> dict:
        body = request.get_json(silent=True)
        if isinstance(body, dict):
            return body
        if request.form:
            return request.form.to_dict()
        return {}

    @app.route("/api/hook/message", methods=["POST", "OPTIONS"])
    def api_hook_message():
        if request.method == "OPTIONS":
            return ("", 204)
        settings = settings_store.get()
        hook = settings["hook"]
        if not hook.get("enabled", True):
            return fail("外部接口未开启", 403, "hook_disabled")
        token = str(hook.get("token") or "")
        if token:
            provided = request.headers.get("X-Danmu-Token", "").strip()
            if not provided:
                auth = request.headers.get("Authorization", "")
                if auth.lower().startswith("bearer "):
                    provided = auth[7:].strip()
            if not provided or not hmac.compare_digest(provided, token):
                return fail("访问令牌不正确", 401, "invalid_token")
        body = read_hook_payload()
        content = body.get("content")
        if content is None:
            content = body.get("message")
        if content is None:
            content = body.get("text")
        if content is None:
            content = body.get("danmu")
        if not isinstance(content, str) or not content.strip():
            return fail("缺少弹幕内容 content")
        user = body.get("user") or body.get("user_name") or body.get("nickname") or "观众"
        force_raw = body.get("force", False)
        force = force_raw if isinstance(force_raw, bool) else str(force_raw).lower() in ("1", "true", "yes")
        try:
            record = pipeline.process(str(user), content, via="hook", force=force, room_id=str(body.get("room_id") or ""))
        except ValueError as exc:
            return fail(str(exc))
        return ok(record)

    @app.post("/api/hook/test")
    def api_hook_test():
        body = read_hook_payload()
        content = body.get("content") or body.get("message") or body.get("text")
        if not isinstance(content, str) or not content.strip():
            return fail("请填写弹幕内容")
        user = body.get("user") or body.get("user_name") or "观众"
        force = bool(body.get("force", False))
        record = pipeline.process(str(user), content, via="hook", force=force)
        return ok(record)

    # ---------------------------- 应用控制 ----------------------------- #
    @app.post("/api/app/shutdown")
    def api_shutdown():
        def _exit():
            time.sleep(0.4)
            os._exit(0)

        try:
            collector_manager.stop()
        except Exception:
            pass
        threading.Thread(target=_exit, daemon=True).start()
        return ok({"message": "程序正在退出"})

    app.extensions["livedanmu"] = {
        "settings": settings_store,
        "library": library_store,
        "records": record_store,
        "pipeline": pipeline,
        "collector": collector_manager,
    }
    return app
