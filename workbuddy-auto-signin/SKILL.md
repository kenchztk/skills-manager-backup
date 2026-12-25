---
name: workbuddy-auto-signin
description: 管理本机 WorkBuddy 每日签到与成长中心奖励（Buddy 加油站签到、旅行礼物、派 Buddy、连登兑换、盲盒）。当用户要求手动签到、查询今日签到状态或积分、自检签到凭据、查看签到日志、更新或重装/卸载自动签到定时任务时使用。后台 macOS launchd 定时任务已配置，默认不要重复注册。
agent_created: true
---

# WorkBuddy 自动签到

## 现状（已安装）

- 上游仓库：`https://github.com/88lin/workbuddy-auto-signin`（MIT，Python 标准库单文件）
- 脚本目录：`/Users/kench/WorkBuddy/2026-12-24-20-03-58/workbuddy-auto-signin`
- 定时任务：`~/Library/LaunchAgents/workbuddy-auto-signin.plist`，标签 `workbuddy-auto-signin`
- 解释器：`/usr/bin/python3`（3.9.6，已验证兼容；勿用未装 CLT 时的占位 `/usr/bin/python3` 之外的未知解释器）
- 触发：每天 00:05、每 4 小时、登录时各跑一次 `signin.py auto`
- 日志：stdout `/tmp/workbuddy-auto-signin.out`，stderr `/tmp/workbuddy-auto-signin.err`

## 定位脚本（唯一真源）

每次执行前从已加载的 plist 读取真实脚本路径与解释器，避免工作区路径变化导致使用过时副本：

```bash
/usr/bin/python3 -c '
import plistlib, os
p = os.path.expanduser("~/Library/LaunchAgents/workbuddy-auto-signin.plist")
d = plistlib.load(open(p, "rb"))
print(" ".join(d["ProgramArguments"]))
'
```

若 plist 不存在或脚本路径不存在，视为安装被破坏：不要静默新建定时任务，先向用户说明并确认是否按「恢复安装」重建。

## 常用操作

在脚本所在目录执行，所有命令输出一行 JSON，直接读取 `report` 字段向用户汇报（不要输出完整响应体或凭据）：

| 需求 | 命令 |
|---|---|
| 手动签到 + 成长中心 | `<python> signin.py auto` |
| 查今日是否已签 / 积分 / 连签 | `<python> signin.py status` |
| 离线自检凭据与解密运行时 | `<python> signin.py doctor` |
| 仅签到 | `<python> signin.py claim` |
| 仅成长中心 | `<python> signin.py growth` |
| 多账号列表 / 绑定 / 切换 | `accounts` / `bind <名字>` / `use <名字>` |

`auto` 幂等：今日已签返回 `ALREADY`，不会重复领取；重复调用安全。

## 排错与维护

- 查看定时任务状态：`launchctl print gui/$(id -u)/workbuddy-auto-signin`，关注 `state`、`last exit code`；正常为 `not running` 且 `last exit code = 0`。
- 查看最近运行记录：`tail -5 /tmp/workbuddy-auto-signin.out`；失败先查 `/tmp/workbuddy-auto-signin.err`。
- `NO_SESSION` / `AUTH_REJECTED`：本机 WorkBuddy 桌面端登录态失效，提示用户重新登录桌面端后重跑 `doctor`。
- 接口失效或服务端改版：在脚本目录执行 `git pull --ff-only`，随后跑 `doctor` 与 `status` 验证。
- 立即触发一次后台任务：`launchctl kickstart -k gui/$(id -u)/workbuddy-auto-signin`。
- 卸载定时任务：`launchctl bootout gui/$(id -u)/workbuddy-auto-signin`。
- 恢复安装：重新 `git clone https://github.com/88lin/workbuddy-auto-signin.git`，按仓库 `workbuddy-auto-signin.plist.example` 填入真实脚本目录和 `/usr/bin/python3`，再 `launchctl bootstrap gui/$(id -u) <plist>`；注意脚本不要放在 `~/Documents`、`~/Desktop`、`~/Downloads`（macOS TCC 会拦截后台进程读取）。

## 约束

- 不复制或改写 `signin.py`，保持上游单文件脚本原样，便于 `git pull` 更新。
- 不创建额外的定时或配置文件；已有 launchd 任务即是唯一调度入口。
- 不输出、不转存认证凭据或 token，只汇报脱敏后的 `report`。
