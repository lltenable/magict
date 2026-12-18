# MCGame 0.17.2 官方 JS 功能模块解析

> 面向后续开发者的速查：想调某个游戏功能，该找哪个 SystemJS 模块、哪个对象、哪个方法。本文把散落在工作区逆向笔记里的 0.17.2 模块级结论整理为正式文档，只整理已有笔记与主仓已验收记录，不新增实机操作。角色信息只写“角色 Lv74”，不含账号、凭据、token、cookie 或原始日志。
>
> **旧版对象表见 [自动悬赏接口与字段.md](自动悬赏接口与字段.md) §2，本文不重复旧版细节。** 旧版 `globalThis.__mc` 在 0.17.2 已移除，入口改为捕获 `ScreenManager.active`；下文路径全部是 0.17.2 的，可复用概念（`book.questList`、`entry` 字段、`closeTo`、NpcStore 等）以“0.17.2 路径 + 与旧版差异”写出。
>
> 证据截止 2026-12-18 21:00（Asia/Shanghai）。自动战斗 `startAuto` 的专项核查笔记 `rev-auto-0172-notes.md`（20:57 生成）已并入 §3；该核查是只读研究（bundle 静态源码 + 实机 `toString()` 比对），`startAuto` 的实际调用效果尚无实机回执，文中如实标注。

## 0. 概览

### 0.1 分析对象与解码

- 客户端 0.17.2 主包：`%LOCALAPPDATA%\MCGame\ota\0.17.2\assets\main\index.f1eb2.js`，7,666,477 字节，约 7.66MB，单行混淆 JS；UTF-8 解码后长度为 7,666,004 个字符。【静态】
- 模块形态：SystemJS，注册名 `chunks:///_virtual/<模块名>.js`；运行时用 `System.get('chunks:///_virtual/ScreenManager.js')` 取模块命名空间，再取 `.ScreenManager` 等导出。【静态】+【实机·只读】（`System.get` 取模块在实机只读侦察中确认可用）
- 字符串混淆：模块内以 `_mcb(idx)`（及模块内别名，如 `const ES=_mcb`）引用开头字符串表 `_mca()`；表共 6645 项，启动时左旋 170 次；`_mcb(0x442)` 解出 `chunks:///_virtual/accountLink.js`。静态还原出 1273 个 `System.register` 模块，未解码引用 0 个。`_mca/_mcb/_mcid` 只是混淆字符串解码器，不是游戏 API。【静态】
- 下文提到的 `raw` 是**原始 bundle 按 UTF-8 解码后的 Python 字符索引**（不是字节偏移，也不是解码替换后的文本偏移），仅供回查，客户端热更新后会漂移。【静态】

### 0.2 为什么旧 `globalThis.__mc` 没了

- 0.17.2 的 release 包移除了旧开发句柄：`DevHandle` 导出为空函数（`function(d){return;}`），解码后搜索 `globalThis.__mc` / `['__mc']` 为 0 命中。旧脚本 `moli_bounty_runtime.js` 因此报 `no_mc`。【实机】+【静态】
- 新版 `Core`/`Flow`/`WorldScreen` 只存在于 SystemJS 模块闭包中，不导出为全局。`globalThis.__mcBoot` 是 NativeOta 的启动对象（另有 `__mcVoiceEvent`、`__mcRestartVM` 等内部 native 全局），不是游戏对象入口，不要拿它们当 API。【静态】
- 实机替代入口：在 `System.get("chunks:///_virtual/ScreenManager.js").ScreenManager.prototype.active` 的 getter 上包一层只读转发并记录 `this`，`this.current` 即活动 `WorldScreen`；活动屏幕 `name === 'world'` 时其 `.game` 为 `Core`。主仓 `tools/bounty_runtime_0172/js/moli_q0172_runtime.js`、`moli_q0172_finish.js`、`moli_q0172_transport.js` 即此模式，工作区的 `moli_q0172_board.js`、`moli_q0172_huntstate.js` 同源。【实机】
- 旧版对照：0.16.7 是 `globalThis.__mc.screens.active` / `__mc.flow` 等直接挂全局（`MMOGame.js`），因此旧版 walkthrough 中的 `__mc.…` 路径不能原样搬到 0.17.2。相关旧版细节见[自动悬赏接口与字段.md](自动悬赏接口与字段.md) §2（该文更新时间为 2026-12-18 02:43，写的是旧进程/旧版对象路径）。【旧版】

### 0.3 证据级别

| 标记 | 含义 |
|---|---|
| 【实机】 | 实机执行过该官方调用，并有真实回执或后续只读确认（到达地图、任务簿移除、`flag:true` 等） |
| 【实机·只读】 | 在 0.17.2 实机进程里只读取值、枚举字段/原型名；未调用写方法 |
| 【静态】 | 0.17.2 bundle 静态解码还原（方法体/常量/偏移）；未运行，需运行期复核 |
| 【旧版】 | 0.16.7 或更早的观测/文档，仅历史参考，不当作 0.17.2 事实 |
| 【待核实】 | 笔记未覆盖、两次静态还原有分歧或需实机确认 |

### 0.4 速查：想做什么 → 看哪里

| 需求 | 0.17.2 入口（均为官方对象方法，调用限制见各节） |
|---|---|
| 拿活动世界屏幕 | 捕获 `ScreenManager` 实例后取 `.active`（=`current`），确认 `name==='world'` |
| 读任务簿 / 进度 / 可交状态 | `g.quests.book.questList`（`Map<qid, entry>`）、`book.questLog`、`book.qn` |
| 刷新任务数据 | `g.quests.init()`（官方 `initQuestManager`） |
| 交任务 | `g.quests.finish(entry, y, z)`，成功看 `onFinishQuest` 回执 `flag:true` |
| 公告板候选 / 接悬赏 | `g.ask('initCB', [])` / `g.ask('takeCBQuest', [key])`；纯函数在 `callBoard.js` |
| 读内置自动战斗状态 | `g.auto.auto / shown / played / defend*`（只读） |
| 开启内置自动战斗（官方方法，是否调用按后续日志的策略） | `g.auto.startAuto()`（无参本地状态机，不自动遇敌；见 §3.1） |
| 看战斗对象 | `a.battle`、`a.battle.w.store`、`a.battle.stage.round`（`watching` 等只读） |
| 传送 | `g.useTransport(mapId, flag)`（`Core.useTransport`，只走免费定时道具分支） |
| 移动 | `a.move.closeTo(x, y)` / `a.move.routeTo(x, y)`（返回不是到达回执） |
| 找 NPC / 战斗型怪 | `a.npcs.get(id)` / `.byId` / `.all()`（`NpcStore`） |
| 点 NPC / 怪 | `a.clicker.click(liveNpc)`（`NpcClicker`） |
| 静态表 | 只读 sqlite `mcgame_data.sqlite`（工作区外部，见 §6） |

## 1. 模块总图与入口对象

### 1.1 入口链：ScreenManager → WorldScreen → Core

- `ScreenManager.js`（模块 raw 4033903）：构造保存 `stage`、`shown`；`get active(){return this.current}`（getter raw 4034327）；`show(g)`（raw 4034367）销毁旧屏幕并把 `this.current` 设为新屏幕。**`active` 是屏幕对象（`WorldScreen` 实例），不是 `Core`，更不是 `__mc`。**【静态】
- `Flow.js`（raw 1788538）：构造保存 `this.screens = ao`（屏幕管理器，raw 1790765 附近）；`openWorld(...)` 加载世界表、构造网络适配器与 `new WorldScreen(...)`（raw 1807889），随后 `this.screens.show(ws)`（raw 1808493）。因此正常进世界后 `screens.current === screens.active === 该 WorldScreen`。`Flow.openMock` 用 MockNet，仅离线用；线上正常路径是 `openWorld` 的适配器（`notify/call/onPush`）。【静态】
- `WorldScreen.js`（raw 7385622，类混淆名 `fC`）：构造里 `new Player(...)`（raw 7403835）、`new Core(net, this.player, templates, …)` 赋给 `this.game`（raw 7404159，`Core` 混淆名 `bw`）、`new NpcStore(...)`（raw 7402501）、`new PlayerMove(...)`（raw 7509441，`this.move=fF` raw 7511341）、`new NpcClicker(...)`（raw 7511508）。【静态】
- `Core.js`（raw 999098，类 raw 1003439，导出别名 `Core = bw`）：核心字段 `net, player, quests, auto, world, gate, data, ui, templates, slots, chat, char, items, skills, Gems/mountClock, fazenda, pets, longBuffs, shops, settings, tbag …`（raw 1006699 起）。`Core.world` 是 **`WorldNet`**（`new bc(...)` raw 1010814），只做逻辑网络业务，**不含** `npcs/move/closeTo/routeTo`；`Core` 本身也没有 `active/screens/npcs/move`。【静态】
- 实机只读复核：`g = a.game` 含 `net, player, quests, auto, settings, tbag, world, …`；`a.player === g.player` 为真；`g.net` 是普通适配器对象，自有键仅 `notify, call, onPush` 三个函数；`q.net === g.net` 为真。【实机·只读】

```
Flow (MMOGame 内部；旧 __mc 曾挂在 MMOGame.js)
  └─ screens : ScreenManager 实例
       └─ get active() === .current
            └─ WorldScreen（实机确认 name === 'world'）
                 ├─ .game : Core(bw)
                 │    ├─ .net      : 与 WorldScreen.net 同一适配器（Flow.openWorld 创建）
                 │    ├─ .player   : Player（与 WorldScreen.player 同一引用）
                 │    ├─ .quests   : QuestNet（同 .net；.book/.tables 见 §2）
                 │    ├─ .auto     : AutoState 实例（见 §3）
                 │    ├─ .world    : WorldNet（逻辑网络业务，不是屏幕）
                 │    ├─ .gate     : RpcGate（只被 Core.send/Core.ask 使用）
                 │    └─ .ask/.send/.useTransport/... 封装，见各节
                 ├─ .player : Player
                 ├─ .net    : 网络适配器
                 ├─ .world  : 服务端世界快照（chooseData/line/mapId…，不是 Core.world）
                 ├─ .npcs   : NpcStore（.byId Map<number,npcEntry>、.hidden、.get/.all）
                 ├─ .move   : PlayerMove（.walker；.closeTo/.routeTo）
                 ├─ .clicker: NpcClicker（.click(liveNpc)、.target、.env）
                 ├─ .battle : BattleHost（.active/.fighting/.stage/.w…）
                 ├─ .encounter : 遇敌/挂机检测状态对象
                 ├─ .links  : LinkEvents（.transport.env …）
                 ├─ .creatures : CreatureStore 资源模型缓存（不是怪物名册）
                 └─ .mapWorld() : 每次返回新的 UI 适配器对象（routeTo/closeTo 转发 this.move）
```

### 1.2 WorldScreen 常用字段（实机只读 + 静态构造）

| 字段 | 说明 | 证据 |
|---|---|---|
| `a.name` | 活动世界屏幕为 `'world'`；诊断先判这个 | 【实机·只读】 |
| `a.mapId` / `a.templateId` | 当前地图 ID / 模板 ID；副本中两者不等，普通图相等（判断可用 `模板===地图`） | 【实机·只读】 |
| `a.mapCtx` | 含 `lineId`、`mapName`（实机只读值如 `{lineId:6, mapName:"仙朵拉城"}`） | 【实机·只读】 |
| `a.mapToken` | 换图会递增的令牌 | 【实机·只读】 |
| `a.inBattle` | 是否在战斗；与 `battle.fighting` 分开检查 | 【实机·只读】 |
| `a.player.taskSweep` | 与 `g.player.taskSweep` 同一对象；扫荡/挂机任务态 | 【实机·只读】 |
| `a.move.walkable` / `a.move.paused` | 可走 / 暂停；官方移动前置 | 【实机·只读】 |
| `a.move.walker` | `posX,posY,objX,objY,moveRoute…`；实时位置优先读它 | 【实机·只读】 |
| `a.links.transport` | `{alert, env}`；`env` 为普通对象（只一层），13 个函数见 §4 | 【实机·只读】 |
| `a.creatures` | `CreatureStore` 模型缓存；实机 `cache.size=36`、`base` 为美术资源基址、`indexed=true`、`rev=9` | 【实机·只读】 |
| `a.target` / `a.hoverNpc` / `a.targetIP` / `a.npcViews` | 点选/悬停视图状态；实机只读时 `targetIP=null`、`hoverNpc=null`、`npcViews={}` | 【实机·只读】 |
| `a.gate` / `a.ui` / `a.net` / `a.world` / `a.vm` | 静态构造存在；注意 `a.world` 是快照 | 【静态】 |

- 原型共 265 个成员（实机只读）。相关名：`buildBattle, buildEncounter, enterBattle, showBattleHud, toggleBattleSet, leaveBattle, battleLook, battleFairy, replayHeldSweep, warmBattle, battleReady, crossBattleRank, spawnNpc, spawnLookNpc, walkNpc, tickWalkNpcs, markNpc, dropNpc, showNpcs, wireChat, listenNpc, npcTip, npcCenter, targetAct, npcAt, autoTaskPanel, taskSweepPanel, listenAutoTask, wireQuestNet, load, mapWorld, newWalker …`。实机只读确认 `enterBattle` 为 function，而 `startBattle/onEncounter/attackNpc/clickNpc/clickMonster/npcClick/doClick/useTransport/useItem/moveTo` 在实例上**不存在**（`undefined`）——不要凭猜名字调用。【实机·只读】

### 1.3 命名陷阱

- `questManager.js` ≠ 任务管理器：它前半是 `canTakeTree/heldTree/loopInfo/loopRows/questCount/canFinishRemotely` 等工具，后半是 `QuestManagerPanel`（任务簿 UI）。它的 `['finish']()` 只是 `this.game.quests.finish(picked, selectId??-1, null)` 的 UI 包装。真正持有任务状态的是 `questNet.js` 的 `QuestNet`。【静态】
- `quests.js` 主要是纯展示辅助、`QUEST_TYPE`/`CURRENCY` 等常量和 `QuestBook` 数据类；`questTable.js` 是静态表条目工厂 `QuestTables`。【静态】+【实机·只读】
- `Core.world`（WorldNet）≠ `a.world`（世界快照）≠ `a.mapWorld()`（临时 UI 适配器）。要找 NPC/移动请到 `a.npcs` / `a.move`。【静态】
- `a.links.transport.env` 是 `LinkEvents` 给传送 UI 的宿主环境；`g` 是 `Core`。两者不同层。【实机·只读】
- `callBoard.js` 的纯函数导出在模块顶层，不在 `Core`/`QuestNet` 上；运行时与 `quests.js` 顶层都没有 `canTake` 导出（`canTake` 在 `QuestNet.prototype` 与 `QuestBook.prototype` 上）。【实机·只读】

### 1.4 Player：getter 与 data 双形态

- `Player.js`（raw 3602282，类 raw 3603104）：构造 `this.data = x, this.prop = y`；`g.player.data` 保留服务端原始字段名（`id,name,exp,classId,pmLevel,currentHp,currentMp,currentSp,posX,posY,posMapId,posDir,bagSlotNum,petMaxNum,showPetId,timeLag,gold,money,goldBind,moneyBind,gender…`，部分值可能是字符串）。【静态】+【实机·只读】
- 原型 getter：`id, name, classId, level, currentHp, currentMp, currentSp, maxHp, maxMp, maxSp, exp, expSkill, posX, posY, posMapId, money, moneyBind, gold, goldBind, exPoint, bagSlotNum, gender, …`。实机只读得到 `player.level=74`、`maxHp=79352`、`currentHp=79352`、`currentMp=704`、`maxMp=704`、`bagSlotNum=6`、`actionState=1`、`exPoint=1000`、`rebirthRank=0`。【实机·只读】
- `level` 由 `exp` 经换算得到，不是 `data.level` 直取；`currentHp` 等 getter 做数值归一化，`data.currentHp` 可能是字符串。`g.player.posMapId` 实机为字符串 `"31"`，比较时用 `Number(...)`。`g.player.posX/posY` 是 data 最近同步值，移动实时位置优先 `a.move.walker.posX/posY/objX/objY`。【静态】+【实机·只读】

## 2. 读取任务相关 JS 模块

### 2.1 `g.quests` 是 QuestNet，`g.quests.book` 是 QuestBook

- `questNet.js`（模块 raw 3850343，导出类 raw 3850927）：构造 `this.net = x; this.player = y; this.host = z; this.book = new QuestBook(()=>this.tables);`。`host` 不是网络对象，是 `Core` 传入的回调包（`itemNum/itemNumByColor/petNumByColor/enoughBag/enoughPetSlot/npcOnMap/template/nextGuide/callGuide`）。`Core.js` raw 1009447 `this.quests = new au(bx, by, {回调…})`，`au = QuestNet`，`bx = Core.net`，`by = Core.player`。【静态】
- 实机只读：`g.quests` 自有键 `book, tables, text, focus, visible, loopQuestStartTime, lines, opens, closes, says, finished, changes, mapNameOf, lastInitTime, npcClass, guides, net, player, host`；`q.tables` 已就绪、`q.visible=false`、`q.focus={full:null,npcId:null}`、`q.lastInitTime` 为进世界时刻。`g.quests.tables` 初始为 `null`，由 `WorldScreen.wireQuestNet` 的 `loadQuestTables().then(...)` 异步注入；未就绪前 `book.replace` 不填充条目。【静态】+【实机·只读】

### 2.2 QuestNet 原型方法（实测名单，按功能分组）

实机 `Object.getOwnPropertyNames(QuestNet.prototype)` 得到：`constructor, setMapNames, onLine, onOpen, onClose, onSay, onFinished, onChanged, line, changed, questLine, setNpcState, refreshNpcs, facts, canTake, init, onAddChaQuest, followNpcQuest, manuallyShow, onClassQuest, reelQuestInfo, open, take, awardsFit, finish, onFinishPush, onFinishQuest, onTakeLoop, onCancelLoop, onFinishLoop, cancelLoop, repairLoop, onGuide, setGuideVisible, setQuestGuide, cancel, cancelQuestion, onCancelQuest`。【实机·只读】

| 方法 | 用途 | 内部是否发请求 / 备注 |
|---|---|---|
| `async init()` | 初始化/重同步任务簿 | `net.call('initQuestManager', [])` → `book.replace(回复)`；随后 `getLoopQuestStartTime []`；先写 `lastInitTime`。官方在进世界后调用【静态】 |
| `async take(x, y)` | 接普通任务（NPC 对话路径） | `x.data.type === 0xb(11)` 走 `takeBuildQuest [{'id':x.data.id,'nid':x.nid}]`；其他走 `takeQuest [x.data.id, y ?? -1]`；本地 `book.qn >= 25` 先拦截。`take` 自己不写 `book`，靠官方 push `onAddChaQuest` 或后续 `init`【静态】 |
| `async finish(x, y, z)` | 交任务 | 见 §2.3【实机】 |
| `canTake(x)` / `facts()` / `awardsFit(x)` | 接取资格 / 背包与等级等事实 / 奖励格检查 | 本地纯读判断，无请求【静态】+【实机·只读】（`facts()` 返回 `{level, levelRe, gender, classId, haveItem}`） |
| `onAddChaQuest(x)` | 处理 push：读 `qn`、`chaFullData(row)`、`book.add(entry, player.id)`、刷新 NPC | 回执同步，不发请求【静态】 |
| `onFinishQuest(x)` / `onFinishPush(x)` | 处理完成回执 / push 包装 | 不发请求；`onFinishPush` 先转 `onFinishQuest` 再通知 `finished` 监听者【静态】 |
| `onCancelQuest` / `onTakeLoop` / `onCancelLoop` / `onFinishLoop` | 取消、循环任务回执同步 | 不发请求【静态】 |
| `cancelLoop(x)` / `repairLoop(x)` / `cancel(x)` | 取消/修复循环、取消任务 | 发 `cancelLoop [x]` / `loopRepaire [x]`（注意 RPC 拼写）/ `cancelQuest [x]`。**本项目禁止调用任何取消类**【静态】 |
| `open/followNpcQuest/manuallyShow/onClassQuest/reelQuestInfo`、`onGuide/setGuideVisible/setQuestGuide/cancelQuestion`、`setMapNames/onLine/onOpen/onClose/onSay/onFinished/onChanged/line/changed/questLine/setNpcState/refreshNpcs` | 面板事件、引导、环境注入 | 非数据入口【静态】 |

- 构造函数向 `net.onPush(...)` 注册了：`onAddChaQuest`、`onCancelQuest`、`onFinishQuest → onFinishPush`、`onFinishGroupLoop → onFinishQuest`、`onUpdateQuestKill → creatureKill(book, …)`、`onTakeLoop/onCancelLoop/onFinishLoop/onGetLoopQuestStartTime/onTakeGroupQuest/onClassQuest/onManuallyShowQuestPanel/reelQuestInfo`。【静态】
- `QuestNet` 所有出站请求都是字面量 `this.net.call(...)`，**不经过 `Core.send/Core.ask`，也不受 `Core.gate.allow` 限流**；任务面板 UI 的 `QuestPanel.js` / `QuestManagerPanel.js` 最终都调 `game.quests.take/finish/cancel…`。要观察任务 RPC 应看 `net.call`（本项目现有 finish 模板只临时包装任务对象自己的 `onFinishQuest` 抓回执，不碰共享 `net.call`）。【静态】

### 2.3 `finish(x, y, z)`：参数、载荷与返回值

还原代码（`questNet.js` raw 3857138，`, ` 处为原文空格）：

```js
async finish(x, y, z) {
  if (0x2 === x.data.at && y <= 0x0) return this.line('sys', this.text('QUESTPANEL_S', 0x6)), !1;
  if (!this.awardsFit(x)) return !1;
  const C = { 'i': x.data.id, 's': y };
  let D;
  0x2 !== x.data.at && (C['n'] = z ?? -0x1);
  try { D = await this.net.call('finishQuest', [C]); } catch { return !0x0; }
  return null !== z && (this.host?.callGuide?.(x.data.id)),
    await this.onFinishQuest(D), !0x0;
}
```

- `x` 必须是完整条目（`x.data.id/at/name`、`x.award` 等，`awardsFit` 会读）。`y` 写入 RPC 的 `s`（官方 UI 传选中项 id，无选择为 `-1`）；`z` 仅在 `x.data.at !== 2` 时写入 `C.n = z ?? -1`，且 `z !== null` 时额外调引导回调 `host.callGuide(id)`。QuestPanel 传 `z = this.npcId`，QuestManagerPanel 传 `z = null`。【静态】
- `data.at === 2`（选择奖励类）时 `y <= 0` 会在本地直接拒绝、**不发 RPC**；本项目现有 `finish(entry, -1, finishNpc)` 写法只对 `at !== 2` 的条目成立。本批悬赏模板 `data.at = 1`，实机交付 19+ 条均走 `{i:qid, s:-1, n:finishNpc}` 成功；`at===2` 的奖励选择仍未适配。【实机】+【静态】
- **`finish()` 的布尔返回值不是成功回执**：网络异常 `catch` 也 `return true`；`{flag:false}` 时 `onFinishQuest(D)` 内部只提示后返回，外层仍 `true`；只有本地守卫或 `awardsFit` 失败才 `false`。【静态】
- `onFinishQuest(x)`（raw 3857713）：`if (!x || typeof x !== 'object') return; if (!x.flag) { x.info && this.line('mid', x.info); return; }`；`flag:true` 才 `book.logFinished(qid)`、若 `x.qn !== undefined` 更新 `book.qn`、`book.remove(qid)`，随后提示、`setNpcState`、`nextGuide` 等。push 路径 `onFinishPush` 与 `await` 路径都归一到它。【静态】
- **成功判据（实机）**：raw `onFinishQuest` 回执 `flag:true` + `qn` 变化 + `book.questList` 中该 qid 移除 + `book.questLog` 含 `|qid|` + 新一次只读 `observe` 确认。主仓已有 19 条真实交付按此验收（另有 0.17.2 之后记录以开发日志为准）。【实机】

### 2.4 `QuestBook`：`questList` / `questLog` / `qn`

入口是 `Core.quests.book`（没有 `QuestNet.questList()` 原型方法；也没有 `Core.questBook`）。【静态】+【实机·只读】

| 成员 | 说明 | 证据 |
|---|---|---|
| `book.questList` | 原生 `Map<number qid, entry>`；`.get(qid)` / `.values()` / `.has(qid)` / `.size` | 【实机·只读】 |
| `book.questLog` | 字符串，默认 `'\|'`；`logFinished(id)` 拼成 `\|id\|…\|`；`isFinished(id)` 用 `includes('\|'+id+'\|')`；进世界时由 `wireQuestNet` 从 `chooseData.cData.questLog` 初始化或取默认 `'\|'`。实机值形如 `"\|1\|689\|…\|"`（历史已完成 qid） | 【静态】+【实机·只读】 |
| `book.qn` | 数值，初值 0；被 push 的 `qn` 或 `wireQuestNet` 的 `Number(chooseData.qn) \|\| 0` 更新；`take` 用它比 `MAX_QUEST_NUM=25`，公告板用 `book.qn` 比 `1000`。官方回执中的 `qn` 变化是增量（可负），**不是任务总数**：实机 `book.qn=0` 而 `questList.size=13` | 【静态】+【实机·只读】 |
| `loopList` / `loopTakeTime` / `guideAble` / `guide` / `lastQuestTime` / `listeners` / `tables` | 循环任务、引导与监听等辅助状态 | 【实机·只读】 |
| `onChange/changed/notify/isTake/isFinished/myLoop/isTakeLoop/canTake/add/noteGuide/remove/logFinished/replace/setKill/count` | 原型方法（实测名单）；`count` getter=`size` | 【实机·只读】+【静态】 |

- `book.replace(x)`（raw 3879047，`initQuestManager` 回执填充）：需 `x.q` 且 `tables()` 就绪；`questList.clear()` 后遍历 `Object.values(x.q)`，每行 `tables.chaFullData(row)` 后 `questList.set(Number(qid), entry)`；`x.l` 重建循环任务；最后 `changed()`。tables 未就绪时它不生效。【静态】
- `book.add(ac, playerId)`（raw 3878250）：`JSON.parse(JSON.stringify(ac))` 深拷贝后 `questList.set(entry.data.id, entry)`；若 `questKill` 无有效项，用 `require` 中 `kind===CREATURE` 生成 `{cid: playerId, creatureId: itemId, num}`。实机 `onAddChaQuest` push 形状 `{qn, d: 角色任务行, pos, clsData}`。【静态】
- `book.setKill(qid, creatureId, num)`（raw 3879536）与 `creatureKill`（`questGuide.js` raw 3810705 起）：`onUpdateQuestKill` push 只把 `questKill[].num` **减去击杀数**、匹配 `Number(creatureId)`，**不改 `entry.state`**。`state` 来自服务器行（`initQuestManager` 回执或 `onAddChaQuest` 的 `d`）；103→104 的推送载体静态未逐处枚举，以只读等 `state===104` 或官方 `init()` 重同步为准。不要手改 `state/questKill/book`。【静态】+【实机·只读】
- 实机只读样本（19:47）：`questList` 13 条 = 10 条悬赏（type=9）+ 3 条非悬赏生活技能（type=10，`kind=1` 物品需求）；1 条 `state=104` 可交、9 条 `state=103` 进行中、`state=102` 0 条。所有悬赏 `data.type=9, data.subType="9-7", data.at=1, data.color=0, c="2"`。说明：`book` 里只有已接任务，**公告板候选不在 `book` 里**（见 §2.7）；`questManager.CAN_TAKE_TYPES=[1,2,4,10]` 是任务簿面板可接列表的类型，不含 9，公告板单独走 CallBoard。【实机·只读】

### 2.5 `QuestTables`：静态表 → 条目工厂

- 实机只读自有键 `requireBy, awardBy, preBy, byType, looked, quests, loops, raw`；原型 `constructor, npcRow, use, quest, loop, loopIds, idsOfType, pre, requireOf, awardOf, fullData, chaFullData, size`；`t.size=5532`；`t.byType={}` 为空，不要依赖；`t.idsOfType(9)` 得 712 个静态 type=9 悬赏模板 id。【实机·只读】
- `fullData(qid)`（raw 3882386）：由 `quest(qid)` 模板生成基础条目 `{id, data, pre, state:-1}`，按模板 `finishNpc/startNpc` 补 `fName/fMid/sName/sMid`，按 `requireBy` 补 `require`（每项加显示字段 `creature`/`name`），按 `awardBy` 补 `award`。`QUEST_REQUIRE = {ITEM:1, CREATURE:2, PET:3}`（raw 3880091，未改名）。【静态】
- `chaFullData(row)`（raw 3883273）：入参是**服务器任务行**，先 `fullData(Number(row.qid))` 得模板条目，再用该行所有键**浅覆盖**到顶层；若 `questKill` 是“非数组 object”则 `Object.values` 转数组。所以运行期条目顶层多了 `qid, state, questKill, takeDate, lastTime…`（`require` 若服务器回传同名也覆盖）。【静态】+【实机·只读】
- 公告板行与任务行都经 `chaFullData(row)` 转成与 `book` 条目同构的对象，所以读法一致。【静态】

### 2.6 `entry` 结构与字段语义（实机只读复核，旧路径总体保留）

- 实机 `book.questList` 条目的顶层键：`id, data, pre, state, fName, fMid, require, c, qid, questKill, takeDate`（不同条目可能多/少若干键）。【实机·只读】
- `entry.data`：静态模板行（`QuestTables.quest` raw 3881133），字段名仍是 `id, name, startNpc, finishNpc, type, subType, color, at, info, startText, completeText, aScriptText, awardExp, moneyType, moneyNum, rt, rn, lm, minLevel, maxLevel, isRebirth, gender, reqClass, preQuestType`。即 `entry.data.type`、`entry.data.finishNpc`、`entry.data.at`、`entry.data.name`、`entry.data.startNpc`、`entry.data.subType` 等仍嵌在 `data` 下；`data.type`/`data.at` 为数字语义。【静态】+【实机·只读】
- `entry.state`：**顶层**字段，服务器下发的角色当前状态；取值见 §2.8 `ST_QUEST`：102 可接、103 进行中、104 可交、101 等级不足。`data.finishNpc <= 0`（如 -1）是“远程/职业 NPC”特例，`canFinishRemotely = state===104 && data.finishNpc<=0`。【实机·只读】+【静态】
- `entry.qid` 与 `entry.id`：模板 qid 在 `id`，服务器行覆盖后顶层通常有 `qid`；官方代码保守写 `entry.qid ?? entry.data.id`。**普通任务 `data.id` 即 qid；公告板悬赏的 `data.id` 是共享静态模板 id，实例身份用 `key` 与条目 `qid`**（实机样本里两者恰好相等但不可依赖）。建议 `Number(entry.qid ?? entry.data.id)`。【静态】
- `entry.require[]`：每项保留表列 `kind, type, itemId, num, q`，并带显示字段 `creature`（kind=2 时 `creature.name`）或 `name`。`kind===1` 物品、`===2` 击杀怪（`itemId` 是 `creature.id`）、`===3` 宠物捕捉。实机样本：`{kind:2, type:12, itemId:293, num:20, creature:{name:"獠牙之主"}}`；进行中 9 条全部 `kind=2,type=12`、无 kind3；三条生活技能任务是 `kind=1`。【实机·只读】+【静态】
- `entry.questKill[]`：服务端进度项（及客户端按 `require` 生成的临时项 `{cid: 玩家角色 id, creatureId, num}`）。**`num` 是剩余需求数，越打越少**：实机样本 require `num:20` 时 `questKill=[{cid:"…", creatureId:"293", num:"0"}]` 表示该条件已完成，`bounty_host` 按剩余量换算。字段可能是字符串，比较用 `Number(...)`；可能为空或含空值。`creatureKill` 只改 `num` 不改 `state`。【实机·只读】+【静态】
- 其他：`entry.c` 是公告板颜色/品质（实机悬赏 `c="2"`，模板 `data.color=0`，以 `entry.c` 为准）；`entry.award`、`pre`、`fName/fMid/sName/sMid`、`takeDate`、`lastTime`；`entry.data.finishNpc` 是模板交付 NPC，实机 9 条进行中为 295（精灵治安官，静态在 map10），可交那条 1429 的 `finishNpc=446`（仙朵拉守卫队长，实机在 map31）。【实机·只读】+【静态】

### 2.7 公告板 CallBoard：`initCB` / `takeCBQuest`

- **`QuestNet` 不含 `initCB/takeCBQuest`**（`questNet.js` 命中 0）。它们属于**公告板面板路径**：`CallBoardPanel.js`（模块 raw 745897）与纯函数模块 `callBoard.js`（[744495,745897)）。`funcdelay.gen.js` 的 CD 延迟表里也列了这些 RPC 名，但那是限流配置不是入口。旧版把 `initCB/takeCBQuest` 当 QuestNet 方法的写法已过时；旧契约（直接 `g.net.call`、紧凑数组格式）见[自动悬赏接口与字段.md](自动悬赏接口与字段.md) §3.4，标注为旧版。【静态】
- 实机只读 `CallBoardPanel.prototype`：`constructor, say, initView, onInitCB, updateView, viewClear, refresh, takeQuest`。面板 `initView()` 源码即 `this.s.game.ask('initCB', []).then(q => this.onInitCB(q))`；`onInitCB(q)` 用 `callBoard.answerPlan(q, row => game.quests.tables?.chaFullData(row) ?? null)`，`'list'` 时把结果 `this.quests`（Map）交给 `updateView` → `touch.setRows(boardRows(this.quests))`。候选只存在面板实例里，`book` 不缓存候选。【实机·只读】+【静态】
- 官方 RPC 形状（`game.ask` = `Core.ask`，先过 `gate.allow` 再 `net.call`，会吞“可忽略错误”返回 `undefined`；`initCB` 不在 `RPC_DELAY` 表内，无本地限频）。【静态】

| 官方调用 | 参数 | 用途 / 消费方 |
|---|---|---|
| `g.ask('initCB', [])` | 无参 | 拉整组公告板候选与剩余刷新次数显示；**不耗令旗**。回执只读解析【静态】；0.17.2 已落地封装在工作区 `bounty_board_0172.py`（`Board0172.read_candidates`）与 `js/moli_q0172_board.js`，走 `g.ask("initCB", [])`【落地参考】 |
| `g.ask('initCBByItem', [k])` | `k` 为令旗颜色序号 0..5（不是 qid/key） | 用悬赏令刷新指定颜色；`refreshPlan` 先验背包 `ITEM_CALLBOARD[k]` 数量 ≥1（`ITEM_CALLBOARD=[731,1330,1331,1332,1333,1335]`）。**可能耗道具，默认不调**【静态】 |
| `g.ask('takeCBQuest', [key])` | 单个 `key`（`initCB` 回执 `data` 的字符串键），不是 `[qid,npcId]` | 接取公告板悬赏。`takePlan(book.qn, key)` 只在 `qn >= 1000`（`MAX_CALLBOARD_QUEST_NUM`，不等于 `MAX_QUEST_NUM=25`）时返回提示，否则 `{kind:'call',args:[key]}`；是否扣令旗由服务端决定【静态】。已落地封装 `Board0172.take(key, qid, action_id)` / `js/moli_q0172_board.js`【落地参考】 |

- `callBoard.js` 纯函数导出（不产候选，只处理已拿到的回执）：`afterTake, answerPlan, boardRows, refreshPlan, takePlan, ITEM_CALLBOARD, MAX_CALLBOARD_QUEST_NUM, NO_FLAG_NOTE, canShowTake`。【实机·只读】
  - `answerPlan(k, l)`：`k` 为假 → `{kind:'none'}`；`k.f && k.data` → 遍历 `Object.entries(k.data)`，每行经 `l(row)` 转 `chaFullData`，得 `{kind:'list', refreshNum:Number(k.n), quests:Map<key,entry>}`；否则 `k.t===1` → `{kind:'note', index:0, num:1000}`；`k.t===2` → `{kind:'note', index:2}`；其余 `{kind:'none'}`。原始回执形如 `{f, data:{key: row}, n, t}`，**`{t:1}` 不是列表**。【静态】
  - `boardRows(map)` → `[{key, text: entry.data.name, color: color(entry.c ?? 0), quest: entry}]`；`canShowTake(entry)` = `Number(entry.state) === CAN_TAKE(102)`。【静态】+【实机·只读】（实机只读说明它是 `ST_QUEST.CAN_TAKE` 判断）
  - `afterTake(questsMap, w)`：仅当 `w && w.f` 真且 `w.i` 存在，`questsMap.delete(String(w.i))` 并返回 true。回执形如 `{f, i:key, info?}`；它**不写 `book`**，任务入账靠官方 push `onAddChaQuest` 或 `q.init()` 重读。【静态】
  - `refreshPlan` / `takePlan` / `NO_FLAG_NOTE` 为 UI 提示映射，见上表；`initCBByItem` 的 `args` 由 `refreshPlan` 给出 `[k]`。【静态】
- 公告板悬赏的 `state` 以 `initCB` 回执行经 `chaFullData` 后的服务器字段为准（102 可接）；`QuestBook.canTake(qid, facts)` 是本地静态模板判断，**不知道服务器本次刷出什么**。实机只读用 `idsOfType(9)` 712 条逐一 `fullData + book.canTake(id, facts())` 得 true 34 条（26 纯击杀、3 纯物品、5 纯捕捉；按规则排除 kind3 后 29 条）——这只是“静态可接”，不是公告板候选，也不能当可接列表直接接取。【实机·只读】

### 2.8 常量（实机只读 + 静态）

| 常量 | 值 | 备注 |
|---|---|---|
| `ST_QUEST` | `{ENOUGH_LEVEL:101, CAN_TAKE:102, IS_TAKE:103, CAN_FINISH:104}` | 实机只读；`npcTalk.js` 定义 |
| `QUEST_TYPE` | `{NEWHAND:1, MAIN:2, CLASS:3, WORLD:4, BUSINESS:5, ACTIVITY:6, LOOP:7, CHALLENGE:8, CALLBOARD:9, GROWUP:10, GUILD:11, LUCKY:12}` | `quests.js` raw 3874241；悬赏=`CALLBOARD=9` |
| `QUEST_REQUIRE` | `{ITEM:1, CREATURE:2, PET:3}` | `questTable.js` raw 3880091 |
| `QUEST_AWARD` | `{ITEM:1, PET:2, SKILL:3}` | 实机只读；`data.at` 用到 1/2/3（见 `awardsFit`） |
| `MAX_QUEST_NUM` | 25 | `quests.js` raw 3874241；`QuestNet.take` 本地拦截；QuestPanel 也按 `book.qn < 0x19` 隐藏接取按钮 |
| `MAX_CALLBOARD_QUEST_NUM` | 1000 | `callBoard.js` raw 745710；公告板 `takePlan` 用；**与 25 是两回事** |
| `ITEM_CALLBOARD` | `[731,1330,1331,1332,1333,1335]` | 公告板刷新用令旗 6 色 |
| `NPC_TYPE` | `QUEST:1, SHOP:2, MAIL:3, PLAN:4, AUCTION:5, SKILL:6, BANK:7, HEAL:8, TRANSPORT:9, BATTLE:10, CLASS_QUEST:11, MATERIAL:12, CALLBOARD:13, ANSWER:14, BOSS:15, TUTOR:16, GUILD:17, BUILD:18, QUEST_BATTLE:19, BOTH_BATTLE:20, FISH_POOL:21, PLANT:22, HERB:23, GATHER:24, WALK:25, SYNCHRO:26, HULA:27, DOTA:28, TRIPLE_TOWN:29` | 实机只读；战斗型=`BATTLE(10)`、`BOSS(15)` |

## 3. 自动战斗相关 JS 模块

### 3.1 `Core.auto`（`g.auto`）：`AutoState` 实例

- `battleAuto.js`（模块 [515299,521016)，`AutoState` 类 raw 518121）导出 `petAuto, playerAuto, playerRoundStart, pressAuto, AutoState`【静态】+【实机·只读】（实机只读源码确认导出名）；`Core.js` raw 1004114 `a1(this,'auto',new bl())`，`bl=AutoState`【静态】。`g.auto` 不是战斗对象，是全局的自动战斗状态机。【实机·只读】
- 实机只读（19:47 与 20:57 两次，PID 13780，map31，角色 Lv74，非战斗）：`g.auto` 自有键 **`auto, shown, defendPlayer, defendPet, played, listeners`**；实测值 **`auto=false, shown=false, defendPlayer=false, defendPet=false, played=0`**；原型方法 **`constructor, onChange, emit, kept, restore, startAuto, stopAuto, hidePanel, startedFight, endedFight, spendRound`**。`listeners` 是 `Set`，两次只读分别看到空 / `size=2`（对应 `AutoBattleCanvas`、`UserBarCanvas.setAutoStyle` 的订阅，随窗口实例化增减，**不是恒定合约**）。`rev-auto` 用 `Function.prototype.toString` 读到的 `startAuto/stopAuto` 原文与静态 bundle 逐字一致。【实机·只读】
- **同一引用**：实机 `g.auto === a.battle.w.auto.state` 为 `true`——战斗视图 `battle.w.auto` 是 `{state: g.auto, setting: fn, self: fn}`，与 `Core.auto` 共享同一状态对象。改 `g.auto` 的任一字段等于改战斗内部状态，所以脚本只读不写。【实机·只读】
- 各方法（源码原文见 `rev-auto-0172-notes.md` §1/§3；**均未在 0.17.2 实机调用过**）：【静态】
  - `onChange(fn)`：`listeners.add(fn)` 并返回取消订阅函数，不立即调用。
  - `emit()`：同步按 `[...listeners]` 逐个调用无参监听器；自身不发网络、不持久化。
  - `kept()`：返回新对象 `{auto, defendPlayer, defendPet, played}`（不含 `shown`）；整个 bundle 只在 `Flow.lineHost.change`（换线）被调用（raw 1809420 附近）。
  - `restore(V)`：直接回写 `V.auto/defendPlayer/defendPet`，`played = V.auto ? V.played : 0`，`shown=false`，`emit()`；无校验。仅 `Flow.openWorld`（raw 1807954）与 `openMock` 在传入旧快照时条件调用——是**换线内存快照**，不是从磁盘/服务器恢复开关。
  - `startAuto()`：**无参**，只做 `shown=true; auto=true; played=0; emit()`（运行时原文 `['startAuto'](){this['shown']=!0x0,this['auto']=!0x0,this['played']=0x0,this['emit']();}`）。
  - `stopAuto()`：`auto=false; shown=false; played=0; emit()`。
  - `hidePanel()`：仅当 `shown===true` 时置 `false` 并 `emit()`，**不改 `auto`**。
  - `startedFight(V)`：`shown = auto && !V; emit()`（`V=false` 表示正式开战）；`endedFight()`：仅清 `shown` 并 `emit()`，**不动 `auto/played`**；`spendRound()`：`played++; emit()`。
- **`startAuto` 的前置与副作用（`rev-auto-0172-notes.md` 2026-12-18 20:57，bundle 静态 + 实机 `toString()` 双重一致）**：【静态】+【实机·只读】
  - 函数体只碰 `this`，不读参数/`arguments`，无 `await/Promise`、无 `net/tpl/item/money/gold/alert/confirm/ui` 访问、无分支；返回 `undefined`（**没有布尔返回值，不要 `if (startAuto())`**）。`this` 必须是 `g.auto` 实例（保持 `g.auto.startAuto()` 调用，不要脱绑或 `.call({})`）。
  - **不要求**在战斗、有宠物、有目标、任务已接、在野外、`shown` 初值或 `cmdMode` 等；唯一硬前提是 `Core` 已构造、`g.auto` 是 `AutoState`、世界尚未销毁。它是**纯本地状态机**：不弹确认、不花金币/券、不耗背包、不发任何网络请求、不改 `defendPlayer/defendPet`/`game.ui` 存档设置。
  - 它只重置 `played=0` 并置 `shown/auto=true`；若在战斗中途强行调用会清零本场计数、干扰既有手动/自动流程，所以仅建议在 `inBattle!==true && fighting!==true` 时首次开启（脚本层守卫，不是函数自身的检查）。
  - `shown=true` 是本地悬浮面板显示位；官方底栏按钮 `UserBarCanvas.autoBattleChange()`（raw 6973640 附近）实际是 `af.auto ? af.stopAuto() : (af.startAuto(), af.hidePanel())`，点完后为 `auto=true, shown=false, played=0`。只调 `startAuto()` 会保留 `shown=true`；不想要面板可紧接 `g.auto.hidePanel()`（仅隐藏面板），不调也功能正确。`AutoBattleCanvas` 的 stop 按钮调 `stopAuto()`，其 refresh 读 `played`。
  - 调用后只能靠只读复核：`g.auto.auto === true`（严格）、`shown`、`played===0`，可在进战后看 `a.battle.w.auto.state.auto===true` 与 `played` 是否随 `spendRound` 增长。截至成文没有任何 0.17.2 实机调用 `startAuto` 的回执，上述“调用后效果”是源码结论，**实机验收状态以开发日志后续记录为准**。
- **`startAuto` 不等于自动遇敌/自动寻路/自动点怪**：它开启的只是“轮到己方时由内置逻辑自动决策出手”。没有找到与 `g.auto` 联动的自动遇怪/挂机/寻路开关；自动遇敌由 `Encounter` 原生上报（§3.4）与服务器 buff/卷轴决定；主动开打仍走 `clicker.click`（§5.3）；`autoTask.js/AutoTaskPanel` 是可能花金币/券的独立服务端任务挂机（`autoTaskStart/autoTaskCancel/autoTaskCompleteByGold/autoTaskGetAward`），`autoExp.js` 是离线收益，均与 `g.auto` 无关，脚本不得调用。【静态】
- 自动决策纯函数（`battleAuto.js`）：`playerRoundStart(V)`：`if (V.auto) return V.spendRound(), 'auto'; return 'ask';`；`pressAuto(V)`：`V.startAuto(); V.spendRound();`（会把 `played` 加 1 并二次 `emit`，不应拿来代替 `startAuto`）；`playerAuto(V)` / `petAuto(V)` 生成 `{cmd, notes}`，由 `BattleRound.autoRest/autoPlayer/autoPet` 调用并经 `sendAuto` → `commander.battleCmd(...)` 发指令。自动出手可能按既有 `game.ui` 设置（`bs*/bt*/p*`）用技能/道具/防御（可能耗 MP 或背包），属于内置战斗流程自身行为，不是 `startAuto` 的消耗；脚本不改这些设置、不另调 `pressUnit/pressAuto/battleCmd` 防止抢发。【静态】
- 生命周期：未发现任何事件自动把 `g.auto.auto` 置 false；`BattleHost.clear()/starEnd()` 只调 `endedFight()` 清 `shown`。`Flow.openWorld` 新建世界时是新 `AutoState`（`auto=false`），仅换线时若传入旧 `kept()` 快照才 `restore`。因此换线/重登/重新进世界后 `auto` 可能丢失 ON，应在新 `a/g` 上重新只读判断。【静态】+【实机·只读】
- 实机只读 `autostate` 模板（`js/moli_q0172_huntstate.js`）只读 `g.auto.auto/shown/played` 与场景字段，**不调用任何 start/stop/attack**；`bounty_hunt_0172.read_auto_state()` 明确要求 `autoKnown===true && auto===true` 才认开启，`None/False` 都按未开/未知处理。工作区 `bounty_loop_0172.py` 的开启适配器等 `bounty_0172.enable_auto` 接入，未配置时返回 `auto_enable_entry_not_configured`。【实机·只读】+【落地参考】
- 旧版历史对照：0.16.7 只读侦察曾在 20:02–20:13 看到 `auto=true, shown=false, played` 随自动回合增长、战斗间隙仍为 true 的状态（`bounty-eb59/runtime/REPORT-runtime-scout.md`）。那是旧版进程观测，**不当作 0.17.2 实测**；只说明 `played` 是已执行自动回合的计数。【旧版】

### 3.2 `a.battle`（BattleHost）与战斗内部对象

- 实机只读自有键：`view, shot, token, fighting, watching, replaying, waiting, lists, nid, result, relive, w`；空闲实测 `fighting=false, watching=false, replaying=false, waiting=[], lists=0, nid=0, token=0, view=null, shot=null, result={expBattle,rep}`；`relive={alert,stops,d}`。【实机·只读】
- 原型（实机只读名单）：`constructor, active, stage, watch, replay, start, playWaiting, checkEscape, petHint, catchFailed, playList, finish, starReport, starEnd, endBattleStart, quitWatch, watchEnd, leaveStage, dropView, clear, onUpp, unitChanged, dispose, cmdReady, openItems, useItemByTemplate, unit`。`active/stage/watch/replay` 是 getter，静态分别返回 `fighting/view/watching/replaying`（`BattleHost` 模块 [552770,561674)，getter raw 554171–554288）。**这些都是战斗写入口/流程方法，本项目不调用**（`start/clear/dispose/leave/checkEscape/useItemByTemplate` 等）。【实机·只读】+【静态】
- `a.battle.w`：战斗视图环境对象，实机只读 33 个键，含 `ui, net, store, effectStore, ready, size, sideExtra, root, above, panels, enter, shown, leave, lookOf, selfId, sprite, tip, visualSettings, auto, creatureTip, battleTip, selfState, starReport, midNote …`。其中 `w.auto = {state: g.auto, setting: fn, self: fn}`；`w.store` 是 `CreatureStore`（见 §3.4）。【实机·只读】
- 静态链路：服务器 push `onBattleStart` → `WorldScreen` 的 `this.battle.start(payload)`（注册 raw 7514542，调用 raw 7514585）→ `enterBattle` 置 `a.inBattle=true`、`move.fightStarts`、`clicker.clearTarget` 等。`BattleHost.start(F, G='fight')`（raw 554330）置 `fighting=true`，`'fight'` 时调 `auto.state.startedFight(false)`；`attachRound(...)` 构造 `BattleRound`，由 `BattleStage.attachRound` 赋给 `stage.round`。`clear()` 置 `fighting=false` 并调 `auto.state.endedFight()`。**客户端没有“开战函数”，是否开战由服务器 push 决定。**【静态】
- `a.battle.stage.round` 是 `BattleRound`（模块 [573603,607335)）：自有 `commands`、`commander`（`Commander` 实例，raw 577080）、`cmdMode`、`cmdState='attack'`、`mk/mkQueue=null`（普通战斗为空，观战/镜像才有）等；方法 `units(), selfUnit(), ownPet(), unitAt(x,y), pressUnit(unit), valid(unit), attackOk(unit,self), autoRest(), autoPlayer(), autoEnv(), sendAuto(aN), playerButton(name), petButton(name)`。实机只读时 `view=null`（非战斗），**未观测到 round**，以上为静态结论。【静态】
- 指令发送端：`battleCommand.js`（[524116,526980)）`ACTION = {attack:-10, defence:-20, escape:-30, timeout:-40, skill:-50, item:-60, catch:-70, position:-80, return:-90, pet:-100, auto:-110}`，`SEND_DELAY=4000ms`；`Commander.battleCmd(tid, action, id=-1, level=-1)` 入队，攒够或节流后 `sendNow()` 调环境 `send(cmds)` → `BattleRound` 的 env.send → `net.notify('battleUpdateCmd',[cmds])`（raw 577750）。【静态】
- `BattleRound.pressUnit(target)`（raw 605355）是官方手动普攻：`cmdMode===true && cmdState==='attack'` 且 `valid(target)` 为真时 `commander.battleCmd(target.battleId, ACTION.attack, 0)`；`valid` 在 attack 态走 `attackOk`（可见/未死/可打侧/前后排）。**本项目策略不用手动普攻、不调技能/道具/捕捉/防御/逃跑，也不叠发指令**；此处仅记录模块事实与静态前置，未在 0.17.2 实机调用。另 `playerButton('btnAuto')`/`petButton('btnAuto')` 内部调 `pressAuto(state)`（自动快捷键路径），脚本不要调用这两条路径，也不要把它们当作开启自动的方法（开启用 §3.1 的 `g.auto.startAuto()`）。【静态】
- 战斗结束判据（只读）：`a.inBattle===false && a.battle?.fighting===false`；`leaveBattle`/`clear` 的具体触发由服务端流程驱动，脚本不调用。任务进度更新走 `onUpdateQuestKill` push（见 §2.4）。【静态】

### 3.3 观察内置自动战要读哪些字段

- 只读读 `g.auto.auto`（总开关，布尔）、`g.auto.shown`（UI 面板显示）、`g.auto.played`（本场自动已打回合数，`spendRound` 递增；`startAuto/stopAuto` 归零；换线 `restore` 在旧 `auto=false` 时也归零）、`g.auto.defendPlayer/defendPet`（自动战中是否保护玩家/宠物）；再配合场景只读 `a.inBattle`、`a.battle.fighting/watching/replaying`、`a.mapId`、`a.player.taskSweep`、HP。`a.battle.w.auto.state` 与 `g.auto` 是同一引用，可在战斗内交叉确认。【实机·只读】+【静态】
- 判别要严格：`autoKnown===true && auto===true` 才算开启；`auto===false` 是明确关闭；`autoKnown===false`/字段缺失是未知，不要当 false 去写。`startAuto()` 返回 `undefined`，成功只看重读后的 `g.auto.auto === true`。【实机·只读】+【静态】
- 模块事实到此为止。**脚本策略（仅在野外目标图且非战斗、`auto===false` 时由官方入口 `g.auto.startAuto()` 开启并可接 `hidePanel()`、开启后只读复核、战斗中只读轮询、不停止/重置内置自动战斗、不叠发指令；`pressAuto/stopAuto/restore` 与直接写字段都不用）以[开发日志](开发日志.md)与[自动悬赏交接](自动悬赏交接.md)的后续记录为准；截至成文 `startAuto` 在 0.17.2 上尚无实机调用回执，功能是否验收看对应日志。**【静态】+【待核实（实机调用）】

### 3.4 `a.encounter` 与 `CreatureStore`

- `a.encounter`（遇敌/静止请求状态对象，`WorldScreen.buildEncounter` 构建，raw 7430027）：实机只读自有键 `lastX=0, lastY=0, safeMids=[], lastStillTime=0, env={mapSafe, airSafe, onGround, mapId, send, sendStill}`（`env` 全是函数）；只读探测时全部默认值、未触发战斗。实机确认 `onEncounter` 在 WorldScreen 实例上为 `undefined`。`rev-auto-0172-notes.md` §4 的静态结论（`encounter.js` raw [1422039,1423187)，`CHECK_DELAY=1000ms`、`CHECK_DIS=100px`）：【实机·只读】+【静态】
  - `onWalking(x,y)`：当 `!(mapSafe() && !needToCheckBattle())`、距离上一点 ≥100px、且非“离地而空安”时 `env.send(x,y)` → `gate.allow('cbom') && net.notify('cbom',[x,y])`（移动触发遇怪，RpcGate `cbom` 限 1000ms）。`WorldScreen` 在走步后（raw 7511175 附近）`this.inBattle || this.encounter.onWalking(...)`。
  - `onFrame(now)`：距上次静止上报不足 2.2s 返回；同样检查非安全图后 `env.sendStill()` → `net.notify('cb', [])`（静止触发遇怪，RpcGate `cb` 限 1000ms）。`WorldScreen` 每帧 tick（raw 7513292 附近）`this.inBattle || this.encounter.onFrame(Date.now())`。
  - `mapSafe=()=>(ui.maps.find(map.id===templateId)?.safeFlag ?? 0)>0`；`airSafe=()=>1===map?.airSafe`；`onGround=()=>flight.playerState===OnGround`。非安全图（如静态 map28 `safeFlag=0, airSafe=1, copyFlag=0`）不抑制遇怪；安全城池（map9/10/31 `safeFlag=1`）抑制。`enterBattle` 调 `encounter.reset(...)`，push `onUpdateSafeBattleMid` → `encounter.setSafeMids(...)`。**`cbom/cb` 本来就由客户端走步/停留自动发出，脚本无需也不应裸调 `encounter.env.send/sendStill/onWalking/onFrame` 或绕过 gate 自拼 `cbom/cb`。**
  - 遇敌增强是服务器 buff/卷轴（只读 sqlite `buff`：`id=1203` 普通原地遇敌 BUFF102751、`id=314` 狂遇敌 BUFFENEMY、`id=313` 不遇敌；`item_template` 327/328/329/1857/1872/1873/2053 等卷轴，2055/2056 满怪卷轴），与 `g.auto` 无关；`startAuto` 不吃卷轴、不加 buff、不发 `cbom/cb`。角色当前已生效 buff 的运行时字段未枚举，不臆测、不自动使用任何卷轴/道具。这些遇敌细节为静态结论，本次整理未另行实机验证。
- `a.creatures` 与 `a.battle.w.store` 都是 `CreatureStore`：实机只读 `a.creatures` 自有键 `cache`/`newIndex`（Map）、`base`（美术资源基址）、`indexed=true`、`rev=9`；`cache.size=36`，`Object.keys` 为空。它是**美术模型缓存，不是地图怪物名册**，没有战斗指令接口。【实机·只读】

## 4. 传送相关：MapTransport、LinkEvents 与 `Core.useTransport`

### 4.1 调用链（静态）

- 链接形式：聊天/任务文本里的 `[@MA|mapId|名]`（完整形如 `[@MA|mapId|mapName|0|0|0]`）由 `chatLinks.parseLink` 解析出 code `MA`；`LinkEvents.handled` 的 `case 'MA'` 调 `transToMap(mapId)` → `MapTransport.toMap(mapId, inInstance)` → `single(mapId)`。`mapTrans.js` 模块区间 [2694805,2697297)。`toMap/mapTrans/go` 等转发入口本轮笔记未逐个展开偏移，细节以 `single/transGroup/go2/withGold` 为准。【静态】
- `LinkEventUtil.js` 把 `transport` 环境暴露给链接：`useTransport: (id, flag) => aW.useTransport(id, flag)`，另有 `useItemGold、useGuildTransport、useTransportGroup`。`a.links.transport.env` 即这个世界屏幕的宿主环境，实机只读自有 13 个函数：`text, itemNum, confirm, info, useTransport, useItemGold, useGuildTransport, goldLocked, busy, closeTips, leadsTeam, choice, useTransportGroup`（`env` 是普通对象，原型链仅一层，不含 Core）。【静态】+【实机·只读】
- `Core.useTransport(mapId, flag)`（raw 1025155）：`this.gate.allow('useTransport') && this.net.notify('useTransport', [mapId, flag])`——**`notify` 不是 `call`，无 Promise 回执**，到达只能靠后续只读轮询。`useTransport` 不在 `RpcGate.RPC_DELAY` 表，gate 恒真；`funcdelay.gen.js` 另有 `useTransport: 500ms` 的 CD 表（非 RpcGate），应节流。`Core.useItemGoldTid` / `Core.useItemGold` 是付费入口，禁止。【静态】+【实机】（已落地 `moli_q0172_transport.js` 经 `g.useTransport(mapId, false)` 发出并被 `net.notify('useTransport',[mapId,false])` 接受）

### 4.2 常量（静态，`mapTrans.js`）

| 常量 | 值 | 说明 |
|---|---|---|
| `TIMED_PASSES` | `[0x5eb,0xb82,0x553,0xb84,0xb85,0xb86,0xe8a,0x134e,0x134d]` = `[1515,2946,1363,2948,2949,2950,3722,4942,4941]` | 免费定时道具（如 `0x553=1363` 逍遥游(30天)）；`single()` 先检查这些 |
| `SENIOR_PASSES` | `[0xb83,0xb84,0xb85,0xb86,0xe8a,0x134e,0x134d]` | 高级定时/通行类；本次不碰 |
| `ITEM_TRANSPORT` | `0x40c = 1036` | 普通传送道具；不主动使用 |
| `ITEM_TRANSPORT_SENIOR` | `0xb83 = 2947` | 高级传送道具；不主动使用 |
| `MAP_GUILD_ID` / `ITEM_GUILD_TRANSPORT` | `49` / `0x7f4` | 公会图与公会传送；拒绝 |
| `INST_MAP_ID` | `0x1e847f` | 副本图判定阈值；`inInstance(q,v,w) = q.copyFlag===3 \|\| (v>0x1e847f && w!==0x31)` |

### 4.3 免费/付费分支与 flag 混淆点

- `MapTransport.single(mapId)`（raw 2696567）：若背包有任一 `TIMED_PASSES` 道具（`itemNum(x)>0`）→ `this.go2(q, true)`；否则检查 `itemNum(ITEM_TRANSPORT)` / `itemNum(ITEM_TRANSPORT_SENIOR)`，有则经确认框 `confirm(...)` 后 `go2(q, true)`；都没有 → `confirm(... withGold(q))`。`go2(q, v)`（raw 2697041）：`this.env.useTransport(q, v); this.env.closeTips();`。`withGold(q)`（raw 2697023）：`this.env.useItemGold(d, q)`。`transGroup` 走 `useTransportGroup`（组队）。【静态】
- `UseItemHost.js`（raw 6963241 附近）：对 `'map'` 型道具直接 `env.useTransport(mapId, true)`。`Core.send('useTransportGroup')`、`withGold`、`useItemGold`、`useGuildTransport`、`useItemGoldTid` 一律禁用。【静态】
- **flag 的实机事实与静态分歧（务必如实看待）**：
  - 主仓[开发日志](开发日志.md)「2026-12-18 17:20–17:35 实机」记录：静态逆向读得 `single` 命中 `TIMED_PASSES` 时 `go2(mapId, false)` → `Core.useTransport(mapId, false)`；实机 `teleport --link '[@MA|9|东玄城]'`（31→9）与 `--link '[@MA|31|仙朵拉城]'`（9→31）两次均以 `useTransport(mapId, false)` 真实到达，耗时约 0.89s/0.91s，传送后金币未变、逍遥游(30天)仍为 1 张。【实机】
  - 工作区更晚（19:57）的静态循环笔记 `rev0172-loop-notes.md` §2.1 把同一段 `single()` 还原为 `go2(q, true)`，并称已落地模板传 `false` 与官方分支不一致；该笔记自己也写明“静态未验证服务端对 flag 的处理”。本整理复核两份笔记无法静态定论 flag 语义。【静态】【待核实】
  - **可交付事实**：0.17.2 实机已验证到达的调用是仓库现有 `moli_q0172_transport.js` / `bounty_0172.py` 的 `g.useTransport(mapId, false)`（仅当免费定时道具 `itemNum > 0` 时才发）；未观测到扣金币或消耗道具。后续若要改 flag 取值或扩大道具种类，应先只读核对并重新实机验收；本文不擅自把实机已验证的 `false` 改成静态笔记的 `true`，也不把 `true` 说成错。【实机】+【待核实】
- 实机只读（19:47）：`a.links.transport.env.itemNum(1363)=1`、`itemNum(1036)=0`、`goldLocked()=true`、`busy()=false`、`leadsTeam()=false`。`env.itemNum` 是 `env` 自有只读函数，转发背包查询；`itemNum/goldLocked/busy/leadsTeam` 可只读，`useTransport/useItemGold/useGuildTransport/useTransportGroup/confirm/choice` 是写或交互操作。【实机·只读】
- 静态前置（`LinkEvents` env / WorldScreen 同名）：`leadsTeam()`=自己是队长且带其他非挂机队员；`busy()`=`inBattle || taskSweep`；`goldLocked()`；`inInstance()`（副本或公会图 49）；仅普通图（`copyFlag=0`、非公会 49）调用。到达判据（实机脚本采用）：轮询到 `a.mapId===目标 && Number(g.player.data.posMapId)===目标 && a.templateId===目标 && a.inBattle===false`，超时不算成功、不盲重传。【静态】+【实机】
- 旧版对照：0.16.7 旧运行时里传送/交付是另一套对象与脚本；旧版手册的 `call/notify` 是协议层描述，不是 0.17.2 的 `Core` 入口。【旧版】

## 5. 移动与 NPC

### 5.1 PlayerMove（`a.move`）

- `move.js`（raw 2940099，导出 raw 2947120）；`WorldScreen` 构造创建 `PlayerMove`（raw 7509441）并存 `this.move`（raw 7511341），环境 `send` 定义为 `(fH)=>{ this.net.notify(fH.method, fH.args); }`（raw 7509882 附近）。【静态】+【实机·只读】
- `routeTo(x, y)`（raw 2952571）：先把坐标数值化；`check()` 得当前状态，若 `!this.walkable || 状态.inBattle` 直接 `return`；用 `getRoute(x, y, hit)` 得路径写入 `walker.moveRoute`、`lastMoveRoute`，`sendCall(...)` 交给 `env.send`，可选 `env.drawRoute`，`rememberStart`、`startWalk`。`closeTo(x, y)`（raw 2953609）：类似但用 `getCloseToRoute` 找目标附近的落点（飞行时用 `env.mapSize()` 边界）。两者都**返回 `undefined`，不是到达回执**；结束要轮询 `move.walker.objX/objY` 与 `move.paused/walkable` 或目标距离。【静态】
- 行走 RPC：`move.js` 内构造 `{'method':'udcr','args':[{'id':am,'route':…,'x':ao,'y':ap}]}`，经 `env.send` → `WorldScreen.net.notify('udcr', [...])`。移动走 `notify`，任务 `init/take/finish` 走 `call`，两套通道；只 hook `net.call` 看不到行走。`walkRoute(am)`（raw 2953386）直接设并发送给定路线；`walker` 是 `Walker` 实例（`posX,posY,objX,objY,moveRoute…`），构造初值取 `player.posX/posY/posDir`。【静态】
- `a.mapWorld()`（raw 7478924）每次返回新的普通适配器：`player()` 优先 `move.walker.posX/posY`、回退 `player.posX/posY`；`npcs()` 返回 `npcs.all()` 数组（没有 `.byId`）；`routeTo/closeTo(x,y)` 转发 `this.move?.routeTo/closeTo`；`clearTargets/targetNpc/targetGate` 操作 `clicker` 与 `targetIP`。它给 `MapCanvas/TouchMapPanel/npcClick` 等 UI 用，不是 `Core.world`。【静态】
- 实机：0.17.2 官方交付已用 `a.move.closeTo(x, y)` 从 `(3000,1800)` 走到 NPC 446 附近 `(3490,1800)`，距 45.0px 后交付成功（开发日志 1432 条）；`a.move.walkable=true`、`paused=false`、`walker.posX/posY` 与 `player.posX/posY` 可读。旧版历史：旧进程上曾用同一原型 API 从 `(2293,1490)` 走到 NPC277 附近——旧进程仅供参考，0.17.2 的入口是 `ScreenManager.active.move`。【实机】+【旧版】

### 5.2 NpcStore（`a.npcs`）

- `npcs.js`（raw 3111453，类 raw 3112774）：构造 `byId = new Map()`（raw 3112820）、`listVersion=0`、`posVersion=0`、`hidden = new Map()`、`quests=()=>[]`、`rowNameFirst=()=>false`、`onState=null`、`table`、`line`；`WorldScreen` 构造 `new NpcStore(loadNpcTable(), world.line)`（raw 7402501）并用 `npcs.quests = () => [...game.quests.book.questList.values()].map(...)` 供任务过滤（raw 7402593）。【静态】+【实机·只读】
- 原型（静态）：`load(entries)` 清空后逐条 `entry(id, row)` 放入 `byId` 或（满足 `waits` 时）`hidden`；`get(id)`（raw 3113967）`byId.get`；`all()`（raw 3114009）`[...byId.values()]`；`entry(x,z)`（raw 3114056 附近）生成 `{id, nid, name, sentName, x, y, resCode, type, row, busy, v, colorCode, lv, subType, state:-1, …}`；`add/remove/moveTo/setState/setBusy`。`get/all` 只返回 `byId`（可见集合），`hidden` 是等待条件隐藏的 NPC（如 `v===-1` 且任务不可见；对 `BATTLE` 类还看 `subType` 是否 `'all'` 或命中任务 id/finishNpc）。**不要直接改 `byId/hidden`，用 `a.npcs.get(id)` 读即可。**【静态】
- 实机只读（19:47，map31）：自有键 `byId(Map, size=27), listVersion, posVersion, hidden(Map, size=0), quests, rowNameFirst, onState, table, line`。`byId` 键为 number，值字段/类型：`id:number, nid:number, sentName:string, name:string, x:number, y:number, resCode:number, type:number, row:object, busy:boolean, v:number, colorCode:number, lv:number, subType:string, state:number`；条目**没有** `creatureId`、`hp/maxHp`、`kind`。27 条类型分布：`type=1` 11 个、`2` 7 个、`7` 1 个、`8` 1 个、`9` 1 个（龙龙传送 531）、`10` 5 个、`19` 1 个（职业晋级考官 600，lv40）；全表 `busy=false, v=1`。任务相关实例：NPC 446 仙朵拉守卫队长 `(3535,1801)` `state=104`；NPC 200/463/541/600 等 `state=102`；NPC 295 精灵治安官（静态 `posMapId=10`）不在 map31 的 `byId` 中。另 `a.player.taskSweep=false`。【实机·只读】
- **战斗型条目实例**：map31 的 5 个 `type=10 (NPC_TYPE.BATTLE)` 是“飞魔头领”刷怪点/战斗型 NPC：`id=5326,5327,5328,5329,5330`，`nid=1173`（同一模板行），`name=飞魔头领`，`subType="all"`，`lv=-1`，`state=-1`，`busy=false`，`resCode=2060090100114`，坐标分别 `(3828,1810) (2261,2250) (4250,2250) (2332,737) (2476,1282)`；静态 `tables.npcRow(1173)` 为 `{id:1173, name:"飞魔头领", type:10, subType:"all", posMapId:200, lv:-1, …}`——`posMapId=200` 是模板所在图，运行时在 map31 出现 5 个实例（`id ≠ nid`）。它们**不是**当前悬赏目标，也不含 `hp/creatureId`。可见 NpcStore 确实会收录战斗型条目；但具体到悬赏目标怪（如 307/308/310/311/313）在目标图上是否、以何种 `type/name/resCode` 出现，未在 0.17.2 实机观测过，**待核实**。【实机·只读】+【待核实】
- 实机只读 map31 的 27 条里没有任何悬赏目标怪名（巨峰神子/麻布老虎/蚀志鬼草/伐木矮人/矮人工头等），`a.npcViews={}`、`a.dotaNpcIds={}`、`a.dotaCreeps={}` 全空，`a.creatures.cache` 不含怪物名册。**“读 `a.npcs` 找怪”只在活体条目存在时成立；`a.npcs.byId` 是当前可见 NPC/刷怪实例的实时表，不是全图怪物清单。**【实机·只读】
- 静态还列出 NPC 运行期 push 处理位于 `WorldScreen.listenNpc`：`onCreateNpcs`（7530571 附近）→ `npcs.load(entries)` 后逐个 `spawnNpc`；`onNpcOn`（7604644）→ `npcs.add`；`onNpcOff/onBossOff` → 移除；`onBossOn/onCreateBoss` → 添加 BOSS；`onNpcPos`（7606708）→ 更新坐标；`onNpcReload` → 刷 `resCode/name`；`onSetNpcState` → `npcs.setState`；`onNpcBusy/onNpcFree` → 改 `busy`。所以活体坐标/`busy` 随 push 变化，每次重读 `a.npcs.get(id)`。【静态】
- 实机只读还确认 `a.clicker.target=null`、`a.targetIP=null`、`a.hoverNpc=null`、`a.lastHitNpc=null`，当时没有可点目标。【实机·只读】

### 5.3 `clicker.click(liveNpc)`（NpcClicker，静态行为）

- `npcClick.js` 模块 [3099096,3101289)；`WorldScreen` 构造 `this.clicker = new NpcClicker(env)`（raw 7511508），env 提供 `state, pos, closeTo, face, allow, send, busy, groupNotice, ask, hula, triple`。实机只读 `a.clicker` 自有键 `target=null, retried=false, env{state,pos,closeTo,face,allow,send,busy,groupNotice,ask,hula,triple}`；原型 `constructor, click, link, clearTarget, onStopped, run, doClick`。**0.17.2 实机未调用过 `clicker.click`。**【实机·只读】+【静态】
- 静态流程 `click(npc)` → `run(npc)`：`WALK(25)` 直接 `'ignored'`；非 `normal` 或已死亡 `'ignored'`；非队长且非挂机跟随的组员 → 提示并 `'group'`；记录 `target`；若 `Math.hypot(dx, dy) > 250`（`CLICK_DISTANCE=0xfa=250`）则 `env.closeTo(x, y)` 返回 `'walk'`；`busy` 返回 `'busy'`；转身后对 `BOSS(15)` 做 `bossQuestion(lv, player.level)`，等级差触发 `'strong'`（`lv-5 > player.level`）或 `'weak'`（`player.level-10 > lv`）时调 `env.ask(...)`（确认弹窗）并返回 `'asked'`；否则 `doClick`：`type===15` 用 `'clickBoss'`，其余 `'clickNpc'`，`env.allow(method)` 为真才 `env.send(method, [npc.id])` 返回 `'sent'`，否则 `'throttled'`。不支持的 `DOTA(28)` 返回 `'unsupported'`。【静态】
- 限频：`RpcGate.RPC_DELAY`（raw 4019753）含 `clickNpc: 0x44c`、`clickBoss: 0x44c`（=1100ms）、`hitNpc: 0x834`（=2100ms）、`sceneChange: 0x44c`、`cb: 0x3e8` 等；`allow`（raw 4020204）窗口内返回 false。`env.send` 是 `net.notify`，所以 `'sent'` 只代表通知已发，**不代表进入战斗或命中**。`hitNpc` 是 `walkNpc` 的 onEnter 碰撞回调（巡逻怪碰玩家），不是主动攻击入口；不要绕过 `clicker.click` 直接 `net.notify('clickNpc')` 或自行发 `hitNpc`。【静态】
- 服务器 push `onBattleStart` → `battle.start` 后才有 `a.inBattle===true && a.battle.fighting===true`。`clicker.clearTarget` 等只清 target，不取消任务；非必要不调。以上为静态模块事实，本项目不执行点击/开战操作。【静态】

## 6. 任务 / 怪物静态数据关系（只读 sqlite）

- 数据文件：`D:/harness工作区/mcgame-data/build/mcgame_data.sqlite`（约 11.4MB；工作区外部，**不在主仓**）。用 `sqlite3` 以只读方式查询；打开方式用 `mode=ro` URI，不写库。运行期以服务器下发行为准（`entry.data/require/questKill/state` 可能被覆盖或修正）。【实机·只读】+【静态】

```
quest(qid) ──< quest_require(qid, kind, type, itemId, num)
                  │ kind=2(击杀): itemId = creature.id      kind=1: itemId = item_template.id
                  ▼
creature(id, name, qLevel, useLv, catchable, classId, resCode, life, …)
   │                                   ▲
   │ cid                               │ cid
   ▼                                   │
map_creature(mid, cid, qLevel, level, startRate, endRate, uniqueFlag, bossFlag, withCloud, battleMode, expMulti)
   │ mid
   ▼
map(id, m, t, flyable, airSafe, type, level, width, height, safeFlag, copyFlag, g, pk, …)

creature_loot(cid, itemId, …)   —— 怪物 → 候选掉落物关联；本仓库只做过 293 → 1021 这类线索核对，不证明掉率
npc(id, name, type, subType, posMapId, posX, posY, lv, classId, resCode, …) —— 静态 NPC / 刷怪点模板行
```

- `quest_require` 的 `kind/type` 含义与客户端 `QUEST_REQUIRE`（1 物品 / 2 击杀怪 / 3 捕捉宠物）一致；击杀类每项 `itemId` 即 `creature.id`、`num` 为需求数量。`quest` 表承载任务名、`info` 描述、类型、等级/职业/性别门槛、`finishNpc`、`at`、奖励类型等模板列（大表正文可能不完整，以实际库为准）。【静态】+【旧版证据边界见[地图怪物核对](地图怪物核对.md)】
- `map_creature` 是“哪张图可能刷哪些怪、`uniqueFlag/bossFlag` 标记、等级档与 `startRate/endRate` 权重”，**不是每场实际数量/概率**；某图 0 行不代表不发生战斗（如旧核对中 `mid=9`、`mid=31` 无行）。`npc` 表 `type=10/15` 是固定刷怪点/战斗型 NPC 模板；随机怪由服务器 `onCreateNpcs/onNpcOn` 下发到 `a.npcs`，不是静态 `npc` 行逐只对应。所以“静态配置有这只怪”≠“当前地图 `a.npcs` 能读到它”，要分两层看。【静态】
- 实例：`map.id=28` 为云麓山脉（`flyable=1,airSafe=1,safeFlag=0,copyFlag=0,level=70,width=3000,height=2000`）；`map_creature` 中 `mid=28` 的 27 行覆盖 `cid ∈ {313,307,308,310,311,484,485}`，其中目标怪：307 巨峰神子、308 麻布老虎、310 蚀志鬼草、311 伐木矮人、313 矮人工头（`level=80, startRate 99.00–100.00, uniqueFlag=1, bossFlag=2`）；`npc` 表 `type=10` 的 map28 记录只有 114 白灵神子、670 邪心黑手、828 冥界恶虎、1642 傀儡制霸者，不含这五种名字。`map.id=10` 为精灵城（`safeFlag=1, copyFlag=0`）；NPC 295 精灵治安官静态在 `posMapId=10, posX=903, posY=837, type=1`。角色进行中的 9 条悬赏（1475/1476/1477/1479/1482/1484/1485/1486/1487，均 `type=9, at=1, finishNpc=295`）目标全在 map28，交付 NPC 在 map10。`resCode` 只能辅助：`311` 与 `313` 同为 `2060100001071`，要靠 `name`/等级等区分。【实机·只读】+【静态】
- 这些类型细节与数字是 2026-12-17/18 的静态快照与当时角色状态，不保证长期有效；新版本重新导出时以库和运行期回执为准。旧导出的创建命令见[新版静态资料](新版静态资料.md)，不要拿旧脚本覆盖。

## 7. 证据与维护

### 7.1 原始来源（均在工作区，不在主仓；不要提交进仓库）

| 来源 | 体量/时间 | 内容与级别 |
|---|---|---|
| `D:/harness工作区/.tmp/rev0172-notes.md` | 47.5KB，2026-12-18 16:34 | 0.17.2 静态逆向：`_mca/_mcb`、Core/Player/WorldScreen/NpcStore/PlayerMove/mapWorld/wireQuestNet、QuestNet/QuestBook/QuestTables、RPC 调用点与偏移【静态】 |
| `D:/harness工作区/.tmp/rev0172-loop-notes.md` | 63.1KB，2026-12-18 19:57 | 0.17.2 静态逆向：CallBoard/`callBoard.js`、传送 `mapTrans.js`、怪物 `in npcs` 与 `clicker.click`、`battleAuto.js`/AutoState/BattleRound/Commander、静态数据关系【静态】 |
| `D:/harness工作区/.tmp/runtime-loop-notes.md` | 26.8KB，2026-12-18 19:49 | 0.17.2 实机只读侦察（PID 13780，map31，角色 Lv74 已进世界非战斗）：原型方法清单、对象自有键与实测值、任务簿 13 条、map31 `byId` 27 条、本地静态 `canTake` 34 条；原始返回在 `.tmp/runtime-loop-recon.json`（约 557KB，含真实角色数据，绝不入库）【实机·只读】 |
| `D:/harness工作区/bounty-eb59/runtime/static-analysis.md`、`REPORT-runtime-scout.md` 等 | 2026-12-17 | 0.16.7 旧版静态+运行态（含旧 `globalThis.__mc` 对象表、旧版 `auto=true/played` 观测）【旧版】 |
| `D:/harness工作区/mcgame-kit/docs/脚本字段与调用手册.md` | 0.16.7 | 旧版字段/调用/协议层手册，历史参考【旧版】 |
| 工作区 `mcgame-kit/` 脚本：`bounty_0172.py`、`bounty_board_0172.py`、`bounty_hunt_0172.py`、`bounty_loop_0172.py`、`js/moli_q0172_runtime.js`、`moli_q0172_finish.js`、`moli_q0172_transport.js`、`moli_q0172_board.js`、`moli_q0172_huntstate.js` | 2026-12-18 | 0.17.2 已落地封装，可作官方调用写法参考；`board/hunt/loop` 目前只在工作区，主仓 `tools/bounty_runtime_0172/` 只有较早的 runtime/finish/transport 与交付脚本。**本文只是它们的阶段快照，功能是否验收看开发日志** |
| `D:/harness工作区/.tmp/rev-auto-0172-notes.md` | 40.8KB，2026-12-18 20:57 | 自动战斗 `g.auto`/`AutoState` 只读专项核查：bundle 静态源码与实机 `toString()` 一致；`startAuto` 无参本地状态机、`Encounter` 遇敌上报、buff/卷轴、`autoTask/autoExp` 区分【静态】+【实机·只读】（未实机调用 `startAuto`） |

### 7.2 维护约定

- 新增结论必须保留证据标记（§0.3）；静态结论未实机验证前不得写成“已验证”，旧版观测必须标【旧版】。
- `raw` 偏移只对 `index.f1eb2.js`（0.17.2，7,666,477 字节）有效；客户端热更新换包后偏移与混淆名都可能失效，先重新定位模块，再以运行时探测为准。
- 实机验证过的调用（`finish`、`closeTo`、`useTransport(mapId,false)` 免费分支、`ScreenManager.active` 捕获）与仅静态/只读的调用（`init/take`、公告板 `initCB/takeCBQuest`、`clicker.click`、`routeTo`、`pressUnit`、`startAuto`）在文中已分开标注；后续实机结果变化时同步更新对应小节与[开发日志](开发日志.md)。
- 不把 `.tmp` 笔记、原始侦察 JSON、真实尝试记录、游戏资产或任何账号/凭据/token/原始日志写入主仓；文中角色仅以“角色 Lv74”脱敏。
- 旧版接口文档 [自动悬赏接口与字段.md](自动悬赏接口与字段.md) §2 顶部已加一行“0.16.7 旧版路径；0.17.2 见本文”的提示，其正文未改。

### 7.3 更新记录

| 日期 | 变更 |
|---|---|
| 2026-12-18 | 首版：整理工作区三份 0.17.2 笔记为正式文档；记录传送 flag 静态分歧与实机已验收的 `false` 路径。20:57 `rev-auto-0172-notes.md` 生成后并入 §3.1/§3.3/§3.4，补齐 `startAuto` 专项 |
