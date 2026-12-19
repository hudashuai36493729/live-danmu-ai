# -*- coding: utf-8 -*-
"""检查 docs 展示页：资源加载、在线演示、响应式布局，并输出展示页截图。

用法：先运行 `python -m http.server 8780 --bind 127.0.0.1 --directory docs`，再执行本脚本。
"""
import os
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get("SHOWCASE_URL", "http://127.0.0.1:8780/")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOT_DIR = os.path.join(ROOT, "docs", "screenshots")
CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append((name, bool(ok), detail))
    print(("PASS  " if ok else "FAIL  ") + name + ((" | " + detail) if detail and not ok else ""))


def main():
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 950})
        page.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        page.on("requestfailed", lambda r: errors.append("requestfailed: " + r.url))
        resp = page.goto(BASE, wait_until="networkidle")
        check("页面访问成功", resp and resp.status == 200)
        check("标题正确", "直播弹幕智能采集回复系统" in page.title(), page.title())
        check("默认白色主题", page.evaluate("document.documentElement.dataset.theme") == "light"
              and page.locator("#theme-label").inner_text() == "黑色",
              str([page.evaluate("document.documentElement.dataset.theme"), page.locator("#theme-label").inner_text()]))
        check("主题切换按钮可见", page.locator("#theme-toggle").is_visible())

        def scroll_all():
            page.evaluate("""async () => {
                document.documentElement.style.scrollBehavior = 'auto';
                const step = window.innerHeight * 0.8;
                for (let y = 0; y < document.body.scrollHeight; y += step) {
                    window.scrollTo(0, y);
                    await new Promise(r => setTimeout(r, 120));
                }
                window.scrollTo(0, 0);
            }""")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(500)
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(200)

        # 懒加载图片需要滚动到可见位置才会请求
        scroll_all()
        images = page.eval_on_selector_all("img", "els => els.map(i => [i.getAttribute('src'), i.complete && i.naturalWidth > 0])")
        check("截图全部加载", len(images) >= 6 and all(ok for _, ok in images), str(images))
        check("没有横向溢出", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))

        page.screenshot(path=os.path.join(SHOT_DIR, "showcase.png"))

        # 黑色主题与本地记忆
        page.locator("#theme-toggle").click()
        page.wait_for_timeout(500)
        check("可切换到黑色主题", page.evaluate("document.documentElement.dataset.theme") == "dark"
              and page.locator("#theme-label").inner_text() == "白色",
              str([page.evaluate("document.documentElement.dataset.theme"), page.locator("#theme-label").inner_text()]))
        check("主题选择写入本地", page.evaluate("localStorage.getItem('live-danmu-theme')") == "dark")
        bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
        check("黑色主题背景生效", bg == "rgb(11, 11, 12)", bg)
        page.wait_for_function("() => { const i = document.querySelector('.hero img'); return i && i.getAttribute('src').indexOf('dashboard-dark.png') !== -1 && i.complete && i.naturalWidth > 0; }", timeout=8000)
        check("黑色主题切换截图", "dashboard-dark.png" in page.locator(".hero img").get_attribute("src"))
        scroll_all()
        dark_images = page.eval_on_selector_all("img", "els => els.map(i => [i.getAttribute('src'), i.complete && i.naturalWidth > 0])")
        check("黑色主题截图全部加载", len(dark_images) >= 6 and all(ok for _, ok in dark_images), str(dark_images))
        check("黑色主题无横向溢出", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
        page.screenshot(path=os.path.join(SHOT_DIR, "showcase-dark.png"))

        page.reload(wait_until="networkidle")
        page.wait_for_timeout(500)
        check("刷新后保持黑色主题", page.evaluate("document.documentElement.dataset.theme") == "dark"
              and page.locator("#theme-label").inner_text() == "白色")
        page.locator("#theme-toggle").click()
        page.wait_for_timeout(300)
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(500)
        check("刷新后保持白色主题", page.evaluate("document.documentElement.dataset.theme") == "light"
              and page.locator("#theme-label").inner_text() == "黑色")

        # 在线演示：命中
        page.click('.demo-chip[data-text="这个多少钱，有优惠吗"]')
        page.wait_for_timeout(200)
        item = page.locator(".feed-item").first
        check("演示命中价格咨询", "价格咨询" in item.inner_text() and "本地规则" in item.inner_text(), item.inner_text())
        check("演示隐藏空状态", page.locator("#demo-empty").count() == 0)

        # 兜底
        page.fill("#demo-input", "可以开发票吗")
        page.click("#demo-form button[type=submit]")
        page.wait_for_timeout(200)
        item = page.locator(".feed-item").first
        check("演示未匹配走兜底", "后台部门询问之后再做回复" in item.inner_text() and "未匹配" in item.inner_text(), item.inner_text())

        # 过滤
        page.fill("#demo-input", "666")
        page.click("#demo-form button[type=submit]")
        page.wait_for_timeout(200)
        item = page.locator(".feed-item").first
        check("演示过滤纯数字", "已过滤" in item.inner_text() and "纯数字" in item.inner_text(), item.inner_text())

        # 指定观众昵称
        page.fill("#demo-user", "阿泽")
        page.fill("#demo-input", "什么时候发货")
        page.press("#demo-input", "Enter")
        page.wait_for_timeout(200)
        item = page.locator(".feed-item").first
        check("演示发货意图与昵称", "发货物流" in item.inner_text() and "阿泽" in item.inner_text(), item.inner_text())

        # 演示最多保留 6 条
        for text in ["颜色有哪些", "今天有什么活动", "点赞", "在吗", "退款怎么弄", "主播好"]:
            page.fill("#demo-input", text)
            page.press("#demo-input", "Enter")
            page.wait_for_timeout(60)
        check("演示最多保留 6 条", page.locator(".feed-item").count() == 6, str(page.locator(".feed-item").count()))

        # 锚点与 FAQ
        page.click('.site-nav a[href="#download"]')
        page.wait_for_timeout(500)
        check("下载区存在", page.locator("#download").is_visible())
        page.locator("#faq details").first.locator("summary").click()
        check("FAQ 可展开", page.locator("#faq details").first.get_attribute("open") is not None)

        # 移动端
        mobile = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=1)
        mobile.on("console", lambda m: errors.append("mobile console: " + m.text) if m.type == "error" else None)
        mobile.on("pageerror", lambda e: errors.append("mobile pageerror: " + str(e)))
        mobile.goto(BASE, wait_until="networkidle")
        check("移动端默认白色", mobile.evaluate("document.documentElement.dataset.theme") == "light"
              and mobile.locator("#theme-label").inner_text() == "黑色")
        check("移动端主题按钮可见", mobile.locator("#theme-toggle").is_visible())
        check("移动端无横向溢出", mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"),
              str(mobile.evaluate("[window.innerWidth, document.documentElement.scrollWidth]")))
        mobile.screenshot(path=os.path.join(SHOT_DIR, "showcase-mobile.png"))
        mobile.locator("#theme-toggle").click()
        mobile.wait_for_timeout(500)
        check("移动端可切换黑色", mobile.evaluate("document.documentElement.dataset.theme") == "dark"
              and mobile.locator("#theme-label").inner_text() == "白色")
        check("移动端黑色无横向溢出", mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"),
              str(mobile.evaluate("[window.innerWidth, document.documentElement.scrollWidth]")))
        mobile.screenshot(path=os.path.join(SHOT_DIR, "showcase-mobile-dark.png"))

        check("没有脚本或资源错误", not errors, "; ".join(errors))
        browser.close()

    failed = [c for c in CHECKS if not c[1]]
    print("\n%d 项检查，%d 项通过，%d 项失败" % (len(CHECKS), len(CHECKS) - len(failed), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
