#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从运行中的 WorkBuddy 客户端进程内存里，定位明文 accessToken（纯标准库）。

背景：
  WorkBuddy 客户端（2026-09 之后的版本）把 ``workbuddy-desktop.info`` 里的
  ``accessToken`` / ``refreshToken`` 字段做了静态加密（``$wbEncrypted`` /
  AES-256-GCM，密钥由客户端在原生存储里持有），磁盘上再也读不到明文。
  但客户端运行时必须把 token 解出来发请求，所以**进程内存里必然有明文 JWT**。

本模块的做法：
  枚举客户端相关进程 -> 只读扫描可读内存 -> 抓 JWT 形态的候选串 ->
  用**只读**接口（checkin-activity-status）试打一次，返回真正可用的那一个。

安全约束：
  - 只读内存（PROCESS_VM_READ），不写任何进程内存。
  - 绝不打印 / 外传 token 本体，对外只暴露掩码与长度。
  - 只用只读接口验证，不发任何写请求。
  - 不落盘、不修改或删除任何文件。

独立运行（诊断用，只打印掩码）：
  python token_recover.py
"""
from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wt
import json
import sys
import urllib.error
import urllib.request

# ===== 常量 =====
ENC_MARKER = "$wbEncrypted"

PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MEM_COMMIT = 0x1000
PAGE_READABLE = {0x02, 0x04, 0x08, 0x20, 0x40, 0x80}

TH32CS_SNAPPROCESS = 0x00000002
MAX_PATH = 260
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

VERIFY_HOST = "www.codebuddy.cn"
VERIFY_PATH = "/v2/billing/meter/checkin-activity-status"

JWT_START_ASCII = b"eyJhbGciOi"
JWT_START_UTF16 = b"e\x00y\x00J\x00h\x00b\x00G\x00c\x00i\x00O\x00i\x00"
B64URL = set(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.")

_TOKEN_CACHE = []
_TOKEN_DETAIL = ""


def is_encrypted_field(value):
    """判断某个登录态字段是不是客户端的 at-rest 加密包装。"""
    if isinstance(value, dict):
        return value.get(ENC_MARKER) == 1 or "envelope" in value
    if isinstance(value, str):
        return value.startswith("{" + '"' + ENC_MARKER)
    return False


def mask(token):
    """只输出可用于比对的掩码，绝不输出可用凭据。"""
    if isinstance(token, bytes):
        token = token.decode("ascii", "replace")
    return "%s...%s(len=%d)" % (token[:6], token[-4:], len(token))


class _PROCESSENTRY32(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD),
                ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", ctypes.c_char * MAX_PATH)]


class _MEMORY_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                ("AllocationProtect", wt.DWORD), ("RegionSize", ctypes.c_size_t),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD)]


def _k32():
    """延迟取 kernel32，便于在非 Windows 平台给出可读报错。"""
    if sys.platform != "win32":
        raise RuntimeError("token 内存恢复仅支持 Windows")
    return ctypes.windll.kernel32


def list_client_pids():
    """枚举所有可执行路径含 workbuddy 的进程，返回 [(pid, exe_path)]。"""
    k32 = _k32()
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    out = []
    if snap == INVALID_HANDLE_VALUE:
        return out
    buf = ctypes.create_unicode_buffer(1024)
    try:
        entry = _PROCESSENTRY32()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32)
        ok = k32.Process32First(snap, ctypes.byref(entry))
        while ok:
            pid = entry.th32ProcessID
            if pid:
                handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
                if handle:
                    size = wt.DWORD(1024)
                    if k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                        if "workbuddy" in buf.value.lower():
                            out.append((pid, buf.value))
                    k32.CloseHandle(handle)
            ok = k32.Process32Next(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return out


def _b64url_ok(part):
    try:
        base64.urlsafe_b64decode(part + b"=" * (-len(part) % 4))
        return True
    except Exception:  # noqa: BLE001
        return False


def _jwt_ok(cand):
    """三段式 + 前两段可解出 JSON，才算真 JWT。"""
    parts = cand.split(b".")
    if len(parts) != 3 or not all(parts):
        return False
    if not all(_b64url_ok(p) for p in parts):
        return False
    for p in parts[:2]:
        try:
            json.loads(base64.urlsafe_b64decode(p + b"=" * (-len(p) % 4)))
        except Exception:  # noqa: BLE001
            return False
    return True


def _extract_jwts(data):
    """从一段内存里抽出所有 JWT 形态的候选串（只看内容，不打印）。"""
    found = []
    for needle, enc in ((JWT_START_ASCII, "ascii"), (JWT_START_UTF16, "utf16")):
        start = 0
        n = len(data)
        while True:
            i = data.find(needle, start)
            if i < 0:
                break
            j = i
            if enc == "ascii":
                limit = min(n, i + 8000)
                while j < limit and data[j] in B64URL:
                    j += 1
                cand = data[i:j]
            else:
                limit = min(n, i + 16000)
                while j + 1 < limit and data[j] != 0 and data[j] in B64URL and data[j + 1] == 0:
                    j += 2
                cand = data[i:j].decode("utf-16-le", "ignore").encode("ascii", "ignore")
            if 600 <= len(cand) <= 8000 and _jwt_ok(cand):
                found.append(cand)
            start = i + 1
    return found


def _scan_pid(pid):
    """只读扫描单个进程的可读内存，返回 JWT 候选列表。"""
    k32 = _k32()
    handle = k32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        handle = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
    if not handle:
        return None, "open-failed(err=%d)" % k32.GetLastError()
    hits = []
    try:
        addr = 0
        max_addr = 0x7FFFFFFEFFFF
        mbi = _MEMORY_BASIC_INFORMATION()
        while addr < max_addr:
            if not k32.VirtualQueryEx(handle, ctypes.c_void_p(addr),
                                      ctypes.byref(mbi), ctypes.sizeof(mbi)):
                break
            base = mbi.BaseAddress or 0
            size = mbi.RegionSize
            if mbi.State == MEM_COMMIT and mbi.Protect in PAGE_READABLE and size > 0:
                cap = min(size, 64 * 1024 * 1024)
                buf = ctypes.create_string_buffer(cap)
                off = 0
                while off < size:
                    rs = min(cap, size - off)
                    read = ctypes.c_size_t(0)
                    ok = k32.ReadProcessMemory(handle, ctypes.c_void_p(base + off),
                                               buf, rs, ctypes.byref(read))
                    if not ok or read.value == 0:
                        break
                    hits.extend(_extract_jwts(buf.raw[:read.value]))
                    off += read.value
            addr = base + size
            if addr <= (mbi.BaseAddress or 0):
                break
    finally:
        k32.CloseHandle(handle)
    return hits, None


def _verify(token):
    """用只读状态接口试打一次，确认该 JWT 是不是可用的 accessToken。"""
    url = "https://" + VERIFY_HOST + VERIFY_PATH
    req = urllib.request.Request(url, method="POST", data=b"{}")
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001
            return exc.code, {"code": -1, "msg": "HTTP %s" % exc.code}
    except Exception as exc:  # noqa: BLE001
        return 0, {"code": -1, "msg": str(exc)}


def recover_access_token(verbose=False):
    """从客户端进程内存恢复明文 accessToken。

    返回 (token, detail)。成功时 token 为明文串（调用方自行保管，禁止打印）；
    失败时 token 为 None，detail 是可直接展示给用户的原因说明。
    """
    global _TOKEN_DETAIL
    if _TOKEN_CACHE:
        return _TOKEN_CACHE[0], _TOKEN_DETAIL
    if sys.platform != "win32":
        _TOKEN_DETAIL = "当前系统不支持内存恢复（仅 Windows）"
        return None, _TOKEN_DETAIL

    try:
        procs = list_client_pids()
    except Exception as exc:  # noqa: BLE001
        _TOKEN_DETAIL = "枚举客户端进程失败：%s" % exc
        return None, _TOKEN_DETAIL

    if not procs:
        _TOKEN_DETAIL = "未发现运行中的 WorkBuddy 客户端进程，请先启动并登录客户端"
        return None, _TOKEN_DETAIL

    candidates = []
    for pid, _path in procs:
        try:
            hits, err = _scan_pid(pid)
        except Exception as exc:  # noqa: BLE001
            if verbose:
                sys.stderr.write("[token] PID %s 扫描异常：%s\n" % (pid, exc))
            continue
        if err:
            if verbose:
                sys.stderr.write("[token] PID %s %s\n" % (pid, err))
            continue
        for tok in hits:
            if tok not in candidates:
                candidates.append(tok)

    if not candidates:
        _TOKEN_DETAIL = ("客户端进程内存中未找到 JWT 形态的凭据（扫描进程 %d 个），"
                         "请确认客户端已登录" % len(procs))
        return None, _TOKEN_DETAIL

    for tok in candidates:
        text = tok.decode("ascii", "replace")
        status, payload = _verify(text)
        code = payload.get("code") if isinstance(payload, dict) else None
        if verbose:
            sys.stderr.write("[token] 候选 %s -> HTTP %s code=%s\n" % (mask(text), status, code))
        if status == 200 and code == 0:
            _TOKEN_CACHE.append(text)
            _TOKEN_DETAIL = "已从客户端进程内存恢复 accessToken（%s）" % mask(text)
            return text, _TOKEN_DETAIL

    _TOKEN_DETAIL = ("内存中找到 %d 个 JWT 候选，但均未通过有效性校验，"
                     "可能登录态已过期，请在客户端重新登录" % len(candidates))
    return None, _TOKEN_DETAIL


def main():
    token, detail = recover_access_token(verbose=True)
    print("结论：%s" % detail)
    if not token:
        return 1
    status, payload = _verify(token)
    data = (payload or {}).get("data") or {}
    print("只读校验：HTTP %s code=%s" % (status, (payload or {}).get("code")))
    print("today_checked_in=%s total_credits=%s"
          % (data.get("today_checked_in"), data.get("total_credits")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
