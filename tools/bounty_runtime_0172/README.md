# 自动悬赏运行时（Frida + V8，适配 MCGame 0.17.2）

本目录是主仓内的**受控**运行时代码副本，来源于工作区 `D:/harness工作区/mcgame-kit/`。2026-12-18 晚起按用户新要求加入全自动闭环：只读观察 + 受控调用官方 JS 接口，并仅允许在野外目标图经官方 `g.auto.startAuto()` 开启内置自动战斗（见文末新章节）。
它通过 Frida 附加到已经手动登录进入世界的 `MCGame.exe`，只在同一 V8 上下文调用游戏自身 JS 对象，
不使用 CUA、截图、键鼠模拟，不改游戏文件，不发裸协议包。

真实运行日志与尝试记录仍在仓库之外：
`D:/harness工作区/bounty-eb59/runs/`（`bounty_attempts.json` 不手改、不清空，不复制到本仓）。

## 客户端 0.17.2 变化与适配

0.17.2 生产包移除了旧版 `globalThis.__mc` 开发句柄（`DevHandle` 在 release 为空函数），
并把核心逻辑收进 SystemJS 模块闭包。实测可用的对象路径为：

- `System.get("chunks:///_virtual/ScreenManager.js").ScreenManager.prototype` 的 `active`
  getter：在原型上包一层只读 getter，记录 `this`（ScreenManager 实例），读取 `inst.current` 即活动 `WorldScreen`。
  包装只转发原 getter，无写操作。
- `active.game` 是 `Core`：`player.data`（`id,name,pmLevel,currentHp,posX,posY,posMapId` 等）、
  `quests`（`QuestNet`）、`net.call`。
- `active.quests.book.questList` 是 `Map<qid, entry>`；任务条目与旧版字段一致：
  `entry.state`、`entry.data.type/finishNpc/at`、`entry.require[]`（`kind` 1 收集 / 2 击杀 / 3 捕捉）、
  `entry.questKill[]`、`book.questLog`、`book.qn`。
- `active.move.closeTo/routeTo(x,y)`、`active.move.walkable/paused`；`active.npcs.byId.get(id)` 返回实时 NPC
  （`id,x,y,busy,m`）；`active.inBattle`、`active.battle.fighting`；`active.mapId`。
- 官方交付入口仍是 `g.quests.finish(entry, -1, finishNpc)`；内部通过 `this.net.call("finishQuest", ...)`
  并走官方 `onFinishQuest` 的 `logFinished/book.remove/setNpcState`。`data.at === 2` 需玩家选奖励，仍拒绝自动交付。
  `q.finish()` 的布尔返回不可信（异常 catch 也可能 resolve `true`），成功只认 raw `flag:true` + 本地移除/日志 + 新观察。

### 文件

| 文件 | 说明 |
|---|---|
| `bounty_0172.py` | 0.17.2 适配宿主：复用 `bounty_host.BountyRunner` 的全部门控/尝试记录；只替换 JS 模板路径。新增免费传送：`Teleport0172`、`parse_ma_link`（客户端 `[@MA|mapId|名字]` 形式）、`Frida0172` 把 `op=transport` 路由到传送模板、`deliver-any` 可跨图交付。CLI：`--pid <PID> status / deliver --qid Q / deliver-any --qid Q / finish --qid Q / walk --x X --y Y / read-npc --npc-id N / teleport --link '[@MA|9|东玄城]' 或 --map 9`。 |
| `js/moli_q0172_transport.js` | 0.17.2 免费传送模板（约 3.3KB 纯 ASCII）：经活动世界界面的 `links.transport.env` 只走官方免费分支 `Core.useTransport(mapId, false)` → `net.notify('useTransport',[mapId,false])`；只有背包存在定时逍遥游道具（如 1363 逍遥游(30天)）才发送，否则拒绝 `no_free_timed_pass`；拒绝公会图(49)/同图/副本/队长带团/忙碌/地图不一致。绝不调用 `useItemGold`。 |
| `deliver_0172_batch.py` | 在**一个持久会话**里按顺序交付多条可交悬赏；每条都走完整 `deliver` 门控，提交间隔由 runner 的 `submit_gap_min/max` 随机抽样（默认 2–3 秒）；任一条非成功立即停，绝不自动重发。 |
| `js/moli_q0172_runtime.js` | 0.17.2 版 `observe/npc(read)/move` 模板（纯 ASCII；用 `ScreenManager.active` getter 捕获活动世界界面）。 |
| `js/moli_q0172_finish.js` | 0.17.2 版官方交付模板：`op=questfinish`，只临时包装 `q.onFinishQuest` 抓 raw 回执并转发原回调，不碰共享 `net.call`。 |
| `bounty_host.py` | 原宿主逻辑（归一化、门控、`AttemptStore`、proactive throttle、人工超时重试上限的纯函数/类）；仅将默认 runs/catalog 路径指向工作区真实位置，并让 `official_finish_template` 默认用 0.17.2 模板。 |
| `frida_host_worker.py` | 单次 attach 持久 worker：一个 Python 进程保持一个 Frida 会话，按需在同一 V8 上下文执行模板。 |
| `js/moli_bounty_runtime.js`、`js/moli_quest_finish.js` | 0.16.7 原版模板，保留供旧客户端/回退使用。 |
| `tests/` | 离线回归（Python `unittest` + Node 假 V8 夹具），不连游戏。 |

### 用法

```powershell
# 先动态查 PID（不要复用旧 PID）
$procs = Get-CimInstance Win32_Process -Filter "Name = 'MCGame.exe'"
# 只读状态
D:/python/python.exe D:/Git/11/magict/tools/bounty_runtime_0172/bounty_0172.py --pid <PID> status
# 同图受控交付单条（官方 closeTo → 实时距离/门控 → 官方 quests.finish → 新观察确认）
D:/python/python.exe D:/Git/11/magict/tools/bounty_runtime_0172/bounty_0172.py --pid <PID> deliver --qid <QID> --max-wait 40 --npc-distance 150
# 在同一个持久会话里连续交付多条（由 runner 随机 2–3 秒节流）
D:/python/python.exe D:/Git/11/magict/tools/bounty_runtime_0172/deliver_0172_batch.py <PID> "1417,1418,..." <日志路径.json>
# 免费传送：客户端地图链接形式（内部 MapTransport → 免费 useTransport(mapId,false)，有定时逍遥游才发，绝不花金币）
D:/python/python.exe D:/Git/11/magict/tools/bounty_runtime_0172/bounty_0172.py --pid <PID> teleport --link '[@MA|9|东玄城]' --teleport-wait 10
# 跨图交付：目标 NPC 在别的地图时先免费传送，再走原同图 deliver
D:/python/python.exe D:/Git/11/magict/tools/bounty_runtime_0172/bounty_0172.py --pid <PID> deliver-any --qid <QID> --max-wait 40
# 离线回归
cd D:/Git/11/magict/tools/bounty_runtime_0172/tests
D:/python/python.exe -m unittest discover -s . -p 'test_*.py'
```

### 安全不变量（必须保持）

- 只操作已手动进入世界的角色；不自动登录/切号/重启游戏，不改游戏文件，不用 CUA/截图/键鼠。
- **永不接/交 kind3 捕捉**（单独或混合）；未知/空/字符串 kind 保守阻断；不按任务名猜类型。
- **轮次语义（2026-12-19 起）**：上一轮已完成（最新成功 take 之后有成功 finish，含已归档记录）的 qid，在公告板再次给出时可重新接取；交付前旧 finish 记录归档到 `archive.finish`，同 key 新报价归档到 `archive.take`。**上一轮未完成（有 take 无后续成功 finish，或历史 take 非 success）仍一律阻断**，绝不重复接取。
- `timeout`/`transport_error`/`accepted_unconfirmed` 等绝不自动重发；只有显式 `flag:false` 且 `reasonClass=="distance"` 才允许在同一 NPC 阈值内“真正移动后”的一次受控重试，总 distinct action id ≤2；人工 `--allow-retry-timeout` 最多一次且总 distinct action id 不超过 2。
- 移动只走官方 `closeTo/routeTo`；`move.sent` 不是到达，距离用最新 `player.posX/Y` 与实时 NPC 坐标计算。
- 成功判据：raw `flag:true` + 官方本地 `has:false`/`log:true` + 新 `observe` 任务簿无该 qid。
- 公开仓库不放真实账号/凭据/原始日志；真实尝试与原始日志留在 `D:/harness工作区/bounty-eb59/runs/`。

### 历史状态（2026-12-18 16:28–16:34 实机，客户端 0.17.2，PID 12940）；最新状态见文末 21:13 更新章节

- 持久附着与同会话连续只读稳定性：同一 worker 进程 30 次只读全部成功、0 错误，中位约 16ms。
- 0.17.2 适配后真实交付 **19 条**：NPC 446 的 1432/1417/1418/1419/1426/1427/1428/1430/1434/1435/1436/1437/1439/1440/1441/1442（16 条），
  NPC 465 的 1415，NPC 510 的 1416，NPC 519 的 1433。每条均为官方 `flag:true`（`qn` 依次 -1..-19）、
  `officialResult {return:true, questStillPresent:false, questLogHasQid:true}`、新观察任务簿移除；连续提交实测间隔 2025–2985ms。
- 交付后实时状态（末次只读）：`mapId=31`，位置 `(1047,927)`，HP 79352；剩余 10 条悬赏 = 1 条可交
  （1429，旧历史阻断不重试）+ 9 条进行中 state103（1475/1476/1477/1479/1482/1484/1485/1486/1487）。
- 同会话连续提交的 `pacing.targetGapMs` 实测 2025.4–2984.8ms（落在配置的 2000–3000ms 区间内）。
- 旧历史条目 1429/1413/1414 原样保留；未接取任何新悬赏、未取消、未花费金币/券/道具、未动内置自动战斗。（以上是该轮 16:28–16:34 当时的状态；后续用户新要求与全自动实机结果见文末。）
- 该轮结束时仍未完成：WinForms 主框架接入、自动接取→打怪/收集→回交闭环、奖励选择（`data.at===2`）、真实服务端边界阈值探测。（自动接取/怪物规划/整圈编排随后已于 2026-12-18 晚落地并完成部分实机验证，现状见文末“当前状态（2026-12-18 21:13 更新）”。）

---

## 2026-12-18 晚：0.17.2 全自动闭环模块（悬赏板接取 → 传送野外/官方内置自动战斗 → 击杀推进 → 交付优先）

此前本 README 的“当前状态（16:28–16:34）”只反映当时那轮受控交付，旧文“未接取新悬赏、未动内置自动战斗、闭环未适配”等表述已不代表当前状态。自本节起，主仓 `tools/bounty_runtime_0172/` 已同步工作区经实机验收的悬赏板接取、怪物规划、整圈编排与官方内置自动战斗开启模块；`bounty_host.py`、`tests/test_bounty_host.py`、`tests/test_deliver.py`、`tests/test_transport_0172.py`、`tests/node_runtime_fixture.cjs` 仍是主仓布局适配版，本次未改动。

### 新增/更新模块

| 文件 | 说明 |
|---|---|
| `bounty_board_0172.py` | 悬赏板薄层：`Board0172.read_candidates()`（官方 `initCB` 只读候选，只有 `s=="resolved"` 且 `f===true` 才 `ok`）、`Board0172.take(key, qid, action_id)`（官方 `takeCBQuest [String(key)]` 薄层单发，严格校验 key/qid/action_id，不持久化、不重试）、`safe_kill_candidates(reply)`（只放行 state 102 且 kinds 为非空真 int、全部 ∈{1,2} 的候选；捕捉 kind3 单独/混合、未知/空/字符串 kind 一律不进安全集）。模块无自带 CLI，作为库被编排器调用。 |
| `js/moli_q0172_board.js` | 5864B 纯 ASCII：只调官方 `game.ask('initCB',[])` 读候选、`game.ask('takeCBQuest',[key])` 接取；按 action id 缓存，同一 id 只发一次（重复读返回缓存结果）；不碰共享 `net.call`。 |
| `bounty_hunt_0172.py` | 纯离线狩猎规划 `plan_hunt(status, db_path=None)`：只读静态 sqlite，不连游戏。同类怪跨多个任务时 `remaining` 取各任务剩余的最大值（共享叠加取 max，不本地扣减）；双图/多图任务按 `byMap` 分图调度（mapId 升序）；收集类 kind1 经 `creature_loot` 映射掉落怪及地图，标 `remainingKnown=False`；捕捉 kind3、混合 kind、未知/空/字符串 kind 不规划。另提供 `read_auto_state(transport)`（只发只读 `op=autostate`）与 `npc_delivery_info(npc_id)`（只读静态 NPC 所在图）。 |
| `js/moli_q0172_huntstate.js` | 3213B 纯 ASCII、只读 autostate：读取 `g.auto.auto/shown/played` 与 `a.inBattle/a.battle.fighting/a.mapId/a.templateId/a.player.taskSweep/hp/posX/posY`；未知字段保持 null 不强迫成 false；无 `startAuto`/`stopAuto`/发包。 |
| `bounty_loop_0172.py` | 整圈编排 `run_loop(runner, ...)` 状态机 + CLI（`build_parser/main`，`python bounty_loop_0172.py --help`）。 |
| `js/moli_q0172_autostart.js` | 2850B 纯 ASCII：仅调用官方 `g.auto.startAuto()`（无参、在 `g.auto` 上直接调用，不耗资源、不发包）；只读确认 `auto===false` 才调，`auto===true` 返回 `already_on` 不再调，调用后以 `after/auto===true` 复核；不调 `stopAuto`/`pressAuto`/`hidePanel`，不改 `game.ui`、不发包。 |
| `bounty_0172.py`（新版） | 含 `AUTOSTART`/`BOARD` 模板常量；`Frida0172.invoke` 路由 `op=transport → js/moli_q0172_transport.js`、`op=cbinit/cbtake → js/moli_q0172_board.js`、`op=autostart → js/moli_q0172_autostart.js`（其余仍走宿主）；`Teleport0172`（免费传送）、`deliver_any`（跨图先免费传送再同图官方交付）、新增 `enable_auto(runner)`（经 `op=autostart` 单次官方调用，仅以重读确认 `auto===true` 判成功）。 |

### 新增 CLI 用法

```powershell
# 整圈编排（有界运行；--log 为结构化报告 JSON，缺省 runs/loop_<时间戳>.json，唯一命名不覆盖旧文件）
D:/python/python.exe D:/Git/11/magict/tools/bounty_runtime_0172/bounty_loop_0172.py --pid <PID> --max-seconds 180 --max-cycles 50 --poll-interval 1.0 --log <json>
# 其它真实可选参数：--runs-dir <dir> --npc-distance 150 --arrive-wait 1.2 --take-wait 4.0 --teleport-wait 8.0
#   --max-wait 40 --max-takes-per-run 30 --wait-auto-seconds 0 --no-hunt --no-take --no-deliver
# 免费传送（bounty_0172.py 既有动作 status/deliver/deliver-any/finish/walk/read-npc/teleport 不变）
D:/python/python.exe D:/Git/11/magict/tools/bounty_runtime_0172/bounty_0172.py --pid <PID> teleport --link '[@MA|16|玉蜂林]'
```

- `bounty_loop_0172.py` 到 `max_cycles`/`max_seconds` 上限即正常结束（`outcome=max_cycles|max_seconds`、`ok=false`）；stdout 打印紧凑摘要，退出码 0 仅当 `ok=true`；完整 ticks/taken/delivered/blocked 报告在 `--log` 指向的 JSON。`bounty_0172.py` 没有单独的 `take`/`autostart` 子命令，板接取与开启内置自动战斗由整圈编排调用。
- `bounty_board_0172.py` 没有自带 CLI，仅作为库使用（模块 docstring 的用法形状）：

```python
import bounty_0172 as a172
from bounty_board_0172 import Board0172, safe_kill_candidates
r, tr = a172.make_runner(PID)              # PID 为当前 MCGame.exe 进程号
reply = Board0172(r).read_candidates()     # 只读官方 initCB，不写账本
safe, skipped = safe_kill_candidates(reply)  # 上层必须用它过滤
# Board0172.take(key, qid, action_id) 只是薄层单发、不记 AttemptStore；真实接取必须走 bounty_loop_0172.run_loop（先 claim 后发送、同一 action id 只发一次）。
```

### 全自动闭环策略（按 `bounty_loop_0172.py::run_loop` 真实实现）

- **每轮先硬门控**：每圈重新 `observe`；`ready` 非真、HP 未知/≤0、`taskSweep!==false`、场景布尔字段缺失即停止对应 `unknown_status`/`player_hp_unknown_or_dead`/`task_sweep_or_unknown_stop`/`scene_state_unknown`。`inBattle/fighting/paused` 为真时只记录 `wait_battle_or_paused` 并按 `poll_interval` 只读等待，不做任何动作。
- **① 交付优先**：`classify_ready` 只把 state 104、`delivery_eligible`（非捕捉等全部门控）且**无任何历史 finish 尝试**的 qid 列为可交；有历史尝试的只记 `blocked_prior_attempt`，永不重试。有可交时查静态 `npc_delivery_info(finishNpc)`（静态查不到再用运行时 `read_npc` 探 NPC 所在图，仍未知则记 `unresolved_npc_map` 跳过）：NPC 在别图先经 `Teleport0172` 免费传送，传送未确认到达即 `teleport_failed` 停止；到达后调 `runner.deliver` 走官方 `closeTo`/`quests.finish` 全部门控（`retry_rejected_distance=False, attempts=1`；`at==2` 选奖励仍拒绝）。交付成功则继续下一轮继续清其余 104；交付失败立即停整圈。
- **② 接取阶段**：交付清空后进入，不管是否已有进行中 103 任务；只要板上还有安全非捕捉候选就逐条接：`initCB` 只读 → 跳过已持有 qid、key 已尝试、qid 历史尝试过的候选 → 生成 `t_`+10 位十六进制 action id → `AttemptStore.claim("take", key, ...)` **先记账再发送** → 官方 `takeCBQuest [String(key)]` → 要求 `s=resolved,f=true` 并在 `take_wait`（默认 4s）内轮询新 `observe` 看到该 qid 以 `state>=103` 出现才记 success。每成功一条重新读板继续，直到 `initCB` 回 `f:false`（无可接/服务端拒绝）、无安全候选、达到 `max_takes_per_run`（默认 30）或 `max_seconds` 到期。**`f:false` 记 `flag_false` 后转击杀阶段，不视为失败、不重发该 key**。`f:true` 但观察窗内任务簿未见 → `accepted_unconfirmed` 停止且绝不重发；timeout/transport_error/refused/rejected → 记录后停止不重发；`initCB` 失败/超时 → `board_error` 停止。纯捕捉候选（如实测 key"8"→1443 kinds[3,3,3,3]）每次读板都被 `kind_not_allowed` 过滤跳过，不进入 take。
- **③ 击杀规划**：`plan_hunt` 只规划 kind2 击杀与 kind1 收集。同类怪跨多个任务共享击杀进度：`remaining` 取各任务剩余 **max** 叠加，不本地扣减；多图/双图任务按 `byMap` 分图调度（每项含 `mapId/mapName/creatures/qids`，按 mapId 升序）；收集类 kind1 由 `creature_loot` 映射到掉落怪与其地图，标 `remainingKnown=False`（数量不可靠，不据此判剩余归零）。捕捉 kind3（单独或混合）、未知/空/字符串 kind 不规划，进 `captureQids`/`unresolved`。
- **④ 站桩/切图**：`plan_hunt.activeQids` 为空时，若有待交付 → `deliver_unresolved_pending` 停止；否则按 take 结果返回 `no_more_candidates`/`max_takes_per_run`（`ok=true`）或 `cannot_take_more_nothing_to_do`/`nothing_to_do` 停止。有 active 时：当前图已在 `byMap` → 原地等；不在 → `pick_next_map` 取 `byMap` 首选图（mapId 最小）免费传送，失败 `teleport_failed` 停止。每轮重新观察/规划：本图 remaining 都归零或本图不再在 `byMap` 后自动切 `byMap` 下一图；全部 active 完成（`byMap` 空）但服务端尚未变 104 时，若只读看到内置 auto 仍开着则 `waiting_server_state` 只读等待，否则 `auto_battle_not_enabled` 停止（`wait_auto_seconds` 默认 0）；服务端一旦给出新 104，下一轮回到 ① 交付优先，清完继续接取/狩猎。
- **⑤ 官方开启内置自动战斗（仅野外目标图）**：到 `byMap` 中的目标图后先只读 `op=autostate`；仅当 `autoKnown===true && auto===false` 才经 `enable_auto` → 官方 `g.auto.startAuto()`（无参、无前置、不耗资源、不发包）。回执 `s=called,auto=true,...` 后 loop 再独立重读确认 `autoKnown===true && auto===true`；若调用本身失败（`called/ok` 非真）立即 `auto_enable_failed` 停止；若已调用但独立重读仍未确认开启，则按 `auto_enable_retries=3` 有界重试，达到上限仍失败即 `auto_enable_failed` 停止。`auto===true` 不重复调用（`already_on`）；`autoKnown!==true`（未知）不会当作 false 去开，默认直接 `auto_battle_not_enabled` 停止。**城镇/交付图/非目标图不读不动 auto；任何地方不调 `stopAuto`/`pressAuto`/`restore`/`hidePanel`/`pressUnit`/`battleCmd`，不改 `game.ui`，不发其它战斗或攻击包**；战斗中只读等待，由游戏内置自动战斗在用户挂机原地遇敌/满怪 buff 下自行出手。

### 安全边界更正（相对旧文“绝不启停自动战斗”）

- 按用户 2026-12-18 新需求改为**全自动**：仅在**野外目标图**且只读确认 `autoKnown===true && auto===false` 时，由脚本调用官方 `g.auto.startAuto()`（无参、无前置、不耗资源、不发包），只读复核 `auto===true` 后靠内置自动战斗打完。**城镇不自动开、任何地方不调 `stopAuto`、不重置、不调其它战斗/攻击接口、不发攻击包**。
- 金币传送 `useItemGold`（免费传送模板仅在背包有定时道具时走 `Core.useTransport(mapId,false)`，无则拒绝 `no_free_timed_pass`）、花券、自动取消任务仍**禁止**；`autoTask*`/`autoExp` 等其它挂机/离线收益接口不调用。
- 捕捉 kind3（单独或混合）永不接取、交付或追踪；未知/空/字符串 kind 保守阻断；任何 take/finish 先记账只发一次，历史尝试不重发；同类怪共享击杀叠加取 max，不本地扣减。

### 2026-12-18 21:08–21:10 实机验收真实结果（PID 13780，客户端 0.17.2）

- 起点只读：`map31 (3000,1800)`，角色 Lv74，HP 79352，预检 `auto=false`。
- 真实接取 4 条成功，均为官方 `game.ask('takeCBQuest',[key])`，回执均 `s=resolved,f=true,i=key,info=null`，新 `observe` 确认 state103：

| key | qid | action id | 时间 |
|---|---|---|---|
| `"1"` | 1439 | `t_edd58c062c` | 21:08:57 |
| `"2"` | 1425 | `t_befe3f7d71` | 21:08:59 |
| `"3"` | 1426 | `t_c7c5983e90` | 21:09:00 |
| `"5"` | 1441 | `t_6e36ad8999` | 21:09:04 |

- `key"8"`→1443 `kinds[3,3,3,3]` 纯捕捉每次 `kind_not_allowed` 跳过；4 条成功后 `initCB` 返回 `f:true,n:1` 仅剩 key8 → 无安全候选 → 转 hunt。真实 attempts 仅新增 take key 1/2/3/5；旧 key`"6"`(1421) 与 finish 记录全未动；1429 以 `blocked_prior_attempt`（旧 `flag_false f_522793ad91`）阻断未重试；`delivered` 为空。
- 免费传送 `31→16 玉蜂林`：`arrived`，耗时 2.08s（背包有 1363 逍遥游(30天)，免费分支 `useTransport(16,false)`）。到位只读 `auto=false,autoKnown=true` → 调用官方 `g.auto.startAuto()` → `s=called,auto=true,autoShown=true,autoPlayed=0` → 只读复核 `auto===true`；随后 `played 1→4`、`inBattle/fighting` 多次为 true。全程未调用 `stopAuto`/`useItemGold`/取消任务/攻击包。
- 运行到上限：`outcome=max_cycles`（50 圈约 88s，`ok=false` 属有界运行正常结束）；日志在工作区 `D:/harness工作区/bounty-eb59/runs/loop_live_02.json`（215081B，工作区不在仓）。
- 之后 21:12:19 只读 `status`：`map16 (1600,500)`，`inBattle=false`；总悬赏 14 = 可交仅 1429（历史阻断）+ 进行中 13 条（旧 9 + 新 4）。新 4 条：1425 苍蝇老虎 20→2（剩 2）；1441 仙人掌 15→0 已完成 / 顽童冰妖 15 未动；1426 冒险雪鼠 20 未动；1439 愤怒之王 1 未动。旧 9 条（map28 云麓山脉）未动。说明内置自动战斗确实在打，任务进度真实推进。

### 离线回归与主仓路径说明

- 主仓副本测试命令：`cd D:/Git/11/magict/tools/bounty_runtime_0172/tests; D:/python/python.exe -m unittest discover -s . -p 'test_*.py'` → `Ran 266 tests ... OK`（exit 0，约 9.5s）。构成：旧 80（test_bounty_host 51 + test_deliver 16 + test_transport_0172 13）+ 新 test_board_0172 31 + test_hunt_0172 64 + test_loop_0172 73 + test_autostart_0172 18 = 266（即 175 基线 + loop 73 + autostart 18）。全部纯离线（Python unittest + Node 假 V8 夹具），不附加实机。
- 路径：`bounty_hunt_0172.py` 的 `DEFAULT_DB_PATH` 与 `test_hunt_0172.py` 的 `DB_PATH` 仍指向真实只读静态库 `D:/harness工作区/mcgame-data/build/mcgame_data.sqlite`；`bounty_0172.py` 的 `REAL_RUNS` 与 `bounty_loop_0172.py --runs-dir` 默认仍指向 `D:/harness工作区/bounty-eb59/runs`（真实账本/日志目录，不入仓）——与主仓 `bounty_host.py` 的默认真实路径做法一致，故保留硬编码。JS 模板路径均相对模块自身（`HERE/js/...`），主仓副本使用主仓 `js/`。新复制的 4 个测试文件已自带 `KIT = TESTS.parent if (TESTS.parent / "bounty_host.py").is_file() else ROOT / "mcgame-kit"` 主仓自适应，夹具只用系统临时目录，不写真实 runs；11 个复制文件与工作区来源 SHA-256 完全一致，未再改动。

### 当前状态（2026-12-18 21:13 更新）——已被文末《2026-12-18 23:50 – 2026-12-19 01:10 实机》章节取代

- 离线：新模块经验收修复（board F1–F5、hunt 4 项 findings）后，离线测试由 175 基线增至 **266 项全绿**；工作区与主仓副本均 `Ran 266 tests OK`。
- 实机：**4 条真实接取成功并开始自动战斗击杀，任务进度真实推进**（见上节）；官方 `startAuto` 于 21:09 实机调用成功。这证明“读板接取 → 免费传送野外目标图 → 官方开启内置自动战斗 → 击杀计数推进”已真实发生。
- 未完成/边界：一整轮“击杀→变 104→免费传回城→`closeTo` NPC→官方 finish→再继续接”的**完整闭环尚未在本次运行内实机走完**（本次 `max_cycles` 结束时尚在玉蜂林战斗，之后只读观察到进度推进但无新 104 可交）；1429 仍历史阻断；奖励选择 `at==2` 未支持；WinForms 主框架未接入；双图任务 `byMap` 调度仅离线单测，本次只实机到达并打了第一张图 map16，自动切到第二张图（map35 冰石雪原）尚未实机触发；收集类 kind1 未实机；内置 auto 仅由脚本在野外目标图开启，城镇未动；真实服务端边界阈值未探测。

## 2026-12-18 23:50 – 2026-12-19 01:10 实机：0.17.2 全自动悬赏流水线（批量交付 / 蓝旗刷新 / 轮次语义 / 常驻守护 / 距离修复）

本节取代 21:13 章节的“当前状态/边界”。以下行为与数字均来自真实常驻运行（`D:/harness工作区/bounty-eb59/runs/` 账本与日志，不入仓）。

### 新增/更新模块

| 文件 | 说明 |
|---|---|
| `js/moli_q0172_flags.js`（新增，<6KB 纯 ASCII） | `op=cbflag` 调官方 `game.ask('initCBByItem',[k])` 刷新公告板（k 默认 3=蓝，模板 1332）；`op=cbflagcount` 只读 `itemNum(29, flag)` 预检，不消耗；返回 `JSON.stringify({ok:true,nonce})`，不发裸包。 |
| `bounty_board_0172.py`（更新） | `Board0172.flag_count()` 只读预检、`Board0172.refresh()` 官方刷新薄层；两者都按 action id 单发，不重复发送。 |
| `bounty_loop_0172.py`（更新） | 批量集中交付、动态换图（`mapTotals/huntOrder`）、unknown 宽限、`loop.stop` 优雅退出与每 tick 状态文件、`npc_distance=50` + 停稳等待、轮次归档、蓝旗刷新预算。 |
| `tests/test_flags_0172.py`（新增） | 蓝旗模板 ASCII/尺寸、预算、预检、usageLog、轮次筛选与换图顺序的离线回归。 |

### CLI（启动常驻 / 停止 / 看状态）

```powershell
# 启动常驻：max-cycles/max-seconds 默认 0=无限；每 tick 原子写 runs/loop_live_state.json
D:/python/python.exe D:/Git/11/magict/tools/bounty_runtime_0172/bounty_loop_0172.py --pid <PID> --poll-interval 1.0 --npc-distance 50 --deliver-batch-min 6 --unknown-grace-seconds 180
# 优雅退出：进程在当前 tick 结束后返回 stopped_by_user，不丢账
New-Item -ItemType File D:/harness工作区/bounty-eb59/runs/loop.stop
# 实时状态（updatedAt/cycles/phase/mapId/inBattle/auto/autoPlayed/ready/active/pendingDeliver...）
Get-Content D:/harness工作区/bounty-eb59/runs/loop_live_state.json -Raw
# 有界调试/单条交付（不攒批、不刷卡）
D:/python/python.exe D:/Git/11/magict/tools/bounty_runtime_0172/bounty_loop_0172.py --pid <PID> --max-cycles 20 --deliver-batch-min 0 --no-refresh
```

PID 必须先动态查当前 `MCGame.exe`，不要复用旧值。

### 批量集中交付

- 默认 `--deliver-batch-min 6`：可交数 <6 且仍有可推进任务（`byMap` 非空）时先攒（`deliver_batch_deferred_accumulate`），不逐条传送；没有目标/候选时强制交付小批量；`--deliver-batch-wait-seconds > 0` 才按时间上限强交（当前默认 0）。
- 达到阈值后按目标地图分组（每图只做一次免费传送），同图按 NPC 分组连续交付；单条失败记 `deliver_failed` 并跳过，继续下一条/下一图，不中断整批。
- 真实证据：`pending=4` 时保持不交；`ready=12` 时 00:40–00:41 一次交付 12 条。

### 蓝旗刷新（官方 `initCBByItem`）

- 板子 `f:false` 或无安全候选时，先 `cbflagcount` 只读预检：无旗（<1）→ `no_flag`，不发送、不记账、不动账本；有旗才 `claim r_<10hex>` 再 `cbflag` 调官方 `initCBByItem([3])`。
- `usageLog` 逐次记录 `before/after/consumed/actionId/回执`；`empty_reply`（`s=error` 且 `consumed=0`、前后数量相同）非致命，记 `empty_reply`，不扣旗、不终止。
- 预算：`--max-refresh-per-run`（默认 20）、`--no-refresh`、`--flag-color`（默认 3）、`--flag-template-id`（默认 1332）。真实：flag 25 条 / success 17 / 累计消耗 17 面；`empty_reply` 若干，均 consumed=0。

### 动态换图

- `plan_hunt` 的 `byMap` 汇总为 `mapTotals`（每图剩余总和降序，并列按 mapId 升序），`huntOrder` 即执行顺序。
- `pick_next_map`：当前图剩余 >0 且 `>= max(5, 0.25 × 其他图最高剩余)` → 留在当前图；否则切到剩余最高的图。
- 真实：`map28 剩 7 / 其他最高 81` → 换到 16；`map35 剩 78 / 其他最高 75` → 留在 35。

### 常驻守护与 unknown 宽限

- `max_cycles/max_seconds` 默认 0（无限）；`runs/loop.stop` 优雅退出；每 tick 原子写 `loop_live_state.json`。
- `observe` 瞬时 not-ready 记 `unknown_wait_retry`，在 `--unknown-grace-seconds`（默认 180）内不停；超过才 `unknown_status_persistent` 停止。此前“一次 not-ready 就杀进程”的行为已废弃。
- auto：仅野外目标图、只读 `autoKnown===true && auto===false` 时调官方 `g.auto.startAuto()`；城镇不动、任何地方不调 `stopAuto`。
- 真实常驻：PID 36160（`--poll-interval 1.0 --npc-distance 50 --deliver-batch-min 6 --unknown-grace-seconds 180`）+ worker 19416；01:12 状态 `cycles=471, mapId=28, auto=true, autoPlayed=119, activeCount=14, pendingDeliver=0`。

### 距离修复

- `npc_distance` 默认 50（原 150 过宽）。传送后等 NPC 可读且玩家连续两次坐标不变（停稳）再调用交付。
- 仅当服务端明确 `flag:false` 且 `reasonClass=="distance"`，才允许“真实重新靠近”后的一次受控重试，总 distinct action id ≤2。
- 真实：95px 触发“距离太远”拒；1416 旧 `f_65a9094d8b` 被拒后重试成功 `f_1cbf8d569a`（attemptCount=2）。

### 轮次语义（可重复悬赏）

- 同一 qid 可重新接取：成功 take 之后有成功 finish 的旧记录在交付前归档到 `archive.finish`，以新 action id 重新交付；同一 key 的新报价归档到 `archive.take`。
- 真实：`archive.finish` 37 个 qid、`archive.take` 10 个 key；1425/1426/1441 等均归档旧记录后重新成功。

### 实机数字（`runs/bounty_attempts.json`，2026-12-18T23:50 之后）

- `finish` 39 条、success 38；`archive.finish` 37 qid；`archive.take` 10 key；`flag` 25 条、success 17、累计消耗蓝旗 17 面。
- `take` 当前 10 条 key1..10 → 1428/1414/1485/1479/1416/1476/1427/1477/1487/1442，全部 success。
- 代表批次：00:29–00:30 交付 1413/1422/1431/1438/1442；00:40–00:41 一批 12 条（1415/1417/1427/1432/1434/1439/1440/1433/1414/1423/1424/1425）；00:43 1477；00:49 一批 8 条（1418/1419/1420/1430/1435/1436/1437/1441）；00:55 map10 NPC295 一次停留连续 6 条（1479/1482/1484/1485/1486/1487）；00:59 map31 NPC446 连续 4 条（1426/1427/1432/1439）；01:08 一批 9 条（1426/1427/1428/1432/1439 在 NPC446；1415 在 NPC465；1416 在 NPC510；1433 在 NPC519；1414 在 map9 NPC277）。
- 1429 始终 `blocked_prior_attempt`（旧 `flag_false` 距离拒 `f_522793ad91`）。

### 仍然禁止（本批未变）

kind3 捕捉单独或混合永不接取/交付/追踪；未知/空/字符串 kind 阻断；不用 `useItemGold`（只走免费 `useTransport`）、不花券、不取消任务、不发裸协议包、不用 CUA/截图/键鼠；不调 `stopAuto`/不重置；take/finish/flag 一律先记账、同一 action id 只发一次。蓝旗消耗是用户授权行为，逐次写入 `usageLog` 与 `flag` 账本。

### 离线回归

- 工作区与主仓副本均 `Ran 307 tests OK`（原 304；新行为调整后净 +3 条守护/轮次用例）。此前 31 项过期断言已按新语义修正：失败类改为“记录并继续”、换图按 `mapTotals` 阈值、unknown 测试显式 `unknown_grace_seconds=0` 保持“超时停”、轮次按 `archive` 语义；kind3/超时不重发/1429 阻断/纯 ASCII 等安全断言全部保留。

### 未完成 / 风险（如实）

- `--deliver-batch-wait-seconds` 仍为 0：小批量只能靠“无目标/无候选”强制交付，长时间凑不满 6 条会一直不交（实测可接受，但未设时间兜底）。
- unknown 宽限只经离线验证，未遇真实 worker/场景瞬时故障。
- 多角色多开与 WinForms 中控未开始；奖励选择 `data.at===2`、收集类 kind1 仍未实机。

## 多账号运行（2026-12-19 试跑）

> 本节是 2026-12-19 下午双客户端试跑后的运行约定。多账号目前只是**顺序试跑**，尚不支持两个 loop 同时运行；真实过程与完整数据见 [开发日志.md](../../docs/开发日志.md) 同时间节与 [自动悬赏交接.md](../../docs/自动悬赏交接.md)。

### 目录与多开

- 多个客户端可以共用同一份 `D:\game\magicgame\MCGame-windows\MCGame.exe`，多开不需要多份安装目录：当天 PID 20416 `trrrgts`（charId 33540）与 PID 16624 `adasrfwa`（charId 33541）路径相同。
- 每账号单独一个 runs 目录：`--runs-dir D:/harness工作区/bounty-eb59/runs/acct_<角色>/`。该目录下各自持有 `bounty_attempts.json`（账本）、`loop_live_state.json`（状态）、`loop.pid`/`loop.out`/日志、`loop.stop`（停止标记）；`loop.stop` 按目录独立，不会影响另一账号。
- 当天目录：`runs/acct_trrrgts/` 由原 `runs/bounty_attempts.json` 复制而来，延续 `trrrgts` 的真实历史；`runs/acct_adasrfwa/` 为全新空账本。原真实账本 `runs/bounty_attempts.json` 未被改写。

### 当前并发限制：同一时刻只跑一个 loop

- 同一 Windows 用户下多个 `MCGame` 客户端共用 `%LOCALAPPDATA%\MCGame\moli-bounty-result.json` 作为模板结果文件（`FridaTransport`/`frida_host_worker` 也读同一路径）。两个 loop 同时跑会互相覆盖或串读结果。
- 因此**当前同一时刻只跑一个 loop**；当天是顺序测：先 A，写 A 的 `loop.stop` 优雅停止后再起 B。
- 并发多账号前必须先改：给每个 PID 分配独立结果文件名（模板写入路径 + host/worker 的 `out_fragment` 按 pid 区分），或加跨进程互斥锁。此项未修。

### 账号 A 示例与结果摘要（PID 20416 `trrrgts`）

```powershell
D:/python/python.exe D:/Git/11/magict/tools/bounty_runtime_0172/bounty_loop_0172.py --pid 20416 --runs-dir D:/harness工作区/bounty-eb59/runs/acct_trrrgts --poll-interval 1.0 --npc-distance 50 --deliver-batch-min 6 --log D:/harness工作区/bounty-eb59/runs/acct_trrrgts/loop_A.json
# 停止：写该账号目录自己的停止标记
New-Item -ItemType File D:/harness工作区/bounty-eb59/runs/acct_trrrgts/loop.stop
# 状态：D:/harness工作区/bounty-eb59/runs/acct_trrrgts/loop_live_state.json
```

- 常驻循环 PID 19856；按旧账本轮次判定可交 `[1419,1422,1424,1425,1435,1441]`，1429 为 `blocked_prior_attempt`（未重试）。
- 14:31:30–14:31:44 连续交付 6 条 `success`：1419→`f_35c280aa9e`、1422→`f_28287738c5`、1424→`f_3a580e2e8a`、1425→`f_7a8e3ad9aa`、1435→`f_3808293d14`、1441→`f_d23085d2fb`。
- 接取 22 条（`takenCount=22`，`active=22`），随后在 map35 狩猎（`auto=true`，`autoPlayed=1`）。
- 写 `acct_trrrgts/loop.stop` 后优雅停止：`outcome=stopped_by_user`，`cycles=52`，`deliveredCount=6`，`takenCount=22`，日志保存为 `acct_trrrgts/loop_A.json`。
- 运行中 `lastError` 曾记 `board_error:empty_reply`（悬赏板 `initCB` 偶发空回执），非致命，未导致停止。
- 同批只读核验：仅对 `trrrgts` 用官方 `initCBByItem([3])` 走临时账本，两次回执 `f:true`，读数 1863→1863（consumed 0，第一次未扣旗）→1862（consumed 1）；之后 `trrrgts` 蓝旗 1862、金币 248,317,322、点券 4,226,607，`adasrfwa` 蓝旗仍 2993、金币 248,291,046、点券 2,112,803，均未因另一账号刷新而变化，金币两边都未动。

### 账号 B 的 `transport_error` 记录（PID 16624 `adasrfwa`，未完成）

- 用全新 `runs/acct_adasrfwa/` 启动循环 PID 22140；客户端 PID 16624 在启动后消失（用户可能关闭或重开客户端），循环报 `status_not_ready:observe_exception:TransportError:persistent_target_unavailable:process PID not found (pid=16624)`。
- B 的账本 `runs/acct_adasrfwa/bounty_attempts.json` 留下 4 条 finish `transport_error`（`no_raw_response`）：1428→`f_56374e69a9` 14:34:00、1430→`f_a8e45ceb44` 14:34:02、1435→`f_3a8ce36285` 14:34:05、1436→`f_dec13e9aa4` 14:34:08。
- 这 4 条 `serverReceived=false`、`flagConfirmed=false`：不能确定服务端是否收到，按规则**不自动重发**，也不要手改成 success。take 桶为空、flag 桶为空。后续重登后是否允许受控处理这 4 条，需人工明确决定。
- 之后终止了挂在已死 PID 上的循环 22140，并清理残留的指向 16624 的 `frida_host_worker`。B 的测试未完成。
- 约 14:45 检查已无 `MCGame.exe`、`bounty_loop`、`frida_host_worker` 在跑；当前无游戏、无循环运行。PID 必须先动态查当前 `MCGame.exe`，不要复用本节旧值。
- 后续顺序：重登客户端后续测 B → 结果文件按 PID 隔离（或互斥锁）→ 才并行多账号；WinForms 中控与多进程 launcher 尚未开工。
