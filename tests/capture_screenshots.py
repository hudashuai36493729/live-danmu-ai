# -*- coding: utf-8 -*-
"""生成展示用截图：先启动服务，再运行 python tests/capture_screenshots.py。"""
import os

import requests
from playwright.sync_api import sync_playwright

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8765")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOT_DIR = os.path.join(ROOT, "docs", "screenshots")
os.makedirs(SHOT_DIR, exist_ok=True)

SAMPLES = [
    ("小鹿", "这个多少钱，有优惠吗"),
    ("阿泽", "什么时候发货，发什么快递"),
    ("晴天", "收到货不合适可以退吗"),
    ("木子", "今天有什么活动"),
    ("路人甲", "666"),
    ("老周", "主播今晚上吃什么"),
    ("Mia", "这个材质怎么样，适合送人吗"),
    ("小宇", "关注了，主播讲得挺实在"),
]


def main():
    # 整理成一套干净的演示数据
    requests.post(BASE + "/api/library/reset", timeout=10)
    requests.post(BASE + "/api/records/clear", timeout=10)
    requests.put(BASE + "/api/settings", json={
        "ai": {"clear_key": True, "enabled": True},
        "host": {
            "name": "小满",
            "live_type": "电商带货",
            "intro": "抖音直播间，认真分享好物和实在建议。",
            "persona": "热情、实在，说话像朋友聊天，不夸张、不催促。",
            "reply_style": "口语化，简短，一两句话，像直播间里随口回复。",
            "max_reply_length": 80,
        },
        "reply": {"fallback": "后台部门询问之后再做回复", "mention_user": False},
        "filter": {"min_length": 2, "ignore_users": ["管理员", "系统消息"], "ignore_keywords": ["666", "哈哈哈", "...", "???"]},
        "hook": {"enabled": True, "token": "dm_live_danmu_demo_token"},
    }, timeout=10).raise_for_status()
    for user, content in SAMPLES:
        requests.post(BASE + "/api/simulate/message", json={"user": user, "content": content}, timeout=20).raise_for_status()

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN", device_scale_factor=1)
        page = context.new_page()
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_timeout(900)
        page.screenshot(path=os.path.join(SHOT_DIR, "dashboard.png"))

        page.locator('[data-page="library"]').first.click()
        page.wait_for_timeout(700)
        page.screenshot(path=os.path.join(SHOT_DIR, "library.png"))

        page.locator('[data-page="ai"]').first.click()
        page.wait_for_timeout(700)
        page.screenshot(path=os.path.join(SHOT_DIR, "ai.png"))

        page.locator('[data-page="hook"]').first.click()
        page.wait_for_timeout(1500)
        page.screenshot(path=os.path.join(SHOT_DIR, "hook.png"))

        page.locator('[data-page="records"]').first.click()
        page.wait_for_timeout(700)
        page.screenshot(path=os.path.join(SHOT_DIR, "records.png"))

        # 移动端
        mobile = browser.new_context(viewport={"width": 390, "height": 844}, locale="zh-CN", device_scale_factor=1)
        m = mobile.new_page()
        m.goto(BASE + "/", wait_until="networkidle")
        m.wait_for_timeout(900)
        m.screenshot(path=os.path.join(SHOT_DIR, "mobile.png"))
        browser.close()
    print("screenshots saved to", SHOT_DIR)


if __name__ == "__main__":
    main()
