from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict

from .ai_engine import AIError, ai_analyze, local_analyze
from .store import LibraryStore, RecordStore, SettingsStore

CACHE_LIMIT = 300


class Pipeline:
    def __init__(self, settings: SettingsStore, library: LibraryStore, records: RecordStore):
        self.settings = settings
        self.library = library
        self.records = records
        self._cache: "OrderedDict[str, dict]" = OrderedDict()
        self._cache_lock = threading.Lock()
        self._last_ai_error = ""
        self._error_lock = threading.Lock()

    # ------------------------------------------------------------------ #
    def invalidate_cache(self) -> None:
        with self._cache_lock:
            self._cache.clear()
        with self._error_lock:
            self._last_ai_error = ""

    def set_last_ai_error(self, message: str) -> None:
        with self._error_lock:
            self._last_ai_error = message

    def ai_status(self) -> dict:
        settings = self.settings.get()
        ai = settings["ai"]
        configured = bool(ai.get("api_key"))
        enabled = bool(ai.get("enabled", True))
        with self._error_lock:
            last_error = self._last_ai_error
        return {
            "configured": configured,
            "enabled": enabled,
            "mode": "ai" if (configured and enabled) else "local",
            "model": ai.get("model", ""),
            "base_url": ai.get("base_url", ""),
            "last_ai_error": last_error,
        }

    def _cache_key(self, user: str, content: str, settings: dict, library: dict) -> str:
        ai = settings["ai"]
        host = settings["host"]
        reply = settings["reply"]
        payload = {
            "base_url": ai.get("base_url"),
            "model": ai.get("model"),
            "temperature": ai.get("temperature"),
            "max_tokens": ai.get("max_tokens"),
            "use_ai": bool(ai.get("enabled", True) and ai.get("api_key")),
            "host": host,
            "fallback": reply.get("fallback"),
            "mention": bool(reply.get("mention_user")),
            "user": user if reply.get("mention_user") else "",
            "content": content,
            "library": self.library.fingerprint(),
        }
        return hashlib.sha1(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()

    # ------------------------------------------------------------------ #
    def process(self, user: str, content: str, via: str = "web", force: bool = False,
                room_id: str = "") -> dict:
        started = time.time()
        user = str(user or "").strip()[:60] or "观众"
        content = str(content or "").strip()[:500]
        if not content:
            raise ValueError("弹幕内容不能为空")

        settings = self.settings.get()
        library = self.library.get()
        flt = settings["filter"]

        filter_reason = ""
        if not force:
            if len(content) < int(flt.get("min_length", 0)):
                filter_reason = f"短于 {flt.get('min_length')} 个字"
            elif content.isdigit():
                filter_reason = "纯数字"
            elif user in (flt.get("ignore_users") or []):
                filter_reason = "忽略的用户"
            else:
                for keyword in flt.get("ignore_keywords") or []:
                    if keyword and keyword.lower() in content.lower():
                        filter_reason = f"包含忽略关键词「{keyword}」"
                        break

        if filter_reason:
            return self.records.add({
                "user": user,
                "content": content,
                "intent": None,
                "confidence": 0.0,
                "matched": False,
                "fallback": False,
                "script_id": None,
                "script_content": "",
                "reply": "",
                "source": "filter",
                "filtered": True,
                "filter_reason": filter_reason,
                "ai_error": "",
                "latency_ms": round((time.time() - started) * 1000),
                "via": via,
                "room_id": room_id,
                "force": bool(force),
            })

        use_ai = bool(settings["ai"].get("enabled", True) and settings["ai"].get("api_key"))
        key = self._cache_key(user, content, settings, library)
        result = None
        source = "ai" if use_ai else "local"
        ai_error = ""

        with self._cache_lock:
            cached = self._cache.get(key)
            if cached is not None:
                result = json.loads(json.dumps(cached, ensure_ascii=False))
                source = "cache"
                self._cache.move_to_end(key)

        if result is None:
            if use_ai:
                try:
                    result = ai_analyze(content, user, settings, library)
                    self.set_last_ai_error("")
                except AIError as exc:
                    ai_error = str(exc)
                    self.set_last_ai_error(ai_error)
                    result = local_analyze(content, settings, library)
                    source = "local"
                except Exception as exc:  # 任何意外都不能让回复链路中断
                    ai_error = f"AI 处理异常：{type(exc).__name__}"
                    self.set_last_ai_error(ai_error)
                    result = local_analyze(content, settings, library)
                    source = "local"
            else:
                result = local_analyze(content, settings, library)

            if result.get("matched") and settings["reply"].get("mention_user"):
                result["reply"] = f"@{user} {result['reply']}"
            if source == "ai":
                with self._cache_lock:
                    self._cache[key] = json.loads(json.dumps(result, ensure_ascii=False))
                    self._cache.move_to_end(key)
                    while len(self._cache) > CACHE_LIMIT:
                        self._cache.popitem(last=False)

        record = self.records.add({
            "user": user,
            "content": content,
            "intent": result.get("intent") or "未匹配",
            "confidence": float(result.get("confidence") or 0.0),
            "matched": bool(result.get("matched", not result.get("fallback"))),
            "fallback": bool(result.get("fallback")),
            "script_id": result.get("script_id"),
            "script_content": result.get("script_content") or "",
            "reply": result.get("reply") or "",
            "source": source,
            "filtered": False,
            "filter_reason": "",
            "ai_error": ai_error,
            "latency_ms": round((time.time() - started) * 1000),
            "via": via,
            "room_id": room_id,
            "force": bool(force),
        })
        return record
