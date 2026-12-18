from __future__ import annotations

import gzip
import logging
import re
import ssl
import threading

import requests
import websocket

from .douyin_pb2 import ChatMessage, ControlMessage, PushFrame, Response
from .encrypt import md5_encrypt
from .signer import make_sign

log = logging.getLogger("livedanmu.collector")

WS_URL_TEMPLATE = (
    "wss://webcast100-ws-web-lq.douyin.com/webcast/im/push/v2/"
    "?app_name=douyin_web&version_code=180800&webcast_sdk_version=1.0.14-beta.0"
    "&update_version_code=1.0.14-beta.0&compress=gzip&device_platform=web&cookie_enabled=true"
    "&screen_width=1920&screen_height=1080&browser_language=zh-CN&browser_platform=Win32"
    "&browser_name=Mozilla"
    "&browser_version=5.0%20(Windows%20NT%2010.0;%20Win64;%20x64)%20AppleWebKit/537.36%20(KHTML,%20like%20Gecko)%20Chrome/137.0.0.0%20Safari/537.36"
    "&browser_online=true&tz_name=Asia/Shanghai"
    "&cursor=u-1_fh-7511183563078362663_t-1748833761054_r-7511183809635723460_d-7511183805340712963"
    "&internal_ext=internal_src:dim|wss_push_room_id:7511169016510040832|wss_push_did:7506916920386848296"
    "|first_req_ms:1748833760959|fetch_time:1748833761054|seq:1|wss_info:0-1748833761054-0-0"
    "|wrds_v:7511183805340715817&host=https://live.douyin.com&aid=6383&live_id=1&did_rule=3"
    "&endpoint=live_pc&support_wrds=1&user_unique_id=7506916920386848296&im_path=/webcast/im/fetch/"
    "&identity=audience&need_persist_msg_count=15&insert_task_id=&live_reason="
    "&room_id={room_id}&heartbeatDuration=0&signature={signature}"
)

HEADERS = {
    "user-agent": (
        "5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36"
    )
}


def parse_room_input(value: str) -> str:
    """把直播间链接或数字房间号统一成 live.douyin.com/{uid} 里的 uid。"""
    raw = str(value or "").strip()
    if not raw:
        raise ValueError("请填写直播间地址或房间号")
    match = re.search(r"live\.douyin\.com/([A-Za-z0-9_.-]+)", raw)
    if match:
        return match.group(1)
    if re.fullmatch(r"\d{4,}", raw):
        return raw
    if raw.startswith("http") and "douyin.com" in raw:
        try:
            resp = requests.get(raw, headers=HEADERS, timeout=12, allow_redirects=True)
            final_url = str(resp.url or "")
            match = re.search(r"live\.douyin\.com/([A-Za-z0-9_.-]+)", final_url)
            if match:
                return match.group(1)
        except requests.RequestException:
            pass
    raise ValueError("请填写类似 https://live.douyin.com/xxx 的直播地址，或纯数字房间号")


class DouYinCollector:
    """抖音直播间弹幕采集：一个后台线程内完成取房号、签名、WebSocket 收包与自动重连。"""

    def __init__(self, room_input: str, on_chat, on_status):
        self.room_input = room_input
        self.on_chat = on_chat
        self.on_status = on_status
        self.stop_event = threading.Event()
        self._ended = threading.Event()
        self._ws_lock = threading.Lock()
        self._ws = None
        self._last_error = ""
        self._room_id = ""
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ #
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self.stop_event.clear()
        self._ended.clear()
        self._thread = threading.Thread(target=self._run, name="douyin-collector", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        ws = self._get_ws()
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass

    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self.stop_event.is_set())

    def join(self, timeout: float = 3.0) -> None:
        if self._thread:
            self._thread.join(timeout)

    # ------------------------------------------------------------------ #
    def _get_ws(self):
        with self._ws_lock:
            return self._ws

    def _set_ws(self, ws) -> None:
        with self._ws_lock:
            self._ws = ws

    def _emit(self, state: str, message: str = "", room_id: str = "") -> None:
        try:
            self.on_status(state, message, room_id)
        except Exception:  # 状态回调不应影响采集线程
            log.exception("on_status 回调异常")

    def _run(self) -> None:
        failures = 0
        try:
            uid = parse_room_input(self.room_input)
        except ValueError as exc:
            self._emit("error", str(exc))
            self._emit("stopped", "已停止采集")
            return
        room_id = ""
        while not self.stop_event.is_set():
            try:
                if failures == 0:
                    self._emit("connecting", "正在连接直播间…")
                self._last_error = ""
                room_id = self._run_once(uid)
                if self._ended.is_set():
                    self._emit("ended", "直播已结束", room_id)
                    break
                if self.stop_event.is_set():
                    break
                failures += 1
                self._emit("reconnecting", self._last_error or "连接已断开，准备重连…", room_id)
                self.stop_event.wait(min(15, 3 + failures * 2))
            except Exception as exc:
                failures += 1
                message = self._friendly_error(exc)
                self._last_error = message
                self._emit("error", message, room_id)
                if self.stop_event.wait(min(20, 3 + failures * 2)):
                    break
                self._emit("reconnecting", "正在重新连接直播间…", room_id)
        if not self._ended.is_set():
            self._emit("stopped", "已停止采集", room_id)

    @staticmethod
    def _friendly_error(exc: Exception) -> str:
        if isinstance(exc, CollectorError):
            return str(exc)
        if isinstance(exc, requests.Timeout):
            return "获取直播间信息超时，请检查网络"
        if isinstance(exc, requests.RequestException):
            return "获取直播间信息失败，请检查网络或直播地址"
        return f"采集出现异常：{type(exc).__name__}"

    def _run_once(self, uid: str) -> str:
        room_id, ttwid = self._fetch_room(uid)
        self._room_id = room_id
        if not ttwid:
            raise CollectorError("没有拿到直播间访问凭证，请稍后再试")
        sign = self._make_sign(room_id)
        ws_url = WS_URL_TEMPLATE.format(room_id=room_id, signature=sign)

        ws = websocket.WebSocketApp(
            ws_url,
            header=HEADERS,
            cookie=f"ttwid={ttwid}",
            on_open=self._on_open,
            on_message=self._on_message,
            on_error=self._on_error,
            on_close=self._on_close,
        )
        self._set_ws(ws)
        ws.run_forever(sslopt={"cert_reqs": ssl.CERT_NONE})
        self._set_ws(None)
        if self._ended.is_set():
            return room_id
        return room_id

    def _fetch_room(self, uid: str) -> tuple[str, str | None]:
        session = requests.Session()
        response = session.get(
            f"https://live.douyin.com/{uid}",
            headers=HEADERS,
            cookies={"__ac_nonce": "0683ab03200786e902e82"},
            timeout=15,
        )
        if response.status_code != 200:
            raise CollectorError(f"直播间页面返回异常（{response.status_code}）")
        match = re.search(r'\\"roomId\\":\\"(\d+)\\"', response.text)
        if not match:
            raise CollectorError("没有找到直播间信息，可能还没开播或地址有误")
        room_id = match.group(1)
        ttwid = response.cookies.get("ttwid") or session.cookies.get("ttwid")
        return room_id, ttwid

    def _make_sign(self, room_id: str) -> str:
        param = {
            "app_name": "douyin_web",
            "version_code": "180800",
            "webcast_sdk_version": "1.0.14-beta.0",
            "update_version_code": "1.0.14-beta.0",
            "compress": "gzip",
            "device_platform": "web",
            "cookie_enabled": "true",
            "screen_width": 1920,
            "screen_height": 1080,
            "browser_language": "zh-CN",
            "browser_platform": "Win32",
            "browser_name": "Mozilla",
            "browser_version": "5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36",
            "browser_online": "true",
            "tz_name": "Asia/Shanghai",
            "cursor": "t-1748834041134_r-7511185012226569781_d-7511185012226523137_u-1_fh-7511184045972533541",
            "internal_ext": "internal_src:dim|wss_push_room_id:7511169016510040832|wss_push_did:7506916920386848296|first_req_ms:1748834041041|fetch_time:1748834041134|seq:1|wss_info:0-1748834041134-0-0|wrds_v:7511184999341623742",
            "host": "https://live.douyin.com",
            "aid": "6383",
            "live_id": 1,
            "did_rule": 3,
            "endpoint": "live_pc",
            "support_wrds": 1,
            "user_unique_id": "7506916920386848296",
            "im_path": "/webcast/im/fetch/",
            "identity": "audience",
            "need_persist_msg_count": "15",
            "insert_task_id": "",
            "live_reason": "",
            "room_id": room_id,
            "heartbeatDuration": "0",
        }
        order = [
            "live_id", "aid", "version_code", "webcast_sdk_version", "room_id", "sub_room_id",
            "sub_channel_id", "did_rule", "user_unique_id", "device_platform", "device_type",
            "ac", "identity",
        ]
        pre_s = ""
        for name in order:
            pre_s += "," + name + "=" + str(param.get(name, ""))
        s = md5_encrypt(pre_s[1:])
        return make_sign(s)

    # ------------------------------------------------------------------ #
    def _on_open(self, ws) -> None:
        self._emit("live", "已连接直播间，正在接收弹幕", self._room_id)

    def _on_error(self, ws, error) -> None:
        self._last_error = "连接直播间失败，正在重试…"
        log.debug("websocket error: %s", error)

    def _on_close(self, ws, close_status_code, close_msg) -> None:
        log.debug("websocket closed: %s %s", close_status_code, close_msg)

    def _on_message(self, ws, message) -> None:
        try:
            frame = PushFrame()
            frame.ParseFromString(message)
            response = Response()
            response.ParseFromString(gzip.decompress(frame.payload))
            if response.need_ack:
                ack = PushFrame(
                    LogID=frame.LogID,
                    payload=response.internal_ext.encode("utf-8"),
                    payload_type="ack",
                ).SerializeToString()
                try:
                    ws.send_binary(ack)
                except Exception:
                    pass
            for msg in response.messages:
                if msg.method == "WebcastChatMessage":
                    self._handle_chat(msg.payload)
                elif msg.method == "WebcastControlMessage":
                    self._handle_control(msg.payload)
        except Exception as exc:
            log.debug("解析弹幕消息失败: %s", exc)

    def _handle_chat(self, payload) -> None:
        chat = ChatMessage()
        chat.ParseFromString(payload)
        user = chat.user.nickname
        content = chat.content
        if not content.strip():
            return
        try:
            self.on_chat(user, content, "")
        except Exception:
            log.exception("处理弹幕失败")

    def _handle_control(self, payload) -> None:
        control = ControlMessage()
        control.ParseFromString(payload)
        if control.status == 3:
            self._ended.set()
            ws = self._get_ws()
            if ws is not None:
                try:
                    ws.close()
                except Exception:
                    pass


class CollectorError(Exception):
    pass
