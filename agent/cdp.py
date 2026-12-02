"""agent cdp —— allin-console 的 CDP 控制通道。

阶段范围（2026-12-02）
----------------------
第一阶段：发现 / 列目标 / 调只读白名单方法。

    python -m agent cdp doctor
    python -m agent cdp targets --json
    python -m agent cdp call --method listProjects --json

第二阶段：写操作四件套 `--write --reason --effect --target-id`。

    python -m agent cdp call --method start --args-json '["allin"]' \
      --write --reason "release smoke 需要启停" --effect project.start --target-id T1

仍不做：
- browser target（`Target.*` / `Browser.*`）；
- 任意 `Runtime.evaluate` 表达式；
- 非 loopback 主机；
- 无显式 effect 的写操作（包括插件命令）。

为什么这样收紧
--------------
Chrome DevTools Protocol 把浏览器/页面能力暴露成 JSON 命令；官方发现端点是
`/json/version` 与 `/json/list`，页面通过 WebSocket 接收 `Runtime.evaluate`
等命令。CDP 端点等价于高权限本地凭据：Chrome 128+ 已基本忽略
`--remote-debugging-address=0.0.0.0`，并要求把调试端口视为仅本机、短期、
隔离 profile 的能力。因此 agent 侧只连 loopback，只 attach page target，
只调用 `window.allin` 的白名单方法；写操作走 effect 显式授权。

allin-console 的渲染层已经是硬边界：`contextIsolation=true`、
`nodeIntegration=false`、`sandbox=true`；preload 只暴露白名单 `window.allin`。
CDP 不应绕过它，而是借它调用；真正执行仍走 `IPC → cli-bus / @allin/core`。

零三方依赖：WebSocket 握手与帧编解码用标准库最小实现（RFC 6455 客户端子集）。
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import socket
import struct
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

EXIT_OK = 0
EXIT_BLOCKING = 1
EXIT_TOOL_ERROR = 2

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9222
DEFAULT_TIMEOUT = 20
MAX_MESSAGE_BYTES = 8 * 1024 * 1024

CONSOLE_PATH_SUFFIX = "/apps/ui/index.html"

# 只读白名单：值表示该方法的参数个数范围。
READ_ONLY_METHODS: dict[str, tuple[int, int]] = {
    "listProjects": (0, 0),
    "runningIds": (0, 0),
    "logs": (1, 2),
    "pluginState": (0, 0),
    "panelData": (1, 1),
}

# 写操作白名单：方法 → (参数范围, 必须声明的 effect)。
# 这些命令永远不会被默认调用：必须 `--write --reason --effect --target-id` 四件套齐备。
WRITE_METHODS: dict[str, tuple[int, int, str]] = {
    "start": (1, 1, "project.start"),
    "stop": (1, 1, "project.stop"),
    "runCli": (2, 3, "cli.run"),
    "runPluginCommand": (1, 1, "plugin.command"),
}

# runCli 只放行只读/自检类子命令，禁止借它绕过 start/stop 的 effect 纪律。
ALLOWED_CLI_SUBCOMMANDS = frozenset({"info", "version", "selfcheck", "logs"})


class CdpError(RuntimeError):
    """CDP 通道错误（退出码 2）。"""


def _sha(obj: Any) -> str:
    text = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def is_loopback(host: str) -> bool:
    """只接受本机回环地址/名称；拒绝 0.0.0.0 与局域网地址。"""
    h = (host or "").strip().lower()
    if h in {"localhost", "ip6-localhost", "ip6-loopback"}:
        return True
    try:
        import ipaddress
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def _validate_endpoint(host: str, port: int) -> None:
    if not is_loopback(host):
        raise CdpError(f"拒绝非 loopback 主机 {host!r}；CDP 只能连本机")
    if not 1 <= port <= 65535:
        raise CdpError(f"非法端口：{port}")


def http_json(host: str, port: int, path: str, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """CDP HTTP 发现端点；失败统一抛 CdpError。"""
    _validate_endpoint(host, port)
    url = f"http://{host}:{port}{path}"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:  # gov-python: allow — stdlib opener；CDP 本地 JSON
            raw = resp.read(MAX_MESSAGE_BYTES)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise CdpError(f"读 {path} 失败：{exc}") from exc
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except ValueError as exc:
        raise CdpError(f"{path} 不是 JSON") from exc
    if not isinstance(data, dict):
        raise CdpError(f"{path} 顶层不是对象")
    return data


def version(host: str, port: int, timeout: int = DEFAULT_TIMEOUT) -> dict:
    return http_json(host, port, "/json/version", timeout)


def raw_targets(host: str, port: int, timeout: int = DEFAULT_TIMEOUT) -> list[dict]:
    return _json_array(host, port, "/json/list", timeout)


def _json_array(host: str, port: int, path: str, timeout: int) -> list[dict]:
    _validate_endpoint(host, port)
    url = f"http://{host}:{port}{path}"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            raw = resp.read(MAX_MESSAGE_BYTES)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise CdpError(f"读 {path} 失败：{exc}") from exc
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except ValueError as exc:
        raise CdpError(f"{path} 不是 JSON") from exc
    if not isinstance(data, list):
        raise CdpError(f"{path} 顶层不是数组")
    return [x for x in data if isinstance(x, dict)]


def is_console_target(target: dict) -> bool:
    """只认 allin-console / cordis-browser 的 UI page target，不认 browser/其他 page。"""
    if str(target.get("type") or "") != "page":
        return False
    url = str(target.get("url") or "")
    parts = urllib.parse.urlsplit(url)
    path = parts.path.replace("\\", "/")
    if not path.endswith(CONSOLE_PATH_SUFFIX):
        return False
    # 文件 URL 是本机 console 的正常形态；HTTP(S) 只允许 loopback，
    # 防止外部站点伪造 /apps/ui/index.html 路径或标题。
    if parts.scheme == "file":
        return True
    if parts.scheme in ("http", "https"):
        return is_loopback(parts.hostname or "")
    return False


def console_targets(host: str, port: int, timeout: int = DEFAULT_TIMEOUT) -> list[dict]:
    return [t for t in _json_array(host, port, "/json/list", timeout) if is_console_target(t)]


def find_target(targets: list[dict], target_id: str = "") -> dict:
    if target_id:
        for t in targets:
            if str(t.get("id") or "") == target_id:
                return t
        raise CdpError(f"找不到 target id：{target_id}")
    console = [t for t in targets if is_console_target(t)]
    if len(console) != 1:
        raise CdpError(
            f"console target 数量={len(console)}；请用 --target-id 明确指定，"
            "避免误连其它页面"
        )
    return console[0]


# ------------------------------------------------------------------ WebSocket 子集

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class _Ws:
    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.buf = b""

    def _recv_exact(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise CdpError("WebSocket 连接被关闭")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _recv_frame(self) -> tuple[int, bytes]:
        b1, b2 = self._recv_exact(2)
        fin = bool(b1 & 0x80)
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack("!H", self._recv_exact(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", self._recv_exact(8))[0]
        if length > MAX_MESSAGE_BYTES:
            raise CdpError(f"WebSocket 帧过大：{length}")
        mask = self._recv_exact(4) if masked else b""
        payload = self._recv_exact(length)
        if masked:
            payload = bytes(v ^ mask[i % 4] for i, v in enumerate(payload))
        if not fin:
            raise CdpError("暂不支持分片 WebSocket 帧")
        return opcode, payload

    def send_json(self, message: dict) -> None:
        payload = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        mask = os.urandom(4)
        n = len(payload)
        header = bytearray([0x81])
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack("!H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack("!Q", n)
        masked = bytes(v ^ mask[i % 4] for i, v in enumerate(payload))
        self.sock.sendall(bytes(header) + mask + masked)

    def recv_json(self) -> dict:
        while True:
            opcode, payload = self._recv_frame()
            if opcode == 0x9:  # ping -> pong
                self.sock.sendall(b"\x8a\x80" + os.urandom(4))
                continue
            if opcode == 0x8:
                raise CdpError("WebSocket 收到 close 帧")
            if opcode != 0x1:
                continue
            try:
                data = json.loads(payload.decode("utf-8", "replace"))
            except ValueError as exc:
                raise CdpError("WebSocket 消息不是 JSON") from exc
            if isinstance(data, dict):
                return data

    def close(self) -> None:
        try:
            self.sock.sendall(b"\x88\x80" + os.urandom(4))
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


def ws_connect(ws_url: str, host: str, timeout: int) -> _Ws:
    parsed = urllib.parse.urlsplit(ws_url)
    if parsed.scheme not in ("ws", "wss"):
        raise CdpError(f"非法 WebSocket URL scheme：{parsed.scheme}")
    if not is_loopback(parsed.hostname or ""):
        raise CdpError(f"拒绝非 loopback WebSocket 主机：{parsed.hostname}")
    if parsed.hostname != host:
        raise CdpError(f"WebSocket 主机与发现端点不一致：{parsed.hostname} != {host}")
    port = parsed.port or (443 if parsed.scheme == "wss" else 80)
    path = parsed.path or "/"
    if "/devtools/page/" not in path:
        raise CdpError("只允许 attach page target（/devtools/page/*）")

    sock = socket.create_connection((parsed.hostname, port), timeout=timeout)
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    req = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {parsed.hostname}:{port}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n\r\n"
    )
    try:
        sock.sendall(req.encode("ascii"))
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = sock.recv(4096)
            if not chunk:
                raise CdpError("WebSocket 握手响应为空")
            head += chunk
            if len(head) > 65536:
                raise CdpError("WebSocket 握手响应过大")
        headers, rest = head.split(b"\r\n\r\n", 1)
        first = headers.split(b"\r\n", 1)[0].decode("ascii", "replace")
        if " 101 " not in first:
            raise CdpError(f"WebSocket 握手失败：{first}")
        accept = ""
        for line in headers.split(b"\r\n")[1:]:
            k, _, v = line.decode("ascii", "replace").partition(":")
            if k.strip().lower() == "sec-websocket-accept":
                accept = v.strip()
        expect = base64.b64encode(hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()).decode("ascii")
        if accept != expect:
            raise CdpError("WebSocket Sec-WebSocket-Accept 校验失败")
        ws = _Ws(sock)
        ws.buf = rest
        return ws
    except Exception:
        sock.close()
        raise


def cdp_call(ws_url: str, host: str, method: str, params: dict, timeout: int,
             message_id: int = 1) -> dict:
    ws = ws_connect(ws_url, host, timeout)
    try:
        ws.send_json({"id": message_id, "method": method, "params": params})
        while True:
            msg = ws.recv_json()
            if msg.get("id") != message_id:
                continue  # CDP event，忽略
            return msg
    finally:
        ws.close()


# ------------------------------------------------------------------ 白名单调用

def validate_call(method: str, args: list[Any], *, write: bool,
                  reason: str, effect: str, target_id: str) -> str:
    """校验方法/参数/effect；返回规范化 effect（只读方法返回 `read`）。"""
    if write and method in READ_ONLY_METHODS:
        raise CdpError(f"{method} 是只读方法，不要加 --write")
    if not write and method not in READ_ONLY_METHODS:
        raise CdpError(f"{method} 是写操作；必须显式 --write --reason --effect --target-id")

    if method in READ_ONLY_METHODS:
        low, high = READ_ONLY_METHODS[method]
        if not low <= len(args) <= high:
            raise CdpError(f"{method} 参数数量应为 {low}–{high}，实际 {len(args)}")
        if effect:
            raise CdpError("只读方法不接受 --effect")
        return "read"

    low, high, expected_effect = WRITE_METHODS[method]
    if not low <= len(args) <= high:
        raise CdpError(f"{method} 参数数量应为 {low}–{high}，实际 {len(args)}")
    if len(reason) < 8:
        raise CdpError("--reason 至少 8 字符：为什么执行这个写操作")
    if effect != expected_effect:
        raise CdpError(f"{method} 必须声明 --effect {expected_effect}，实际 {effect or '(空)'}")
    if not target_id:
        raise CdpError("写操作必须显式 --target-id，禁止自动选择 target")
    if method == "runCli":
        sub = str(args[1] or "")
        if sub not in ALLOWED_CLI_SUBCOMMANDS:
            raise CdpError(f"runCli 子命令 {sub!r} 不在白名单：{sorted(ALLOWED_CLI_SUBCOMMANDS)}")
        extras = args[2] if len(args) == 3 else []
        if not isinstance(extras, list) or not all(isinstance(x, str) for x in extras):
            raise CdpError("runCli 第三个参数必须是字符串数组 extraArgs")
    if method == "runPluginCommand":
        # 插件命令的具体副作用无法从 commandId 推断；effect 必须显式给出，
        # 不允许靠命令名/描述“看起来无害”来隐式放行。
        if not str(args[0] or ""):
            raise CdpError("runPluginCommand 需要 commandId")
    return effect


def build_eval_expression(method: str, args: list[Any]) -> str:
    js_method = json.dumps(method, ensure_ascii=False)
    js_args = json.dumps(args, ensure_ascii=False)
    return (
        "(async () => {\n"
        "  const api = window.allin;\n"
        f"  const method = {js_method};\n"
        f"  const args = {js_args};\n"
        "  if (!api || typeof api[method] !== 'function') {\n"
        "    return {ok: false, reason: 'method-unavailable', method};\n"
        "  }\n"
        "  try {\n"
        "    const value = await api[method](...args);\n"
        "    return {ok: true, value};\n"
        "  } catch (e) {\n"
        "    return {ok: false, reason: String(e && e.message || e), method};\n"
        "  }\n"
        "})()"
    )


def call_console_method(host: str, port: int, method: str, args: list[Any],
                        target_id: str = "", timeout: int = DEFAULT_TIMEOUT,
                        *, write: bool = False, reason: str = "", effect: str = "") -> dict:
    _validate_endpoint(host, port)
    effect = validate_call(method, args, write=write, reason=reason,
                           effect=effect, target_id=target_id)
    targets = raw_targets(host, port, timeout)
    target = find_target(targets, target_id)
    ws_url = str(target.get("webSocketDebuggerUrl") or "")
    if not ws_url:
        raise CdpError("target 缺 webSocketDebuggerUrl")
    expression = build_eval_expression(method, args)
    reply = cdp_call(ws_url, host, "Runtime.evaluate", {
        "expression": expression,
        "awaitPromise": True,
        "returnByValue": True,
        "userGesture": False,
    }, timeout)
    if reply.get("error"):
        raise CdpError(f"CDP Runtime.evaluate 错误：{reply['error']}")
    result = ((reply.get("result") or {}).get("result") or {})
    value = result.get("value")
    if not isinstance(value, dict):
        raise CdpError("CDP 返回非对象结果")
    ok = value.get("ok") is True
    return {
        "schema": "agent/cdp-call/v1",
        "host": host,
        "port": port,
        "target_id": str(target.get("id") or ""),
        "target_url": str(target.get("url") or ""),
        "method": method,
        "args": args,
        "write": write,
        "effect": effect,
        "reason": reason,
        "ok": ok,
        "value": value.get("value"),
        "reason": value.get("reason", ""),
        "digest": _sha(value.get("value")),
    }


def _parse_args_json(text: str) -> list[Any]:
    if not text:
        return []
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise CdpError(f"--args-json 不是 JSON：{exc}") from exc
    if not isinstance(data, list):
        raise CdpError("--args-json 必须是 JSON 数组")
    return data


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent cdp", description="allin-console CDP 控制通道（写操作需显式授权）")
    ap.add_argument("action", choices=["doctor", "targets", "call"])
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    ap.add_argument("--target-id", default="", help="call：明确指定 page target id")
    ap.add_argument("--method", default="", help="call：只读方法名")
    ap.add_argument("--args-json", default="[]", help="call：JSON 数组作为参数")
    ap.add_argument("--write", action="store_true", help="call：允许写操作方法")
    ap.add_argument("--reason", default="", help="call：写操作理由（至少 8 字符）")
    ap.add_argument("--effect", default="", help="call：写操作 effect 声明")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    try:
        _validate_endpoint(args.host, args.port)
        if args.action == "doctor":
            v = version(args.host, args.port, args.timeout)
            all_targets = raw_targets(args.host, args.port, args.timeout)
            consoles = [t for t in all_targets if is_console_target(t)]
            out = {
                "schema": "agent/cdp-doctor/v1",
                "endpoint": f"http://{args.host}:{args.port}",
                "browser": v.get("Browser", ""),
                "protocol_version": v.get("Protocol-Version", ""),
                "targets": len(all_targets),
                "console_targets": len(consoles),
                "ok": bool(v.get("Browser")) and len(consoles) >= 1,
                "hints": [] if consoles else [
                    "未发现 allin-console page target；确认控制台已用 --remote-debugging-port 启动"
                ],
            }
            if args.json:
                _print_json(out)
            else:
                print(f"CDP {out['endpoint']} browser={out['browser'] or '<unknown>'} "
                      f"targets={out['targets']} console={out['console_targets']}")
                for hint in out["hints"]:
                    print(f"  ! {hint}")
            return EXIT_OK if out["ok"] else EXIT_BLOCKING

        if args.action == "targets":
            rows = [{
                "id": str(t.get("id") or ""),
                "type": str(t.get("type") or ""),
                "title": str(t.get("title") or ""),
                "url": str(t.get("url") or ""),
            } for t in console_targets(args.host, args.port, args.timeout)]
            out = {"schema": "agent/cdp-targets/v1", "targets": rows}
            if args.json:
                _print_json(out)
            else:
                print(f"console targets {len(rows)}")
                for row in rows:
                    print(f"  {row['id']:<24} {row['title'][:40]}  {row['url']}")
            return EXIT_OK if rows else EXIT_BLOCKING

        if args.action == "call":
            if not args.method:
                raise CdpError("call 需要 --method")
            call_args = _parse_args_json(args.args_json)
            out = call_console_method(args.host, args.port, args.method, call_args,
                                      args.target_id, args.timeout,
                                      write=args.write, reason=args.reason, effect=args.effect)
            if args.json:
                _print_json(out)
            else:
                print(f"{out['method']} ok={out['ok']} digest={out['digest']}")
                if out["reason"]:
                    print(f"  reason: {out['reason']}")
            return EXIT_OK if out["ok"] else EXIT_BLOCKING
    except CdpError as exc:
        print(f"CDP ERROR: {exc}", file=sys.stderr)
        return EXIT_TOOL_ERROR
    return EXIT_TOOL_ERROR
