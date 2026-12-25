---
name: workbuddy-auto-signin
description: 管理本机 WorkBuddy 每日签到与成长中心奖励（Buddy 加油站签到、旅行礼物、派 Buddy、连登兑换、盲盒）。当用户要求手动签到、查询今日签到状态或积分、自检签到凭据、查看签到日志、更新脚本，或恢复/配置自动签到定时任务时使用。当前后台 launchd 定时任务已取消，默认只提供手动命令，不自动注册定时任务。
agent_created: true
---

# WorkBuddy 自动签到

## 现状

- 上游仓库：`https://github.com/88lin/workbuddy-auto-signin`（MIT，Python 标准库单文件）
- 脚本目录：`/Users/kench/WorkBuddy/2026-12-24-20-03-58/workbuddy-auto-signin`
- 解释器：`/usr/bin/python3`（3.9.6，已验证兼容）
- **后台定时任务已取消**（2026-12-25）：`launchctl bootout` 已执行，`~/Library/LaunchAgents/workbuddy-auto-signin.plist` 已移入废纸篓，备份在 `/Users/kench/WorkBuddy/2026-12-24-20-03-58/.workbuddy/backup/workbuddy-auto-signin.plist`。默认不自动签到，仅在用户要求时手动执行或按「恢复安装」重建。
- 历史日志：`/tmp/workbuddy-auto-signin.out`、`/tmp/workbuddy-auto-signin.err`

## 定位脚本

优先从 plist 读取解释器和脚本路径（若用户日后恢复了定时任务）；plist 不存在时直接使用默认脚本路径：

```bash
/usr/bin/python3 -c '
import plistlib, os
p = os.path.expanduser("~/Library/LaunchAgents/workbuddy-auto-signin.plist")
d = plistlib.load(open(p, "rb")) if os.path.exists(p) else None
cmd = d["ProgramArguments"] if d else ["/usr/bin/python3", "/Users/kench/WorkBuddy/2026-12-24-20-03-58/workbuddy-auto-signin/signin.py", "auto"]
print(" ".join(cmd))
'
```

若默认脚本路径也不存在，不要静默新建定时任务，先向用户说明并确认是否按「恢复安装」重新克隆。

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
- 不自动创建后台定时任务或额外配置；仅在用户明确要求恢复自动签到时按「恢复安装」操作。
- 不输出、不转存认证凭据或 token，只汇报脱敏后的 `report`。
