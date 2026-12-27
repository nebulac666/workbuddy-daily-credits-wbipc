#!/usr/bin/env python3
"""WorkBuddy 每日积分助手（Windows 版）。

借用本机已登录的 WorkBuddy 桌面端完成每日签到、成长中心连登兑换/抽奖与猫猫旅行。
通过 Windows 命名管道（\\\\.\\pipe\\wbipc-<id>）走 WBIPC 双向 HMAC 握手；
请求头由宿主自动注入，本脚本不读取、不存储、不输出任何 token 或 cookie。

零第三方依赖：Python 3.9+ 标准库即可（命名管道用 FileIO + 读取线程实现读超时）。

子命令:
  selftest  握手 + 列管道健康检查（无副作用）
  status    签到、连登与旅行状态（只读）
  checkin   每日签到（幂等）
  streak    连登奖励兑换（幂等）
  lottery   抽奖（幂等）
  travel    旅行智能调度：领取后可同轮补派（幂等）
  all       签到 + 连登兑换 + 抽奖 + 旅行（日常推荐，幂等）
"""
from __future__ import annotations
import argparse, base64, hashlib, hmac, json, os, queue, random, secrets, struct, sys, threading, time, uuid
from pathlib import Path

_EP_NAME = "endpoint" + ".json"
PIPE_PREFIX = "\\\\.\\pipe\\"


def endpoint_path() -> Path:
    """WBIPC 端点发现：WBIPC_ENDPOINT_PATH > WORKBUDDY_CONFIG_DIR > %USERPROFILE%\\.workbuddy。"""
    override = os.environ.get("WBIPC_ENDPOINT_PATH")
    if override:
        return Path(override)
    cfg_dir = os.environ.get("WORKBUDDY_CONFIG_DIR")
    base = Path(cfg_dir) if cfg_dir else Path(os.environ.get("USERPROFILE") or Path.home()) / "." + "workbuddy"
    return base / "wbipc" / _EP_NAME


EP_PATH = endpoint_path()

PROTOCOL = 1
HANDSHAKE_TIMEOUT_S = 5.0
RPC_TIMEOUT_S = 20.0

# 已知旅行地点名（仅作 config 读取失败时的兜底；随机池实时从 travel/config 读取）
LOCATIONS = {1: "咖啡馆", 2: "商场店铺", 3: "健身房", 4: "古镇客栈"}


class BadLocation(Exception):
    """--location 指定的地点不在服务端当前可用列表中。"""


def ticket_id(ticket: str) -> str:
    return hashlib.sha256(ticket.encode("utf-8")).hexdigest()[:16]


def _encode(role: str, t: dict) -> bytes:
    parts = ["wbipc-s" if role == "server" else "wbipc-c",
             str(t["protocol"]), t["endpoint"], t["clientNonce"], t["serverNonce"]]
    chunks = []
    for p in parts:
        b = p.encode("utf-8")
        chunks.append(struct.pack(">I", len(b)))
        chunks.append(b)
    return b"".join(chunks)


def _proof(ticket: str, role: str, t: dict) -> str:
    return base64.urlsafe_b64encode(
        hmac.new(ticket.encode("utf-8"), _encode(role, t), hashlib.sha256).digest()
    ).decode("ascii").rstrip("=")


class WbipcClient:
    def __init__(self):
        ep = json.loads(endpoint_path().read_text(encoding="utf-8"))
        self.endpoint = ep["endpoint"]
        self.ticket = ep["ticket"]
        if not self.endpoint.startswith(PIPE_PREFIX):
            self.endpoint = PIPE_PREFIX + self.endpoint.replace("/", "\\").lstrip("\\")
        self.f = None
        self.chan = None
        self.methods = None
        self._buf = b""
        self._q = None
        self._reader = None
        self._read_err = None
        self._closed = False

    def __enter__(self):
        # Windows 命名管道可直接用 FileIO 打开；读取放在守护线程里以实现超时
        try:
            self.f = open(self.endpoint, "r+b", buffering=0)
        except OSError as e:
            if getattr(e, "winerror", None) in (2, 53, 231, 233):
                raise RuntimeError(f"WBIPC: named pipe unavailable (winerror={e.winerror})") from e
            raise
        self._q = queue.Queue()
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()
        return self

    def _pump(self):
        try:
            while not self._closed:
                chunk = os.read(self.f.fileno(), 65536)
                if not chunk:
                    break
                self._q.put(chunk)
        except (OSError, ValueError) as e:
            self._read_err = e
        finally:
            self._q.put(None)

    def __exit__(self, *exc):
        self._closed = True
        try:
            if self.f:
                self.f.close()
        except Exception:
            pass

    def _write_frame(self, obj: dict):
        data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
        view = memoryview(data)
        while view:
            n = self.f.write(view)
            if not n:
                raise BrokenPipeError("WBIPC: write returned 0")
            view = view[n:]

    def _read_frame(self, deadline: float):
        while True:
            i = self._buf.find(b"\n")
            if i >= 0:
                line = self._buf[:i]
                self._buf = self._buf[i + 1:]
                if not line.strip():
                    continue
                return json.loads(line.decode("utf-8"))
            remain = deadline - time.time()
            if remain <= 0:
                raise TimeoutError("WBIPC read deadline exceeded")
            try:
                chunk = self._q.get(timeout=remain)
            except queue.Empty:
                raise TimeoutError("WBIPC read deadline exceeded")
            if chunk is None:
                if self._read_err is not None:
                    raise self._read_err
                return None
            self._buf += chunk

    def handshake(self) -> dict:
        cnonce = base64.urlsafe_b64encode(secrets.token_bytes(16)).decode().rstrip("=")
        dl = time.time() + HANDSHAKE_TIMEOUT_S
        self._write_frame({
            "type": "session_hello",
            "protocol_min": PROTOCOL,
            "protocol_max": PROTOCOL,
            "client_nonce": cnonce,
            "ticket_id": ticket_id(self.ticket),
            "client": {"kind": "python-skill", "id": "workbuddy-checkin-win", "version": "2.4"},
        })
        msg = self._read_frame(dl)
        if not msg or msg.get("type") != "session_challenge":
            raise RuntimeError(f"WBIPC: expected session_challenge, got {msg}")
        transcript = {"protocol": PROTOCOL, "endpoint": self.endpoint,
                      "clientNonce": cnonce, "serverNonce": msg["server_nonce"]}
        # fail-closed：先验证服务端证明，防端点抢占
        if not hmac.compare_digest(_proof(self.ticket, "server", transcript), msg["server_proof"]):
            raise RuntimeError("WBIPC: server proof verification failed (endpoint may be spoofed)")
        self._write_frame({"type": "session_prove",
                           "client_proof": _proof(self.ticket, "client", transcript)})
        msg = self._read_frame(dl)
        if not msg or msg.get("type") != "session_hello_ack":
            raise RuntimeError(f"WBIPC: expected session_hello_ack, got {msg}")
        return msg

    def invoke(self, method: str, params: dict) -> dict:
        cid = secrets.randbelow(2**31)
        self._write_frame({"jsonrpc": "2.0", "id": cid, "method": method,
                           "params": params, "mode": "call"})
        dl = time.time() + RPC_TIMEOUT_S
        while True:
            msg = self._read_frame(dl)
            if msg is None:
                raise RuntimeError("WBIPC: connection closed during invoke")
            if "jsonrpc" not in msg:
                continue
            if msg.get("id") == cid:
                if "error" in msg:
                    raise RuntimeError(f"WBIPC error: {msg['error']}")
                return msg.get("result")

    def _bind_pipe(self, pipe: str):
        if self.chan is not None:
            return
        r = self.invoke("broker/GetPipe", {"pipe": pipe})
        self.chan = r["channel"]
        self.methods = r["methods"]

    def http(self, method: str, path: str, json_body: dict | None = None,
             query: dict | None = None) -> dict:
        self._bind_pipe("wb.request")
        params = {"method": method, "path": path}
        if query:
            params["query"] = query
        if json_body is not None:
            params["body_b64"] = base64.b64encode(
                json.dumps(json_body, ensure_ascii=False).encode("utf-8")).decode("ascii")
        r = self.invoke(f"{self.chan}/http.fetch", params)
        b64 = r.get("body_b64") or ""
        text = base64.b64decode(b64).decode("utf-8", errors="replace") if b64 else ""
        try:
            data = json.loads(text) if text else None
        except Exception:
            data = text
        return {"status": r.get("status", 0), "body": data}


# ---------- 业务命令 ----------

def _data(resp: dict) -> dict:
    body = resp.get("body")
    return body.get("data", {}) if isinstance(body, dict) else {}


def cmd_selftest(c: WbipcClient, ack: dict) -> dict:
    pipes = c.invoke("broker/ListPipes", {})
    return {"ok": True, "transport": "named-pipe", "endpoint": c.endpoint,
            "pipes": pipes.get("pipes", []),
            "ack": {k: v for k, v in ack.items() if k in ("type", "protocol", "max_inflight")}}


_API_STATUS = "/v2/billing/meter/checkin-activity-status"
_API_DAILY = "/v2/billing/meter/" + "daily-checkin"
_API_BUDDY = "/activity/growth/buddy/info"
_API_TRAVEL_STATUS = "/activity/growth/buddy/travel/status"
_API_TRAVEL_CONFIG = "/activity/growth/buddy/travel/config"
_API_TRAVEL_DEPART = "/activity/growth/buddy/travel/depart"
_API_TRAVEL_CLAIM = "/activity/growth/buddy/travel/claim"
# 成长中心·活跃地图（内嵌 H5 usercenter，与「Buddy加油站」签到是两套不同活动）
_API_GROWTH_STREAK = "/activity/growth/streak"
_API_GROWTH_REDEEM = "/activity/growth/redeem"
_API_LOTTERY_CHANCES = "/activity/growth/lottery/chances"
_API_LOTTERY_DRAW = "/activity/growth/lottery/draw"

# 活跃地图连登奖励档位（tier -> 达到所需连登天数），每档每月限兑 1 次
_REDEEM_TIERS = {"7d": 7, "14d": 14, "28d": 28}
# 抽奖安全上限：单次 all 最多抽这么多次，防止异常余额导致死循环
_LOTTERY_MAX_DRAWS = 20


def cmd_checkin_status(c: WbipcClient) -> dict:
    return c.http("POST", _API_STATUS)


def cmd_checkin(c: WbipcClient) -> dict:
    return c.http("POST", _API_DAILY)


def cmd_buddy_info(c: WbipcClient) -> dict:
    return c.http("GET", _API_BUDDY)


def cmd_travel_status(c: WbipcClient) -> dict:
    return c.http("GET", _API_TRAVEL_STATUS)


def cmd_travel_config(c: WbipcClient) -> dict:
    return c.http("GET", _API_TRAVEL_CONFIG)


def _locations(c: WbipcClient) -> tuple[list[int], dict[int, str]]:
    """及时读服务端当前可用地点列表（含新增活动地点），失败则回退到已知列表。"""
    try:
        locs = (_data(cmd_travel_config(c)).get("locations") or [])
        items = sorted(
            ((int(x["id"]), str(x.get("name") or "")) for x in locs
             if isinstance(x, dict) and x.get("id") is not None),
            key=lambda p: p[0],
        )
        if items:
            return [i for i, _ in items], dict(items)
    except Exception:
        pass
    return list(LOCATIONS), dict(LOCATIONS)


def cmd_travel_depart(c: WbipcClient, location_id: int | None = None,
                      locs: tuple[list[int], dict[int, str]] | None = None) -> dict:
    ids, names = locs or _locations(c)
    if location_id is not None:
        if location_id not in ids:
            avail = " / ".join(f"{i} {names[i]}" for i in sorted(ids))
            raise BadLocation(f"当前可用地点：{avail}；收到的是 {location_id}。")
        lid = location_id
    else:
        lid = random.choice(ids)
    return c.http("POST", _API_TRAVEL_DEPART, {"location_id": lid})


def cmd_travel_claim(c: WbipcClient) -> dict:
    return c.http("POST", _API_TRAVEL_CLAIM, {})


def _depart_detail(c: WbipcClient) -> dict:
    """派出后立刻回读旅行状态，取回本次已锁定的积分、时长与到达时间。"""
    try:
        d = _data(cmd_travel_status(c))
    except Exception as e:
        return {"read_error": str(e)}
    loc = d.get("location") or {}
    return {
        "state": d.get("state"),
        "location": loc.get("name"),
        "reward_credit": d.get("reward_credit"),
        "reward_energy": d.get("reward_energy"),
        "duration_hours": d.get("duration_hours"),
        "arrive_at": d.get("arrive_at"),
    }


def _growth_streak(c: WbipcClient) -> dict:
    """只读服务端连登状态（成长中心·活跃地图 GET /activity/growth/streak）。

    这是界面上「已连续登录 N 天」的唯一数据源：streak.days 由服务端按真实登录/签到记录计算，
    与本地脚本运行次数、本地日志条数、以及「Buddy加油站」checkin 接口的 streak_days/cumulative_days
    都无关，禁止用本地计数推断或替代。
    """
    data = _data(c.http("GET", _API_GROWTH_STREAK))
    s = data.get("streak") or {}
    rs = data.get("redemption_status") or {}
    return {
        "source": "GET " + _API_GROWTH_STREAK,
        "streak_days": s.get("days") or 0,
        "month_total_days": s.get("month_total_days") or 0,
        "month_consumed_days": s.get("month_consumed_days") or 0,
        "next_tier": s.get("next_tier"),
        "next_tier_remaining": s.get("next_tier_remaining"),
        "makeup_cards": (data.get("makeup_cards") or {}).get("balance"),
        "tier_status": {t: rs.get(f"tier_{t}_status") for t in _REDEEM_TIERS},
    }


def cmd_status(c: WbipcClient) -> dict:
    return {"checkin": cmd_checkin_status(c), "growth_streak": _growth_streak(c),
            "travel": cmd_travel_status(c)}


def cmd_streak_reward(c: WbipcClient) -> dict:
    """成长中心·活跃地图的「兑换奖励」按钮（连登 7/14/28 天档）。

    这是内嵌 H5（usercenter）里独立的一套活动，靠 /activity/growth/streak 读状态、
    POST /activity/growth/redeem {tier, client_token} 领取，与「Buddy加油站」签到无关。
    幂等由服务端保证：同一档本月重复兑返回 HTTP 409（alreadyClaimedThisMonth），不重复发奖。
    这里先读状态，只对「已解锁且本月未兑」的档位逐档领取，跳过 locked/claimed。
    """
    st = c.http("GET", _API_GROWTH_STREAK)
    data = _data(st)
    streak_obj = data.get("streak") or {}
    streak = streak_obj.get("days") or 0
    rs = data.get("redemption_status") or {}
    tiers_meta = {t.get("tier"): t for t in (rs.get("tiers") or []) if isinstance(t, dict)}

    out = {
        "action": "noop",
        "source": "GET " + _API_GROWTH_STREAK,
        "streak_days": streak,
        "month_total_days": streak_obj.get("month_total_days") or 0,
        "next_tier": streak_obj.get("next_tier"),
        "next_tier_remaining": streak_obj.get("next_tier_remaining"),
        "makeup_cards": (data.get("makeup_cards") or {}).get("balance"),
        "redeemed": [],
        "skipped": [],
    }

    for tier, need_days in _REDEEM_TIERS.items():
        status = rs.get(f"tier_{tier}_status")
        cnt = rs.get(f"tier_{tier}_count") or 0
        meta = tiers_meta.get(tier) or {}
        # 只兑：连登达标 + 服务端标记 available + 本月未兑；其余跳过
        if streak < need_days or status != "available" or cnt > 0:
            out["skipped"].append({"tier": tier, "status": status,
                                   "count": cnt, "reason": "locked_or_claimed"})
            continue
        token = f"redeem-{tier}-{uuid.uuid4()}"
        resp = c.http("POST", _API_GROWTH_REDEEM,
                      {"tier": tier, "client_token": token})
        rstatus = resp.get("status")
        body = resp.get("body") or {}
        if rstatus == 200 and body.get("code") == 0:
            d = body.get("data") or {}
            out["redeemed"].append({
                "tier": tier,
                "credit": d.get("credit_granted") or 0,
                "energy": d.get("energy_granted") or 0,
                "cards": d.get("cards_granted") or 0,
                "chances": d.get("chances_granted") or 0,
                "redemption_id": d.get("redemption_id"),
                "meta": meta,
            })
        elif rstatus == 409 or body.get("code") == 409:
            out["skipped"].append({"tier": tier, "reason": "already_claimed_this_month"})
        else:
            out["skipped"].append({"tier": tier, "reason": "redeem_failed",
                                   "status": rstatus, "code": body.get("code"),
                                   "msg": body.get("msg")})

    if out["redeemed"]:
        out["action"] = "redeem"
    return out


def cmd_lottery(c: WbipcClient, max_draws: int | None = None) -> dict:
    """成长中心·活跃地图的「抽奖」（转盘）。

    POST /activity/growth/lottery/draw {client_token}，token 格式 draw-<uuid>，
    每抽一次消耗一次机会。幂等策略：先读 /lottery/chances 的 balance，
    余额为 0 就跳过（服务端对余额不足返回 400，属正常，不重试）。
    因此重复运行不会重复消耗/重复抽奖——只有兑换新档位产生新次数时才有得抽。
    奖品只有积分/小额实物，均为免费机会所得，不涉及付费/邀请/分享。
    """
    limit = max_draws if isinstance(max_draws, int) else _LOTTERY_MAX_DRAWS

    def balance() -> int:
        r = c.http("GET", _API_LOTTERY_CHANCES)
        d = _data(r)
        try:
            return max(0, int(d.get("balance") or 0))
        except (TypeError, ValueError):
            return 0

    before = balance()
    out = {
        "action": "noop",
        "balance_before": before,
        "balance_after": before,
        "drawn": [],
    }
    if before <= 0:
        out["reason"] = "no_chances"
        return out

    n = 0
    while n < min(before, limit):
        token = f"draw-{uuid.uuid4()}"
        resp = c.http("POST", _API_LOTTERY_DRAW, {"client_token": token})
        rstatus = resp.get("status")
        body = resp.get("body") or {}
        if rstatus == 200 and body.get("code") == 0:
            d = body.get("data") or {}
            out["drawn"].append({
                "prize_name": d.get("prize_name"),
                "prize_type": d.get("prize_type"),
                "credit": d.get("credit_amount") or 0,
                "prize_code": d.get("prize_code"),
                "idempotent_hit": bool(d.get("idempotent_hit")),
                "draw_uuid": d.get("draw_uuid"),
            })
            n += 1
            # 每次抽后重新读余额：余额归零或服务端异常都立即停，不反复重试
            if balance() <= 0:
                break
        else:
            # 400 insufficient lottery chance balance / 503 prize pool 等属正常，停止
            out["stop_reason"] = {"status": rstatus, "code": body.get("code"),
                                  "msg": body.get("msg")}
            break

    out["balance_after"] = balance()
    if out["drawn"]:
        out["action"] = "draw"
    return out


def cmd_travel(c: WbipcClient, location_id: int | None = None) -> dict:
    """智能调度：idle→派出 / traveling→报告到达时间 / arrived→领取后紧接着派出。

    单次运行可在「领取到期旅行」后再派出新旅行：claim 成功后重读状态，
    若已回到 idle 且未达每日上限，就立即 depart，避免领取日空档一天。
    幂等由服务端保证（重复 claim/depart 返回 403 或 daily_limit_reached），不做额外重试。
    """
    status_resp = cmd_travel_status(c)
    data = _data(status_resp)
    state = data.get("state", "unknown")
    # 及时读当前可用地点，供随机选（或校验 --location）；仅在需要派出时才请求 config
    locs = None

    def _ensure_locs():
        nonlocal locs
        if locs is None:
            locs = _locations(c)
        return locs

    if state == "arrived":
        claim_resp = cmd_travel_claim(c)
        body = claim_resp.get("body") or {}
        claimed = claim_resp.get("status") == 200 and body.get("code") == 0
        out = {
            "action": "claim" if claimed else "claim_failed",
            "actions": ["claim"],
            "state": state,
            "state_after": state,
            "claim": claim_resp,
        }
        if not claimed:
            return out
        # 领取成功后重读状态，空闲且未达当日上限则紧接着派出，一趟到底
        after_status = cmd_travel_status(c)
        after = _data(after_status)
        after_state = after.get("state", "unknown")
        out["state_after"] = after_state
        if after_state == "idle" and not after.get("daily_limit_reached"):
            depart_resp = cmd_travel_depart(c, location_id, _ensure_locs())
            out["depart"] = depart_resp
            out["depart_detail"] = _depart_detail(c)
            out["actions"].append("depart")
            out["action"] = "claim_and_depart"
            out["state_after"] = (_data(depart_resp).get("state") or "traveling")
        elif after_state == "idle":
            out["depart_skipped"] = {"reason": "daily_limit_reached"}
        elif after_state == "traveling":
            out["depart_skipped"] = {"reason": "already_traveling"}
        return out
    if state == "idle":
        if data.get("daily_limit_reached"):
            return {"action": "noop", "state": state, "reason": "daily_limit_reached"}
        depart_resp = cmd_travel_depart(c, location_id, _ensure_locs())
        return {"action": "depart", "state": state, "state_after": "traveling",
                "depart": depart_resp, "depart_detail": _depart_detail(c)}
    if state == "traveling":
        return {"action": "noop", "state": state,
                "arrive_at": data.get("arrive_at"),
                "reward_credit": data.get("reward_credit"),
                "location": (data.get("location") or {}).get("name")}
    return {"action": "unknown_state", "raw_status": status_resp}


def cmd_all(c: WbipcClient, location_id: int | None = None) -> dict:
    checkin = cmd_checkin(c)
    streak_reward = cmd_streak_reward(c)
    # 连登天数一律以服务端成长中心连登接口为准（不是本地运行次数，也不是加油站签到接口的口径）
    streak_server = {k: streak_reward.get(k) for k in
                     ("source", "streak_days", "month_total_days",
                      "next_tier", "next_tier_remaining", "makeup_cards")}
    return {
        "checkin": checkin,
        "streak_server": streak_server,
        "streak_reward": streak_reward,
        "lottery": cmd_lottery(c),  # 兑换新档位会产生抽奖次数，紧跟其后抽掉
        "travel": cmd_travel(c, location_id),
    }


# ---------- 错误处理 ----------

def _friendly_error(e: Exception) -> dict:
    """把底层异常翻译成普通用户能看懂的话 + 建议动作。"""
    s = str(e)
    if isinstance(e, BadLocation):
        return {"code": "E_BAD_LOCATION", "message": "指定的地点不在服务端当前可用列表中。",
                "action": "不传 --location 让脚本随机选，或按下面的可用地点 ID 指定。", "detail": s}
    if isinstance(e, FileNotFoundError) or _EP_NAME in s:
        return {"code": "E_NO_ENDPOINT", "message": "找不到 WorkBuddy 的通信端点文件。",
                "action": "请先启动 WorkBuddy 桌面端并完成登录，再运行本脚本。", "detail": s}
    if isinstance(e, OSError):
        we = getattr(e, "winerror", None)
        if we in (2, 53, 231, 233) or "named pipe unavailable" in s:
            return {"code": "E_PIPE_GONE",
                    "message": "命名管道不存在或正忙（WinError "
                               + (str(we) if we is not None else "?") + "）。",
                    "action": "启动并登录 WorkBuddy 桌面端；若有多个实例，先关闭多余的窗口。",
                    "detail": s}
        if we in (109, 232) or isinstance(e, BrokenPipeError):
            return {"code": "E_DISCONNECTED", "message": "命名管道在执行途中断开。",
                    "action": "重跑一次本命令即可；签到和领取都是幂等的，不会重复扣发。",
                    "detail": s}
    if "server proof" in s:
        return {"code": "E_SPOOFED_ENDPOINT",
                "message": "通信端点校验失败（可能被另一个实例占用或端点文件过期）。",
                "action": "关闭多余的 WorkBuddy 窗口；若仍失败，重启 WorkBuddy 桌面端后重试。",
                "detail": s}
    if isinstance(e, TimeoutError) or "timed out" in s or "deadline" in s:
        return {"code": "E_TIMEOUT", "message": "WorkBuddy 响应超时，桌面端可能正忙或已假死。",
                "action": "等 10 秒后重试一次；若连续失败，重启 WorkBuddy 桌面端。", "detail": s}
    if isinstance(e, (ConnectionRefusedError, BrokenPipeError, ConnectionResetError)) \
            or "connection closed" in s or "No such file" in s:
        return {"code": "E_DISCONNECTED",
                "message": "连接在执行途中断开（通常是桌面端正在重启或网络切换）。",
                "action": "重跑一次本命令即可；签到和领取都是幂等的，不会重复扣发。", "detail": s}
    if "请在 WorkBuddy 中登录" in s or "not logged in" in s.lower():
        return {"code": "E_NOT_LOGGED_IN", "message": "WorkBuddy 桌面端尚未登录。",
                "action": "打开 WorkBuddy 完成登录后重试。", "detail": s}
    return {"code": "E_UNEXPECTED", "message": "发生未知错误。",
            "action": "先跑 selftest 自检；若仍失败，带着下面的 detail 反馈。", "detail": s}


TRANSIENT = {"E_DISCONNECTED", "E_TIMEOUT"}


def main():
    if not sys.platform.startswith("win"):
        print(json.dumps({"ok": False, "error": {
            "code": "E_UNSUPPORTED_PLATFORM",
            "message": "wbipc_win.py 仅支持 Windows 命名管道；macOS 请使用 wbipc_mac.py。",
            "action": "在 macOS 上运行 wbipc_mac.py，在 Windows 上运行 wbipc_win.py。"}},
            ensure_ascii=False, indent=2))
        sys.exit(2)
    ap = argparse.ArgumentParser(description="WorkBuddy 每日积分助手（Windows）")
    ap.add_argument("cmd", choices=["status", "checkin", "streak", "lottery", "travel", "all", "selftest"])
    ap.add_argument("--location", type=int, default=None,
                    help="派出旅行的地点 ID（从服务端 travel/config 实时读取）；不指定则从当前可用地点中随机")
    args = ap.parse_args()

    loc = args.location
    if loc is not None and loc <= 0:
        print(json.dumps({"ok": False, "error": {
            "code": "E_BAD_LOCATION",
            "message": f"--location 必须是正整数地点 ID，收到的是 {loc}。",
            "action": "不传 --location 让脚本实时读取并随机选，或传服务端当前可用的地点 ID。"}},
            ensure_ascii=False, indent=2))
        sys.exit(2)

    attempts = 0
    while True:
        try:
            with WbipcClient() as c:
                ack = c.handshake()
                if args.cmd == "selftest":
                    out = cmd_selftest(c, ack)
                elif args.cmd == "status":
                    out = cmd_status(c)
                elif args.cmd == "checkin":
                    out = cmd_checkin(c)
                elif args.cmd == "streak":
                    out = cmd_streak_reward(c)
                elif args.cmd == "lottery":
                    out = cmd_lottery(c)
                elif args.cmd == "travel":
                    out = cmd_travel(c, loc)
                elif args.cmd == "all":
                    out = cmd_all(c, loc)
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as e:
            attempts += 1
            fe = _friendly_error(e)
            transient = fe["code"] in TRANSIENT
            if transient and attempts < 2:
                time.sleep(2)
                continue
            print(json.dumps({"ok": False, "error": fe,
                              "hint": "脚本可重复运行，不会重复领奖；" +
                                      ("已自动重试 1 次仍失败。" if transient else "")},
                             ensure_ascii=False, indent=2))
            sys.exit(1)


if __name__ == "__main__":
    main()
