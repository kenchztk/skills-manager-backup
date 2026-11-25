#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WorkBuddy 每日自动领积分（独立脚本，纯标准库，无第三方依赖）。

流程：
  1. 读取本机已登录 WorkBuddy 的登录态（workbuddy-desktop.info）。
     新版客户端把 accessToken 做了静态加密，磁盘上只有 $wbEncrypted 密文；
     此时自动降级为「从运行中的客户端进程内存恢复明文 JWT」（token_recover.py）。
  2. 每日签到 POST /v2/billing/meter/daily-checkin（接口幂等，当日已签返回「今天已签到」）。
  3. 可选 --travel-auto：派猫猫旅行「先领后派」闭环
     （GET 状态 -> 若 arrived 则 claim -> 若 idle 且未达每日上限则 depart）。
  4. 可选 --status：只读资产总览（不发任何写请求）。

展示增强（v1.4.0）：
  - 连续签到进度：连续天数 / 本周进度 / 距下个里程碑还差几天、可得多少积分。
  - 当前活动信息：活动主题名 + 活动周期。
  - --invite：我的邀请码 + 邀请战绩（只读）。
  - --buddy：Buddy 形象信息（名字 / 稀有度 / 性格，只读）。
  - --status：一次性只读总览（签到进度 + 积分 + 能量 + 旅行 + 邀请 + Buddy）。

安全约束：
  - 只读登录态，绝不打印 / 外传 accessToken。
  - 内存恢复只读进程内存（PROCESS_VM_READ），不写任何进程内存、不落盘 token。
  - 写接口仅限 daily-checkin、travel/claim、travel/depart；不调用兑换 / 抽奖等其它写接口。
  - --status / --invite / --buddy 全程只读，不发任何写请求。
  - 旅行派遣前必查 daily_limit_reached，达上限绝不发写请求。
  - 不修改或删除任何文件（仅向 stdout 输出结果）。
输出：默认打印人类可读摘要；--json 打印机器可读 JSON（供自动化读取）。
"""
from __future__ import annotations

import json
import os
import random
import sys
import urllib.error
import urllib.request

AUTH_FILENAMES = ["workbuddy-desktop.info"]
EXTENSION_DIRS = [os.path.join("CodeBuddyExtension", "Data", "Public", "auth")]
USER_AUTH_DIR = os.path.join(".workbuddy", "auth")

CHECKIN_STATUS_PATH = "/v2/billing/meter/checkin-activity-status"
CHECKIN_PATH = "/v2/billing/meter/daily-checkin"

TRAVEL_DOMAIN = "www.workbuddy.cn"
TRAVEL_STATUS_PATH = "/activity/growth/buddy/travel/status"
TRAVEL_DEPART_PATH = "/activity/growth/buddy/travel/depart"
TRAVEL_CLAIM_PATH = "/activity/growth/buddy/travel/claim"
TRAVEL_CONFIG_PATH = "/activity/growth/buddy/travel/config"
GROWTH_ENERGY_PATH = "/activity/growth/energy"  # GET 能量余额（独立货币，用于派遣 Buddy）
INVITE_CODE_PATH = "/activity/workbuddy/invitation/v2/my-code"           # GET 我的邀请码
INVITE_RECORDS_PATH = "/activity/workbuddy/invitation/v2/invite-records"  # GET 邀请战绩
BUDDY_INFO_PATH = "/activity/growth/buddy/info"                          # GET Buddy 形象信息


def find_login_state():
    """按优先级搜索本机 WorkBuddy 登录态文件，返回首个命中路径或 None。"""
    candidates = []
    for env_key in ("LOCALAPPDATA", "APPDATA"):
        base = os.environ.get(env_key)
        if base:
            for ext in EXTENSION_DIRS:
                candidates.append(os.path.join(base, ext))
    home = os.path.expanduser("~")
    candidates.append(os.path.join(home, "Library", "Application Support",
                                   "CodeBuddyExtension", "Data", "Public", "auth"))
    candidates.append(os.path.join(home, ".config", "CodeBuddyExtension",
                                   "Data", "Public", "auth"))
    candidates.append(os.path.join(home, USER_AUTH_DIR))
    for d in candidates:
        for name in AUTH_FILENAMES:
            p = os.path.join(d, name)
            if os.path.isfile(p):
                return p
    return None


def resolve_access_token(value):
    """把登录态字段解析成明文 token 串。

    新版客户端（2026-09 起）对 ``accessToken`` 做了静态加密，磁盘上是
    ``{"$wbEncrypted": 1, "envelope": "..."}`` 这种结构，读不到明文。
    此时改从「运行中的客户端进程内存」里定位明文 JWT（见 token_recover.py）。
    """
    if isinstance(value, str) and value:
        return value
    try:
        from token_recover import is_encrypted_field, recover_access_token
    except Exception:  # noqa: BLE001
        return None
    if not is_encrypted_field(value):
        return None
    token, detail = recover_access_token()
    if token:
        return token
    raise ValueError(detail)


def load_credentials(path):
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    auth = data.get("auth", {})
    token = resolve_access_token(auth.get("accessToken"))
    domain = auth.get("domain")
    if not token or not domain:
        raise ValueError("登录态缺少 accessToken 或 domain，请先在 WorkBuddy 客户端登录")
    return token, domain


def api_call(host, token, path, method="POST", payload=None):
    """通用接口调用。payload 非 None 时按 JSON 编码发送。"""
    url = "https://" + host + path
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    else:
        body = b"{}" if method == "POST" else None
    req = urllib.request.Request(url, method=method, data=body)
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8", "replace"))
        except Exception:
            return exc.code, {"code": -1, "msg": "HTTP " + str(exc.code)}
    except Exception as exc:  # noqa: BLE001
        return 0, {"code": -1, "msg": str(exc)}


def fetch_status(domain, token):
    st, body = api_call(domain, token, CHECKIN_STATUS_PATH)
    if st != 200 or not isinstance(body, dict) or body.get("code") != 0:
        raise RuntimeError("查询状态失败：HTTP %s, %s" % (st, body.get("msg") if isinstance(body, dict) else body))
    return body.get("data", {})


def do_checkin(domain, token, status=None):
    """自动签到（写接口）。先查后签，幂等安全。

    status 可由调用方预先查好传入，避免重复请求（省一次接口调用）。
    """
    if status is None:
        try:
            status = fetch_status(domain, token)
        except Exception as exc:  # noqa: BLE001
            return {"action": "failed", "success": False, "message": "查询前置状态失败：%s" % exc}
    if status.get("today_checked_in"):
        return {"action": "skipped", "already_checked_in": True, "message": "今日已签到，无需重复打卡"}
    st, chk = api_call(domain, token, CHECKIN_PATH)
    code = chk.get("code") if isinstance(chk, dict) else None
    msg = chk.get("msg") if isinstance(chk, dict) else None
    if st == 200 and code == 0:
        return {"action": "checked_in", "success": True, "message": msg or "签到成功", "data": chk.get("data")}
    if code == 10001 and "已签到" in (msg or ""):
        return {"action": "skipped", "already_checked_in": True, "message": msg or "今日已签到"}
    return {"action": "failed", "success": False, "message": msg or ("HTTP %s" % st), "code": code}


# ===== 派猫猫旅行（Buddy Travel，域名 www.workbuddy.cn，不带 /v2 前缀）=====

def _travel_get(token, path):
    try:
        st, body = api_call(TRAVEL_DOMAIN, token, path, method="GET")
        if st != 200 or not isinstance(body, dict) or body.get("code") != 0:
            return None
        return body.get("data")
    except Exception:  # noqa: BLE001
        return None


def travel_claim(token):
    """领取已到达旅行的积分（写接口）。"""
    try:
        st, body = api_call(TRAVEL_DOMAIN, token, TRAVEL_CLAIM_PATH, method="POST", payload={})
    except Exception as exc:  # noqa: BLE001
        return {"action": "failed", "success": False, "message": str(exc)}
    if st == 200 and isinstance(body, dict) and body.get("code") == 0:
        data = body.get("data") or {}
        credit = data.get("reward_credit")
        return {"action": "claimed", "success": True, "reward_credit": credit,
                "message": "已领取旅行奖励 +%s 积分" % (credit if credit is not None else "?")}
    return {"action": "failed", "success": False,
            "message": (body.get("msg") if isinstance(body, dict) else None) or ("HTTP %s" % st),
            "code": body.get("code") if isinstance(body, dict) else None}


def travel_depart(token, location_id=None, locations=None):
    """派出 Buddy 旅行（写接口）。location_id 为空时从可选地点中随机。"""
    chosen = location_id
    if chosen is None:
        ids = [loc.get("id") for loc in (locations or []) if loc.get("id") is not None]
        if not ids:
            return {"action": "failed", "success": False, "message": "未获取可选地点列表，跳过派遣"}
        chosen = random.choice(ids)
    try:
        st, body = api_call(TRAVEL_DOMAIN, token, TRAVEL_DEPART_PATH,
                            method="POST", payload={"location_id": chosen})
    except Exception as exc:  # noqa: BLE001
        return {"action": "failed", "success": False, "location_id": chosen, "message": str(exc)}
    if st == 200 and isinstance(body, dict) and body.get("code") == 0:
        data = body.get("data") or {}
        loc = data.get("location") or {}
        return {"action": "departed", "success": True, "location_id": chosen,
                "location_name": loc.get("name"),
                "message": "已派出 Buddy 前往【%s】" % (loc.get("name") or ("地点 %s" % chosen))}
    return {"action": "failed", "success": False, "location_id": chosen,
            "message": (body.get("msg") if isinstance(body, dict) else None) or ("HTTP %s" % st),
            "code": body.get("code") if isinstance(body, dict) else None}


def fetch_energy(token):
    """读取能量余额（GET，独立货币，用于派遣 Buddy）。失败返回 None。"""
    try:
        st, body = api_call(TRAVEL_DOMAIN, token, GROWTH_ENERGY_PATH, method="GET")
        if st != 200 or not isinstance(body, dict) or body.get("code") != 0:
            return None
        return body.get("data") or {}
    except Exception:  # noqa: BLE001
        return None


def travel_auto(token, location_id=None):
    """派猫猫旅行全自动闭环（写操作）：先领取、后派遣。

    返回中含 claimed_credit（本次实际领取积分）与 pending_credit（若仍有 Buddy 已到达待领取）。
    """
    log = []
    claimed_credit = 0
    status = _travel_get(token, TRAVEL_STATUS_PATH)
    if status is None:
        return {"success": False, "available": False, "log": ["查询旅行状态失败，已跳过旅行写操作"],
                "claimed_credit": 0, "pending_credit": None}
    pending = status.get("reward_credit")
    if status.get("state") == "arrived":
        r = travel_claim(token)
        log.append(r.get("message") or r.get("action"))
        if r.get("action") == "claimed":
            claimed_credit += (r.get("reward_credit") or 0)
            fresh = _travel_get(token, TRAVEL_STATUS_PATH)
            if fresh is not None:
                status = fresh
            pending = status.get("reward_credit")
    if status.get("daily_limit_reached"):
        log.append("今日派遣次数已用完，跳过派遣")
    elif status.get("state") in (None, "", "idle"):
        config = _travel_get(token, TRAVEL_CONFIG_PATH) or {}
        r = travel_depart(token, location_id, config.get("locations") or [])
        log.append(r.get("message") or r.get("action"))
    else:
        log.append("Buddy 正在旅行中，无需派遣")
    pending_credit = pending if status.get("state") == "arrived" else None
    return {"success": True, "available": True, "log": log,
            "claimed_credit": claimed_credit, "pending_credit": pending_credit}


# ===== 只读展示类（邀请 / Buddy / 连续签到进度），全部零写入 =====

def _growth_get(token, path):
    """GET 只读接口（域名 www.workbuddy.cn），失败返回 None。"""
    try:
        st, body = api_call(TRAVEL_DOMAIN, token, path, method="GET")
        if st != 200 or not isinstance(body, dict) or body.get("code") != 0:
            return None
        return body.get("data")
    except Exception:  # noqa: BLE001
        return None


def extract_streak(status):
    """从签到状态里整理连续签到进度（纯本地整理，不发额外请求）。"""
    if not isinstance(status, dict):
        return None
    return {
        "streak_days": status.get("streak_days") or 0,
        "today_checked_in": bool(status.get("today_checked_in")),
        "week_checkin_days": status.get("week_checkin_days") or 0,
        "week_progress": status.get("week_progress") or [],
        "is_streak_day": bool(status.get("is_streak_day")),
        "next_streak_day": status.get("next_streak_day") or 0,
        "streak_bonus_days": status.get("streak_bonus_days") or 0,
        "streak_bonus_credit": status.get("streak_bonus_credit") or 0,
        "theme_name": status.get("theme_name") or "",
        "activity_name": status.get("activity_name") or "",
        "end_time": status.get("end_time") or "",
    }


def fetch_invite(token):
    """我的邀请码 + 邀请战绩（纯只读）。"""
    code = _growth_get(token, INVITE_CODE_PATH) or {}
    rec = _growth_get(token, INVITE_RECORDS_PATH) or {}
    if not code and not rec:
        return None
    return {
        "invite_code": code.get("invite_code") or "",
        "expires_at": code.get("expires_at") or "",
        "total_invited": rec.get("total_invited") or 0,
        "total_used": rec.get("total_used") or 0,
        "total_credits": rec.get("total_credits") or 0,
    }


def fetch_buddy(token):
    """Buddy 形象信息（纯只读）。"""
    data = _growth_get(token, BUDDY_INFO_PATH)
    if not isinstance(data, dict):
        return None
    b = data.get("buddy") or {}
    if not isinstance(b, dict) or not b.get("name"):
        return None
    return {
        "name": b.get("name") or "",
        "rarity": b.get("rarity") or "",
        "personality": b.get("personality") or "",
        "soul_desc": b.get("soul_desc") or "",
    }


def print_streak_block(streak):
    """打印连续签到进度 + 当前活动信息。"""
    if not streak:
        return
    days = streak.get("streak_days") or 0
    week = streak.get("week_checkin_days") or 0
    total = len(streak.get("week_progress") or []) or 7
    line = "连续签到：%s 天 · 本周 %s/%s" % (days, week, total)
    nxt = streak.get("next_streak_day") or 0
    bonus_days = streak.get("streak_bonus_days") or 0
    bonus_credit = streak.get("streak_bonus_credit") or 0
    if bonus_days and bonus_credit:
        remain = max(bonus_days - days, 0)
        line += " · 再签 %s 天可得额外 %s 积分" % (remain, bonus_credit)
    elif nxt:
        line += " · 下个里程碑：第 %s 天" % nxt
    if streak.get("is_streak_day"):
        line += " · 今天是里程碑日"
    print(line)
    theme = streak.get("theme_name") or ""
    act = streak.get("activity_name") or ""
    if theme or act:
        info = " · ".join(x for x in (theme, act) if x)
        end = streak.get("end_time") or ""
        if end:
            info += "（活动至 %s）" % end
        print("当前活动：%s" % info)


def print_travel_line(travel):
    """打印旅行状态（只读总览用）。"""
    if not travel:
        return
    state = travel.get("state") or ""
    zh = {"idle": "空闲（可派遣）", "traveling": "旅行中", "arrived": "已到达待领取"}.get(state) or (state or "未知")
    line = "旅行状态：%s" % zh
    if travel.get("daily_limit_reached"):
        line += " · 今日派遣次数已用完"
    if travel.get("pending_credit"):
        line += " · 待领取 %s 积分" % travel["pending_credit"]
    print(line)


def print_invite_block(invite):
    """打印邀请码 + 邀请战绩。"""
    if not invite:
        return
    if invite.get("invite_code"):
        print("我的邀请码：%s" % invite["invite_code"])
    print("邀请战绩：已邀请 %s 人 · 已使用 %s · 累计获得 %s 积分"
          % (invite.get("total_invited", 0),
             invite.get("total_used", 0),
             invite.get("total_credits", 0)))


def main():
    args = sys.argv[1:]
    as_json = "--json" in args
    travel_auto_on = "--travel-auto" in args
    status_only = "--status" in args                     # 只读总览，不发任何写请求
    want_invite = "--invite" in args or status_only      # 邀请码 + 战绩（只读）
    want_buddy = "--buddy" in args or status_only        # Buddy 形象信息（只读）
    location_id = None
    for idx, arg in enumerate(args):
        if arg == "--location" and idx + 1 < len(args):
            try:
                location_id = int(args[idx + 1])
            except ValueError:
                sys.stderr.write("[travel] --location 需为整数，已忽略\n")

    path = find_login_state()
    if not path:
        msg = "未找到本机登录态文件，请先在 WorkBuddy 客户端登录。"
        print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False) if as_json else msg)
        return 1

    try:
        token, domain = load_credentials(path)
    except Exception as exc:  # noqa: BLE001
        msg = "读取登录态失败：%s" % exc
        print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False) if as_json else msg)
        return 1

    # 签到状态只查一次：既用于「是否已签」判断，也用于余额与连续进度展示
    status_error = None
    try:
        status_data = fetch_status(domain, token)
    except Exception as exc:  # noqa: BLE001
        status_data, status_error = None, str(exc)

    streak = extract_streak(status_data) if status_data else None
    balance = status_data.get("total_credits") if status_data else None

    invite = fetch_invite(token) if want_invite else None
    buddy = fetch_buddy(token) if want_buddy else None
    energy = fetch_energy(token)
    energy_balance = (energy or {}).get("balance") if energy else None

    # ===== 只读总览模式：全程不发写请求 =====
    if status_only:
        raw_travel = _travel_get(token, TRAVEL_STATUS_PATH)
        travel_view = None
        if isinstance(raw_travel, dict):
            travel_view = dict(raw_travel)
            travel_view["pending_credit"] = raw_travel.get("reward_credit")
        out = {
            "ok": status_data is not None,
            "mode": "status",
            "streak": streak,
            "travel": travel_view,
            "total_credits": balance,
            "energy_balance": energy_balance,
            "invite": invite,
            "buddy": buddy,
        }
        if status_error:
            out["status_error"] = status_error
        if as_json:
            print(json.dumps(out, ensure_ascii=False, indent=2))
        else:
            print("== WorkBuddy 资产总览（只读）==")
            if streak:
                print_streak_block(streak)
            else:
                print("签到状态：查询失败 - %s" % (status_error or "未知"))
            print_travel_line(travel_view)
            if balance is not None:
                print("加油站活动积分：%s（签到累计池，非账户可用余额）" % balance)
            if energy_balance is not None:
                print("能量余额：%s（用于派遣 Buddy）" % energy_balance)
            if invite:
                print_invite_block(invite)
            if buddy:
                print("Buddy：%s（%s · %s）" % (buddy.get("name", ""), buddy.get("rarity", ""),
                                              buddy.get("personality", "")))
            print("（本次为只读总览，未执行任何签到 / 旅行写入）")
        return 0 if status_data is not None else 1

    result = do_checkin(domain, token, status=status_data)
    travel = travel_auto(token, location_id) if travel_auto_on else None

    # 本次真的签上了才会改变连续天数/余额，此时补查一次以展示最新进度
    if result.get("action") == "checked_in":
        try:
            fresh = fetch_status(domain, token)
            status_data = fresh
            streak = extract_streak(fresh)
            balance = fresh.get("total_credits")
        except Exception:  # noqa: BLE001
            pass

    out = {
        "ok": result.get("action") != "failed",
        "checkin": result,
        "streak": streak,
        "travel": travel,
        "total_credits": balance,
        "energy_balance": energy_balance,
        "invite": invite,
        "buddy": buddy,
    }
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print("== WorkBuddy 每日领积分 ==")
        act = result.get("action")
        if act == "checked_in":
            print("签到：成功（%s）" % result.get("message", ""))
        elif act == "skipped":
            print("签到：今日已签到，跳过")
        else:
            print("签到：失败 - %s" % result.get("message", "未知"))
        if streak:
            print_streak_block(streak)
        if travel:
            for line in (travel.get("log") or []):
                print("旅行：" + line)
            if travel.get("claimed_credit"):
                print("本次旅行领取：+%s 积分（已到账）" % travel["claimed_credit"])
            if travel.get("pending_credit"):
                print("待领取：还有 %s 积分（Buddy 已到达，下次运行自动领取）" % travel["pending_credit"])
        if balance is not None:
            print("加油站活动积分：%s（签到累计池，非账户可用余额）" % balance)
        if energy_balance is not None:
            print("能量余额：%s（用于派遣 Buddy）" % energy_balance)
        if invite:
            print_invite_block(invite)
        if buddy:
            print("Buddy：%s（%s · %s）" % (buddy.get("name", ""), buddy.get("rarity", ""),
                                          buddy.get("personality", "")))
    return 0 if result.get("action") != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
