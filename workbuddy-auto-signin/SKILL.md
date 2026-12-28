---
name: workbuddy-auto-signin
description: 执行本机 WorkBuddy 每日签到与成长中心奖励脚本（Buddy 加油站签到、旅行礼物、派 Buddy、连登兑换、盲盒）。当用户要求手动签到、查询今日签到状态或积分、自检签到凭据时使用。
agent_created: true
---

# WorkBuddy 自动签到

## 执行命令

`signin.py` 与本文件同目录，为本 skill 的自包含入口；`<skill目录>` 指加载时给出的 Base directory for this skill：

```bash
cd "<skill目录>"
/usr/bin/python3 signin.py <command>
```

本机 `<skill目录>` 为 `/Users/kench/.workbuddy/skills/workbuddy-auto-signin`。

所有命令输出一行 JSON，只向用户汇报 `report` 字段，不输出完整响应体或凭据。

| 需求 | `<command>` |
|---|---|
| 签到 + 成长中心（默认） | `auto` |
| 查今日是否已签 / 积分 / 连签 | `status` |
| 离线自检凭据与解密运行时 | `doctor` |
| 仅签到 | `claim` |
| 仅成长中心 | `growth` |
| 多账号列表 / 绑定 / 切换 | `accounts` / `bind <名字>` / `use <名字>` |

`auto` 幂等：今日已签返回 `ALREADY`，不会重复领取。

## 排错

- `NO_SESSION` / `AUTH_REJECTED`：WorkBuddy 桌面端登录态失效，提示用户重新登录桌面端后重跑 `doctor`。
- 接口失效或服务端改版：在上游仓库 `/Users/kench/WorkBuddy/2026-12-24-20-03-58/workbuddy-auto-signin` 执行 `git pull --ff-only`，把更新后的 `signin.py` 原样同步到本 skill 目录，随后跑 `doctor` 与 `status` 验证。
- 脚本路径不存在：不再猜测或重建，直接告知用户 skill 目录缺少 `signin.py`。

## 约束

- `signin.py` 仅随本 skill 目录分发，保持上游单文件原样，不改写；不依赖外部仓库路径运行。
- 发布/打包时只放 `SKILL.md` 与 `signin.py`，不要打包运行时在 skill 目录生成的 `accounts/`、`.env`、`signin.log`（可能含凭据或日志）。
- 不输出、不转存认证凭据或 token。
