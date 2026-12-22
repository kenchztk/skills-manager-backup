---
name: lobsterai-checkin
description: 为 LobsterAI（有道龙虾）执行每日签到领取积分（接口直签，无需 GUI）。当用户要求“龙虾签到”“领取每日积分”“查今天签到状态”时使用。
---

# LobsterAI 每日签到

通过 LobsterAI 客户端本地登录态直接调用官方活动接口完成每日签到，无需打开客户端窗口或模拟点击。

## 原理

1. 只读打开 `~/Library/Application Support/LobsterAI/lobsterai.sqlite`（Windows 为 `%APPDATA%\LobsterAI\lobsterai.sqlite`），读取 `kv` 表中 `auth_tokens` 的 `accessToken`。
2. `GET {base}/api/client-activities/slot?placement=desktop_sidebar&clientVersion=<ver>&containerApiVersion=2&platform=<plat>` 获取当前活动（`activityCode`、`configRevision`）。
3. `GET {base}/api/client-activities/{activityCode}/context?configRevision=N` 查询今日签到状态（`state.claimedToday`）。
4. 未签到则 `POST {base}/api/client-activities/{activityCode}/actions/check_in`，body：`{"configRevision": N, "idempotencyKey": "lobsterai-checkin-<uuid>", "payload": {}}`。
5. 服务端返回 `51104` 表示今日已领取（幂等）；`51102` 表示登录态失效。

服务端地址默认 `https://lobsterai-server.youdao.com`（生产环境），可用环境变量 `LOBSTER_SERVER_BASE_URL` 覆盖。

## 使用

```bash
python3 scripts/lobsterai_checkin.py            # 查询 + 签到（默认）
python3 scripts/lobsterai_checkin.py --status   # 只读查询今日状态
python3 scripts/lobsterai_checkin.py --json     # JSON 输出
```

退出码 0 表示成功（含“今日已签到”），1 表示失败。每次运行会追加一行结果到 `scripts/checkin.log`（不含任何凭据）。

## 安全边界

- 只读登录态数据库，绝不回写客户端数据。
- 不打印、不落盘 accessToken / refreshToken；仅解析 JWT 的 `exp` 判断是否过期。
- 唯一写操作是调用官方签到接口领取当日积分；重复执行安全（服务端幂等）。
- 若登录态过期（JWT `exp` 已到或接口返回 51102），提示用户打开 LobsterAI 客户端刷新登录后再执行。
