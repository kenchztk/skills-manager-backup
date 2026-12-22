#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LobsterAI（有道龙虾）每日签到脚本（接口直签，无需 GUI 点击 / OCR）。

原理（逆向自 LobsterAI 客户端 2026.12.17 的 main.js 与开源仓库源码）：
  1. 以只读方式打开客户端本地 KV 库 lobsterai.sqlite，读取 kv 表里的
     ``auth_tokens``（JSON：{accessToken, refreshToken}），不修改、不回写。
  2. GET  {base}/api/client-activities/slot?placement=desktop_sidebar
          &clientVersion=<ver>&containerApiVersion=2&platform=<plat>
      → 拿到当前生效的活动 descriptor（activityCode、configRevision）。
  3. GET  {base}/api/client-activities/{activityCode}/context?configRevision=N
      → 查看今日是否已签到（state.claimedToday）。
  4. 未签到则 POST {base}/api/client-activities/{activityCode}/actions/check_in
     body: {"configRevision": N, "idempotencyKey": "...", "payload": {}}
     → 领取当日积分（默认 100 积分），服务端对重复领取返回 code=51104。

鉴权：Authorization: Bearer <accessToken>（与客户端一致的登录态）。
      accessToken 是 JWT，脚本只读取其 exp 判断是否过期，绝不打印/落盘。

用法：
  python3 lobsterai_checkin.py              # 查询 + 签到（默认）
  python3 lobsterai_checkin.py --status     # 只读：只查询今日状态，不签到
  python3 lobsterai_checkin.py --json       # 机器可读 JSON 输出
  python3 lobsterai_checkin.py --base-url URL   # 覆盖服务端地址（默认生产环境）
  python3 lobsterai_checkin.py --help

退出码：0 成功（含“今日已签到”跳过）；1 失败。
"""

import argparse
import base64
import json
import os
import plistlib
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

DEFAULT_BASE_URL = "https://lobsterai-server.youdao.com"
APP_BUNDLE = "/Applications/LobsterAI.app"
APP_NAME = "LobsterAI"
PLACEMENT = "desktop_sidebar"
CONTAINER_API_VERSION = 2
HTTP_TIMEOUT = 20
MAX_RETRY = 1

# 服务端业务码（src/shared/activity/constants.ts）
CODE_OK = 0
CODE_ALREADY_CLAIMED = 51104
CODE_LOGIN_REQUIRED = 51102
CODE_REVISION_MISMATCH = 51106


# ---------------------------------------------------------------- 路径与登录态

def _user_data_dirs():
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        return [os.path.join(home, "Library", "Application Support", APP_NAME)]
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
        return [os.path.join(base, APP_NAME)]
    return [os.path.join(home, ".config", APP_NAME)]


def find_db_path():
    for d in _user_data_dirs():
        p = os.path.join(d, "lobsterai.sqlite")
        if os.path.isfile(p):
            return p
    return None


def read_tokens(db_path):
    """只读打开 sqlite，读取 kv.auth_tokens。返回 (access_token, refresh_token)。"""
    uri = "file:%s?mode=ro" % urllib.parse.quote(db_path)
    con = sqlite3.connect(uri, uri=True, timeout=5)
    try:
        row = con.execute(
            "SELECT value FROM kv WHERE key = 'auth_tokens'").fetchone()
    finally:
        con.close()
    if not row or not row[0]:
        raise RuntimeError("未找到登录态（kv.auth_tokens 为空），请先在 LobsterAI 客户端登录")
    try:
        data = json.loads(row[0])
    except Exception as e:
        raise RuntimeError("登录态解析失败：%s" % e)
    token = data.get("accessToken")
    if not isinstance(token, str) or not token.strip():
        raise RuntimeError("登录态中没有 accessToken，请先在 LobsterAI 客户端登录")
    return token, data.get("refreshToken")


def jwt_exp(token):
    """解析 JWT payload 的 exp（秒级时间戳）；非 JWT 或解析失败返回 None。"""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
        exp = claims.get("exp")
        return int(exp) if exp else None
    except Exception:
        return None


def detect_client_version():
    """读取本机 LobsterAI 客户端版本；失败时回退到已知版本。"""
    try:
        if sys.platform == "darwin":
            plist = os.path.join(APP_BUNDLE, "Contents", "Info.plist")
            with open(plist, "rb") as f:
                return str(plistlib.load(f).get("CFBundleShortVersionString") or "")
        if sys.platform.startswith("win"):
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command",
                 "(Get-Item '%APPDATA%\\..\\Local\\Programs\\LobsterAI\\LobsterAI.exe')"
                 ".VersionInfo.ProductVersion"],
                stderr=subprocess.DEVNULL, timeout=5)
            return out.decode(errors="ignore").strip()
    except Exception:
        pass
    return "2026.12.17"


def platform_name():
    if sys.platform == "darwin":
        return "darwin"
    if sys.platform.startswith("win"):
        return "win32"
    return "linux"


# ---------------------------------------------------------------------- HTTP

def api_request(base, path, token, method="GET", payload=None):
    url = base.rstrip("/") + path
    data = None
    headers = {
        "Authorization": "Bearer %s" % token,
        "Accept": "application/json",
        "X-LobsterAI-Client-Version": detect_client_version(),
        "User-Agent": "LobsterAI-Checkin-Script/1.0",
    }
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            body = resp.read().decode("utf-8", "replace")
            try:
                return resp.status, json.loads(body)
            except json.JSONDecodeError:
                return resp.status, {"raw": body[:500]}
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", "replace")
            try:
                return e.code, json.loads(body)
            except json.JSONDecodeError:
                return e.code, {"raw": body[:500]}
        except Exception:
            return e.code, {"raw": ""}


def _is_ok(status, body):
    return 200 <= status < 300 and isinstance(body, dict) and body.get("code") == CODE_OK


# -------------------------------------------------------------------- 业务流

def query_status(base, token, client_version):
    """只读查询：slot → context。返回 (descriptor, context) 或抛错。"""
    q = urllib.parse.urlencode({
        "placement": PLACEMENT,
        "clientVersion": client_version,
        "containerApiVersion": str(CONTAINER_API_VERSION),
        "platform": platform_name(),
    })
    status, slot = api_request(base, "/api/client-activities/slot?" + q, token)
    if not _is_ok(status, slot):
        raise RuntimeError(_err_text("查询活动槽位失败", status, slot))
    data = slot.get("data") or {}
    activity = data.get("activity")
    if data.get("slotState") != "available" or not activity:
        raise RuntimeError("当前没有可用的签到活动（slotState=%s）" % data.get("slotState"))
    code = activity.get("activityCode")
    revision = activity.get("configRevision")
    if not code or not isinstance(revision, int):
        raise RuntimeError("活动描述缺少 activityCode/configRevision")

    q2 = urllib.parse.urlencode({"configRevision": str(revision)})
    status, ctx = api_request(
        base, "/api/client-activities/%s/context?%s"
        % (urllib.parse.quote(code, safe=""), q2), token)
    if not _is_ok(status, ctx):
        raise RuntimeError(_err_text("查询签到状态失败", status, ctx))
    return activity, ctx.get("data") or {}


def _err_text(prefix, status, body):
    msg = ""
    if isinstance(body, dict):
        msg = body.get("message") or body.get("error") or body.get("raw") or ""
    return "%s：HTTP %s%s" % (prefix, status, ("（%s）" % msg) if msg else "")


def claim(base, token, activity, context):
    code = activity["activityCode"]
    revision = activity["configRevision"]
    payload = {
        "configRevision": revision,
        "idempotencyKey": "lobsterai-checkin-%s" % uuid.uuid4(),
        "payload": {},
    }
    path = "/api/client-activities/%s/actions/check_in" % urllib.parse.quote(code, safe="")
    return api_request(base, path, token, method="POST", payload=payload)


def run(status_only=False):
    result = {
        "status": "unknown",
        "action": None,
        "points": None,
        "claimed_today": None,
        "claimed_days": None,
        "reward_credits": None,
        "msg": "",
        "detail": {},
    }
    try:
        db_path = find_db_path()
        if not db_path:
            raise RuntimeError("未找到 lobsterai.sqlite，请确认已安装并启动过 LobsterAI 客户端")
        result["detail"]["db_path"] = db_path
        token, _refresh = read_tokens(db_path)
        exp = jwt_exp(token)
        if exp is not None:
            left = exp - int(time.time())
            result["detail"]["token_expires_in_days"] = round(left / 86400.0, 1)
            if left <= 60:
                raise RuntimeError("登录凭证已过期，请打开 LobsterAI 客户端（会自动刷新登录态）后重试")

        base = os.environ.get("LOBSTER_SERVER_BASE_URL") or DEFAULT_BASE_URL
        result["detail"]["base_url"] = base
        version = detect_client_version()

        activity, ctx = query_status(base, token, version)
        st = ctx.get("state") or {}
        result["claimed_today"] = st.get("claimedToday")
        result["claimed_days"] = st.get("claimedDays")
        result["reward_credits"] = st.get("rewardCredits")
        result["detail"]["activity_code"] = activity.get("activityCode")
        result["detail"]["config_revision"] = activity.get("configRevision")
        result["detail"]["timezone"] = st.get("timezone")
        result["detail"]["claimed_credits"] = st.get("claimedCredits")

        if ctx.get("lifecycleState") != "active":
            result.update(status="ok", action="skip_inactive",
                          msg="签到活动当前不可用（lifecycleState=%s）" % ctx.get("lifecycleState"))
            return result
        if not ctx.get("authenticated"):
            raise RuntimeError("服务端未识别登录态（authenticated=false），请重新登录客户端")

        if status_only:
            result.update(status="ok", action="skip_status_only",
                          msg="状态查询成功（未执行签到）")
            return result

        if st.get("claimedToday") is True:
            result.update(status="ok", action="skip_already_signed",
                          msg="今日已签到，无需重复领取")
            return result
        if "check_in" not in (ctx.get("actions") or []):
            result.update(status="ok", action="skip_no_action",
                          msg="当前活动不支持 check_in 动作")
            return result

        # 领取（最多重试 MAX_RETRY 次网络错误；业务码已领取直接按成功处理）
        last_err = None
        for attempt in range(MAX_RETRY + 1):
            try:
                http, body = claim(base, token, activity, ctx)
            except Exception as e:  # 网络异常
                last_err = "网络错误：%s" % e
                if attempt < MAX_RETRY:
                    time.sleep(2)
                    continue
                break
            code = body.get("code") if isinstance(body, dict) else None
            if http == 200 and code == CODE_OK:
                data = body.get("data") or {}
                res = data.get("result") or {}
                granted = res.get("creditsGranted")
                result["points"] = granted
                result.update(status="ok", action="clicked",
                              msg="签到成功" + (("，+%s 积分" % granted) if granted else ""))
                result["claimed_today"] = True
                return result
            if code == CODE_ALREADY_CLAIMED:
                result.update(status="ok", action="skip_already_signed",
                              msg="今日已签到（服务端返回已领取 51104）")
                result["claimed_today"] = True
                return result
            if code == CODE_LOGIN_REQUIRED:
                raise RuntimeError("登录态失效（51102 LoginRequired），请在客户端重新登录")
            if code == CODE_REVISION_MISMATCH:
                raise RuntimeError("活动配置已更新（51106 RevisionMismatch），请重试脚本")
            last_err = _err_text("领取失败", http, body)
            break
        result.update(status="error", action="failed", msg=last_err or "领取失败")
        return result
    except Exception as e:
        result.update(status="error", msg=str(e))
        return result


def write_log(res):
    try:
        log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "checkin.log")
        ts = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
        line = json.dumps({
            "time": ts,
            "status": res.get("status"),
            "action": res.get("action"),
            "points": res.get("points"),
            "msg": res.get("msg"),
        }, ensure_ascii=False)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser(description="LobsterAI（有道龙虾）每日签到脚本")
    parser.add_argument("--status", action="store_true", help="只读查询今日签到状态")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--base-url", default=None, help="覆盖服务端地址")
    parser.add_argument("--no-log", action="store_true", help="不写 checkin.log")
    args = parser.parse_args()

    if args.base_url:
        os.environ["LOBSTER_SERVER_BASE_URL"] = args.base_url

    res = run(status_only=args.status)
    if not args.no_log:
        write_log(res)

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        extra = ""
        if res.get("claimed_days") is not None:
            extra = "；已累计签到 %s 天，今日奖励 %s 积分" % (
                res.get("claimed_days"), res.get("reward_credits"))
        print("%s%s%s" % ("[OK] " if res.get("status") == "ok" else "[FAIL] ",
                          res.get("msg") or "", extra))

    return 0 if res.get("status") == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
