---
name: workbuddy-auto-signin
description: 一次性执行本机 WorkBuddy 每日签到与成长中心奖励 CLI（Buddy 加油站签到、旅行礼物、派 Buddy、连登兑换、盲盒）。当用户要求手动签到、查询今日签到状态或积分、自检签到凭据时使用。只运行单次命令，不配置后台定时任务。
agent_created: true
---

# WorkBuddy 自动签到（一次性 CLI）

## 执行命令

固定入口，工作目录为脚本所在目录：

```bash
cd /Users/kench/WorkBuddy/2026-12-24-20-03-58/workbuddy-auto-signin
/usr/bin/python3 signin.py <command>
```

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
- 接口失效或服务端改版：执行 `git pull --ff-only`，随后跑 `doctor` 与 `status` 验证。
- 脚本路径不存在：不再猜测或重建，直接告知用户仓库目录缺失。

## 约束

- 不复制或改写 `signin.py`，保持上游单文件脚本原样，便于 `git pull` 更新。
- 只做单次 CLI 调用，不创建或修改任何后台定时任务、plist 或额外配置。
- 不输出、不转存认证凭据或 token。
