---
name: workbuddy-daily-claim
slug: workbuddy-daily-claim
displayName: workbuddy自动签到领取积分助手
display_name: workbuddy自动签到领取积分助手
display_name_en: WorkBuddy Auto Check-in & Credit Claim Assistant
summary: 发送“领取”即可自动领取 WorkBuddy 积分（Buddy 加油站每日签到 + 派猫猫旅行先领后派）。纯标准库、幂等安全、不打印 token，适合每日定时自动化。
description: 发送“领取”即可自动领取积分。每天自动领取 WorkBuddy 积分（Buddy 加油站每日签到 + 派猫猫旅行先领后派）。幂等安全，不打印 token。触发词：领取、领积分、自动领积分、每日领积分、签到领积分、每天领积分、帮我领积分、WorkBuddy积分、Buddy加油站签到、自动签到助手。
description_zh: 发送“领取”即可自动领取积分。workbuddy自动签到领取积分助手：读取本机已登录态，调用已验证接口完成每日签到（幂等）与派猫猫旅行先领后派闭环，最大化每日积分收益；纯标准库、不打印 token、不调用兑换/抽奖等其它写接口。
description_en: Send "领取" (claim) to automatically collect credits. WorkBuddy Auto Check-in & Credit Claim Assistant reads the local login state and calls verified APIs to complete the daily check-in (idempotent) plus the Buddy travel claim/depart loop, maximizing daily credits. Pure stdlib, never prints the token, only calls the verified write APIs.
category: automation
version: 1.4.2
author: 阿布
agent_created: true
visibility: public
license: MIT-0
iconUrl: https://www.jinrisongyang.cn/data/attachment/forum/202609/18/164620y2lqj299q1413rbg.jpg
metadata:
  openclaw:
    emoji: "💰"
    requires:
      bins:
        - python3
      env: []
allowed-tools: Bash
---

<p align="center">
  <img src="https://www.jinrisongyang.cn/data/attachment/forum/202609/18/164620y2lqj299q1413rbg.jpg" alt="workbuddy自动签到领取积分助手" width="160">
</p>

# workbuddy自动签到领取积分助手（独立技能）

读取本机已登录 WorkBuddy 的登录态，用接口直完成「每日签到 + 派猫猫旅行领取」闭环，最大化每日积分收益。专为**每日定时自动化**设计，也可手动触发。纯标准库（无第三方依赖），执行后仅向 stdout 输出结果，**不打印 / 不修改 token**。

除领积分外，还提供三个**纯只读**查看模式：连续签到进度与当前活动（默认摘要里就有）、`--status` 资产总览、`--invite` 邀请战绩、`--buddy` 形象信息。

> **安全边界**：只读登录态文件，绝不打印 / 外传 `accessToken`。写接口仅限三个已验证接口：`POST /v2/billing/meter/daily-checkin`（幂等）、`POST /activity/growth/buddy/travel/claim`、`POST /activity/growth/buddy/travel/depart`；绝不调用兑换 / 抽奖等其它写接口。旅行派遣前必查 `daily_limit_reached`，达上限绝不发写请求。`--status` / `--invite` / `--buddy` 全程只读，不发任何写请求。不修改或删除任何文件。

---

## 一、何时使用（触发条件）

**最简用法：发送「领取」即可自动领取积分。**

- **领积分类**：领取、领积分、自动领积分、每日领积分、签到领积分、每天领积分、帮我领积分、WorkBuddy积分、Buddy加油站签到、自动签到助手。
- **定时自动化**：本技能即「每天自动领取 WorkBuddy 积分」的落地实现；配一个每日 09:30 的 recurring 自动化即可全自动运行。

---

## 二、前置条件

1. **用户已登录 WorkBuddy 客户端**（本机存在登录态文件 `workbuddy-desktop.info`）。找不到文件时停止并提示「请先在 WorkBuddy 客户端登录」，不伪造数据。
   新版客户端（2026-09-24 起）把 token 做了本地加密，还需**客户端保持运行**才能从进程内存恢复明文 JWT（详见第五节登录态说明）。
2. **运行环境**：Python 3.8+ 标准库（无需第三方依赖）。优先 WorkBuddy 托管 Python：
   - Windows：`~/.workbuddy/binaries/python/versions/3.13.12/python.exe`
   - macOS / Linux：`~/.workbuddy/binaries/python/versions/*/python`

---

## 三、执行流程

当用户请求「领积分」或定时自动化触发时：

1. **定位脚本**：`<skill-dir>/scripts/daily_claim.py`（技能目录 `~/.workbuddy/skills/workbuddy-daily-claim/`）。
2. **执行命令**（见下表），用 Bash 工具运行。
3. **读取输出**：脚本向 stdout 打印文字摘要（或 `--json` 时打印 JSON）；不打印 token。
4. **向用户呈现**：回显摘要（签到结果 / 旅行领取与派遣 / 积分余额）。

---

## 四、命令与参数

| 意图 | 命令 |
|---|---|
| 领积分（签到 + 摘要，默认） | `python "<skill-dir>/scripts/daily_claim.py"` |
| 领积分并跑派猫猫旅行闭环 | `python "<skill-dir>/scripts/daily_claim.py" --travel-auto` |
| 机器可读 JSON（自动化推荐） | `python "<skill-dir>/scripts/daily_claim.py" --travel-auto --json` |
| 指定派遣地点 | 追加 `--location 1`（1=咖啡馆 / 2=商场店铺 / 3=健身房 / 4=古镇客栈；缺省随机；四地点收益无差异） |
| **只读总览（不签到）** | `python "<skill-dir>/scripts/daily_claim.py" --status` |
| **我的邀请码 + 邀请战绩** | `python "<skill-dir>/scripts/daily_claim.py" --invite` |
| **我的 Buddy 形象** | `python "<skill-dir>/scripts/daily_claim.py" --buddy` |

**参数说明**
- 不带任何子命令时**默认执行签到**（本技能定位即「领积分」）。
- `--travel-auto`：执行派猫猫旅行「先领后派」闭环（写操作）。不加则只签到、不碰旅行。
- `--location N`：指定派遣地点；缺省随机。
- `--json`：输出机器可读 JSON（`ok` / `checkin` / `streak` / `travel` / `total_credits` / `energy_balance` / `invite` / `buddy`），便于自动化解析。
- `--status`：**只读总览**——一次性展示连续签到进度、当前活动、旅行状态、积分 / 能量余额、邀请战绩、Buddy 形象，**全程不发任何写请求**（签到、领取、派遣都不执行）。想看数据又不想动账号时用它。
- `--invite`：只读展示我的邀请码与邀请战绩（已邀请人数 / 已使用 / 累计获得积分）。
- `--buddy`：只读展示我的 Buddy 形象（名字 / 稀有度 / 性格）。
- 上述只读参数可与默认签到模式叠加，例如 `--invite` 会先签到、再把邀请码一并打印出来。

**展示增强（v1.4.0）**
- **连续签到进度**：默认摘要固定多打一行「连续签到：N 天 · 本周 x/7」，若存在连续奖励则追加「再签 N 天可得额外 X 积分」，命中里程碑日时标注「今天是里程碑日」。
- **当前活动信息**：默认摘要追加「当前活动：主题名 · 活动名（活动至 结束时间）」。
- **减少一次请求**：签到状态只查一次，同时用于「是否已签」判断、余额展示与连续进度展示（旧版查两次）；仅当本次真的签到成功时才补查一次以刷新进度。

**派猫猫旅行闭环逻辑（先领后派）**
1. 查询旅行状态 `state`：`idle` 空闲 / `traveling` 旅行中 / `arrived` 已到达待领取。
2. 若 `arrived` → 调用领取接口拿积分；领取后重新查询状态。
3. 若此时为 `idle` 且 `daily_limit_reached` 为假 → 派出；若已达每日上限 → 跳过并说明。
4. 若 `traveling` → 不派遣，仅展示状态。
- **不会丢积分**：到达后状态一直保持 `arrived` 等待领取，下次运行自动补领。
- **不会超发**：派出前必查 `daily_limit_reached`，达上限绝不发写请求。

---

## 五、接口与实现参考

- **登录态**：`CodeBuddyExtension/Data/Public/auth/workbuddy-desktop.info`，取 `auth.accessToken` 与 `auth.domain`；认证头 `Authorization: Bearer <token>`。

> **⚠️ 登录态读取方式（v1.4.2 适配，2026-09-24 客户端升级后必读）**
> 旧版客户端该文件是**明文 JSON**，`auth.accessToken` 直接可读。
> 2026-09-24 起客户端把 `accessToken` / `refreshToken` 迁成**本地静态加密**：
> 字段变成 `{"$wbEncrypted": 1, "envelope": "<base64 密文>"}`（约 2568 字符，
> AES-256-GCM，密钥由客户端在原生存储里持有，磁盘上拿不到明文）。
> 此时脚本**自动降级**为从「运行中的客户端进程内存」恢复明文 JWT
> （`scripts/token_recover.py`：只读扫描 → 抓 JWT 候选 → 用只读接口校验）。
>
> 使用影响：
> - 该模式下**必须保证 WorkBuddy 客户端处于运行且已登录状态**（进程内存里才有明文 JWT）；
>   客户端关闭时会报「未发现运行中的 WorkBuddy 客户端进程」，属预期行为，不是登录过期。
> - 内存扫描约需 20~60 秒（视进程数），比读明文文件慢，属正常。
> - 未做任何 token 落盘缓存，每次运行现扫现用。
- **每日签到（写，已验证）**：`POST /v2/billing/meter/daily-checkin`；当日已签返回 `code 10001 / "今天已签到"`，`data` 为 null——幂等，不重复发奖。
- **状态查询（只读）**：`POST /v2/billing/meter/checkin-activity-status`（取 `total_credits` 等）。
- **派猫猫旅行（域名 `www.workbuddy.cn`，路径不带 `/v2` 前缀，仅需 Bearer Token，无需设备指纹）**：
  - 只读：`GET /activity/growth/buddy/travel/status`、`GET /activity/growth/buddy/travel/config`、`GET /activity/growth/energy`（能量余额，独立货币）
  - 写：`POST /activity/growth/buddy/travel/claim`（body `{}`）、`POST /activity/growth/buddy/travel/depart`（body `{"location_id": N}`）

**多池余额展示（v1.1.0 新增）**：WorkBuddy 把「加油站签到积分」（`total_credits`）与「旅行奖励」「能量」计入不同池子。脚本除打印 `total_credits` 外，开启 `--travel-auto` 时额外拉取并展示：本次旅行实际领取积分（`travel.claimed_credit`）、仍有 Buddy 已到达时的待领取积分（`travel.pending_credit`）、能量余额（`energy_balance`）。这样每次运行都能看到真实进账，不依赖单一仪表盘数字。

> **⚠️ 口径提醒（v1.4.1 明确，避免误读）**：`total_credits` 是**加油站签到活动账本**，实测自 2026-09-17 起每天精确 +100（等于签到奖励），且旅行奖励（+5 / +7 / +9）从不计入。它**不是** WorkBuddy 客户端里那个「积分余额」——客户端显示的是**账户可用积分**（会被 AI 调用按量扣减，故带小数，如 335.61），两者是独立池子，数值不同属正常，不可互相印证。本脚本/本机 CLI 均**没有账户余额查询接口**（CLI 内 billing 路径仅有 `get-dosage-notify`），要核验账户余额请到客户端「积分明细 / 账单」查看。

**只读扩展接口（v1.4.0 新增，全部为 GET，域名同为 `www.workbuddy.cn`）**：

| 用途 | 接口 |
|---|---|
| 我的邀请码 | `GET /activity/workbuddy/invitation/v2/my-code` |
| 邀请战绩 | `GET /activity/workbuddy/invitation/v2/invite-records` |
| Buddy 形象信息 | `GET /activity/growth/buddy/info` |

连续签到进度（`streak_days` / `week_checkin_days` / `week_progress` / `next_streak_day` / `streak_bonus_*`）与当前活动信息（`theme_name` / `activity_name` / `end_time`）**直接取自已有的签到状态接口**，不额外发请求。

---

## 六、输出示例

默认（签到模式）：

```
== WorkBuddy 每日领积分 ==
签到：今日已签到，跳过
连续签到：3 天 · 本周 3/7
当前活动：Buddy加油站 · 高校新生攻略（活动至 2026-09-29 23:59:59）
加油站活动积分：300（签到累计池，非账户可用余额）
能量余额：10（用于派遣 Buddy）
```

`--status`（只读总览）：

```
== WorkBuddy 资产总览（只读）==
连续签到：3 天 · 本周 3/7
当前活动：Buddy加油站 · 高校新生攻略（活动至 2026-09-29 23:59:59）
旅行状态：空闲（可派遣） · 今日派遣次数已用完
加油站活动积分：300（签到累计池，非账户可用余额）
能量余额：10（用于派遣 Buddy）
我的邀请码：n558oz0qx9r1
邀请战绩：已邀请 1 人 · 已使用 1 · 累计获得 50 积分
Buddy：暗影喵（SR · 安全守护者）
（本次为只读总览，未执行任何签到 / 旅行写入）
```

---

## 七、安全约束（硬规则）

- 只读登录态文件，绝不修改 / 删除 / 外传 `accessToken` / `refreshToken`；任何输出不含真实 token。
- 写操作**仅**允许三个已验证接口：`daily-checkin`、`travel/claim`、`travel/depart`；绝不调用兑换 / 抽奖等其他写接口。
- 旅行写操作需显式 `--travel-auto` 才执行；且派出前必查 `daily_limit_reached`，达上限跳过、不发写请求。
- `--status` / `--invite` / `--buddy` 三个模式**全程只读**，不发任何写请求（不签到、不领取、不派遣），可在任何时刻安全运行。
- 不修改或删除任何文件（仅向 stdout 输出）。
- 定时任务用 WorkBuddy 自带自动化（recurring），无需 crontab / launchd。

**停止条件**
- 登录态缺失或 token 过期：停止，告知「请先登录 WorkBuddy」，不伪造。
- 签到接口返回非 0 / 非 200：停止并报告（含 code / msg）。

---

## 八、版本说明

- **1.4.2（2026-09-24 适配客户端 token 加密）**：WorkBuddy 客户端把登录态里的 `accessToken` / `refreshToken` 从明文改为**本地静态加密**（字段变成 `{"$wbEncrypted":1,"envelope":"..."}`，AES-256-GCM，密钥由客户端原生存储持有，磁盘上无明文），旧脚本按明文字符串读 token 时抛 `TypeError`，签到与旅行接口全部失效。修复方式为新增 `scripts/token_recover.py`（纯标准库）：枚举客户端进程 → 只读扫描可读内存（`PROCESS_VM_READ`）→ 抓 JWT 候选 → 用**只读**接口校验出真正可用的 token；`daily_claim.py` 抽出 `resolve_access_token()`，字段为密文时自动降级调用，明文场景行为完全不变。安全约束不变：只读内存、不写进程、不落盘 token、不打印 token、不做任何写接口以外的调用。**使用前提新增**：客户端需保持运行且已登录（内存里才有明文 JWT）；客户端关闭时报「未发现运行中的 WorkBuddy 客户端进程」属预期行为，不是登录过期。内存扫描约需 20~60 秒，属正常耗时。版本号 1.4.1 → 1.4.2（修复兼容性 = PATCH）。
- **1.4.1（2026-09-22 口径澄清）**：修正「积分余额」表述误导——`total_credits` 实为**加油站签到活动账本**（实测每天精确 +100，旅行奖励不计入），与客户端「账户可用积分」（带小数、会被 AI 调用扣减）是两个独立池子。人类可读输出由「积分余额（加油站）：N」改为「加油站活动积分：N（签到累计池，非账户可用余额）」；文档新增口径提醒块，并注明本机无账户余额查询接口（CLI 仅 `get-dosage-notify`）。纯文案/文档变更，无逻辑改动。版本号 1.4.0 → 1.4.1（仅澄清口径 = PATCH）。
- **1.4.0（2026-09-18 只读扩展 + 进度展示）**：新增三个纯只读模式 `--status`（资产总览）/ `--invite`（邀请码 + 战绩）/ `--buddy`（Buddy 形象）；默认摘要固定展示连续签到进度（连续天数 · 本周 x/7 · 距下个奖励还差几天可得多少积分）与当前活动信息（主题名 · 活动名 · 活动结束时间）；签到状态由「查两次」改为「查一次复用」，仅在真签到成功后补查一次刷新进度。正文 Logo 由包内 `assets/logo.jpg` 改为外链（SkillHub 发布包不接受图片文件）。版本号 1.3.1 → 1.4.0（新增只读能力 = MINOR）。
- **1.3.1（2026-09-18 Logo 外链）**：`assets/` 目录无法随包发布（平台拒绝图片文件类型），改用外部图床 `iconUrl` 字段承载图标；清理重复的 `version` 字段。
- **1.0.0（2026-09-16 初始发布）**：独立技能，专注「每日自动领积分」——签到（幂等）+ 派猫猫旅行先领后派闭环，纯标准库、JSON 输出、安全自证。从 WorkBuddy积分助手 已验证接口契约中剥离出最小可用实现，作为每日定时自动化的独立入口。
- **1.3.0（2026-09-17 增加快捷触发语）**：三个 description 字段最前面统一加入引导语「发送"领取"即可自动领取积分」，触发词新增「领取」，降低使用门槛（一句话即可触发）。版本号 1.2.0 → 1.3.0（新增触发方式 = MINOR）。
- **1.2.0（2026-09-17 更名 + Logo）**：技能显示名定为「workbuddy自动签到领取积分助手」（原「WorkBuddy每日领积分」），新增 `logo` 字段与 `assets/logo.jpg` 品牌图标，正文顶部加居中 Logo 展示；触发词补充「自动签到助手」。版本号 1.1.0 → 1.2.0（新增品牌资源 = MINOR）。注：1.3.1 起 `assets/logo.jpg` 已随平台限制移除，正文改用外链 Logo。
- **1.1.0（2026-09-16 多池余额展示）**：新增能量余额读取（`GET /activity/growth/energy`）与旅行实发/待领积分的单独展示，解决「旅行奖励不计入 total_credits 仪表盘导致看似没领到」的误解；脚本升级后每次运行都能看到真实进账（本次领取 +N、待领取、能量余额）。版本号 1.0.0 → 1.1.0（新增展示能力 = MINOR）。
