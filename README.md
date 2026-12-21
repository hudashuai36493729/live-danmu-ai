# 直播弹幕智能采集回复系统

直播弹幕接入、意图判断、话术匹配、AI 改写，一条链路做完。Windows 安装版双击即用；也可以直接在浏览器里查看网页展示版，并试用在线弹幕演示（演示用本地关键词规则，不连接真实直播间）。

- 网页展示版：https://hudashuai36493729.github.io/live-danmu-ai/
- 下载安装包：https://github.com/hudashuai36493729/live-danmu-ai/releases/latest
- 作品集：https://hudashuai36493729.github.io/portfolio/

![直播弹幕智能采集回复系统展示页](docs/screenshots/showcase.png)

## 能做什么

- **采集直播弹幕**：输入 `https://live.douyin.com/房间号` 或数字房间号开始接收，断线自动重连，直播结束自动停止。
- **识别意图**：AI 一次调用同时返回意图、置信度、选中的话术编号和改写后的回复；没有 AI 时用本地关键词规则兜底。
- **话术库**：按意图分组，每条话术可以单独启用或停用。支持搜索、导入导出 JSON 和一键恢复默认。默认内置 6 个意图、13 条示例话术。
- **AI 回复**：兼容 OpenAI 对话接口格式的服务。默认 `https://api.deepseek.com/v1` 和 `deepseek-chat`，换服务只需要改 Base URL、模型名和 Key。AI 只能在话术库内容上改写，不会凭空编价格或承诺。
- **无人直播接口**：给无人直播软件和虚拟人留了一个 HTTP 入口。把弹幕 POST 过来，拿到回复拿回去播报即可。话术库没有对应内容时返回固定的兜底话术。
- **记录与统计**：每条弹幕的时间、观众、内容、意图、回复、来源和耗时都会入库，可以搜索、筛选、导出 CSV/JSONL。
- **黑白主题**：控制台默认白色，右上角可以切到黑色，选择会记在当前浏览器里。

控制台页面：控制台、话术库、AI 与主播、无人直播接口、回复记录。

![控制台](docs/screenshots/dashboard.png)

## 安装使用

1. 打开 [Releases](https://github.com/hudashuai36493729/live-danmu-ai/releases/latest)，下载 `LiveDanmuAI-Setup-1.0.1.exe`。
2. 双击安装。默认装到当前用户的程序目录，不需要管理员权限；桌面和开始菜单会生成快捷方式。
3. 启动后浏览器自动打开 `http://127.0.0.1:8765`，进入控制台。

安装包没有商业代码签名，第一次运行时 Windows 可能提示“未知发布者”，点“更多信息 → 仍要运行”。Releases 里同时提供免安装压缩包，解压后运行 `LiveDanmuAI.exe` 也能用。

采集功能只负责接收和生成回复，不会登录主播账号，也不会向直播间发送消息。

## 接入 AI 模型

打开 **AI 与主播** 页面，填三项：

| 字段 | 说明 |
| --- | --- |
| API Base URL | 兼容 OpenAI 格式的接口地址，默认 `https://api.deepseek.com/v1` |
| 模型名称 | 默认 `deepseek-chat` |
| API Key | 保存在本机 `settings.json`，页面和接口只返回后四位 |

保存前可以先点“测试连接”。不填 Key 也能用，此时走本地关键词规则：命中意图就取该意图下第一条启用的话术，没命中就走兜底。AI 请求失败时会自动回退到同一套本地规则，不会卡住直播间。

当前 AI 与主播页面还可以设置主播人设、回复风格、回复字数上限、兜底话术、过滤规则等。

## 接入无人直播

入口地址是 `POST http://127.0.0.1:8765/api/hook/message`。先在“无人直播接口”页面打开开关；如果设置了访问令牌，请求要带 `X-Danmu-Token: 你的令牌`（也接受 `Authorization: Bearer 你的令牌`）。

```bash
curl -X POST "http://127.0.0.1:8765/api/hook/message" \
  -H "Content-Type: application/json" \
  -H "X-Danmu-Token: 你的访问令牌" \
  -d "{\"user\":\"小鹿\",\"content\":\"这个多少钱，有优惠吗\"}"
```

字段：

| 字段 | 说明 |
| --- | --- |
| `user` | 观众昵称，可选，不传时显示为“观众” |
| `content` | 弹幕内容，必填 |
| `force` | 可选，传 `true` 跳过昵称、关键词和长度过滤 |
| `room_id` | 可选，房间标识，会随这条记录一起保存 |

成功时返回：

```json
{
  "ok": true,
  "data": {
    "time": "23:42:08",
    "user": "小鹿",
    "content": "这个多少钱，有优惠吗",
    "intent": "价格咨询",
    "confidence": 0.92,
    "matched": true,
    "fallback": false,
    "script_id": "price-1",
    "reply": "今天直播间下单有专属价，具体规格和到手价可以点下方小黄车看看。",
    "source": "ai",
    "latency_ms": 1620
  }
}
```

话术库没有匹配内容时，接口仍然返回 200，`matched` 为 `false`、`fallback` 为 `true`，`reply` 固定为设置里的兜底话术，默认是：

> 后台部门询问之后再做回复

接口关闭时返回 403，令牌不对返回 401，`content` 为空返回 400。接口开了跨域响应，浏览器里也可以直接调用。

## 话术库

话术按意图组织，每条话术有标题、正文、启用状态。AI 只能在启用的意图和话术里做选择；如果模型返回了不存在的话术编号，这条会按“未匹配”处理并走兜底，不会把模型自己编的内容发出去。

默认话术库包含：价格咨询、发货物流、产品咨询、优惠活动、售后问题、主播互动，共 13 条示例话术。可以直接在“话术库”页面修改，也可以导出 JSON 编辑后再导入。

## 过滤规则

默认会拦下这些弹幕，不进入回复流程：

- 长度少于 2 个字
- 纯数字
- 来自忽略昵称（默认 `管理员, 系统消息`）
- 包含忽略关键词（默认 `666, 哈哈哈, ..., ???`）

被过滤的弹幕仍会出现在记录里，标记为“已过滤”和原因。规则可以在“AI 与主播”页面调整；接无人直播接口时传 `force: true` 可以单独跳过。

## 数据保存在哪里

- 源码运行：项目目录下 `data/`
- 安装版：`%APPDATA%\LiveDanmuAI\data`
- 日志：`%APPDATA%\LiveDanmuAI\app.log`

`data/` 里有 `settings.json`（设置和 API Key）、`library.json`（话术库）、`records.jsonl`（回复记录）。卸载安装程序只移除应用文件，这个目录会保留。

## 从源码运行

需要 Python 3.10+，Windows 10/11。

```bash
git clone https://github.com/hudashuai36493729/live-danmu-ai.git
cd live-danmu-ai
pip install -r requirements.txt
python -m app --port 8765
```

启动后会自动打开浏览器。加 `--no-browser` 可以只起服务；加 `--port` 可以换端口。

## 构建 Windows 包

```bash
pip install pyinstaller
python tools/build_all.py
```

产物在 `dist/`：

- `LiveDanmuAI.exe`：单文件免安装程序
- `LiveDanmuAI-1.0.1-portable.zip`：免安装压缩包
- `LiveDanmuAI-Setup-1.0.1.exe`：安装程序（需要 Inno Setup 6.3+，找不到 ISCC 时只构建免安装版可用 `--portable`）

安装包自带 Python 运行环境和签名脚本，目标电脑不需要装 Python 或 Node.js。

## 测试

```bash
python -W ignore -m unittest discover -s tests -p "test_*.py"
```

测试覆盖话术库读写、AI 返回校验与兜底、过滤规则、接口鉴权、记录导出等。浏览器端到端测试需要先启动服务，再运行：

```bash
pip install playwright
python tests/e2e_browser.py        # 默认连 http://127.0.0.1:8765，需要本机有 Edge
python tests/check_showcase.py     # 展示页检查，需要先起静态服务 8780
```

AI 联调脚本 `tests/live_ai_check.py` 会对正在运行的服务做一次真实模型调用，需要环境变量 `DEEPSEEK_TEST_KEY`。

## 目录结构

```
app/                 后端与网页控制台
  ai_engine.py       AI 调用、本地意图规则、提示词
  pipeline.py        过滤 → 意图 → 话术 → 回复的流水线
  douyin_live.py     直播弹幕采集、断线重连
  signer.py          QuickJS 执行签名脚本
  web.py             HTTP 接口与页面
  store.py           设置、话术库、记录存储
  web_ui/            控制台前端
  assets/            签名脚本
docs/                网页展示版（GitHub Pages 发布目录）
tools/               图标、打包与安装脚本
tests/               单元测试、端到端测试、联调脚本
```
