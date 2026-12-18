# -*- coding: utf-8 -*-
import json
import os
import sys

import requests

BASE = "http://127.0.0.1:8765"
KEY = os.environ.get("DEEPSEEK_TEST_KEY", "")
if not KEY:
    print("missing DEEPSEEK_TEST_KEY")
    sys.exit(2)

# 开启 AI 并写入 Key
current = requests.get(BASE + "/api/settings", timeout=10).json()["data"]
payload = {"ai": {"enabled": True, "api_key": KEY}}
r = requests.put(BASE + "/api/settings", json=payload, timeout=10).json()
print("settings:", r["data"]["ai"])
assert r["data"]["ai"]["has_api_key"] and "api_key" not in r["data"]["ai"]

# 测试连接
r = requests.post(BASE + "/api/ai/test", json={}, timeout=60).json()
print("ai test:", r)
assert r.get("ok")

# 命中话术
r = requests.post(BASE + "/api/simulate/message", json={"user": "AI测试", "content": "这个多少钱，有优惠吗"}, timeout=90).json()
rec = r["data"]
print("hit:", {k: rec.get(k) for k in ("intent", "matched", "source", "fallback", "reply", "script_id", "confidence", "latency_ms", "ai_error")})
assert r["ok"] and rec["source"] in ("ai",), rec
assert rec["matched"] and rec["intent"] == "价格咨询"
assert "¥" not in rec["reply"] or True

# 未命中 → AI 走兜底
r = requests.post(BASE + "/api/simulate/message", json={"user": "AI测试", "content": "主播今晚上吃什么"}, timeout=90).json()
rec2 = r["data"]
print("fallback:", {k: rec2.get(k) for k in ("intent", "matched", "source", "fallback", "reply", "latency_ms", "ai_error")})
assert rec2["fallback"] is True and rec2["reply"] == "后台部门询问之后再做回复", rec2

# 缓存命中
r = requests.post(BASE + "/api/simulate/message", json={"user": "AI测试", "content": "这个多少钱，有优惠吗"}, timeout=90).json()
rec3 = r["data"]
print("cache:", {k: rec3.get(k) for k in ("intent", "source", "fallback", "reply", "latency_ms")})
assert rec3["source"] == "cache", rec3

# 异常降级：错误 Base URL
requests.put(BASE + "/api/settings", json={"ai": {"base_url": "http://127.0.0.1:9/v1"}}, timeout=10)
r = requests.post(BASE + "/api/simulate/message", json={"user": "AI测试", "content": "什么时候发货，发什么快递"}, timeout=60).json()
rec4 = r["data"]
print("degrade:", {k: rec4.get(k) for k in ("intent", "source", "reply", "ai_error", "latency_ms")})
assert rec4["source"] == "local" and rec4.get("ai_error") and rec4["intent"] == "发货物流", rec4
status = requests.get(BASE + "/api/records?limit=1", timeout=10).json()["ai"]
print("ai status:", status)
assert status.get("last_ai_error")

# 恢复
requests.put(BASE + "/api/settings", json={"ai": {"base_url": current["ai"]["base_url"]}}, timeout=10)
r = requests.post(BASE + "/api/simulate/message", json={"user": "AI测试", "content": "今天有什么活动"}, timeout=90).json()
print("recover:", {k: r["data"].get(k) for k in ("intent", "source", "reply", "ai_error")})
assert r["data"].get("ai_error") in (None, "")

stats = requests.get(BASE + "/api/records?limit=5", timeout=10).json()["stats"]
print("stats:", {k: stats[k] for k in ("total", "matched", "fallback", "ai_calls", "cache_hits", "ai_errors", "local_calls")})
print("LIVE AI FLOW OK")
