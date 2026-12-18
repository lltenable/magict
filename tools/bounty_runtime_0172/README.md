# 自动悬赏运行时（Frida + V8，适配 MCGame 0.17.2）

本目录是主仓内的**只读/受控**运行时代码副本，来源于工作区 `D:/harness工作区/mcgame-kit/`。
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
- 已有尝试记录（任何状态）一律阻断；`timeout`/`transport_error`/`accepted_unconfirmed` 等绝不自动重发；
  只有显式 `flag:false` 且 `reasonClass=="distance"` 才允许在同一 NPC 阈值内“真正移动后”的一次受控重试；
  人工 `--allow-retry-timeout` 最多一次且总 distinct action id 不超过 2。
- 移动只走官方 `closeTo/routeTo`；`move.sent` 不是到达，距离用最新 `player.posX/Y` 与实时 NPC 坐标计算。
- 成功判据：raw `flag:true` + 官方本地 `has:false`/`log:true` + 新 `observe` 任务簿无该 qid。
- 公开仓库不放真实账号/凭据/原始日志；真实尝试与原始日志留在 `D:/harness工作区/bounty-eb59/runs/`。

### 当前状态（2026-12-18 16:28–16:34 实机，客户端 0.17.2，PID 12940）

- 持久附着与同会话连续只读稳定性：同一 worker 进程 30 次只读全部成功、0 错误，中位约 16ms。
- 0.17.2 适配后真实交付 **19 条**：NPC 446 的 1432/1417/1418/1419/1426/1427/1428/1430/1434/1435/1436/1437/1439/1440/1441/1442（16 条），
  NPC 465 的 1415，NPC 510 的 1416，NPC 519 的 1433。每条均为官方 `flag:true`（`qn` 依次 -1..-19）、
  `officialResult {return:true, questStillPresent:false, questLogHasQid:true}`、新观察任务簿移除；连续提交实测间隔 2025–2985ms。
- 交付后实时状态（末次只读）：`mapId=31`，位置 `(1047,927)`，HP 79352；剩余 10 条悬赏 = 1 条可交
  （1429，旧历史阻断不重试）+ 9 条进行中 state103（1475/1476/1477/1479/1482/1484/1485/1486/1487）。
- 同会话连续提交的 `pacing.targetGapMs` 实测 2025.4–2984.8ms（落在配置的 2000–3000ms 区间内）。
- 旧历史条目 1429/1413/1414 原样保留；未接取任何新悬赏、未取消、未花费金币/券/道具、未动内置自动战斗。
- 仍未完成：WinForms 主框架接入、自动接取→打怪/收集→回交闭环、奖励选择（`data.at===2`）、真实服务端边界阈值探测。
