from __future__ import annotations

import copy
import csv
import io
import json
import os
import threading
import time
import uuid
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

from .paths import data_dir

FALLBACK_TEXT = "后台部门询问之后再做回复"

DEFAULT_SETTINGS = {
    "version": 1,
    "ai": {
        "enabled": True,
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "api_key": "",
        "temperature": 0.6,
        "max_tokens": 300,
        "timeout": 20,
    },
    "host": {
        "name": "主播",
        "live_type": "电商带货",
        "intro": "抖音直播间，认真分享好物和实在建议。",
        "persona": "热情、实在，说话像朋友聊天，不夸张、不催促。",
        "reply_style": "口语化，简短，一两句话，像直播间里随口回复。",
        "max_reply_length": 80,
    },
    "filter": {
        "ignore_users": ["管理员", "系统消息"],
        "ignore_keywords": ["666", "哈哈哈", "...", "???"],
        "min_length": 2,
    },
    "reply": {
        "fallback": FALLBACK_TEXT,
        "mention_user": False,
    },
    "hook": {"enabled": True, "token": ""},
    "collector": {"room": ""},
}


def now_str(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time()).strftime("%Y-%m-%d %H:%M:%S")


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _deep_merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        raw = value.replace("，", ",").replace("、", ",").replace("\n", ",").split(",")
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        raw = [value]
    seen: list[str] = []
    for item in raw:
        text = str(item).strip()
        if text and text not in seen:
            seen.append(text)
    return seen


# --------------------------------------------------------------------------- #
# 设置
# --------------------------------------------------------------------------- #
class SettingsStore:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "settings.json"
        self._lock = threading.RLock()
        self._data = self._load()

    def _load(self) -> dict:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    merged = _deep_merge(DEFAULT_SETTINGS, raw)
                    merged["version"] = 1
                    return merged
            except Exception:
                pass
        data = copy.deepcopy(DEFAULT_SETTINGS)
        self._save(data)
        return data

    def _save(self, data: dict) -> None:
        _atomic_write(self.path, json.dumps(data, ensure_ascii=False, indent=2))

    def get(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._data)

    def update(self, patch: dict) -> dict:
        with self._lock:
            merged = _deep_merge(self._data, patch)
            self._data = self._validate(merged)
            self._save(self._data)
            return copy.deepcopy(self._data)

    def _validate(self, data: dict) -> dict:
        ai = data["ai"]
        base_url = str(ai.get("base_url") or "").strip()
        if not (base_url.startswith("http://") or base_url.startswith("https://")):
            raise ValueError("API 接口地址需要以 http:// 或 https:// 开头")
        ai["base_url"] = base_url.rstrip("/")
        model = str(ai.get("model") or "").strip()
        if not model:
            raise ValueError("请填写模型名称")
        ai["model"] = model
        ai["enabled"] = bool(ai.get("enabled", True))
        ai["api_key"] = str(ai.get("api_key") or "").strip()
        try:
            ai["temperature"] = min(2.0, max(0.0, float(ai.get("temperature", 0.6))))
            ai["max_tokens"] = int(ai.get("max_tokens", 300))
            ai["timeout"] = int(ai.get("timeout", 20))
        except (TypeError, ValueError) as exc:
            raise ValueError("模型参数格式不正确") from exc
        ai["max_tokens"] = min(4000, max(32, ai["max_tokens"]))
        ai["timeout"] = min(120, max(3, ai["timeout"]))

        host = data["host"]
        host["name"] = str(host.get("name") or "").strip()[:40] or "主播"
        host["live_type"] = str(host.get("live_type") or "").strip()[:40]
        host["intro"] = str(host.get("intro") or "").strip()[:400]
        host["persona"] = str(host.get("persona") or "").strip()[:600]
        host["reply_style"] = str(host.get("reply_style") or "").strip()[:400]
        try:
            host["max_reply_length"] = min(500, max(10, int(host.get("max_reply_length", 80))))
        except (TypeError, ValueError):
            host["max_reply_length"] = 80

        flt = data["filter"]
        flt["ignore_users"] = _as_list(flt.get("ignore_users"))[:100]
        flt["ignore_keywords"] = _as_list(flt.get("ignore_keywords"))[:200]
        try:
            flt["min_length"] = min(50, max(0, int(flt.get("min_length", 2))))
        except (TypeError, ValueError):
            flt["min_length"] = 2

        reply = data["reply"]
        fallback = str(reply.get("fallback") or "").strip()
        if not fallback:
            raise ValueError("兜底回复不能为空")
        reply["fallback"] = fallback[:120]
        reply["mention_user"] = bool(reply.get("mention_user", False))

        hook = data["hook"]
        hook["enabled"] = bool(hook.get("enabled", True))
        token = str(hook.get("token") or "").strip()
        if len(token) > 120:
            raise ValueError("访问令牌过长")
        hook["token"] = token

        collector = data["collector"]
        collector["room"] = str(collector.get("room") or "").strip()[:300]
        return data


# --------------------------------------------------------------------------- #
# 话术库
# --------------------------------------------------------------------------- #
def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def _default_library() -> dict:
    intents = [
        {
            "id": "intent-price",
            "name": "价格咨询",
            "description": "询问商品价格、优惠、值不值得买",
            "keywords": ["多少钱", "价格", "优惠", "便宜", "几块", "打折", "划算", "贵"],
            "scripts": [
                {"id": "script-price-1", "content": "今天直播间下单有专属价，具体的规格和到手价可以点一下下方小黄车，看到的就是实时价格。", "note": "标准版", "enabled": True},
                {"id": "script-price-2", "content": "这个价格在直播间下单会更划算，优惠券记得先领，结算时自动抵扣。", "note": "强调领券", "enabled": True},
            ],
        },
        {
            "id": "intent-shipping",
            "name": "发货物流",
            "description": "询问发货时间、快递、运费、物流进度",
            "keywords": ["发货", "快递", "物流", "几天到", "什么时候到", "包邮", "运费", "单号"],
            "scripts": [
                {"id": "script-shipping-1", "content": "下单后一般 48 小时内发货，着急的话可以备注一下，我们尽量优先安排。", "note": "发货时效", "enabled": True},
                {"id": "script-shipping-2", "content": "默认发普通快递，偏远地区可能会慢一两天，单号出来后可以在订单里查看。", "note": "快递说明", "enabled": True},
                {"id": "script-shipping-3", "content": "直播间下单默认包邮，具体以订单页面显示为准。", "note": "运费说明", "enabled": True},
            ],
        },
        {
            "id": "intent-product",
            "name": "产品咨询",
            "description": "询问材质、规格、用法、适用人群等商品细节",
            "keywords": ["材质", "怎么用", "效果", "保质期", "规格", "颜色", "尺码", "适合", "好用吗", "有什么区别"],
            "scripts": [
                {"id": "script-product-1", "content": "这款平时用起来比较省事，具体的规格和适用场景我贴在商品详情里了，下单前可以再核对一下。", "note": "通用介绍", "enabled": True},
                {"id": "script-product-2", "content": "材质和尺寸都以商品页标注为准，拿不准的话可以把你的需求发出来，我帮你一起看。", "note": "参数引导", "enabled": True},
            ],
        },
        {
            "id": "intent-promo",
            "name": "优惠活动",
            "description": "询问满减、赠品、领券、抽奖等直播活动",
            "keywords": ["活动", "满减", "赠品", "买一送一", "领券", "福利", "抽奖", "有什么赠"],
            "scripts": [
                {"id": "script-promo-1", "content": "今天直播间的活动是领券加满减，赠品数量有限，具体以商品页面显示为准。", "note": "活动说明", "enabled": True},
                {"id": "script-promo-2", "content": "福利都在小黄车里，先领券再下单，能叠加的都会自动算进去。", "note": "引导下单", "enabled": True},
            ],
        },
        {
            "id": "intent-aftersale",
            "name": "售后问题",
            "description": "退换货、退款、破损、质量问题等售后诉求",
            "keywords": ["退货", "换货", "退款", "坏了", "破损", "售后", "质量有问题", "不合适"],
            "scripts": [
                {"id": "script-aftersale-1", "content": "收到货如果有问题先别急，在订单里联系客服，把情况拍下来发过去，会尽快给你处理。", "note": "标准售后", "enabled": True},
                {"id": "script-aftersale-2", "content": "支持正常售后，具体规则以商品页面为准，有订单号发客服查起来会更快。", "note": "引导客服", "enabled": True},
            ],
        },
        {
            "id": "intent-interaction",
            "name": "主播互动",
            "description": "打招呼、关注点赞、闲聊等互动类弹幕",
            "keywords": ["关注", "点赞", "主播好", "晚上好", "辛苦了", "唱歌", "聊天", "在吗", "来了"],
            "scripts": [
                {"id": "script-interaction-1", "content": "欢迎来到直播间，喜欢的话点个关注，后面开播会第一时间看到。", "note": "欢迎关注", "enabled": True},
                {"id": "script-interaction-2", "content": "谢谢大家的点赞和陪伴，有问题直接在公屏打出来，我尽量一个个回。", "note": "互动感谢", "enabled": True},
            ],
        },
    ]
    return {"version": 1, "updated_at": now_str(), "intents": intents}


def _normalize_script(raw: dict, intent_id: str, used_ids: set[str]) -> dict:
    content = str(raw.get("content") or "").strip()
    if not content:
        raise ValueError("话术内容不能为空")
    if len(content) > 2000:
        raise ValueError("单条话术请控制在 2000 字以内")
    script_id = str(raw.get("id") or "").strip() or _new_id("script")
    if script_id in used_ids or not script_id:
        script_id = _new_id("script")
    used_ids.add(script_id)
    return {
        "id": script_id,
        "content": content,
        "note": str(raw.get("note") or "").strip()[:60],
        "enabled": bool(raw.get("enabled", True)),
    }


def _normalize_intent(raw: dict, used_intent_ids: set[str], used_script_ids: set[str]) -> dict:
    name = str(raw.get("name") or "").strip()
    if not name:
        raise ValueError("意图名称不能为空")
    if len(name) > 40:
        raise ValueError("意图名称请控制在 40 字以内")
    intent_id = str(raw.get("id") or "").strip() or _new_id("intent")
    if intent_id in used_intent_ids:
        intent_id = _new_id("intent")
    used_intent_ids.add(intent_id)
    scripts = raw.get("scripts") or []
    if not isinstance(scripts, list):
        raise ValueError("话术列表格式不正确")
    out_scripts = [_normalize_script(item, intent_id, used_script_ids) for item in scripts if isinstance(item, dict)]
    return {
        "id": intent_id,
        "name": name,
        "description": str(raw.get("description") or "").strip()[:200],
        "keywords": _as_list(raw.get("keywords"))[:50],
        "scripts": out_scripts,
    }


def normalize_library(raw) -> dict:
    if isinstance(raw, list):
        intents_raw = raw
    elif isinstance(raw, dict):
        intents_raw = raw.get("intents")
        if intents_raw is None and "name" in raw:
            intents_raw = [raw]
        if not isinstance(intents_raw, list):
            raise ValueError("话术库格式不正确，需要包含 intents 数组")
    else:
        raise ValueError("话术库格式不正确")

    used_intent_ids: set[str] = set()
    used_script_ids: set[str] = set()
    names: set[str] = set()
    intents: list[dict] = []
    for item in intents_raw:
        if not isinstance(item, dict):
            continue
        intent = _normalize_intent(item, used_intent_ids, used_script_ids)
        if intent["name"] in names:
            raise ValueError(f"意图名称重复：{intent['name']}")
        names.add(intent["name"])
        intents.append(intent)
    if len(intents) > 200:
        raise ValueError("意图数量过多")
    if sum(len(i["scripts"]) for i in intents) > 2000:
        raise ValueError("话术数量过多")
    return {"version": 1, "updated_at": now_str(), "intents": intents}


class LibraryStore:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "library.json"
        self._lock = threading.RLock()
        self._data = self._load()

    def _load(self) -> dict:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                return normalize_library(raw)
            except Exception:
                pass
        data = _default_library()
        self._save(data)
        return data

    def _save(self, data: dict) -> None:
        _atomic_write(self.path, json.dumps(data, ensure_ascii=False, indent=2))

    def _commit(self) -> dict:
        self._data["updated_at"] = now_str()
        self._save(self._data)
        return self.get()

    def get(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._data)

    def enabled_scripts(self) -> list[dict]:
        with self._lock:
            out = []
            for intent in self._data["intents"]:
                for script in intent["scripts"]:
                    if script.get("enabled", True):
                        out.append({
                            "id": script["id"],
                            "content": script["content"],
                            "note": script.get("note", ""),
                            "intent_id": intent["id"],
                            "intent": intent["name"],
                        })
            return out

    def fingerprint(self) -> str:
        with self._lock:
            relevant = [
                (i["id"], i["name"], i["description"], i["keywords"],
                 [(s["id"], s["content"], s.get("enabled", True)) for s in i["scripts"]])
                for i in self._data["intents"]
            ]
        import hashlib
        return hashlib.sha1(json.dumps(relevant, ensure_ascii=False).encode("utf-8")).hexdigest()

    def _find_intent(self, intent_id: str) -> dict | None:
        return next((i for i in self._data["intents"] if i["id"] == intent_id), None)

    def _find_script(self, script_id: str) -> tuple[dict | None, dict | None]:
        for intent in self._data["intents"]:
            for script in intent["scripts"]:
                if script["id"] == script_id:
                    return intent, script
        return None, None

    def add_intent(self, payload: dict) -> dict:
        with self._lock:
            name = str(payload.get("name") or "").strip()
            if not name:
                raise ValueError("请输入意图名称")
            if any(i["name"] == name for i in self._data["intents"]):
                raise ValueError("已有同名意图")
            if len(name) > 40:
                raise ValueError("意图名称请控制在 40 字以内")
            used_intent_ids = {i["id"] for i in self._data["intents"]}
            used_script_ids = {s["id"] for i in self._data["intents"] for s in i["scripts"]}
            intent = _normalize_intent(
                {
                    "name": name,
                    "description": payload.get("description", ""),
                    "keywords": payload.get("keywords", []),
                    "scripts": payload.get("scripts", []),
                },
                used_intent_ids,
                used_script_ids,
            )
            self._data["intents"].append(intent)
            self._commit()
            return copy.deepcopy(intent)

    def update_intent(self, intent_id: str, payload: dict) -> dict:
        with self._lock:
            intent = self._find_intent(intent_id)
            if not intent:
                raise ValueError("意图不存在")
            if "name" in payload:
                name = str(payload.get("name") or "").strip()
                if not name:
                    raise ValueError("请输入意图名称")
                if any(i["name"] == name and i["id"] != intent_id for i in self._data["intents"]):
                    raise ValueError("已有同名意图")
                intent["name"] = name[:40]
            if "description" in payload:
                intent["description"] = str(payload.get("description") or "").strip()[:200]
            if "keywords" in payload:
                intent["keywords"] = _as_list(payload.get("keywords"))[:50]
            self._commit()
            return copy.deepcopy(intent)

    def delete_intent(self, intent_id: str) -> None:
        with self._lock:
            before = len(self._data["intents"])
            self._data["intents"] = [i for i in self._data["intents"] if i["id"] != intent_id]
            if len(self._data["intents"]) == before:
                raise ValueError("意图不存在")
            self._commit()

    def add_script(self, intent_id: str, payload: dict) -> dict:
        with self._lock:
            intent = self._find_intent(intent_id)
            if not intent:
                raise ValueError("意图不存在")
            used_script_ids = {s["id"] for i in self._data["intents"] for s in i["scripts"]}
            script = _normalize_script(payload, intent_id, used_script_ids)
            intent["scripts"].append(script)
            self._commit()
            return copy.deepcopy(script)

    def update_script(self, script_id: str, payload: dict) -> dict:
        with self._lock:
            intent, script = self._find_script(script_id)
            if not script or not intent:
                raise ValueError("话术不存在")
            target_intent = intent
            new_intent_id = payload.get("intent_id")
            if new_intent_id and new_intent_id != intent["id"]:
                target = self._find_intent(new_intent_id)
                if not target:
                    raise ValueError("目标意图不存在")
                target_intent = target
            if "content" in payload:
                content = str(payload.get("content") or "").strip()
                if not content:
                    raise ValueError("话术内容不能为空")
                if len(content) > 2000:
                    raise ValueError("单条话术请控制在 2000 字以内")
                script["content"] = content
            if "note" in payload:
                script["note"] = str(payload.get("note") or "").strip()[:60]
            if "enabled" in payload:
                script["enabled"] = bool(payload.get("enabled"))
            if target_intent["id"] != intent["id"]:
                intent["scripts"] = [s for s in intent["scripts"] if s["id"] != script_id]
                target_intent["scripts"].append(script)
            self._commit()
            return copy.deepcopy(script)

    def delete_script(self, script_id: str) -> None:
        with self._lock:
            found = False
            for intent in self._data["intents"]:
                before = len(intent["scripts"])
                intent["scripts"] = [s for s in intent["scripts"] if s["id"] != script_id]
                if len(intent["scripts"]) != before:
                    found = True
            if not found:
                raise ValueError("话术不存在")
            self._commit()

    def import_library(self, raw, mode: str = "merge") -> dict:
        incoming = normalize_library(raw)
        with self._lock:
            if mode == "replace":
                self._data = incoming
                self._commit()
                return self.get()
            used_intent_ids = {i["id"] for i in self._data["intents"]}
            used_script_ids = {s["id"] for i in self._data["intents"] for s in i["scripts"]}
            existing = {i["name"]: i for i in self._data["intents"]}
            for new_intent in incoming["intents"]:
                target = existing.get(new_intent["name"])
                if not target:
                    new_intent["id"] = new_intent["id"] if new_intent["id"] not in used_intent_ids else _new_id("intent")
                    used_intent_ids.add(new_intent["id"])
                    new_scripts = []
                    for script in new_intent["scripts"]:
                        if script["id"] in used_script_ids:
                            script["id"] = _new_id("script")
                        used_script_ids.add(script["id"])
                        new_scripts.append(script)
                    new_intent["scripts"] = new_scripts
                    self._data["intents"].append(new_intent)
                    existing[new_intent["name"]] = new_intent
                else:
                    for kw in new_intent.get("keywords", []):
                        if kw not in target["keywords"]:
                            target["keywords"].append(kw)
                    if new_intent.get("description"):
                        target["description"] = new_intent["description"]
                    have = {s["content"] for s in target["scripts"]}
                    for script in new_intent["scripts"]:
                        if script["content"] in have:
                            continue
                        if script["id"] in used_script_ids:
                            script["id"] = _new_id("script")
                        used_script_ids.add(script["id"])
                        target["scripts"].append(script)
            self._commit()
            return self.get()

    def reset_default(self) -> dict:
        with self._lock:
            self._data = _default_library()
            self._commit()
            return self.get()


# --------------------------------------------------------------------------- #
# 记录
# --------------------------------------------------------------------------- #
class RecordStore:
    MAX_MEMORY = 5000

    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "records.jsonl"
        self._lock = threading.RLock()
        self._records: list[dict] = []
        self._next_seq = 1
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        records: list[dict] = []
        try:
            with self.path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except Exception:
                        continue
                    if isinstance(item, dict):
                        records.append(item)
        except OSError:
            return
        max_seq = 0
        for item in records:
            seq = item.get("seq")
            if isinstance(seq, int) and seq > max_seq:
                max_seq = seq
        self._records = records[-self.MAX_MEMORY:]
        self._next_seq = max_seq + 1 if records else 1

    def add(self, record: dict) -> dict:
        with self._lock:
            ts = float(record.get("ts") or time.time())
            item = dict(record)
            item["seq"] = self._next_seq
            item["id"] = f"r{self._next_seq:06d}-{uuid.uuid4().hex[:4]}"
            item["ts"] = ts
            item["time"] = now_str(ts)
            self._next_seq += 1
            self._records.append(item)
            if len(self._records) > self.MAX_MEMORY:
                self._records = self._records[-self.MAX_MEMORY:]
            try:
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(item, ensure_ascii=False) + "\n")
            except OSError:
                pass
            return dict(item)

    def list(self, limit: int = 100, include_filtered: bool = True) -> list[dict]:
        limit = max(1, min(int(limit), 1000))
        with self._lock:
            items = [dict(r) for r in self._records if include_filtered or not r.get("filtered")]
            return list(reversed(items[-limit:]))

    def since(self, seq: int, limit: int = 200) -> list[dict]:
        with self._lock:
            out = [dict(r) for r in self._records if int(r.get("seq", 0)) > int(seq)]
            return out[: max(1, min(int(limit), 500))]

    def clear(self) -> None:
        with self._lock:
            self._records = []
            _atomic_write(self.path, "")

    def stats(self) -> dict:
        with self._lock:
            items = list(self._records)
        today = datetime.now().strftime("%Y-%m-%d")
        processed = [r for r in items if not r.get("filtered")]
        today_items = [r for r in processed if str(r.get("time", "")).startswith(today)]
        matched = sum(1 for r in processed if r.get("matched"))
        fallback = sum(1 for r in processed if r.get("fallback"))
        latencies = [float(r.get("latency_ms", 0)) for r in processed if r.get("latency_ms")]
        intents: dict[str, int] = {}
        for r in processed:
            name = r.get("intent") or "未匹配"
            intents[name] = intents.get(name, 0) + 1
        sources = {"ai": 0, "local": 0, "cache": 0}
        for r in processed:
            src = r.get("source")
            if src in sources:
                sources[src] += 1
        return {
            "total": len(processed),
            "today": len(today_items),
            "today_matched": sum(1 for r in today_items if r.get("matched")),
            "matched": matched,
            "fallback": fallback,
            "filtered": sum(1 for r in items if r.get("filtered")),
            "avg_latency_ms": round(sum(latencies) / len(latencies)) if latencies else 0,
            "ai_calls": sources["ai"],
            "cache_hits": sources["cache"],
            "local_calls": sources["local"],
            "ai_errors": sum(1 for r in processed if r.get("ai_error")),
            "intents": sorted(
                [{"name": k, "count": v} for k, v in intents.items()],
                key=lambda x: (-x["count"], x["name"]),
            ),
            "sources": sources,
        }

    def export_jsonl(self) -> str:
        with self._lock:
            return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in self._records)

    def export_csv(self) -> str:
        with self._lock:
            items = list(self._records)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["序号", "时间", "观众", "弹幕", "意图", "置信度", "是否命中话术", "话术", "回复", "来源", "兜底回复", "已过滤", "过滤原因", "耗时(ms)", "入口", "AI错误"])
        source_label = {"ai": "AI 生成", "local": "本地规则", "cache": "缓存"}
        for r in items:
            writer.writerow([
                r.get("seq", ""),
                r.get("time", ""),
                r.get("user", ""),
                r.get("content", ""),
                r.get("intent") or "",
                r.get("confidence", ""),
                "是" if r.get("matched") else "否",
                r.get("script_content", ""),
                r.get("reply", ""),
                source_label.get(r.get("source"), r.get("source", "")),
                "是" if r.get("fallback") else "否",
                "是" if r.get("filtered") else "否",
                r.get("filter_reason", ""),
                r.get("latency_ms", ""),
                r.get("via", ""),
                r.get("ai_error", ""),
            ])
        return "\ufeff" + buf.getvalue()
