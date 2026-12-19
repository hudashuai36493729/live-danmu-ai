# -*- coding: utf-8 -*-
"""浏览器端到端检查：先启动服务，再运行 python tests/e2e_browser.py（需要本机 Edge 与 playwright）"""
import json
import os
import sys
import time

import requests
from playwright.sync_api import sync_playwright

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8765")
SHOT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "screenshots")
os.makedirs(SHOT_DIR, exist_ok=True)

problems = []


def check(condition, message):
    if condition:
        print("  ok  " + message)
    else:
        print("  FAIL " + message)
        problems.append(message)


def main():
    requests.post(BASE + "/api/library/reset", timeout=5)
    requests.post(BASE + "/api/records/clear", timeout=5)
    requests.post(BASE + "/api/collector/stop", timeout=5)
    requests.put(BASE + "/api/settings", json={
        "ai": {"clear_key": True, "enabled": True},
        "hook": {"enabled": True, "token": ""},
        "reply": {"fallback": "后台部门询问之后再做回复", "mention_user": False},
    }, timeout=5)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 950}, locale="zh-CN")
        page = context.new_page()
        console_errors = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: console_errors.append("pageerror: " + str(e)))

        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_timeout(600)
        print("[theme]")
        check(page.evaluate("document.documentElement.dataset.theme") == "light", "默认白色主题")
        check(page.locator("#theme-label").inner_text() == "黑色", "白色主题下按钮显示“黑色”")
        check(page.locator("#theme-toggle").is_visible(), "主题切换按钮可见")
        check(page.locator("#version-pill").inner_text() == "v1.0.1", "版本号显示 v1.0.1")
        page.locator("#theme-toggle").click()
        page.wait_for_timeout(400)
        check(page.evaluate("document.documentElement.dataset.theme") == "dark", "可切换到黑色主题")
        check(page.locator("#theme-label").inner_text() == "白色", "黑色主题下按钮显示“白色”")
        check(page.evaluate("localStorage.getItem('live-danmu-theme')") == "dark", "主题选择写入本地")
        check(page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()") == "#0b0b0c",
              "黑色主题变量生效")
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(500)
        check(page.evaluate("document.documentElement.dataset.theme") == "dark"
              and page.locator("#theme-label").inner_text() == "白色", "刷新后保持黑色主题")
        page.locator("#theme-toggle").click()
        page.wait_for_timeout(300)
        check(page.evaluate("document.documentElement.dataset.theme") == "light", "可切回白色主题")
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(600)
        check(page.evaluate("document.documentElement.dataset.theme") == "light"
              and page.locator("#theme-label").inner_text() == "黑色", "刷新后保持白色主题")

        print("[dashboard]")
        check(page.title() == "直播弹幕智能采集回复系统", "页面标题正确")
        check(page.locator(".feed-empty").count() == 1, "空状态可见")
        check("本地规则模式" in page.locator("#ai-pill").inner_text(), "未配置 Key 时显示本地规则模式")
        page.screenshot(path=os.path.join(SHOT_DIR, "dashboard-empty.png"))

        # 空状态示例 chip 直接发送
        page.locator(".example-chip").first.click()
        page.wait_for_selector("#feed .feed-item", timeout=8000)
        page.wait_for_timeout(500)
        check(page.locator(".feed-item").count() >= 1, "空状态示例按钮可点击发送")
        check("价格咨询" in page.locator("#feed .feed-item").first.inner_text(), "示例按钮发送后命中意图")

        # 播放整套示例
        page.locator("#btn-sim-play").click()
        page.wait_for_function(
            "() => document.querySelectorAll('.feed-item').length >= 9 && document.querySelector('#btn-sim-play').textContent === '播放示例'",
            timeout=30000,
        )
        page.wait_for_timeout(600)
        check(page.locator(".feed-item").count() >= 9, "示例弹幕全部进入弹幕流")
        feed_text = page.locator("#feed").inner_text()
        check("这个多少钱" in feed_text and "价格咨询" in feed_text, "价格咨询意图命中")
        check("后台部门询问之后再做回复" in feed_text, "话术库未命中时使用兜底回复")
        check("已跳过" in feed_text and "666" in feed_text, "短弹幕被过滤并展示")
        page.wait_for_function("() => Number(document.querySelector('#stat-today').textContent) >= 8", timeout=6000)
        check(int(page.locator("#stat-today").inner_text()) >= 8, "今日处理数量更新")
        check(int(page.locator("#stat-fallback").inner_text()) >= 1, "兜底计数更新")
        check(page.locator("#intent-bars .bar-row").count() >= 3, "意图分布渲染")

        # 手动发送
        page.fill("#sim-user", "测试观众")
        page.fill("#sim-content", "这个多少钱，有优惠吗")
        page.locator("#btn-sim-send").click()
        page.wait_for_function(
            "() => document.querySelector('#feed .feed-user') && document.querySelector('#feed .feed-user').textContent === '测试观众' && document.querySelector('#feed .feed-text').textContent === '这个多少钱，有优惠吗'",
            timeout=10000,
        )
        first_item = page.locator("#feed .feed-item").first.inner_text()
        check("测试观众" in first_item and "价格咨询" in first_item, "手动发送弹幕并命中意图")
        check(page.locator("#sim-content").input_value() == "", "发送后输入框清空")

        # 关闭过滤显示
        page.eval_on_selector("#feed-show-filtered", "el => el.click()")
        page.wait_for_timeout(300)
        check("已跳过" not in page.locator("#feed").inner_text(), "关闭“显示已过滤”后过滤弹幕隐藏")
        page.eval_on_selector("#feed-show-filtered", "el => el.click()")
        page.wait_for_timeout(300)
        check("已跳过" in page.locator("#feed").inner_text(), "重新打开“显示已过滤”后恢复显示")

        page.wait_for_timeout(500)
        page.screenshot(path=os.path.join(SHOT_DIR, "dashboard.png"))

        # ------------------------------------------------------------
        print("[library]")
        page.locator('.nav__item[data-page="library"]').click()
        page.wait_for_selector("#page-library.is-active")
        check(page.locator(".intent-item").count() == 6, "默认话术库 6 个意图")
        check(page.locator(".script-card").count() >= 1, "默认话术渲染")
        check("6 个意图 · 13 条话术" in page.locator("#intent-count").inner_text(), "话术统计正确")

        # 搜索
        page.fill("#library-search", "发货")
        page.wait_for_timeout(300)
        check(page.locator(".intent-item").count() >= 1 and "发货" in page.locator("#intent-detail").inner_text(), "搜索定位到发货意图")
        page.fill("#library-search", "")
        page.wait_for_timeout(200)

        # 新增意图
        page.locator("#btn-new-intent").click()
        page.wait_for_selector("#modal-root.is-open")
        page.fill("#mi-name", "测试意图")
        page.fill("#mi-desc", "自动化测试创建的意图")
        page.fill("#mi-kw", "测试词，暗号")
        page.locator("#modal-submit").click()
        page.wait_for_function("() => !document.querySelector('#modal-root').classList.contains('is-open')", timeout=5000)
        page.wait_for_timeout(300)
        check(page.locator(".intent-item", has_text="测试意图").count() == 1, "新增意图成功")
        check("测试意图" in page.locator("#intent-detail").inner_text(), "新增后自动选中")

        # 新增话术
        page.locator('.intent-detail__actions [data-action="new-script"]').click()
        page.wait_for_selector("#modal-root.is-open")
        page.fill("#ms-content", "这是一条测试话术，先检查流程。")
        page.fill("#ms-note", "测试备注")
        page.locator("#modal-submit").click()
        page.wait_for_function("() => !document.querySelector('#modal-root').classList.contains('is-open')", timeout=5000)
        page.wait_for_timeout(300)
        check(page.locator(".script-content", has_text="这是一条测试话术").count() == 1, "新增话术成功")

        # 停用话术
        page.eval_on_selector('.script-card input[data-action="toggle-script"]', "el => el.click()")
        page.wait_for_timeout(700)
        check(page.locator(".script-card.is-disabled").count() == 1, "话术可停用")

        # 编辑话术
        page.locator('.script-card [data-action="edit-script"]').first.click()
        page.wait_for_selector("#modal-root.is-open")
        page.fill("#ms-content", "这是编辑后的测试话术。")
        page.locator("#modal-submit").click()
        page.wait_for_function("() => !document.querySelector('#modal-root').classList.contains('is-open')", timeout=5000)
        page.wait_for_timeout(400)
        check(page.locator(".script-content", has_text="这是编辑后的测试话术").count() == 1, "话术编辑成功")

        # 删除话术
        page.locator('.script-card [data-action="delete-script"]').first.click()
        page.wait_for_selector("#modal-root.is-open")
        page.locator("#modal-submit").click()
        page.wait_for_function("() => !document.querySelector('#modal-root').classList.contains('is-open')", timeout=5000)
        page.wait_for_timeout(400)
        check(page.locator(".script-content", has_text="这是编辑后的测试话术").count() == 0, "话术删除成功")

        # 删除意图
        page.locator('.intent-detail__actions [data-action="delete-intent"]').click()
        page.wait_for_selector("#modal-root.is-open")
        page.locator("#modal-submit").click()
        page.wait_for_function("() => !document.querySelector('#modal-root').classList.contains('is-open')", timeout=5000)
        page.wait_for_timeout(400)
        check(page.locator(".intent-item", has_text="测试意图").count() == 0, "意图删除成功")
        page.screenshot(path=os.path.join(SHOT_DIR, "library.png"))

        # ------------------------------------------------------------
        print("[ai settings]")
        page.locator('.nav__item[data-page="ai"]').click()
        page.wait_for_selector("#page-ai.is-active")
        check(page.locator("#s-fallback").input_value() == "后台部门询问之后再做回复", "默认兜底回复正确")
        page.fill("#s-fallback", "稍等一下，我确认好再回你。")
        page.locator("#btn-ai-save").click()
        page.wait_for_timeout(900)
        settings = requests.get(BASE + "/api/settings", timeout=5).json()["data"]
        check(settings["reply"]["fallback"] == "稍等一下，我确认好再回你。", "兜底回复保存成功")
        page.fill("#s-fallback", "后台部门询问之后再做回复")
        page.locator("#btn-ai-save").click()
        page.wait_for_timeout(700)
        settings = requests.get(BASE + "/api/settings", timeout=5).json()["data"]
        check(settings["reply"]["fallback"] == "后台部门询问之后再做回复", "兜底回复已恢复")
        page.locator("#btn-toggle-key").click()
        check(page.locator("#s-ai-key").get_attribute("type") == "text", "Key 输入框可切换显示")
        page.locator("#btn-toggle-key").click()
        page.screenshot(path=os.path.join(SHOT_DIR, "ai.png"))

        # ------------------------------------------------------------
        print("[hook]")
        page.locator('.nav__item[data-page="hook"]').click()
        page.wait_for_selector("#page-hook.is-active")
        page.locator("#btn-gen-token").click()
        token = page.locator("#s-hook-token").input_value()
        check(token.startswith("dm_") and len(token) > 20, "生成访问令牌")
        page.locator("#btn-hook-save").click()
        page.wait_for_timeout(800)
        hook_cfg = requests.get(BASE + "/api/settings", timeout=5).json()["data"]["hook"]
        check(hook_cfg["token"] == token and hook_cfg["enabled"] is True, "接口令牌已保存")

        # 未带令牌 401
        r = requests.post(BASE + "/api/hook/message", json={"user": "外部工具", "content": "什么时候发货"}, timeout=5)
        check(r.status_code == 401, "未带令牌返回 401")
        # 带令牌
        r = requests.post(BASE + "/api/hook/message", headers={"X-Danmu-Token": token}, json={"user": "无人直播", "content": "什么时候发货"}, timeout=5)
        body = r.json()
        check(r.status_code == 200 and body.get("ok") and body["data"]["intent"] == "发货物流", "带令牌调用接口成功")
        check(bool(body["data"].get("reply")), "接口返回回复内容")

        # 页面内调试发送
        page.fill("#hook-user", "接口测试")
        page.fill("#hook-content", "今天有什么活动")
        page.locator("#btn-hook-send").click()
        page.wait_for_function("() => document.querySelector('#hook-result').textContent.includes('优惠活动')", timeout=8000)
        result_text = page.locator("#hook-result").inner_text()
        check('"ok": true' in result_text and "优惠活动" in result_text, "接口调试面板返回结果")
        page.locator('#code-tabs button[data-tab="python"]').click()
        page.wait_for_timeout(200)
        check("requests.post" in page.locator("#code-sample").inner_text(), "接入代码切换为 Python")
        page.screenshot(path=os.path.join(SHOT_DIR, "hook.png"))

        # ------------------------------------------------------------
        print("[records]")
        page.locator('.nav__item[data-page="records"]').click()
        page.wait_for_selector("#page-records.is-active")
        page.wait_for_timeout(800)
        rows = page.locator("#records-body tr").count()
        check(rows >= 8, "回复记录页有数据")
        page.fill("#records-search", "发货")
        page.wait_for_timeout(300)
        searched = page.locator("#records-body").inner_text()
        check("发货" in searched and "这个多少钱" not in searched, "记录搜索生效")
        page.fill("#records-search", "")
        page.select_option("#records-source", "filter")
        page.wait_for_timeout(300)
        source_text = page.locator("#records-body").inner_text()
        check("已过滤" in source_text or "666" in source_text, "记录来源筛选生效")
        page.select_option("#records-source", "")
        page.wait_for_timeout(200)
        page.screenshot(path=os.path.join(SHOT_DIR, "records.png"))

        print("[dialogs and navigation]")
        page.locator('.nav__item[data-page="dashboard"]').click()
        page.wait_for_selector("#page-dashboard.is-active")
        page.wait_for_timeout(400)
        check(page.locator("#stat-today").inner_text() != "0", "返回控制台数据仍在")

        # 移动端视图
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(400)
        check(page.locator("#theme-toggle").is_visible(), "移动端主题切换按钮可见")
        check(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "移动端白色主题无横向溢出")
        page.screenshot(path=os.path.join(SHOT_DIR, "mobile.png"), full_page=False)
        page.locator("#theme-toggle").click()
        page.wait_for_timeout(400)
        check(page.evaluate("document.documentElement.dataset.theme") == "dark", "移动端可切换到黑色主题")
        check(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "移动端黑色主题无横向溢出")
        page.screenshot(path=os.path.join(SHOT_DIR, "mobile-dark.png"), full_page=False)
        page.locator("#theme-toggle").click()
        page.wait_for_timeout(300)
        page.set_viewport_size({"width": 1440, "height": 950})

        check(not console_errors, "浏览器控制台无报错" + ("：" + "; ".join(console_errors[:5]) if console_errors else ""))
        browser.close()

    print("")
    if problems:
        print("FAILED: %d problem(s)" % len(problems))
        for item in problems:
            print(" -", item)
        sys.exit(1)
    print("ALL UI CHECKS PASSED")


if __name__ == "__main__":
    main()
