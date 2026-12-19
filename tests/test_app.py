# -*- coding: utf-8 -*-
"""核心逻辑与 HTTP 接口测试，不访问外部网络。运行：python -m unittest discover -s tests -v"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 测试数据放到临时目录，避免读写项目 data/
_TMP = tempfile.mkdtemp(prefix="livedanmu-test-")
os.environ["LIVE_DANMU_DATA_DIR"] = _TMP

from app import ai_engine  # noqa: E402
from app.ai_engine import AIError, ai_analyze, local_analyze  # noqa: E402
from app.douyin_live import parse_room_input  # noqa: E402
from app.pipeline import Pipeline  # noqa: E402
from app.signer import make_sign  # noqa: E402
from app.store import (  # noqa: E402
    FALLBACK_TEXT,
    LibraryStore,
    RecordStore,
    SettingsStore,
    normalize_library,
)
from app.web import create_app, public_settings  # noqa: E402


def tearDownModule():
    shutil.rmtree(_TMP, ignore_errors=True)


class StoreAndAnalyzeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="livedanmu-unit-"))
        self.settings = SettingsStore(self.tmp / "settings.json")
        self.library = LibraryStore(self.tmp / "library.json")
        self.records = RecordStore(self.tmp / "records.jsonl")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_default_library(self):
        data = self.library.get()
        self.assertEqual(len(data["intents"]), 6)
        self.assertEqual(sum(len(i["scripts"]) for i in data["intents"]), 13)
        self.assertEqual({i["name"] for i in data["intents"]}, {
            "价格咨询", "发货物流", "产品咨询", "优惠活动", "售后问题", "主播互动",
        })

    def test_local_intent_match_and_fallback(self):
        settings = self.settings.get()
        library = self.library.get()
        hit = local_analyze("这个多少钱，有优惠吗", settings, library)
        self.assertEqual(hit["intent"], "价格咨询")
        self.assertFalse(hit["fallback"])
        self.assertTrue(hit["script_id"])
        miss = local_analyze("可以开发票吗", settings, library)
        self.assertEqual(miss["intent"], "未匹配")
        self.assertTrue(miss["fallback"])
        self.assertEqual(miss["reply"], FALLBACK_TEXT)

    def test_disabled_scripts_are_skipped(self):
        intent = self.library.get()["intents"][0]
        for script in intent["scripts"]:
            self.library.update_script(script["id"], {"enabled": False})
        hit = local_analyze(intent["keywords"][0], self.settings.get(), self.library.get())
        self.assertTrue(hit["fallback"])
        self.assertEqual(hit["reply"], FALLBACK_TEXT)
        self.assertEqual(hit["intent"], intent["name"])

    def test_library_crud_and_import(self):
        intent = self.library.add_intent({"name": "发票咨询", "keywords": ["发票", "开票"]})
        script = self.library.add_script(intent["id"], {"content": "可以开发票，下单时备注抬头。", "note": "标准"})
        self.assertEqual(script["content"], "可以开发票，下单时备注抬头。")
        updated = self.library.update_script(script["id"], {"enabled": False})
        self.assertFalse(updated["enabled"])
        with self.assertRaises(ValueError):
            self.library.add_intent({"name": "发票咨询"})
        # 合并导入：同名意图合并关键词，不重复话术
        incoming = {"intents": [{"name": "价格咨询", "keywords": ["最低价"], "scripts": [
            {"content": "今天直播间下单有专属价，具体的规格和到手价可以点一下下方小黄车，看到的就是实时价格。"},
            {"content": "导入的新话术", "note": "导入"},
        ]}]}
        merged = self.library.import_library(incoming, "merge")
        price = next(i for i in merged["intents"] if i["name"] == "价格咨询")
        self.assertIn("最低价", price["keywords"])
        self.assertTrue(any(s["content"] == "导入的新话术" for s in price["scripts"]))
        self.assertEqual(sum(1 for s in price["scripts"] if s["content"].startswith("今天直播间下单")), 1)
        with self.assertRaises(ValueError):
            normalize_library({"intents": [{"name": "A"}, {"name": "A"}]})
        self.library.delete_script(script["id"])
        self.library.delete_intent(intent["id"])
        self.assertEqual(len(self.library.get()["intents"]), 6)

    def test_public_settings_masks_key(self):
        out = public_settings({"ai": {"api_key": "sk-1234567890abcdef"}})
        self.assertNotIn("api_key", out["ai"])
        self.assertTrue(out["ai"]["has_api_key"])
        self.assertEqual(out["ai"]["key_hint"], "cdef")

    def test_ai_analyze_with_mocked_model(self):
        settings = self.settings.get()
        settings["ai"]["api_key"] = "sk-test-1234567890"
        library = self.library.get()
        reply_json = json.dumps({
            "intent": "价格咨询", "confidence": 0.88,
            "script_id": "script-price-1", "reply": "今天下单更划算，点下方小黄车看实时价。",
        }, ensure_ascii=False)
        with mock.patch.object(ai_engine, "call_chat", return_value=reply_json):
            out = ai_analyze("多少钱", "小明", settings, library)
        self.assertEqual(out["intent"], "价格咨询")
        self.assertEqual(out["script_id"], "script-price-1")
        self.assertFalse(out["fallback"])
        self.assertIn("小黄车", out["reply"])

        # 模型选了不存在的话术 → 强制兜底，不采用模型自由发挥的回复
        bad = json.dumps({"intent": "价格咨询", "script_id": "script-missing", "reply": "随便编的价格"}, ensure_ascii=False)
        with mock.patch.object(ai_engine, "call_chat", return_value=bad):
            out = ai_analyze("多少钱", "小明", settings, library)
        self.assertTrue(out["fallback"])
        self.assertEqual(out["reply"], FALLBACK_TEXT)

        # 模型返回非 JSON → 抛出 AIError，由上层降级
        with mock.patch.object(ai_engine, "call_chat", return_value="我觉得应该这样回复"):
            with self.assertRaises(AIError):
                ai_analyze("多少钱", "小明", settings, library)

    def test_pipeline_ai_cache_and_degrade(self):
        self.settings.update({"ai": {"api_key": "sk-test-1234567890"}})
        pipeline = Pipeline(self.settings, self.library, self.records)
        reply_json = json.dumps({
            "intent": "价格咨询", "confidence": 0.9,
            "script_id": "script-price-1", "reply": "AI 改写回复",
        }, ensure_ascii=False)
        with mock.patch.object(ai_engine, "call_chat", return_value=reply_json) as fake:
            first = pipeline.process("观众甲", "这个多少钱")
            second = pipeline.process("观众甲", "这个多少钱")
        self.assertEqual(first["source"], "ai")
        self.assertEqual(first["reply"], "AI 改写回复")
        self.assertEqual(second["source"], "cache")
        self.assertEqual(fake.call_count, 1)

        with mock.patch.object(ai_engine, "call_chat", side_effect=AIError("AI 服务暂时不可用（502）")):
            third = pipeline.process("观众乙", "什么时候发货")
        self.assertEqual(third["source"], "local")
        self.assertEqual(third["intent"], "发货物流")
        self.assertIn("502", third["ai_error"])
        self.assertTrue(pipeline.ai_status()["last_ai_error"])
        pipeline.invalidate_cache()
        self.assertEqual(pipeline.ai_status()["last_ai_error"], "")

    def test_pipeline_filter_and_force(self):
        pipeline = Pipeline(self.settings, self.library, self.records)
        filtered = pipeline.process("路人", "666")
        self.assertTrue(filtered["filtered"])
        self.assertEqual(filtered["source"], "filter")
        filtered2 = pipeline.process("管理员", "这个多少钱")
        self.assertEqual(filtered2["filter_reason"], "忽略的用户")
        forced = pipeline.process("管理员", "这个多少钱", force=True)
        self.assertFalse(forced["filtered"])
        self.assertEqual(forced["intent"], "价格咨询")
        self.assertEqual(forced["source"], "local")
        stats = self.records.stats()
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["filtered"], 2)

    def test_records_incremental_and_export(self):
        pipeline = Pipeline(self.settings, self.library, self.records)
        r1 = pipeline.process("甲", "这个多少钱")
        r2 = pipeline.process("乙", "什么时候发货")
        self.assertEqual(len(self.records.since(r1["seq"])), 1)
        self.assertEqual(self.records.since(r2["seq"]), [])
        csv_text = self.records.export_csv()
        self.assertTrue(csv_text.startswith("\ufeff"))
        self.assertIn("甲", csv_text)
        jsonl = self.records.export_jsonl()
        self.assertEqual(len([ln for ln in jsonl.splitlines() if ln.strip()]), 2)
        self.records.clear()
        self.assertEqual(self.records.stats()["total"], 0)


class SignerAndCollectorTests(unittest.TestCase):
    def test_make_sign(self):
        first = make_sign("live_id=1,aid=6383")
        second = make_sign("live_id=1,aid=6383")
        self.assertIsInstance(first, str)
        self.assertGreater(len(first), 10)
        self.assertIsInstance(second, str)
        self.assertNotEqual(first, "")

    def test_parse_room_input(self):
        self.assertEqual(parse_room_input("https://live.douyin.com/123456789"), "123456789")
        self.assertEqual(parse_room_input("123456789"), "123456789")
        self.assertEqual(parse_room_input(" https://live.douyin.com/abc_123?x=1 "), "abc_123")
        with self.assertRaises(ValueError):
            parse_room_input("")
        with self.assertRaises(ValueError):
            parse_room_input("不是直播间地址")


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.client = cls.app.test_client()
        cls.ext = cls.app.extensions["livedanmu"]

    def setUp(self):
        # 每个用例从前面的状态里恢复默认
        self.ext["library"].reset_default()
        self.ext["records"].clear()
        settings = self.ext["settings"]
        settings.update({
            "ai": {"enabled": True, "api_key": "", "base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat"},
            "hook": {"enabled": True, "token": ""},
            "reply": {"fallback": FALLBACK_TEXT, "mention_user": False},
        })
        self.ext["pipeline"].invalidate_cache()

    def test_health_and_index(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertEqual(body["name"], "LiveDanmuAI")
        self.assertEqual(body["version"], "1.0.1")
        self.assertEqual(body["ai_mode"], "local")
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/favicon.ico").status_code, 200)

    def test_settings_api_key_roundtrip(self):
        r = self.client.put("/api/settings", json={"ai": {"api_key": "sk-roundtrip-1234567890"}})
        data = r.get_json()["data"]
        self.assertTrue(data["ai"]["has_api_key"])
        self.assertNotIn("api_key", data["ai"])
        r = self.client.get("/api/settings")
        self.assertNotIn("api_key", r.get_json()["data"]["ai"])
        self.assertEqual(self.ext["settings"].get()["ai"]["api_key"], "sk-roundtrip-1234567890")
        r = self.client.put("/api/settings", json={"ai": {"clear_key": True}})
        self.assertFalse(r.get_json()["data"]["ai"]["has_api_key"])
        r = self.client.put("/api/settings", json={"ai": {"base_url": "not-a-url"}})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.get_json()["ok"])

    def test_library_endpoints(self):
        r = self.client.get("/api/library")
        self.assertEqual(len(r.get_json()["data"]["intents"]), 6)
        r = self.client.post("/api/library/intents", json={"name": "测试意图", "keywords": ["测试"]})
        self.assertEqual(r.status_code, 200)
        new_id = r.get_json()["data"]["intents"][-1]["id"]
        r = self.client.post(f"/api/library/intents/{new_id}/scripts", json={"content": "测试话术内容"})
        script_id = r.get_json()["data"]["intents"][-1]["scripts"][0]["id"]
        r = self.client.put(f"/api/library/scripts/{script_id}", json={"content": "修改后的话术"})
        self.assertEqual(r.get_json()["data"]["intents"][-1]["scripts"][0]["content"], "修改后的话术")
        r = self.client.get("/api/library/export")
        self.assertEqual(r.status_code, 200)
        exported = json.loads(r.get_data(as_text=True))
        self.assertTrue(any(i["name"] == "测试意图" for i in exported["intents"]))
        r = self.client.post("/api/library/import", json={"data": {"intents": [{"name": "新导入", "scripts": [{"content": "导入话术"}]}]}})
        self.assertTrue(any(i["name"] == "新导入" for i in r.get_json()["data"]["intents"]))
        r = self.client.delete(f"/api/library/scripts/{script_id}")
        self.assertEqual(r.status_code, 200)
        r = self.client.delete(f"/api/library/intents/{new_id}")
        self.assertEqual(r.status_code, 200)
        r = self.client.delete("/api/library/intents/not-exist")
        self.assertEqual(r.status_code, 400)

    def test_simulate_and_records_endpoints(self):
        r = self.client.post("/api/simulate/message", json={"user": "张三", "content": "这个多少钱"})
        self.assertEqual(r.status_code, 200)
        rec = r.get_json()["data"]
        self.assertEqual(rec["intent"], "价格咨询")
        self.assertEqual(rec["source"], "local")
        self.assertFalse(rec["fallback"])
        r = self.client.post("/api/simulate/message", json={"user": "张三", "content": "666"})
        self.assertTrue(r.get_json()["data"]["filtered"])
        r = self.client.post("/api/simulate/message", json={"content": ""})
        self.assertEqual(r.status_code, 400)
        r = self.client.get("/api/records?include_filtered=0")
        body = r.get_json()
        self.assertEqual(len(body["data"]), 1)
        self.assertEqual(body["stats"]["total"], 1)
        self.assertEqual(body["stats"]["filtered"], 1)
        seq = body["data"][0]["seq"]
        r = self.client.get(f"/api/records?since_seq={seq - 1}")
        self.assertTrue(r.get_json()["incremental"])
        self.assertEqual(self.client.get("/api/records/export?format=csv").status_code, 200)
        self.assertEqual(self.client.get("/api/records/export?format=jsonl").status_code, 200)
        self.assertEqual(self.client.post("/api/records/clear").status_code, 200)
        self.assertEqual(self.ext["records"].stats()["total"], 0)

    def test_mention_and_fallback_settings(self):
        self.client.put("/api/settings", json={"reply": {"mention_user": True, "fallback": "稍后回复您"}})
        rec = self.client.post("/api/simulate/message", json={"user": "李四", "content": "这个多少钱"}).get_json()["data"]
        self.assertTrue(rec["reply"].startswith("@李四 "))
        rec2 = self.client.post("/api/simulate/message", json={"user": "李四", "content": "可以开发票吗"}).get_json()["data"]
        self.assertEqual(rec2["reply"], "稍后回复您")

    def test_hook_token_and_cors(self):
        self.assertEqual(self.client.post("/api/hook/message", json={"content": "多少钱"}).status_code, 200)
        self.client.put("/api/settings", json={"hook": {"token": "secret-token"}})
        r = self.client.post("/api/hook/message", json={"content": "多少钱"})
        self.assertEqual(r.status_code, 401)
        r = self.client.post("/api/hook/message", json={"content": "多少钱"}, headers={"X-Danmu-Token": "secret-token"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("Access-Control-Allow-Origin"), "*")
        r = self.client.post("/api/hook/message", json={"content": "多少钱"}, headers={"Authorization": "Bearer secret-token"})
        self.assertEqual(r.status_code, 200)
        self.client.put("/api/settings", json={"hook": {"enabled": False}})
        r = self.client.post("/api/hook/message", json={"content": "多少钱"}, headers={"X-Danmu-Token": "secret-token"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client.open("/api/hook/message", method="OPTIONS").status_code, 204)
        # 字段别名与强制绕过过滤
        self.client.put("/api/settings", json={"hook": {"enabled": True}})
        r = self.client.post("/api/hook/message", json={"nickname": "王五", "message": "666", "force": True}, headers={"X-Danmu-Token": "secret-token"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["data"]["via"], "hook")

    def test_collector_validation(self):
        r = self.client.post("/api/collector/start", json={"room": ""})
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/collector/start", json={"room": "bad room"})
        self.assertEqual(r.status_code, 400)
        r = self.client.get("/api/collector/status")
        self.assertFalse(r.get_json()["data"]["running"])

    def test_ai_test_requires_key(self):
        r = self.client.post("/api/ai/test", json={})
        self.assertEqual(r.status_code, 400)
        self.assertIn("API Key", r.get_json()["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
