from __future__ import annotations

import json
import re
import time

import requests

from .store import FALLBACK_TEXT


class AIError(Exception):
    pass


def _endpoint(base_url: str) -> str:
    url = base_url.rstrip("/")
    if url.endswith("/chat/completions"):
        return url
    return url + "/chat/completions"


def _error_detail(response) -> str:
    try:
        data = response.json()
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict):
                return str(err.get("message") or err.get("code") or "")[:160]
            if err:
                return str(err)[:160]
            return str(data.get("message") or "")[:160]
    except Exception:
        pass
    try:
        return response.text[:160].replace("\n", " ")
    except Exception:
        return ""


def call_chat(ai: dict, messages: list[dict], *, temperature: float | None = None,
              max_tokens: int | None = None, timeout: int | None = None) -> str:
    """调用 OpenAI 兼容的对话接口，返回助手文本。"""
    key = str(ai.get("api_key") or "").strip()
    if not key:
        raise AIError("尚未配置 API Key")
    endpoint = _endpoint(str(ai.get("base_url") or ""))
    payload = {
        "model": ai.get("model") or "deepseek-chat",
        "messages": messages,
        "temperature": float(ai.get("temperature", 0.6) if temperature is None else temperature),
        "max_tokens": int(ai.get("max_tokens", 300) if max_tokens is None else max_tokens),
        "stream": False,
    }
    timeout_s = int(ai.get("timeout", 20) if timeout is None else timeout)
    try:
        response = requests.post(
            endpoint,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json=payload,
            timeout=timeout_s,
        )
    except requests.Timeout as exc:
        raise AIError(f"AI 接口请求超时（{timeout_s} 秒）") from exc
    except requests.ConnectionError as exc:
        raise AIError("无法连接 AI 接口，请检查网络或接口地址") from exc
    except requests.RequestException as exc:
        raise AIError(f"AI 接口请求失败：{type(exc).__name__}") from exc

    if response.status_code != 200:
        detail = _error_detail(response)
        code = response.status_code
        if code == 401:
            msg = "API Key 无效或已失效（401）"
        elif code == 402:
            msg = "AI 账户余额不足（402）"
        elif code == 404:
            msg = "接口地址或模型名称不正确（404）"
        elif code == 429:
            msg = "AI 接口请求过于频繁（429），请稍后再试"
        elif code >= 500:
            msg = f"AI 服务暂时不可用（{code}）"
        else:
            msg = f"AI 接口返回错误（{code}）"
        if detail:
            msg += f"：{detail}"
        raise AIError(msg)

    try:
        data = response.json()
        content = data["choices"][0]["message"]["content"]
    except Exception as exc:
        raise AIError("AI 接口返回内容格式不正确") from exc
    if not isinstance(content, str) or not content.strip():
        raise AIError("AI 接口没有返回有效内容")
    return content.strip()


def _flatten_scripts(library: dict) -> tuple[list[dict], list[dict]]:
    intents = library.get("intents", [])
    scripts: list[dict] = []
    for intent in intents:
        for script in intent.get("scripts", []):
            if script.get("enabled", True):
                scripts.append({
                    "id": script["id"],
                    "content": str(script.get("content", "")).strip(),
                    "intent_id": intent["id"],
                    "intent": intent["name"],
                })
    return intents, scripts


def _parse_json_reply(text: str) -> dict:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
    except Exception:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start < 0 or end <= start:
            raise AIError("AI 返回格式无法解析")
        try:
            parsed = json.loads(cleaned[start:end + 1])
        except Exception as exc:
            raise AIError("AI 返回格式无法解析") from exc
    if not isinstance(parsed, dict):
        raise AIError("AI 返回格式无法解析")
    return parsed


def _build_messages(content: str, user: str, settings: dict, library: dict) -> list[dict]:
    ai = settings["ai"]
    host = settings["host"]
    fallback = settings["reply"]["fallback"] or FALLBACK_TEXT
    max_len = int(host.get("max_reply_length", 80))
    intents, scripts = _flatten_scripts(library)

    intent_lines = []
    for intent in intents:
        desc = intent.get("description") or ""
        kws = "、".join(intent.get("keywords") or [])
        intent_lines.append(f"- {intent['name']}：{desc}" + (f"（关键词：{kws}）" if kws else ""))
    names = "、".join(i["name"] for i in intents) or "（话术库为空）"

    script_lines = []
    used_chars = 0
    included = 0
    for script in scripts:
        text = script["content"]
        if len(text) > 600:
            text = text[:600] + "…"
        line = f"- [{script['id']}]（{script['intent']}）{text}"
        if used_chars + len(line) > 24000 and included > 0:
            break
        script_lines.append(line)
        used_chars += len(line)
        included += 1
    script_block = "\n".join(script_lines) if script_lines else "（暂无可用话术）"
    omitted_note = ""
    if included < len(scripts):
        omitted_note = f"\n（话术库较大，以上仅列出前 {included} 条。）"

    system = f"""你是抖音直播间「{host.get('name') or '主播'}」的弹幕助理。你的工作是判断观众弹幕的意图，从话术库里找最合适的一条话术，并据此回复观众。

【主播信息】
直播类型：{host.get('live_type') or '未填写'}
简介：{host.get('intro') or '未填写'}
人设：{host.get('persona') or '未填写'}
说话风格：{host.get('reply_style') or '自然、口语化、简短'}

【可用意图】
{chr(10).join(intent_lines) if intent_lines else '（暂无）'}

【话术库】
{script_block}{omitted_note}

【判断规则】
1. intent 只能从这些意图里选一个：{names}；都不属于就填「未匹配」。
2. 同时判断话术库里有没有能回答这条弹幕的话术：有就选最合适的一条，script_id 填方括号里的编号；没有就填 null。只有确实相关才选，不要硬凑。
3. script_id 为 null 时，reply 必须固定为「{fallback}」。
4. 选中话术后，reply 以该话术为基础，改成适合直播间口播的自然回复，可以带一句称呼，但不要编造话术库以外的价格、承诺或事实，不超过 {max_len} 字。
5. reply 里不要出现话术编号、括号等标记，不要提 AI、机器人、话术库。
6. 观众只是打招呼或问与直播内容无关的事，没有对应话术时，同样按第 2、3 条处理。

只输出一个 JSON 对象，不要代码块，不要多余解释：
{{"intent": "意图名称", "confidence": 0.0, "script_id": "编号或null", "reply": "回复内容"}}"""

    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"观众「{user or '观众'}」发来弹幕：{content}"},
    ]


def ai_analyze(content: str, user: str, settings: dict, library: dict) -> dict:
    """一次模型调用，同时得到意图、话术选择和回复。"""
    intents, scripts = _flatten_scripts(library)
    script_map = {s["id"]: s for s in scripts}
    intent_names = {i["name"] for i in intents}
    fallback = settings["reply"]["fallback"] or FALLBACK_TEXT

    text = call_chat(settings["ai"], _build_messages(content, user, settings, library))
    parsed = _parse_json_reply(text)

    intent_name = str(parsed.get("intent") or "").strip()
    if intent_name not in intent_names:
        intent_name = "未匹配"
    raw_script_id = parsed.get("script_id")
    script_id = None
    if isinstance(raw_script_id, str):
        candidate = raw_script_id.strip().strip("[]")
        if candidate and candidate.lower() not in {"null", "none", "无"}:
            script_id = candidate
    script = script_map.get(script_id) if script_id else None

    try:
        confidence = float(parsed.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = min(1.0, max(0.0, confidence))

    reply = parsed.get("reply")
    reply = reply.strip() if isinstance(reply, str) else ""

    if script is None:
        return {
            "intent": intent_name,
            "confidence": round(confidence, 2),
            "script_id": None,
            "script_content": "",
            "reply": fallback,
            "fallback": True,
            "matched": False,
        }

    if not reply or reply == fallback:
        reply = script["content"]
    return {
        "intent": script["intent"],
        "confidence": round(confidence, 2),
        "script_id": script["id"],
        "script_content": script["content"],
        "reply": reply,
        "fallback": False,
        "matched": True,
    }


def local_analyze(content: str, settings: dict, library: dict) -> dict:
    """没有可用的 AI 接口时，用关键词规则完成意图判断和话术匹配。"""
    fallback = settings["reply"]["fallback"] or FALLBACK_TEXT
    text = content.lower()
    best: tuple[float, dict, list[str]] | None = None
    for intent in library.get("intents", []):
        hits = [kw for kw in (intent.get("keywords") or []) if kw and kw.lower() in text]
        if not hits:
            continue
        score = sum(len(kw) for kw in hits) + len(hits) * 0.5
        if best is None or score > best[0]:
            best = (score, intent, hits)

    if best is None:
        return {
            "intent": "未匹配",
            "confidence": 0.0,
            "script_id": None,
            "script_content": "",
            "reply": fallback,
            "fallback": True,
            "matched": False,
        }

    _, intent, hits = best
    scripts = [s for s in intent.get("scripts", []) if s.get("enabled", True)]
    if not scripts:
        return {
            "intent": intent["name"],
            "confidence": min(0.9, round(0.5 + 0.1 * len(hits), 2)),
            "script_id": None,
            "script_content": "",
            "reply": fallback,
            "fallback": True,
            "matched": False,
        }
    script = scripts[0]
    return {
        "intent": intent["name"],
        "confidence": min(0.9, round(0.5 + 0.1 * len(hits), 2)),
        "script_id": script["id"],
        "script_content": script["content"],
        "reply": script["content"],
        "fallback": False,
        "matched": True,
    }


def test_ai(settings: dict) -> dict:
    started = time.time()
    reply = call_chat(
        settings["ai"],
        [
            {"role": "system", "content": "你是连接测试助手，只回复四个字：连接正常。"},
            {"role": "user", "content": "测试"},
        ],
        temperature=0,
        max_tokens=16,
        timeout=min(int(settings["ai"].get("timeout", 20)), 20),
    )
    return {"reply": reply[:100], "latency_ms": round((time.time() - started) * 1000)}
