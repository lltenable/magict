# MCGame 0.17.2 官方 JS 模块详表（模块级索引与证据）

> **定位**：功能入口、调用链与策略性说明见 [JS模块解析_0.17.2.md](JS模块解析_0.17.2.md)（同时编写中，成文时已落盘）。本文是模块 atlas / reference：以“SystemJS 模块 → 导出/类 → 运行时实例/挂载点 → 原型方法/字段 → RPC/推送 → raw 偏移 → 证据级别”为单位，供后续开发者查“某个功能在哪个模块、叫什么名、能读什么、怎么调”。
>
> 本文只整理 0.17.2 bundle 静态逆向与既有实机**只读**资料；本表编写期间没有启动/附着游戏、没有调用 Frida、没有发网络包、没有改代码或 bundle。角色只写“角色 Lv74”，不含账号、角色名、token、cookie、密码或原始带凭据日志。旧版对象路径仅作历史对照，不能直接套到 0.17.2。

## 0. 适用范围、口径与图例

- **客户端版本**：MCGame **0.17.2**；OTA bundle 只读路径 `C:\Users\Administrator\AppData\Local\MCGame\ota\0.17.2\assets\main\index.f1eb2.js`。
- **文件口径**：7,666,477 字节（UTF-8）；Python `str` 解码后长度 **7,666,004 字符**；本文独立计算的 SHA-256 为 `5c61c7f459e860bb42260be6f52914e3580d2bc0895a8731df95c5396e9e4174`。单行混淆，1274 个 `System['register']` 命中中有 1273 个命名模块、另有 1 个尾部注册。
- **raw 偏移**：**原始 bundle 按 UTF-8 解码后的 Python `str` 0 基字符索引，不是字节偏移**，也**不是替换解密字符串后的文本偏移**。表内 raw 通常指向方法名 `['xxx'](...)`、导出 `a('X'...` 或 ASCII 常量的起始位置；原 SQLite 扫描经解码映射回原位的值标为 raw；少量未逐字符断言者写“约/附近”，不能当精确坐标用。该偏移只对上面这个文件有效，客户端热更换包后全部可能失效。
- **字符串解码**：`_mca()` 表 6645 项，需左旋 **170** 次；`_mcb(a,b)` 中 `a=a-0x15a`，表项用自定义 Base64 字母表解码再按 UTF-8 解。校验例：`_mcb(0x442)` → `chunks:///_virtual/accountLink.js`。`_mcid` 是 `_mcb` 别名；模块内还常有 `const XX=_mcb` 别名，扫描时必须一并解码，否则读到的“原文 raw 偏移”会被漏掉的字符串替换污染。
- **静态库**：`D:/harness工作区/mcgame-data/build/mcgame_data.sqlite`（只读打开，11,390,976 字节）；其中的任务/怪物/地图是构建数据**模板快照**，不是当前服务器动态状态或角色背包。
- **证据截止**：2026-12-18 晚；已纳入 20:57 生成的内置自动战斗专项只读笔记 `rev-auto-0172-notes.md`。自动战斗 `startAuto` 的“调用后效果”全为源码/状态机推断与只读 `toString()`，没有 0.17.2 实机调用回执。

| 标记 | 含义 | 在本表里的例子 |
|---|---|---|
| 【实机已验证】 | 0.17.2 真实角色上走过官方入口并有验收证据；证据来自主仓既有交接/运行记录，不是本表子任务新做调用 | `QuestNet.finish` 的真实交付验收；既有 `closeTo` 移动路径；`ScreenManager.active` 捕获 |
| 【实机只读】 | 0.17.2 进程内只读取对象/原型/字段/`toString()`，没有触发写方法 | `g.auto` 字段与原型；`QuestBook.questList`；`a.move.walker`；`a.clicker` 方法名 |
| 【静态】 | bundle 只读反混淆/原型结构，或 SQLite 只读查询；本表新增核验也属此级 | 各类 raw 偏移、RPC 名、`MapTransport.single` 分支、静态表结构 |
| 【旧版】 | 0.16.7 或更早资料，只做历史参考，**不**当 0.17.2 实测 | 旧 `globalThis.__mc`、旧对象表、旧进程 auto 观测 |
| 【待核】 | 有线索但缺参数、同一性或实机回执 | 某些模块具体导出、服务端对传送 flag 的解释、未进入战斗时的指令循环 |

**读前必看：本表核对原始字符后纠正/收紧的 6 点**

1. **`MapTransport.single(q)` 的免费定时道具分支传 `false`，不是 `true`**。原文 raw 2696682 附近：`g['some'](x=>w['itemNum'](x)>0x0)` 命中时 `return this['go2'](q,!0x1)`；普通传送道具 `ITEM_TRANSPORT`/高级 `SENIOR_PASSES` 确认分支才是 `go2(q,!0x0)`；兜底 `withGold` 走付费。旧 `.tmp/rev0172-loop-notes.md` §2 把前者记成 `true`，属误读；详见 §2.4。
2. **`RPC_DELAY` 没有 `'cb'` 项**。原始解码表只证实有 `'cbom':0x3e8`、`'clickNpc'/'clickBoss':0x44c`、`'hitNpc':0x834` 等；旧笔记里带问号的 `'cb':0x3e8(?)` 不应再写成已证实事实。`Encounter.onFrame` 确有（令读者以为不存在的骨架扫描漏了它），见 §2.3。
3. **`DevHandle.js` 没有名为 `release` 的导出或方法**。实际导出是 `devHandle`（空函数 `function(d){return;}`）和 `DEV_HANDLE`；`MMOGame.js` 把 `devHandle` 作为别名导入并调用。详见 §2.6。
4. **`startAuto` 是本地状态开关，且与 `stopAuto/hidePanel/restore/pressAuto` 语义不同**。`startAuto()` 无参、只置 `shown=true, auto=true, played=0` 并同步 `emit()`；不自行发包/扣费。`stopAuto` 才是关闭并清零 `played`。截至证据截止，实际调用尚无回执，只有静态 + 实机只读 `toString()`。详见 §2.3。
5. **常量 raw 的精确口径**：`'QUEST_TYPE'` 字面量 raw 3874243、`'MAX_QUEST_NUM'` raw 3874423、`'CURRENCY'` raw 3874608；旧笔记把同一行附近都写成约 3874241。`QUEST_REQUIRE`/`AWARD`/`PRE` 字面量分别在 raw 3880101 / 3880161 / 3880213。值不变。
6. **静态库 `map` 的 id=31 宽高为 4500×2500**（旧笔记 §5.2 写 4000 宽是转录误差）；这是库内地图元数据，不等于运行时视口实测。

---

## 1. 模块总表（一行一模块）

> 模块名均为运行时 `chunks:///_virtual/<Name>.js`；下表省去前缀。证据标记可叠加；“—”表示未定位/无该字段。**“实机只读”不等于调用过该方法**。

| 模块（virtual） | 运行时导出 / 类（raw） | 关键实例 / 挂载点 | 作用 | 证据级别 | 备注 |
|---|---|---|---|---|---|
| `Core.js` [999098,1040863) | `a0('Core',bw)` raw 1040793；类 `bw` raw 1003439；另导出 `MAX_LEVEL`、`TARGET_CHARACTER`、`TARGET_PET` | `WorldScreen.game === Core`（raw 7404159）：`g.net/player/quests/auto/slots/items/templates/gate/world/ui…` | 核心聚合根/模块门面 | 【静态】+【实机只读】 | `Core.world` 是 `WorldNet`，不含 `npcs/move/closeTo`；Core 无 `active` |
| `questNet.js` [3850343,3861226) | `QuestNet` raw 3850927；构造 raw 3851400 | **`Core.quests`**（Core raw 1009447 `new au(...)`，`au=QuestNet`） | 任务管理器/同步器，持有 book/tables，发任务 RPC | 【静态】+【实机只读】；`finish` 官方链有【实机已验证】交接 | 不是 `questManager.js` UI；没有 `initCB/takeCBQuest` |
| `quests.js` [3866048,3879845) | `QuestBook` raw 3876451；`QUEST_TYPE` raw 3874243；`MAX_QUEST_NUM` raw 3874423；另有一批纯展示 helper、`CURRENCY` 等 | **`Core.quests.book`**；`QuestNet` 构造 `new g(()=>this.tables)` | 任务簿数据容器、资格/日志/替换 | 【静态】+【实机只读】 | 顶层导出无 `canTake` 函数；`book.canTake` 才是方法；不是任务管理器 |
| `questTable.js` [3879845,3883585) | `QuestTables` raw 3880517；`QUEST_REQUIRE`/`QUEST_AWARD`/`QUEST_PRE` raw字面量 3880101/3880161/3880213 | **`Core.quests.tables`**（异步注入，运行期已就绪；`t.size=5532`） | 静态任务表 → `fullData/chaFullData` 条目工厂 | 【静态】+【实机只读】 | `byType` 不直接枚举；用 `idsOfType(9)` 实读 712 个模板 |
| `CallBoardPanel.js` [745897,747963) | `CallBoardPanel`（类 raw 约 746379）；原型 `constructor,say,initView,onInitCB,updateView,viewClear,refresh,takeQuest` | 公告板 UI 面板实例（没有全局常驻；`panel.s.game`→Core）。实机只读确认原型/源码，未取实际面板数据 | `initCB`→`onInitCB`→`answerPlan`；`refresh`→`initCBByItem`；`takeQuest`→`takeCBQuest` | 【静态】+【实机只读】 | 候选 Map 只存 `panel.quests`，不在 book/net；真实 `initCB/takeCBQuest` 尚无本批实机调用回执 |
| `callBoard.js` [744495,745897) | 纯函数/常量：`afterTake,answerPlan,boardRows,refreshPlan,takePlan,ITEM_CALLBOARD,MAX_CALLBOARD_QUEST_NUM,NO_FLAG_NOTE,canShowTake` | 被 `CallBoardPanel`/`TouchCallBoard` 等导入；非单例 | 公告板回执规划、行转换、是否可显示接取 | 【静态】+【实机只读】 | 全部只处理已拿到的数据，不产真实候选、不发包 |
| `callBoardTouch.js` [747963,752716) | 许多纯布局/摘要函数：`heldState,requireRows,reqSummary,detailMode,flagLayout,flagState,gradeOf,handIn,rewardFactor,…` 及 CSS 常量 | 公告板触摸 UI 的展示层 | 布局、需求行/头部显示、颜色与摘要 | 【静态】 | `requireRows` 区分 kill/collect/catch（只读界面逻辑），无 RPC |
| `TouchCallBoard.js` [5060128,5079685) | 触摸 UI 类（导出名未单独核，记为待核） | `TouchCallBoard.take()` 调 `h.take(picked)`；`refresh()` 调 `h.refresh(pickedFlag)` | 触摸层把点击/刷新转给面板 handler | 【静态】 | 不直接发包；`picked` 行来自 `boardRows` |
| `questManager.js` [3831854,3835513) | `canTakeTree,heldTree,loopInfo,loopRows,rowColor,CAN_TAKE_TYPES,questCount,canFinishRemotely` 等纯函数/常量 | 被 UI 导入；不是 Core 上的实例 | 任务树/可接树/循环任务/计数纯逻辑 | 【静态】+【实机只读】 | `CAN_TAKE_TYPES=[1,2,4,10]` 不含 9；不产公告板候选 |
| `QuestManagerPanel.js` [3835513,3850343) | `QuestManagerPanel`（导出约 raw 3838371） | 任务簿面板实例（UI） | 展示 `book.questList` 树、计时、引导；`finish()` raw 调用点 3845686 | 【静态】 | 类里的 `finish/cancel*` 是 UI 方法转发到 `game.quests`，不是 QuestNet |
| `mapTrans.js` [2694805,2697297) | `MapTransport` raw 2695439；`inInstance` raw 2694998；常量见 §2.4 | 静态由 `LinkEventUtil` 的 links/transport 环境使用；实机 `a.links.transport` 见 `{alert,env}`，与 `MapTransport` 同一性【待核】 | 选择传送道具/组队/金币分支付费并调 `env.useTransport` | 【静态】+【实机只读】形状 | 免费定时分支 `go2(q,false)` 已原文纠正；金币分支 `useItemGold` |
| `LinkEventUtil.js` [2396812,2413212) | `LinkEvents`（类约 raw 2399031）；`this.transport` raw≈2399409；env 方法见 §2.4 | `WorldScreen.buildLinks` raw 7555993 返回对象挂到 `a.links`；实机只读键 `stamps,medals,transport,playerMenu,linkColors,titles,env` | 聊天链接识别/分发（如 `[MA\|9\|地名]`）及传送 env 绑定 | 【静态】+【实机只读】 | `[MA]` 最终 `transToMap(Number(id))`；聊天点击可能触发传送，不是只读 |
| `UseItemHost.js` [6960857,6964444) | `UseItemHost`（类约 raw 6962180） | 道具使用宿主（UI 使用道具时调用）；不是 Core 常驻导出 | `case 'map'`：组队走 `send('useTransportGroup',[I])`，否则 `useTransport(I,true)` | 【静态】 | 与 `MapTransport.single` 定时分支的 flag 不同；使用道具本身可能消耗背包 |
| `ScreenManager.js` [4033903,4035375) | `ScreenManager` raw 4034188 | `Flow.screens`；实机 `ScreenManager.current/active` 为 WorldScreen | 管理当前屏幕、popup/overlay | 【静态】+【实机只读】 | `get active(){return this.current;}` raw 4034327；`show` raw 4034367 销毁旧屏并替换 |
| `Flow.js` [1788538,1809686) | `Flow` 类（解码定位约 raw 1790322） | 由 MMOGame 启动闭包创建；持 `screens`、`session`、`world` | 登录/开世界/换线/关世界编排，造网络适配器、WorldScreen 并 `screens.show(ws)` | 【静态】+【实机只读】捕获 `screens` | `openWorld` raw 1807553；`openMock` raw 1808653；auto `restore` raw 1807954/1808824，换线 `kept` raw 1809420 |
| `MMOGame.js` [2822839,2833959) | `MMOGame`（`a0('MMOGame',…class…)` 约 raw 2827136；`start` raw 2827183，`async boot` 紧随其后） | 游戏启动入口类；导入 `devHandle` alias raw 2825221；调用 raw 2832711 | 引擎初始化、资源/同步/OTA、创建 Flow/ScreenManager 等闭包对象 | 【静态】 | 没有把 Core/WorldScreen 暴露成 `globalThis.__mc`；未执行启动代码 |
| `WorldScreen.js` [7385622,7630100) | 类 `fC`（`class fC` raw 7398460）；`a0('WorldScreen',fC)` raw 7630054 | 正常开世界后 `ScreenManager.current === active === WorldScreen`；常用别名 `a` | 世界场景聚合：game/player/npcs/move/clicker/battle/encounter/links/mapWorld | 【静态】+【实机只读】对象图/265 成员名 | 构造点：npcs 7402501、player 7403835、game 7404159、move 7509441→保存 7511341、clicker 7511508；battle 7428943（builder 7464511）、encounter 7430027 |
| `Player.js` [3602282,3608569) | `Player` raw 3603104；导出还有 `levelUpExp` raw 3602738 等 | `Core.player === WorldScreen.player`（同一构造对象） | 角色数据代理：`data/prop` + 只读 getters/setters | 【静态】+【实机只读】 | `this.data=x,this.prop=y` raw≈3603876；等级由 `exp` 计算；`currentHp` 等是 getter 非存储字段 |
| `move.js` [2940099,2956435) | `PlayerMove` raw 2947120；另导出 `Walker` 等移动辅助/常量（未逐项列） | **`WorldScreen.move`**（raw 7509441 `new ch(...)`；保存 raw 7511341；dispose raw 7497806 置 null）；`a.move.walker` 运行期可读 | 走步、寻路/接近、发送 `udcr` notify、walker 状态机 | 【静态】+【实机只读】；`closeTo` 路径有既有【实机已验证】交接 | `routeTo` raw 2952571；`closeTo` raw 2953609；`walkRoute` raw 2953386；返回值 `undefined` 非到达回执 |
| `npcs.js` [3111453,3116032) | `NpcStore` raw 3112774；`NPC_TYPE` raw≈3111718；`UNSUPPORTED_TYPES` raw≈3112177 | **`WorldScreen.npcs`**（raw 7402501 `new NpcStore(table,line)`）；`byId=new Map()` raw 3112820 | 当前地图可见 NPC/怪物/Boss/服务设施存储，随 push 更新 | 【静态】+【实机只读】 | `get` raw 3113967；`all` raw 3114009；条目无 hp/creatureId/kind；`creatures` 不是怪表 |
| `npcClick.js` [3099096,3101289) | `NpcClicker` raw 3099702；`CLICK_DISTANCE=250` raw 3099484；`BOSS_STRONG_GAP=5` raw 3099511；`BOSS_WEAK_GAP=10` raw 3099538 | **`WorldScreen.clicker`**（raw 7511508 `new fd(env)`）；实机只读 `target=null,retried=false,env{state,pos,closeTo,face,allow,send,busy,groupNotice,ask,hula,triple}` | 点击 NPC/怪：近距/朝向/确认/节流后发 `clickNpc` 或 `clickBoss` | 【静态】+【实机只读】对象；未调用 `click` | `doClick` raw 3101088；`'sent'` 仅 notify 已派发，不是开战回执 |
| `battleAuto.js` [515299,521016) | `AutoState` raw 518121；`petAuto`函数 raw≈515586；`playerAuto` raw≈516713；`playerRoundStart` raw≈517884；`pressAuto` raw≈517974 | **`Core.auto`**（Core raw 1004114 `new bl()`，`bl=AutoState`）；实机 `g.auto === a.battle.w.auto.state` 为 true | 自动战斗本地开关/计数；玩家/宠物自动决策纯函数；回合开始判定 | 【静态】+【实机只读】（字段/原型/`toString()`）；实际调用【待核/无回执】 | `auto,shown,defendPlayer,defendPet,played,listeners`；不自动寻路/遇敌；详见 §2.3 |
| `battleCommand.js` [524116,526980) | `ACTION` raw 524665；`SEND_DELAY=4000` raw 524840；`Commander` raw 525045；`attackValid` 等纯函数 | `BattleRound.commander`（BattleRound raw 577080 `new Commander(env)`） | 战斗指令校验/构造/排队/节流发送 | 【静态】 | `battleCmd` raw 525582；`sendNow` raw≈526538；`round.env.send` raw 577750 → `battleUpdateCmd` notify |
| `battle.js` [508256,515299) | 战斗辅助：`WatchQueue` raw≈511023、`RoundQueue` raw≈511380、`barFill/barValue/barsShown`、`BATTLE_W/H`,`UNIT_CHAR/UNIT_CREATURE/UNIT_PET`,`BATTLE_ID`,`BATTLE_POS`,`MOVE_*` 等 | 被 BattleRound/BattleHost 等导入的纯函数/常量 | 战斗视图/队列/单位类型/位置等基础工具 | 【静态】 | 不是 `WorldScreen.battle` 实例类；导出极多，未逐项详列 |
| `BattleHost.js` [552770,561674) | `BattleHost`（`b('BattleHost',class…` 约 raw 553462） | **`WorldScreen.battle`**（`buildBattle` raw 7464511 `new fm({...})`；`this.battle=` raw 7428943；`fm=BattleHost`） | 战斗生命周期宿主：start/stage/战场调度/结束清理 | 【静态】+【实机只读】非战斗态字段/原型 | `active` getter raw 554171；`stage` 554212；`watch` 554248；`replay` 554288；`start` raw 554330；`clear` raw 560210；观察时全 false |
| `BattleStage.js` [640321,659083) | `BattleStage`（混淆导出 `H('BattleStage',class`，raw≈642438）；引用 `WatchQueue/RoundQueue` | `BattleHost.stage === battle.view`；真实战斗态实例本批只读时 `view=null`，未直接持有 | 战场渲染/单位视图/回合挂载/回放队列 | 【静态】 | `attachRound` raw 647673 把 `round=new BattleRound({...})` 放到 stage；`toggleInfo` raw 646532；非战斗时不能从只读探针取 round |
| `BattleRound.js` [573603,607335) | `BattleRound`（`J('BattleRound',class…` raw≈575524） | 战斗激活时 `battle.stage.round`；正常战斗 `mk/mkQueue=null` | 回合命令输入/自动出手/手动点选、单位查询、发送自动 cmd | 【静态】仅；未进入战斗实测 | 自有 `commands`/`commander`/`cmdMode`/`cmdState`/`mk` 等；`pressUnit` raw 605355；详见 §2.3 |
| `BattleSkills.js` [632282,640321) | `BattleSkills` raw≈632976 | `round.skills`（选中技能时由 UI/回合持有） | 技能选择校验和发 `ACTION.skill` 指令 | 【静态】 | `valid` raw 638765；`press` raw 639744；`reset` raw 639882；不是纯读，本表不展开调用 |
| `encounter.js` [1422039,1423187) | `Encounter` raw 1422339；`CHECK_DIS=100` raw 1422294；`CHECK_DELAY=1000` raw 1422316 | **`WorldScreen.encounter`**（`buildEncounter` raw 7477414 附近；`this.encounter=` raw 7430027）；实机只读 `lastX,lastY,safeMids,lastStillTime,env` | 走步/静止是否向服务器上报遇怪检测；不是 `g.auto` 开关 | 【静态】+【实机只读】默认态 | `onWalking`→`cbom`；`onFrame`→`sendStill`/`cb`；见 §2.3 |
| `CreatureStore.js` [1046769,1052983) | `CreatureStore` raw≈1050973；`LoadedModel` raw≈1050713；`CREATURE_ART_REV=9` raw≈1048036 | `WorldScreen.creatures`（raw 7402846 `new cx(base+…,true,rev)`）；实机只读 `a.creatures.cache` 是模型缓存，`battle.w.store` 同名资源缓存 | 美术/模型/纹理缓存（怪物长什么样），**不是怪物实体列表** | 【静态】+【实机只读】 | 缓存含 `cache/newIndex/base/indexed/rev` 等；不得用 `a.creatures` 查任务怪坐标/HP |
| `rpcGate.js` [4019498,4020385) | `RPC_DELAY` raw≈4019750；`RpcGate` raw 4020119 | **`Core.gate`**（Core raw≈1004060 `new ba()`；`ba=RpcGate`） | `Core.send/ask` 与部分 UI env 的本地时间窗限流 | 【静态】 | `allow` raw 4020204；无配置项直接 true；`QuestNet`/`Core.useTransport` 直调 `net`，不经过 `Core.ask/send` 以外的同一路径；表无 `cb` |
| `slots.js` [4195555,4202687) | `SlotStore` raw 4197842；`GameDataCache` raw 4200443；`SLOT_SID_BAG/…`、`pageOfSid/seatOfSid/seatDrawKey/instanceTemplateTable/QUALITY_COLOR` 等 | **`Core.slots`**（Core raw 1003594 `new SlotStore()`；`a8=bs['SlotStore']`） | 背包/装备槽位客户端数据存储和模板缓存 | 【静态】 | 行键 `rows/bySid`、监听器；改动类方法会动客户端状态，只读不调用；本批只读未展开其运行时内容 |
| `templates.js` [4611174,4612558) | `TemplateTable` raw 4611610；`Templates` raw 4612300；`iconCodes` raw≈4611353；`TBL_EQUIPT_INSTANCE=18`、`TBL_EQUIPT_TEMPLATE=19`、`TBL_ITEM_INSTANCE=28`、`TBL_ITEM_TEMPLATE=29`、`TBL_PET=39` | `Core.templates`（构造传入 `bz` raw 1006732；Core host `template:(…)= >bz.get(…)`）；具体包装类【待核】 | 静态模板按 type/id 查询、模板值缓存；`Templates.get(type,id)` 只分派 item/equipt 表 | 【静态】 | `TemplateTable.get` 用 cols/rows 建对象并缓存；`Core.templates` 未必是直接 `Templates` 实例，需运行时 `ctorName` 核实 |
| `itemNet.js` [2288374,2291406) | `ItemNet` raw 2289012；另导出 `closenessLine`、`CALLBACK_S` | **`Core.items`**（Core raw 1010289 `new aD(bx)`；Core import `aD=bs['ItemNet']` raw≈1001487） | 物品使用/回调/确认等网络业务（高阶，未逐原型详查） | 【静态】部分 | 同模块可见 `prompt` 确认后 `net.notify('useItem',…)`、`onUsePackageByMoney` 等；使用类路径可能耗道具/金币，不是只读查询 |
| `worldNet.js` [7372848,7381511) | `WorldNet`（类声明约 raw 7373807） | **`Core.world`**（Core raw 1010814 `new bc(bx,by,{logout,setInstance,now})`；`bc=WorldNet`） | 游戏世界逻辑网络业务（NPC交互、队伍、世界事件等由 Core 装配） | 【静态】 | **不含** `npcs/move/closeTo/routeTo`；不要拿 `g.world` 找移动 |
| `npcTalk.js` [3132286,3134834) | 任务/交谈常量与文案，`ST_QUEST` 等（由 QuestNet 注入依赖） | 被导入为常量来源；实机只读常量对象见 §2.7 | 状态枚举、NPC 对话文本/辅助 | 【静态】+【实机只读】常量值 | `ST_QUEST={ENOUGH_LEVEL:101,CAN_TAKE:102,IS_TAKE:103,CAN_FINISH:104}` |
| `questGuide.js` [3810705,3815423) | `creatureKill(book,creatureId,killCount)` 等 | `QuestNet` 导入用于 `onUpdateQuestKill` push（不是 Core 实例） | 把击杀进度从 `questKill[].num` 扣除并通知任务簿 | 【静态】 | 只改 `num`，不改 `state`；`entry.state` 102/103/104 以服务器行/刷新为准 |

---

## 2. 按领域分节详表

### 2.1 任务读取与任务簿（QuestNet / QuestBook / QuestTables）

**入口对象路径 → 实例所在**

```text
实机已有只读引用 sm (ScreenManager), a=sm.current(WorldScreen), g=a.game(Core)
g.quests          = QuestNet 实例          ← Core.js raw 1009447 new QuestNet(net, player, hostCallbacks)
g.quests.book     = QuestBook 实例         ← questNet.js 构造 raw 3851400 new g(()=>this.tables)
g.quests.tables   = QuestTables 实例       ← WorldScreen.wireQuestNet raw 7568967 异步 loadQuestTables().then(t=>quests.tables=t)
g.net             = Flow.openWorld 的适配器（notify/call/onPush）；实机只读 g.net 仅这 3 个键，普通对象
g.quests.net === g.net 为 true；q.host 只放 Core 提供的本地回调，不是网络
```

- 静态：`QuestNet` 构造 `this.net=x; this.player=y; this.host=z; this.book=new g(()=>this.tables); this.book.onChange(()=>this.changed())`。实机只读自有键：`book,tables,text,focus,visible,loopQuestStartTime,lines,opens,closes,says,finished,changes,mapNameOf,lastInitTime,npcClass,guides,net,player,host`。`q.tables` 已就绪、`q.visible=false`、`q.focus={full:null,npcId:null}`。`QuestBook` 自有键：`questList(Map),loopList,loopTakeTime,questLog,qn,guideAble,guide,lastQuestTime,listeners,tables`。
- **没有 `QuestNet.questList()` 方法**。读任务集合用 `g.quests.book.questList`（原生 `Map<number,entry>`，`.get(qid)/.values()/.size`）；`QuestBook.count` getter 返回 size。实机只读某时点 `book.qn=0` 而 `book.questList.size=13`（10 悬赏 + 3 生活技能），**`qn` 不是任务条数**；`questLog` 是 `'|id|id|…|'` 历史完成字符串。

**QuestNet 原型方法表（raw 为方法定义起点）**

| 方法 | raw | 参数 / 行为 | 读写 / 风险 | 证据 |
|---|---:|---|---|---|
| `init` | 3853698 | `async()`；`net.call('initQuestManager',[])` → `book.replace`，随后拉 `getLoopQuestStartTime`；更新 `lastInitTime` | 会发 RPC、重写本地任务簿；不是纯本地读取 | 【静态】+【实机只读】存在/已由世界入口调用 |
| `take` | 3855916 | `async(entry,npcId)`；本地 `book.qn>=25` 先拦；`data.type===11` 走 `takeBuildQuest`，否则 `takeQuest [data.id, npcId??-1]`；不直接写 book | 写操作：向服务器接取；成功入账依赖 push `onAddChaQuest` 或后续 init | 【静态】 |
| `finish` | 3857138 | `async(entry,selectId,finishNpc)`；先 `data.at===2 && selectId<=0` 返回 false；`awardsFit` 失败 false；`finishQuest [C]`；随后 `onFinishQuest(D)` | 写操作：交付；**返回值不是成功回执**（catch 也 true） | 【静态】+官方入口【实机已验证】交接 |
| `onAddChaQuest` | 3854014 | push 处理：读 `{qn,d,pos?,clsData?}`；`book.qn=…`；`tables.chaFullData({...d,pos,clsData})`；`book.add(entry,player.id)`；刷新 NPC | 写本地 book；不直接发 RPC | 【静态】 |
| `onFinishQuest` | 3857713 | async 回执处理：x 缺失或非 object 直接 return；`!flag` 仅 info；`flag` 才 `book.logFinished(qid)`、若 qn 有则赋值、`book.remove(qid)`、提示/NPC状态/引导等 | 写本地 book；不直接发 RPC | 【静态】；`flag:true` 路径有【实机已验证】交接 |
| `onFinishPush` | 3857596 | `x&&onFinishQuest(x)`；遍历 `finished` 监听者，传 `Number(x?.qid)` | 本地回执归一/通知；不直接发 RPC | 【静态】 |
| `onCancelQuest` | 3860856 | 取消回执同步 | 写本地/变更；不要主动触发 | 【静态】 |
| `onFinishGroupLoop` | — | 构造注册时转 `onFinishQuest(B[0])`（组队循环完成回执；方法名未单列 raw） | 本地回执处理 | 【静态】 |
| `onTakeLoop / onCancelLoop / onFinishLoop` | 3858666 / 3858981 / 3859511 | 循环任务回执同步 | 本地写；仅观察 | 【静态】 |
| `onUpdateQuestKill` | — | 构造注册→`creatureKill(book, Number(id), Number(n))`；扣 `questKill[].num`，通知监听 | 只改进度 num，不改 state；仅观察 | 【静态】 |
| `cancelLoop / repairLoop / cancel` | 3860069 / 3860143 / 3860661 | 发 `cancelLoop [x]` / `loopRepaire [x]` / `cancelQuest [x]`（注意 RPC 拼写 `loopRepaire`） | 写操作：取消/修复，本工程禁自动取消；不要调 | 【静态】 |
| `facts / canTake / awardsFit` | 3853450 / 3853632 / 3856456 | `facts()` 取等级/性别/职业/物品查询；`canTake(id)`=`book.canTake(id,facts())` 纯本地；`awardsFit(entry)` 查奖励/背包容量 | 纯查询、不改任务；`canTake` 只反映静态模板+当前本地簿，不是公告板可接列表 | 【静态】+【实机只读】只读调用 `facts/canTake` |
| `setNpcState / refreshNpcs` | 3853179 / 3853291 | 由任务回执更新 NPC 显示状态/重刷；`setNpcState(x>0)` 内部可能 `net.call('setNpcState',[x])` | 内部写/发通知；不要手调 | 【静态】 |
| `open / followNpcQuest / manuallyShow / onClassQuest / reelQuestInfo` | 3855711 / 3854692 / 3855064 / 3855275 / 3855574 | 任务 NPC 打开/聚焦、职业/引导相关 UI 交互 | UI 写操作；不是读入口 | 【静态】 |
| `onGuide / setGuideVisible / setQuestGuide / cancelQuestion` | 3860218 / 3860298 / 3860389 / 3860732 | 引导/提示状态 | 写 UI；不要主动触发 | 【静态】 |
| `setMapNames / onLine / onOpen / onClose / onSay / onFinished / onChanged / line / changed / questLine` | 3852459 / 3852499 / 3852576 / 3852653 / 3852733 / 3852807 / 3852894 / 3852978 / 3853033 / 3853087 | 事件/环境注入、消息文本线、通知变更 | 多为内部回调；`line`/`changed` 只用于了解通知流 | 【静态】+【实机只读】原型名更完整 |

> 实机只读原型名单（顺序保留）：`constructor,setMapNames,onLine,onOpen,onClose,onSay,onFinished,onChanged,line,changed,questLine,setNpcState,refreshNpcs,facts,canTake,init,onAddChaQuest,followNpcQuest,manuallyShow,onClassQuest,reelQuestInfo,open,take,awardsFit,finish,onFinishPush,onFinishQuest,onTakeLoop,onCancelLoop,onFinishLoop,cancelLoop,repairLoop,onGuide,setGuideVisible,setQuestGuide,cancel,cancelQuestion,onCancelQuest`。上表个别 raw 若只来自笔记而未重测，均不改变方法名/读边界。

**QuestNet 的全部 `this.net.call(...)` 调用点（解码后 9 处）**

| raw（调用表达式起） | RPC | 载荷 / 触发 |
|---:|---|---|
| 3853234 | `setNpcState` | `[x]`；仅 `x>0 && host.npcOnMap(x)`，catch 空（由 `setNpcState`/刷新路径发） |
| **3853767** | **`initQuestManager`** | `[]`；`init()` 拉簿 |
| 3853903 | `getLoopQuestStartTime` | `[]`；`init()` 后 `.then(y=>loopQuestStartTime=y??{})` |
| 3856075 | `takeBuildQuest` | `[{'id':entry.data.id,'nid':w(entry.nid)}]`；仅 `data.type===11` |
| **3856162** | **`takeQuest`** | `[entry.data.id, npcId??-1]`；普通任务 |
| **3857397** | **`finishQuest`** | `[{'i':entry.data.id,'s':selectId,'n':finishNpc??-1}]`；`n` 仅 `data.at!==2` 加入（at===2 时不带 n） |
| 3860087 | `cancelLoop` | `[x]`，catch 空 |
| 3860161 | `loopRepaire` | `[x]`（拼写如此） |
| 3860675 | `cancelQuest` | `[x]`，catch 空 |

接收者字面均为 `this['net']['call']`，不是 `Core.ask`；因此不走 `Core.gate.allow` 限流。`host.npcOnMap/itemNum/itemNumByColor/petNumByColor/enoughBag/enoughPetSlot/template/nextGuide/callGuide` 都是 Core 注入的本地回调，`.callGuide` 是引导不是 RPC。

**`finish(entry, y, z)` 关键行为（raw 3857138 起，逐字还原）**

```js
async finish(x,y,z){
  if(0x2===x['data']['at'] && y<=0x0) return this['line']('sys',this['text']('QUESTPANEL_S',0x6)),!0x1;
  if(!this['awardsFit'](x)) return !0x1;
  const C={'i':x['data']['id'],'s':y};
  let D;
  0x2!==x['data']['at'] && (C['n']=z??-0x1);
  try { D=await this['net']['call']('finishQuest',[C]); } catch { return !0x0; }
  return null!==z && this['host']['callGuide']?.(x['data']['id']),
         await this['onFinishQuest'](D), !0x0;
}
```

- `entry` 必须完整（`data.id/data.at/data.name/award` 等）；`y` 是选择/分支参数，官方 UI 传 `qc.selectId ?? -1`；`z` 是交付 NPC。`data.at===2` 且 `y<=0` 本地直接拒、不发包（是否命中取决于具体 qid 的运行期 `entry.data.at`，不能因“旧写法一直用 -1”忽略）。
- 正常返回、网络 catch、服务端 `{flag:false}` 外层都可能是 `true`；**验收看 `onFinishQuest` 抓到 `flag:true` + `book.questLog` 含 `|qid|` + `questList` 移除/`qn` 更新 + 新一次只读确认**。不要用 `if(finish(...))` 当成功。
- `onFinishQuest` 解析回执 `B.flag/B.qid/B.qn/B.info…`；`logFinished(id)` raw 3878917 往字符串追加 `id+'|'`；`book.qn` 只在其存在时更新。注销/关闭对话等后续 UI 行为不改变验收判据。

**`QuestBook` 字段与原型（`quests.js`）**

| 成员 | raw | 签名/作用 | 读/写边界 | 证据 |
|---|---:|---|---|---|
| `questList` | 字段 3876499 | `new Map()`；键数字 qid，值 entry | 读 `.get/.values/.size` 安全；勿 `.set/.clear/.delete` | 【静态】+【实机只读】Map size/键值 |
| `questLog` / `qn` | 字段 3876584 / 3876614 | `questLog` 默认是单个竖线字符作为定界哨兵，`qn` 默认 `0`；接线时来自 `chooseData.cData.questLog`/`chooseData.qn` | 只读；`isFinished(id)` 按竖线包住 id 的 `questLog.includes(竖线+id+竖线)` 查历史已完成，`qn` 只是容量计数 | 【静态】+【实机只读】 |
| `loopList` / `loopTakeTime` / `guide` / `listeners` / `tables` | 3876529 / 3876551 / — | 循环任务字典、Time Map、引导 Map、监听器、取表函数 | 内部状态，只读勿改 | 【静态】+【实机只读】自有键 |
| `onChange(fn)` | 3876759 | 加监听，返回取消函数 | 注册本地监听 | 【静态】+【实机只读】 |
| `changed()` / `notify()` | 3876849 / 3876907 | 遍历 listeners；`notify` 即 `changed` | 只触发通知，不发网络 | 【静态】 |
| `isTake(id)` / `isFinished(id)` | 3876939 / 3876991 | `questList.has(id)` / `questLog.includes('\|'+id+'\|')`（竖线定界） | 纯读 | 【静态】+【实机只读】只读调用 |
| `myLoop(id)` / `isTakeLoop(id)` | 3877059 / 3877162 | 查循环任务记录/是否已接 | 纯读（可被纯逻辑调用） | 【静态】 |
| `canTake(qid,facts)` | 3877371 | 本地条件：未接/未完成→模板存在→等级区间→性别→reqClass→`pre`（物品或前置任务/转身等）；返回布尔 | 纯读、无副作用；**不是**公告板实时候选判定 | 【静态】+【实机只读】只读调用 |
| `add(row, playerId)` | 3878250 | 深拷贝 `row`；`questList.set(row.data.id, entry)`；若 `questKill` 无有效项且有 `require`，为 CREATURE 生成 `{cid:playerId,creatureId:itemId,num}`；`noteGuide;changed` | 写本地簿；由官方 onAddChaQuest/初始化路径调用，不要手改 | 【静态】 |
| `noteGuide(entry)` | 3878681 | 按 `entry.qid??data.id` 更新引导状态 | 本地写 | 【静态】 |
| `remove(qid)` | 3878850 | `questList.delete(qid)` 并 changed | 写本地簿；由回执路径处理，不要手删 | 【静态】 |
| `logFinished(qid)` | 3878917 | 往 `questLog` 追加 qid；空串特殊修正 | 写本地历史；由 `flag:true` 回执调用 | 【静态】 |
| `replace(reply, …)` | 3879047 | `initQuestManager` 回复填充：需要 `reply.q` 且 `tables()` 就绪；先 `questList.clear()`，逐 `Object.values(reply.q)` 经 `tables.chaFullData` 后按 qid `set`；`reply.l` 重建 loop；末尾 changed | 覆盖本地簿；**纯本地但会重置**，只在官方 init 路径；tables 未就绪不生效 | 【静态】 |
| `setKill(qid,creatureId,num)` | 3879536 | 找 `questKill` 中 `Number(creatureId)` 匹配，写 `num`（剩余量），changed 返回 true | 写本地进度；实际 `onUpdateQuestKill` push 走 `creatureKill` 扣减，并非调它；两者都不要脚本手调 | 【静态】 |
| `get count` | 3879769 | 返回 `questList.size` | 纯读 | 【静态】 |

**`QuestTables` 字段与原型（`questTable.js`）**

- 静态构造（raw 3880517 起）：字段 `requireBy,awardBy,preBy,byType,looked,quests,loops,raw`；实机只读这些自有键都存在且 `size=5532`。`looked` 是延迟注入的“已加载数据观察器”，提供 `npc(id)`、`creature(id)`、`template(type,id)` 等取表方法；`QuestNet.tables` 晚注入，`book.replace` 需要它。`byType` 静态按方法 `idsOfType` 的 `.get(type)` 使用应为 Map 类索引（实机只读探针仅序列化显示 `{}`，不能据此断言为空）；请用方法取：实机只读 `idsOfType(9)` 得 **712** 个静态悬赏模板。

| 方法 | raw | 参数/作用 | 读写/风险 | 证据 |
|---|---:|---|---|---|
| `npcRow(id)` | 3881015 | 通过 `looked.npc(id)` 取 NPC 模板行；实机只读 `npcRow(1173)` 返回 id/name/type…/posMapId 等 | 纯读/有缓存 | 【静态】+【实机只读】 |
| `use(looked)` | 3881104 | 注入已加载表观察器 | 改 tables 依赖状态；仅初始化 | 【静态】 |
| `quest(qid)` | 3881133 | 由 `quests.get(qid)` 生成 `entry.data`（数字字段 `f`、文本字段 `k` 还原） | 纯读、返回新对象 | 【静态】 |
| `loop(qid)` / `loopIds()` | 3881864 / 3882130 | 循环任务模板/全部 id | 纯读 | 【静态】 |
| `idsOfType(type)` | 3882175 | `byType.get(type)??[]`；实机只读 type9=712、返回数组（勿改其内容） | 纯读（返回底层数组，复制后使用） | 【静态】+【实机只读】 |
| `pre(qid)` / `requireOf(qid)` / `awardOf(qid)` | 3882229 / 3882276 / 3882333 | 分别返回 `preBy/requireBy/awardBy.get(qid)??[]` | 纯读 | 【静态】 |
| `fullData(qid)` | 3882386 | `j=quest(qid)`，无模板返回 null；返回 `{id:qid,data:j,pre:pre(qid),state:-1}`；按模板 `finishNpc/startNpc` 给 `fName/fMid/sName/sMid`；按 `requireBy` 建 `require`（CREATURE 项加 `creature=looked.creature(itemId)`，ITEM 项加 `name=template(type,itemId)?.name`，PET 加 creature 名）；按 `awardBy` 放 `award` | 纯读、返回新对象；`state:-1` 是模板默认不是角色状态；`id` 是静态模板 qid | 【静态】+【实机只读】只读调用 |
| `chaFullData(serverRow)` | 3883273 | `j=fullData(Number(row.qid))`，无模板 null；`for(Object.keys(row)) j[k]=row[k]` **顶层浅覆盖**；若 `questKill` 为“非数组 object”则 `Object.values` 转数组 | 纯读（新对象），但服务器同名字段可覆盖模板 `require` 等；不要把它当纯静态模板 | 【静态】+【实机只读】 |
| `get size` | 3883506 | `raw.rows.length` | 纯读 | 【静态】+【实机只读】=5532 |

**entry 字段地图（0.17.2 实机只读键 + 静态工厂）**

| 层级/字段 | 含义与注意点 | 证据 |
|---|---|---|
| `id` / `qid` | `id` 是模板 qid（`fullData` 首字段）；`chaFullData(row)` 后顶层通常有服务器 `qid`。官方保守写 `qid ?? data.id`；建议数字归一 `Number(entry.qid ?? entry.data.id)`。**公告板实例行绝不能拿 `data.id` 当实例 qid 或 key** | 【静态】+【实机只读】 |
| `data` | 静态任务模板行，常见 `id,name,startNpc,finishNpc,type,subType,color,at,info,startText,completeText,aScriptText,awardExp,moneyType,moneyNum,rt,rn,lm,minLevel,maxLevel,isRebirth,gender,reqClass,preQuestType`；实机样本悬赏 `data.type=9,subType="9-7",at=1,color=0,startNpc=-1,finishNpc` 常为 295/446 等模板值 | 【静态】+【实机只读】 |
| `state` | **顶层**，模板默认 -1，服务器行覆盖；`ST_QUEST`：101 等级不足/不足、102 可接、103 已接进行中、104 可交。实机只读当时 10 悬赏：1429=104，其余 9 条=103，无 102；这是时点样本非永久表 | 【静态】+【实机只读】 |
| `require` | 数组；每项原始列 `kind,type,itemId,num,q`（`q` 在实读进度行为 1）+显示字段 `creature`/`name`。`kind=QUEST_REQUIRE`：1 物品、2 击杀怪、3 捕捉/宠物；`itemId` 对 kind2 是 creature.id，`num` 是需求数。任一 kind3 或未知/空不满足“纯击杀白名单”；客户端本地资格不保证服务端允许 | 【静态】+【实机只读】 |
| `questKill` | 顶层数组或 `chaFullData` 从服务器 object 转来的 `Object.values`；元素 `{cid,creatureId,num}`，实机读数值多为字符串（用 Number 比较）；`cid`=角色 id，`creatureId` 匹配 `Number`，**`num` 是剩余需求**。`onUpdateQuestKill`/`creatureKill` 减去击杀数、`setKill` 置 num；不要自行写。 | 【静态】+【实机只读】 |
| `award` / `pre` | 奖励数组（quest_award）/前置数组（quest_pre）；本地判断 `awardsFit`/`canTake` 使用；显示名/物品等不要与任务奖励实际发放混淆 | 【静态】 |
| `fName/fMid/sName/sMid` | 模板生成时按 finish/start NPC 查得名称/地图；服务端行可能覆盖/缺失；实机样本顶键含 fName/fMid 等 | 【静态】+【实机只读】 |
| `c` / `data.color` | 公告板实例行颜色/品质通常在顶层 `c`（实机样本 `c="2"`，`boardRows` 用 `entry.c??0`，`callBoardTouch.heldState` 同）；模板 `data.color` 常为 0，不能替代实例 `c`；刷新旗色索引 0..5 又是另一套 | 【静态】+【实机只读】 |
| `takeDate` / `lastTime` | 服务器行的接取/计时字段；`QuestManagerPanel.createTimers` 读 `lastTime`，实机样本顶层有 `takeDate`；显示计时不等于可安全改 | 【静态】+【实机只读】 |
| `data.at` | 奖励类型分支；`finish` 对 at===2 有 `y<=0` 本地守卫；实机样本悬赏 at=1，但不保证每一条/每次更新。`data.type===11` 才走建造任务接取分支 | 【静态】+【实机只读】 |

**任务侧 RPC / 推送速查**

- `call`（有回复）：`initQuestManager`、`getLoopQuestStartTime`、`takeQuest`、`takeBuildQuest`、`finishQuest`、`setNpcState`（内部）、`cancelLoop`、`loopRepaire`、`cancelQuest`。
- `onPush`（服务器推）：`onAddChaQuest`、`onCancelQuest`、`onFinishQuest`、`onFinishGroupLoop`、`onUpdateQuestKill`，以及循环/组队/职业/引导相关 `onTakeLoop/onCancelLoop/onFinishLoop/onGetLoopQuestStartTime/onTakeGroupQuest/onClassQuest/onManuallyShowQuestPanel/reelQuestInfo`（方法体未逐项展开）。
- 任务表就绪顺序：`WorldScreen` 构造 → `wireQuestNet` raw 7568967 注入 text/map/class/npcOnMap、设置 `book.qn/questLog`、`loadQuestTables().then(...)`，再延时约 1 秒 `await quests.init()`；WorldScreen 加载流程另有一处 `quests.init()`（static raw≈7469801）。实机只读确认进入世界后 `tables` 已就绪；脚本读取前仍应检查非空。`init()`/`initCB` 都会发包，不是纯函数。

---

### 2.2 悬赏公告板（CallBoardPanel / callBoard / callBoardTouch）

**入口对象路径 → 实例所在**

```text
公告板是 UI 面板，没有一个可从 Core 直接读的“候选缓存”。
面板实例：panel.s.game.ask(...) → Core.ask(method,args) → Core.net.call
实际调用时等价入口：a.game.ask('initCB',[])；g.ask('takeCBQuest',[key])；不是 QuestNet 方法。
回执只在 panel.quests (Map)；g.quests.book 里只有已接/可交流程任务，不能等它出现未接公告板候选。
```

- 模块 `CallBoardPanel.js` raw `[745897,747963)`，`CallBoardPanel` 类约 raw 746379。实机只读看到原型/源码：`constructor,say,initView,onInitCB,updateView,viewClear,refresh,takeQuest`（`say/updateView/viewClear` 部分方法为内部 UI；原模块还有一个 `refresh`/`takeQuest` 注册在首显/触摸事件上不是独立 RPC）。本批只读没有打开公告板、没有调用 `initCB`；**候选 Map 的真实内容本批未观测**。

| 面板方法 | raw（定义/关键片段） | 作用与参数 | 读/写风险 | 证据 |
|---|---:|---|---|---|
| `initView()` | 定义≈746940；`ask('initCB',[])` 片段≈746955 | `g.ask('initCB',[])` → `.then(q=>this.onInitCB(q))` | 发请求拉候选；`initCB` 客户端无参、源码不检查耗旗；**不是纯本地读**，有网络频率成本，需官方入口/策略确认 | 【静态】+【实机只读】源码 |
| `onInitCB(q)` | 747008 | `answerPlan(q, row=> g.quests.tables ? g.quests.tables.chaFullData(row) : null)`；若 `kind:'note'` → `say(index,num)`；若 `'list'` → `this.quests=v.quests; updateView()` | 只把回执变成 Map/更新 UI，不发包；tables 未就绪时行变 null 不入选 | 【静态】+【实机只读】 |
| `updateView()` / `viewClear()` | ≈747278 / ≈747359 | `touch.setRows(boardRows(this.quests))` / 清空触摸行 | 本地 UI；不写 book | 【静态】 |
| `refresh(k)` | 747420 | `v=g; w=refreshPlan(k, item=>g.itemNum(TBL_ITEM_TEMPLATE,item)>=1)`；`'note'`→say；`'call'`→`g.ask('initCBByItem',w.args).then(onInitCB)` | **可能耗悬赏令旗/券的刷新**；默认不要自动调，不是查候选的只读入口 | 【静态】+【实机只读】源码 |
| `takeQuest(q)` | 747626 | `v=takePlan(g.quests.book.qn,q.key)`；note→say；否则 `touch.setTakeBusy(true)`，`g.ask('takeCBQuest',v.args).then(w=> afterTake(this.quests,w)?updateView():setTakeBusy(false))` | 正式接取写操作；`args=[key]`；本地只检查 qn 上限，扣旗/券由服务器决定 | 【静态】+【实机只读】源码；未实机调用 |
| `say(index,num?)` | ≈746782 | 本地化 `CALLBOARDPANEL_S` 提示，替换 `{num}` 等参数；`systemText` 显示 | 本地提示 | 【静态】 |

**`callBoard.js` 纯函数与常量（raw 744495–745897）**

| 成员 | raw | 参数/返回值（按还原源码） | 读/写/风险 | 证据 |
|---|---:|---|---|---|
| `answerPlan(k,l)` | 744862 | `k` 是服务器回执。`!k`→`{kind:'none'}`；若 `k.f && k.data`：遍历 `Object.entries(k.data)`，跳过假值，`s=l(row)`（即 `tables.chaFullData(row)` 或 null），仅 `s` 存在时 `Map.set(key,s)`；返回 `{kind:'list',refreshNum:Number(k.n),quests:Map}`；否则 `k.t===1`→`{kind:'note',index:0,num:1000}`；`k.t===2`→`{kind:'note',index:2}`；其余 `none` | 纯转换、不发包；不改变 row；不是候选来源 | 【静态】+【实机只读】导出 |
| `boardRows(map)` | 745228 | `[...map].map(([key,entry])=>({key,text:entry.data.name,color:color(entry.c??0),quest:entry}))` | 纯展示；返回新数组；`key` 是字符串服务器 key | 【静态】+【实机只读】 |
| `canShowTake(entry)` | 745820 | `Number(entry.state)===ST_QUEST.CAN_TAKE`（102） | 纯读状态；不判 kind/奖励/次数 | 【静态】+【实机只读】 |
| `refreshPlan(k,l)` | 745362 | `k` 为旗色索引；`k<0 \|\| k>5`→`{kind:'none'}`；`l(g[k])` 为真→`{kind:'call',args:[k]}`；否则 `{kind:'note',index:j[k]}`；`g=ITEM_CALLBOARD`，`j=NO_FLAG_NOTE` | 纯规划；`'call'` 的 args 是颜色序号不是 qid/key | 【静态】+【实机只读】导出 |
| `takePlan(k,l)` | 745492 | `k` 是 `book.qn`，`l` 是 `q.key`；`k>=1000`→`{kind:'note',index:3}`；否则 `{kind:'call',args:[l]}` | 纯规划；只做客户端次数上限提示，不保证服务器资源 | 【静态】+【实机只读】导出 |
| `afterTake(k,l)` | 744784 | `return !(!l \|\| !l.f) && k.delete(String(l.i))`；`k`=panel.quests Map，`l`=takeCBQuest 回执。只有 `flag l.f` 真才删 `String(l.i)` key，返回是否删除 | 纯本地 Map 变更（改 panel 候选，不改 book/task）；不要当入账确认 | 【静态】+【实机只读】导出 |
| `ITEM_CALLBOARD` | 745650 | `[0x2db,0x532,0x533,0x534,0x535,0x537]` = `[731,1330,1331,1332,1333,1335]`（6 个悬赏令旗/刷新道具 id；项目笔记称东玄令旗 6 色） | 只是常量和背包查询；不要使用它们 | 【静态】+【实机只读】常量 |
| `MAX_CALLBOARD_QUEST_NUM` | 745710 | `0x3e8=1000`；`answerPlan` 的 `t===1` note.num 和 `takePlan` 上限共用 | 常量；与 `MAX_QUEST_NUM=25` 不同 | 【静态】+【实机只读】 |
| `NO_FLAG_NOTE` | ≈745747 | `{0:20,1:4,2:18,3:19,4:22,5:21}`（实机只读同十进制）；是本地化提示索引表 | 常量；不是状态码枚举 | 【静态】+【实机只读】 |

- **回执形状与使用**：服务器 `initCB` 回执形如 `{f:<bool>, data:{<key>:<row>,…}, n:<number>, t:<number>}`。只有 `answerPlan` 返回 `kind:'list'` 才是候选；`t=1` 是次数提示（note index0,num1000），`t=2` 是无候选提示（note index2），不能把 `{t:1}` 当列表。`refreshNum` 只是 `n` 数字显示，不能据此绕过换旗。
- **接取回执**：`takeCBQuest` 官方面板传 `[q.key]`（`takePlan(qn,q.key)` → `args:[key]`）。回执形如 `{f:<bool>,i:<key>,info?:string,…}`；`afterTake(panel.quests,w)` 仅在 `w.f` 且 key 存在时删除候选，决定 UI 重绘或清 busy。**`afterTake` 不写 `QuestBook`**；新接悬赏入账由服务器 push `onAddChaQuest`（或后续官方 `init`）完成。实机只读验收思路：合法接取后 `game.quests.book.questList.get(qid).state===103` 且 qn 更新；本批没有新接取回执。
- **可接判定**：`canShowTake` 只用 `state===102`；要保守检查已接/已交还要结合 `book.isTake(qid)/isFinished(qid)`。`entry.state` 来自服务器行；`entry.data.type=9`/`entry.data.at`、`entry.require` 逐项 kind、`entry.c` 颜色、`entry.data.finishNpc` 等是客户端本地可复核项（见 §2.1 entry 字段）。本地 `QuestNet.canTake/book.canTake` 面向静态模板/任务簿，不查公告板本次刷出的行；本地实算“静态可接”不等于服务器板面候选。实机只读 19:47 样本：静态 type9 712 条、本地 `canTake=true` 34（26 纯击杀 kind2 + 3 纯物品 kind1 + 5 纯 kind3；后五按项目规则排除，kind3 混合为 0），book 中无 state102；候选必须请求 `initCB` 才拿得到，不能伪造。
- **颜色/次数**：令旗颜色索引 0..5 是刷新道具数组下标，不是 `entry.c` 品质数；`ITEM_CALLBOARD` 六色旗用于 `initCBByItem([k])`，不要混用。客户端 `takeCBQuest` 只检查 `qn>=1000` 的 UI 上限；是否扣令旗、券、金币由服务端决定，静态不能保证“take 不耗”。

**相关模块/边界（避免找错入口）**

- `callBoardTouch.js` raw `[747963,752716)`：`heldState/requireRows/reqSummary/gradeOf/flagLayout/flagState/flagType/flagTileHeight/rowY` 等纯布局/显示；`requireRows` 把 `kind` 分 `kill/collect/catch`，不产候选、不发包。运行期只读导出名单确认存在大量此类函数；未逐函数列 raw。
- `TouchCallBoard.js` raw `[5060128,5079685)`：触摸层 `take()` 取当前 `picked` 行且 `!takeBusy` 后转 `handler.take(picked)`；`refresh()` 在 `pickedFlag>=0` 且距上次 `lockedUntil` 1 秒后转 `handler.refresh(pickedFlag)`。只做 UI 转交。
- `questManager.js`（raw 3831854 起）导出纯函数 `canTakeTree,heldTree,loopInfo,loopRows,rowColor,questCount,canFinishRemotely` 等和 `CAN_TAKE_TYPES=[1,2,4,10]`；`canTakeTree` 只是静态表+`fullData`，`heldTree` 只分组当前 book；`canFinishRemotely(state104&&finishNpc<=0)` 不产公告板。`QuestManagerPanel` 在另一模块，UI `finish()` raw 调用点 3845686 调的是 `game.quests.finish(...)`，不是 `QuestNet` 本身。
- `funcdelay.gen.js`（raw 1837181 起）中列有 `initCB/initCBByItem/takeCBQuest/takeQuest/initQuestManager/finishQuest` 等延迟配置字符串；**那是 CD 配置表，不是函数定义/调用入口**。`RPC_DELAY` 里没有 `initCB/takeCBQuest`（见 §2.7），不要根据同名混淆。

---

### 2.3 自动战斗与战斗（Core.auto / AutoState / battle / encounter）

**入口对象路径 → 实例所在**

```text
a = ScreenManager.current (WorldScreen, name==='world')
a.game(Core).auto = g.auto = AutoState 实例          [Core raw 1004114 new bl(); bl=AutoState]
a.battle = BattleHost 实例                           [WorldScreen buildBattle raw 7464511, fm=BattleHost; raw 7428943赋值]
a.battle.w.auto.state === g.auto                     [实机只读 true；同一状态对象]
a.battle.stage = getter 返回 a.battle.view           [BHost raw 554212；战斗未激活时可 null]
a.battle.stage.round = BattleRound（战斗激活时）    [BattleStage.attachRound raw 647673 new BattleRound]
a.encounter = Encounter 实例                         [WorldScreen raw 7430027 buildEncounter]
a.creatures / a.battle.w.store = 美术/模型缓存        不是 monsters 列表
```

#### 2.3.1 `AutoState`（`battleAuto.js` raw [515299,521016)）

- 实机只读（两次，角色 Lv74，map31，非战斗）：`g.auto` 自有键 `auto,shown,defendPlayer,defendPet,played,listeners`；值 `auto=false,shown=false,defendPlayer=false,defendPet=false,played=0`；listeners 为 Set，观察时 size 2（随窗口创建/销毁可变化，非固定合约）。`Object.getOwnPropertyNames(proto)` 与源码一致；`startAuto/stopAuto` `toString()` 与静态逐字一致。**这些只是只读观察；本表不声称调用过任何 AutoState 写方法。**

| 原型成员 | raw（方法名） | 源码行为 / 参数 | 读/写 / 风险事实 | 证据 |
|---|---:|---|---|---|
| `constructor` / 字段 | 类 raw 518121；构造器 raw≈518145 | 初始化 `auto=false,shown=false,defendPlayer=false,defendPet=false,played=0,listeners=new Set()` | 本地状态；UI 可能注册监听 | 【静态】+【实机只读】 |
| `onChange(V)` | 518301 | `listeners.add(V)`；返回取消订阅函数（仅 delete），不会立即调用 V | 本地订阅；注册回调可能影响 UI；不要拿它当战斗入口 | 【静态】+【实机只读】 |
| `emit()` | 518388 | `for(const V of [...listeners]) V()` 同步通知无参监听器；自身无 net/try | 会触发已注册 UI 刷新；若监听器抛错会冒泡（源码 emit 无 catch） | 【静态】+【实机只读】 |
| `kept()` | 518441 | 返回 `{auto,defendPlayer,defendPet,played}`，**不含 shown** | 纯本地读；只用于换线内存快照，不写存档/服务器 | 【静态】+【实机只读】 |
| `restore(V)` | 518571 | 回写 `auto/defendPlayer/defendPet`；`played=V.auto?V.played:0`；`shown=false`；emit。无参数校验 | **写本地状态**；V 缺键会 TypeError/undefined；仅 Flow 新世界在传入旧快照时调；不是从磁盘恢复，也不是官方无参开战入口 | 【静态】 |
| `startAuto()` | 518757 | 无参：`shown=true; auto=true; played=0; emit()`；返回 `undefined`（无 `return`/Promise） | **写本地状态开关**；函数体不访问 net/item/money/alert/ui，不消耗、不发包、不弹确认；会清零已有 `played`（建议仅非战斗空闲时首次 ON）；不清 `defend*`/`game.ui`；不自动寻路、不自动遇敌、不点怪 | 【静态】+【实机只读】`toString()`；**实际调用无回执【待核】** |
| `stopAuto()` | 518845 | `auto=false; shown=false; played=0; emit()` | **写本地状态：关闭自动并清零计数**，不只是隐藏；不要与 `hidePanel` 混用，脚本不应误调用 | 【静态】+【实机只读】`toString()` |
| `hidePanel()` | 518932 | `shown && (shown=false, emit())` | 只隐藏面板；不改 `auto/played/defend*`；官方底栏按钮开启后立即调它 | 【静态】+【实机只读】 |
| `startedFight(V)` | 519000 | `shown = auto && !V; emit()`；V=false 正式开战 | 只改 shown；不自动把 auto 置 true，不累加 played | 【静态】；由 BattleHost 内部生命周期触发 |
| `endedFight()` | 519067 | `shown && (shown=false, emit())`；只清 shown，**不动 auto/played** | 战斗自然结束/清理时触发；不是关闭自动总开关 | 【静态】 |
| `spendRound()` | 519136 | `played++; emit()` | 计数并通知 UI；`playerRoundStart` 在 auto=true 时调用 | 【静态】+【实机只读】初始 0 |

- **谁调用开关**：`UserBarCanvas.js` raw `[6968628,6982679)` 的 `autoBattleChange()` raw 6973567/6973640 附近：`af.auto ? af.stopAuto() : (af.startAuto(), af.hidePanel())`。`AutoBattleCanvas.js` raw `[385963,386915)` 的 `stop` 回调约 raw 386410 调 `g.game.auto.stopAuto()`；`onHidden`→`hidePanel()`，`onChange`→`refresh()` 读 `played`。`WorldScreen.buildBattle` 传 `'auto': {state:g.auto, setting:f=>Number(g.game.ui[f]), self:()=>({currentHp,finalHp,currentMp,finalMp})}`（静态 raw≈7465111/7466xx，见 auto 笔记）。`Flow.openWorld` 新建世界默认 `auto=false`；只有传旧 `kept()` 快照才 `restore`。换线/重登后应重新只读核状态，不假定跨世界保留。
- **自动决策纯函数（逻辑导出，不等于无副作用）**：`playerRoundStart(V)` raw≈517884：`if(V.auto) return V.spendRound(),'auto'; return 'ask';`；`pressAuto(V)` raw≈517974：`V.startAuto(), V.spendRound();`，会把 `played` 变 1 并再次 emit，且 V 必须是 AutoState 一类对象；不要用它代替无参 `g.auto.startAuto()`。`petAuto(V)` raw≈515586、`playerAuto(V)` raw≈516713 读取 env 的 `setting('bs1'…'bs10','p*','bt*')`、`self/pet/units` 等，返回 `{cmd:{tid,action,id,level},notes}`；无宠物等返回 `ACTION.auto`(-110) 指令。按既有设置可能选技能（耗 MP）或道具（耗背包）、防御等；这些是开启后内置自动逻辑的实际行为，和 `startAuto` 本身无消耗不同。脚本不改 `game.ui`，不另调 `pressAuto` 叠加。
- **只读判别**：`auto===true` 才是内置自动开关已 ON；`shown` 只是面板显示；`played` 只是本场累计；`autoKnown===false`/字段缺失是未知，不当 false 去写。开关无返回值，只能重读 `g.auto.auto===true` 验证（实际调用验收仍待日志）。
- **自动遇敌与挂机是其他系统**：`Encounter.onWalking/onFrame` 由 WorldScreen 每步/tick 原生触发上报（见下），服务器/已生效 buff 决定遇怪；`g.auto` 不读 buff、不吃卷轴、不调 `move/clicker/net`。`autoTask.js`/`AutoTaskPanel`（模块 raw≈406966 起）、`autoExp.js` raw≈390030 起是独立付费/领取/挂机类功能，不是 `g.auto`；`Player.taskSweep` 是服务端任务扫荡状态。`battleBuff.js` 只是战斗内状态；都不可混同为自动战斗状态机。

#### 2.3.2 `battleCommand.js` 与 `BattleRound`（指令只在静态证据内）

- **`battleCommand.js`** raw `[524116,526980)`：
  - `ACTION` raw 524665：`{attack:-10,defence:-20,escape:-30,timeout:-40,skill:-50,item:-60,catch:-70,position:-80,return:-90,pet:-100,auto:-110}`（原文十六进制负值）；`SEND_DELAY=0xfa0=4000ms` raw 524840；`TIME_MAX=0x19=25` raw 524864；同模块 `attackValid/behindSomeOne/vNeighborBid` 做位置/前排可见性校验。
  - `Commander` raw 525045：构造 `cmds=[],last=null,sending=false,newRoundAt=undefined,queue=null,env`。`battleCmd(x,y,z=-1,A=-1)` raw 525582：若 `last && y===ACTION.auto` 等直接重用/转发；通常 `cmds.push({tid:x,action:y,id:z,level:A})`，达到规则（≥2 或环境需要）发送；`sendCmds()` raw≈526305 按 `newRoundAt` 与 `SEND_DELAY` 等 `env.later(...)` 节流；`sendNow()` raw≈526538 `last=cmds; env.send(cmds); cmds=[]`。`round.env.send` raw 577750 → `net.notify('battleUpdateCmd',[cmds])`。这是 notify 单向通知，不是 `net.call` Promise；官方自动/手动指令都汇到此处。
- **`BattleRound.js`** raw `[573603,607335)`，类定义约 raw 575498；`BattleStage.attachRound` raw 647673 创建它。静态字段/方法（不据此直接调用）：

| 成员 | raw | 作用 / 条件 | 读/写风险 | 证据 |
|---|---:|---|---|---|
| `units()` | 581001 | `[...this.d.stage.units.values()]` 返回视图单位数组 | 只读；仅战斗激活时可用 `round` | 【静态】 |
| `selfUnit()` / `ownPet()` / `unitAt(x,y)` | 581065 / 581189 / 599321 | 从 units 找自己/宠物/坐标单位（`selfUnit` 比 unit.type+id=selfId）；`unitAt` 命中视图 | 只读视图；类型/结构未在运行态核对 | 【静态】 |
| `attackOk(target,self)` / `valid(target)` | 601373 / 600864 | `attackOk` 组装 `{battleId,dead,visible,left:isGuestSide(...)}` 用 `attackValid` 检查存活/可见/对侧/前后排；`valid` 按 cmdState 分流（attack/skill/item/catch…） | 纯校验；不是发指令 | 【静态】 |
| `pressUnit(target)` | 605355 | 仅 `cmdMode===true` 内部分支：`cmdState==='catch'`→catch 校验后发 `ACTION.catch`；`'skill'`→`skills.press(target)`；`'attack'` 且 `valid(target)`→`commander.battleCmd(target.battleId,ACTION.attack,0)`；`'item'` 等另有分支 | **不是只读/通用选择器**：不同 cmdState 会发不同指令/耗技能道具；自动 `g.auto.auto===true` 时内置逻辑会自行选敌，不应叠发；手动普攻仅在非自动、正常战斗非观战/回放/镜像、`cmdMode===true`、`cmdState==='attack'`、`round.valid(target)` 为真时同源；**全部静态，0.17.2 未进入战斗实测** | 【静态】 |
| `startNewRound()` | 582988 | 回合开始；若 `this.d.auto` 且 `playerRoundStart(state)==='auto'` 则走 `autoPlayer()`；否则展示手动按钮/重置 cmdState 等（raw 5836xx 附近） | 内部生命周期写；不要手动推进回合 | 【静态】 |
| `autoRest()` | 589132 | 静态实现为 `mkQueue` 镜像/回放自动决策环境（旧笔记原文：仅 mkQueue 分支；普通自动由 startNewRound→autoPlayer/Pet） | 内部；不要调用 | 【静态】 |
| `autoEnv(id)` | 594426 | 组装自动函数需要的 setting/self/pet/units/skill/defendPlayer/defendPet 等 env | 只读环境构造，但主要为内部；函数本身不发送 | 【静态】 |
| `sendAuto(result)` | 595533 | 遍历 `result.notes` 显示 midNote，然后 `commander.battleCmd(tid,action,id,level)` | 发真实战斗指令的桥；不要手动调 | 【静态】 |
| `autoPlayer()` / `autoPet()` | 595812 / 595935 | 检查 `d.auto && 单位存在`，调用 `playerAuto/petAuto(autoEnv(...))` 再 `sendAuto`；`autoPet` 另检查 petAlive 等 | 内部自动出手，可能按设置用技能/道具；不在外部叠加 | 【静态】 |
| `playerButton(name)` / `petButton(name)` | 593273 / 596093 | 处理底部自动/手动按钮名；`btnAuto` 附近会调 `pressAuto(state)` 再 autoRest/autoPlayer/Pet（`petAuto` 依赖 mk） | 写状态/快捷自动；不要人工调用替代开关；`pressAuto` 不是无副作用 | 【静态】 |
| `openItems()` / `useItemByTemplate()` / `timeOut()` / `catchSelect()` 等 | — / — / 592948 / — | 物品面板、按模板吃道具、超时自动 `battleCmd(-1,ACTION.timeout)`、捕捉等官方 UI 入口 | 写/耗资源/退出战斗/捕捉；非只读，不列作可用入口 | 【静态】 |

#### 2.3.3 `BattleHost.js` / `BattleStage.js` / `BattleSkills.js`（宿主、阶段、技能）

- **`BattleHost`** raw `[552770,561674)`：实机只读自有键 `view,shot,token,fighting,watching,replaying,waiting,lists,nid,result,relive,w`。在 map31 非战斗时 `fighting=false,watching=false,replaying=false,waiting=[](size0),lists=0,nid=0,token=0,view=null,shot=null,result={expBattle,rep}…`。原型完整名单见模块总表；本批未调用任何方法。

| 成员 | raw | 作用 | 读/写风险 | 证据 |
|---|---:|---|---|---|
| `get active` / `get stage` / `get watch` / `get replay` | 554171 / 554212 / 554248 / 554288 | 返回 `fighting/view/watching/replaying`；`active` 是战斗进行标志不是服务器状态 | 纯读；`stage` 可 null | 【静态】+【实机只读】 |
| `async start(F,G='fight')` | 554330 | 从快照创建/启动战斗舞台；`fighting=true`；按 G `'fight'/'watch'/'replay'`；读取快照/资源/`BattleStage`；调用 `auto.state.startedFight(false)`（只影响 shown）；`w.auto` 加 `skill` 访问器传 round | 官方生命周期/战斗视图写入口；通常由服务器 `onBattleStart` push 触发，不能靠它“发起遇到怪物的 PV‌E战斗” | 【静态】 |
| `finish/starReport/starEnd/endBattleStart/leaveStage/dropView/clear/dispose/watchEnd/quitWatch/checkEscape` | 558735 / 558935 / 559061 /559279 /559822 /560082 /560210 /561069 /559728 /559613 /557666 | 结算、报告、清理、退出观战/回放等；`clear` 最终把 fighting/watching/replaying 置 false、清 waiting，触发 `auto.state.endedFight()`（只清 shown）等；`clear` 的调用点 raw 557786 在 checkEscape/notify 路径，真正定义 raw 560210 | 生命周期写；不要为重置自动/脱战调用 `clear/dispose`；`quitWatch` notify 非普通战斗入口 | 【静态】 |
| `cmdReady/openItems/useItemByTemplate/unit` | 561113 起 / 561246 / 561383 / 561517 | 把命令就绪/打开物品/用物品/取单位转发给 `view.round` | 前两者 UI/道具可达消耗；`unit` 只读转发；`useItemByTemplate` 不要调用 | 【静态】 |
| `playWaiting/playList/petHint/catchFailed/onUpp/unitChanged` 等 | — | 播放队列、提示、结算变化/单位变化处理 | 内部事件回调 | 【静态】+原型名【实机只读】 |

- **`BattleStage.js`** raw `[640321,659083)`：`attachRound` raw 647673：`this['round'] = new ay({...aJ,'stage':this,'ui':...,'size':...})`。`ay=BattleRound`，`aJ` 由 BattleHost 组装（hud、net、selfId、confirm、items、auto、skills、roundSeq、serverNow 等）。`WorldScreen.battle.stage.round` 只在真实战斗时有效；Read-only snapshot had `a.battle.view=null` and `stage=null`，本表没有拿到 round 实例。
- **`BattleSkills.js`** raw `[632282,640321)`：`valid` raw 638765、`press` raw 639744、`reset` raw 639882（近似）；`press(target)` 需 `picked` 技能、校验后调用 `r.cmd(target.battleId,skill.row.id,skill.level)`，而 `r.cmd` 由 BattleRound raw 579584 传入转发到 `commander.battleCmd(...ACTION.skill...)`；可能耗 MP/道具，本表只索引不调用。
- **开战入口边界**：WorldScreen 静态 raw≈7514542 注册 `net.onPush('onBattleStart', fH=>this.battle.start(fH[0]))`（调用 raw≈7514585）；`enterBattle(data)` raw 7477985 置 `this.inBattle=true`、`move.fightStarts`、`clicker.clearTarget` 等并通知 UI；离开 `leaveBattle` raw 7482501 置 false。**没有独立的客户端“开战函数”可直接创建怪物战**；正常主动开打是 `clicker.click(liveNpc)` → `clickNpc/clickBoss` notify，之后等服务器 push/状态。实机只读确认 WorldScreen 原型无 `startBattle/attackNpc/clickNpc/clickMonster/npcClick/doClick` 这些名字（存在的是 `enterBattle` 等内部生命周期方法）；不要臆造。
- **进度与结束**：`onUpdateQuestKill` push → `creatureKill` 把 `questKill[].num` 减击杀数（remaining 语义），不直接改 `entry.state`。战斗是否结束看 `a.inBattle===false` 与 `a.battle.active===false` 等只读状态；state 103→104 的实际推送路径本批未逐条验证，需以服务器刷新后的任务簿为准。旧版 0.16.7 的 `auto=true/played` 实机统计只是历史参考。

#### 2.3.4 `Encounter`（`encounter.js` raw [1422039,1423187)）

- 实机只读 `a.encounter` 自有键：`lastX=0,lastY=0,safeMids=[],lastStillTime=0,env={mapSafe,airSafe,onGround,mapId,send,sendStill}`（env 全是函数）。当时非战斗，未直接调用这些方法。

| 成员 | raw | 行为/参数 | 读/写或风险 | 证据 |
|---|---:|---|---|---|
| 常量 `CHECK_DIS` / `CHECK_DELAY` | 1422294 / 1422316 | `100`（像素/距离阈值）/`1000`（ms） | 常量 | 【静态】 |
| `setSafeMids(arr)` | 1422479 | 把 env.push 的 `onUpdateSafeBattleMid` 值转 Number/filter/isFinite 后存 `safeMids` | 写本地列表；由服务器 push 触发 | 【静态】 |
| `needToCheckBattle()` | 1422569 | `safeMids.includes(env.mapId())`；函数名易误解：返回“该地图是否被列入额外需检测列表”，不返回是否在战斗 | 纯读 | 【静态】 |
| `onWalking(x,y)` | 1422654 | 不满足 `mapSafe && !needToCheckBattle` 抑制、与 `(lastX,lastY)` 距离 ≥100（`!(hypot<d)`）、且不是 `!onGround && airSafe` 时调用 `env.send(x,y)`；否则 false | 使原生遇怪上报；不是让脚本调的自定义入口；WorldScreen 走步后自动调用（静态 raw≈7511175） | 【静态】+【实机只读】字段/未触发 |
| `onFrame(now)` | 1422878 | 距 `lastStillTime` < `2.2*1000=2200ms` 返回 false；非安全/需检测且非空中保护时 `env.sendStill()`，`lastStillTime=now` 返回 true | 每帧原生自动上报；非纯查询；不要手动调用/绕 gate 发 `cbom/cb` | 【静态】+【实机只读】字段 |
| `reset(x,y)` | 1423112 | 设 `lastX=x,lastY=y` | 本地写；enterBattle 生命周期调用 raw≈7478182 | 【静态】 |

- 静态 `WorldScreen.buildEncounter`（raw≈7477414）env：`mapSafe=()=>map.safeFlag>0`，`airSafe=()=>airSafe===1`，`onGround=()=>flight.playerState===OnGround`，`mapId=()=>this.mapId`；`send(x,y)` 走 `gate.allow('cbom') && net.notify('cbom',[x,y])`；`sendStill()` 走 `net.notify('cb',[])`（无 Promise；原笔记为静态）。WorldScreen tick raw≈7513292 `this.inBattle || encounter.onFrame(Date.now())`；走步 raw≈7511175 `this.inBattle || encounter.onWalking(walker.x,walker.y)`。实机静态库 map28 `airSafe=1,safeFlag=0`；map10/31 `safeFlag=1`。这些触发不是 `g.auto`；服务器 buff/卷轴（如 BUFF102751/BUFFENEMY 等）由另一系统，本地未枚举角色当前 buff 键，不臆测。
- `rpcGate.js` 表只有 `'cbom':0x3e8` 而没有 `'cb'`，所以前者有 1000ms 门控，后者在 `allow('cb')` 无本地时间窗配置（是否另有 CD 由别的表/服务器处理，未核）。`Encounter` 的 `onFrame` 存在且静态可读；旧笔记没有列它到原型表只是漏列。

#### 2.3.5 `CreatureStore.js`（不是怪表）

- 模块 raw `[1046769,1052983)`；`CreatureStore` raw≈1050973；`LoadedModel` raw≈1050713；`CREATURE_ART_REV=9` raw≈1048036。WorldScreen raw 7402846 `this.creatures = new cx(base+…,true,rev)`，`cx=CreatureStore` 别名静态；实机 `a.creatures` 自有 `cache`/`newIndex` Map、`base`(资源基址字符串)、`indexed=true`、`rev=9`，只读时 `cache.size=36`（当时模型缓存数量，不是怪数）。`a.battle.w.store` 实机同名资源缓存（模型/纹理缓存）；`LoadedModel`/缓存/加载/释放纹理之类方法，不含任务怪HP/坐标。`WorldScreen.spawnNpc` raw≈7542390只用它画模型；实体数据来自 `NpcStore`。**找怪不要查 `a.creatures`，也不要把它当 CreatureTable 数据表；怪物模板行从静态 SQLite `creature`/`map_creature` 与运行的 `NpcStore/战斗推送` 来。**

---

### 2.4 传送（MapTransport / LinkEvents / UseItemHost / Core.useTransport）

**入口对象路径 → 实例所在**

```text
Core 层：g.useTransport(mapId, flag)          [Core.js raw 1025155]
   → g.gate.allow('useTransport') → g.net.notify('useTransport',[mapId,flag])   // notify，非 call，无返回回执
UI links：a.links (实机只读键 stamps,medals,transport,playerMenu,linkColors,titles,env)
   a.links.transport = {alert, env}            [实机只读形状，身份与 mapTrans.js MapTransport 的同一性待核]
   a.links.transport.env = {text,itemNum,confirm,info,useTransport,useItemGold,useGuildTransport,
                            goldLocked,busy,closeTips,leadsTeam,choice,useTransportGroup}
   LinkEventUtil.js 的 LinkEvents 绑定 'transport'（raw≈2399409）：env.useTransport 委托给 Core.useTransport
道具使用宿主 UseItemHost：case 'map' → 组队 send('useTransportGroup',[id]) / 否则 useTransport(id,true)
```

**`mapTrans.js` raw [2694805,2697297)：导出常量（静态原文）**

| 导出 | raw（符号） | 值 | 说明 |
|---|---:|---|---|
| `ITEM_TRANSPORT` | 2695150 | `0x40c` = 1036 | 普通传送道具 id；`single` 分支可能扣此道具；`withGold` 也把它作为 `useItemGold(d,q)` 的 d |
| `ITEM_TRANSPORT_SENIOR` | 2695178 | `0xb83` = 2947 | 高级传送道具；确认后可 `go2(q,true)`；`groupWithGold` 用 `f` |
| `TIMED_PASSES` | 2695213 | `[0x5eb,0xb82,0x553,0xb84,0xb85,0xb86,0xe8a,0x134e,0x134d]` = `[1515,2946,1363,2948,2949,2950,3722,4942,4941]` | 定时/逍遥游类免费分支数组；`single` 命中任一道具 `itemNum>0` 时直接 `go2(q,false)`。实机只读某时点 `env.itemNum(1363)=1`，`itemNum(1036)=0` |
| `SENIOR_PASSES` | 2695291 | `[2947,2948,2949,2950,3722,4942,4941]`（`f,0xb84,0xb85,0xb86,0xe8a,0x134e,0x134d`） | 高级/组队可用集合；具体业务使用于 `transGroup` 分支 |
| `MAP_GUILD_ID` | 2695354 | `0x31` = 49 | 公会地图特殊分支 |
| `ITEM_GUILD_TRANSPORT` | 2695379 | `0x7f4` = 2036 | 公会传送道具；`go(49)` 检查 `env.itemNum(m)>0` 才 `toGuildMap()`，否则 info |
| `INST_MAP_ID` | 2695413 | `0x1e847f` = 1999999 | `inInstance(q,v,w)=q.copyFlag===3 \|\| (v>0x1e847f && w!==0x31)`（raw 2694998 附近导出）；判断副本/特殊实例阈值 |

**`MapTransport` 原型（raw 为定义处；同名括号内是行为）**

| 方法 | raw | 源码行为 / 参数 | 读/写或风险 | 证据 |
|---|---:|---|---|---|
| `toMap(q,v)` | 2695513 | 若 `!v` 直接 `go(q)`；否则先 `env.confirm(text('LINKEVENTUTIL_S',2),()=>go(q))` | UI/确认包装；可能触发传送 | 【静态】 |
| `go(q)` | 2695641 | `q!==MAP_GUILD_ID`→`mapTrans(q)`；若 q=49：有公会传送道具→`toGuildMap`，否则 info | 分支入口；公会图/组队另行 | 【静态】 |
| `toGuildMap()` | 2695792 | `env.confirm(text('WORLDMAPICON_S',7),()=>env.useGuildTransport())` | 公会付费/道具确认；不要调 | 【静态】 |
| `mapTrans(q)` | 2695915 | 仅 `q>0`；`env.leadsTeam()` 则 `transGroup(q)`，否则 `single(q)` | 选择组队/单人选路；不是直接发包 | 【静态】 |
| `transGroup(q)` | 2696020 | `env.choice(...,[选项…], cb)`；选 0→`single(q)`；选 1 时若有 `SENIOR_PASSES` 道具→`env.useTransportGroup(q); closeTips()`，否则 confirm→`groupWithGold(q)` | 组队传送写操作/付费分支；不要调用 | 【静态】 |
| `groupWithGold(q)` | 2696407 | 若 `goldLocked()` 为真则 info 返回；否则当 `busy()` 为 false 时调用 `env.useItemGold(f,q)` 并 `closeTips()`（`f=SENIOR=2947` 高级道具/金币付费分支） | 付费/消耗分支；禁止当免费传送 | 【静态】 |
| **`single(q)`** | **2696567** | 先关旧 `alert`；`if(TIMED_PASSES.some(x=>env.itemNum(x)>0)) return go2(q,false)`；否则 `itemNum(ITEM_TRANSPORT=1036)>0`→`confirm(()=>go2(q,true))`；否则 `itemNum(ITEM_TRANSPORT_SENIOR=2947)>0`→`confirm(()=>go2(q,true),true)`；三者都无→`confirm(()=>withGold(q))` | **分支事实与旧笔记相反点**：免费定时→**false**；普通/高级道具→**true**；落到 `withGold` 为付费确认 | 【静态】原文 raw 2696682 断言 |
| `go2(q,v)` | 2697041 | `this.env.useTransport(q,v); this.env.closeTips();`；无额外结果返回值 | 向 env 传原样 flag；客户端不保证到达/扣费结果 | 【静态】 |
| `withGold(q)` | 2697115（定义） | `goldLocked()` info；`busy() \|\| env.useItemGold(d,q)`（d=ITEM_TRANSPORT=1036）；`closeTips()` | **付费/金币或券分支，禁止调用** | 【静态】 |

- **原始字符断言（免费 vs 普通/高级）**：raw 2696682 附近 `if(null===v... , this['alert']=null, g['some'](x=>w['itemNum'](x)>0x0)) return this['go2'](q,!0x1); w['itemNum'](d)>0x0 ? this['alert']=w['confirm'](...,()=>this['go2'](q,!0x0)) : w['itemNum'](f)>0x0 ? this['alert']=w['confirm'](...,()=>this['go2'](q,!0x0),!0x0) : this['alert']=w['confirm'](...,()=>this['withGold'](q));`。`!0x1` 是 false，`!0x0` 是 true；`g=TIMED_PASSES`，`d=ITEM_TRANSPORT`，`f=ITEM_TRANSPORT_SENIOR`。**所以不能笼统地说“官方免费一定传 true”**：`WorldScreen` UI 的定时道具路径传 false；`UseItemHost` 的 `'map'` 道具路径传 true；两者都只是不同的官方分支。旧/主仓脚本传的 `false` 与 `MapTransport.single` 的免费定时分支静态一致，但**服务端如何解释 flag、是否扣某项道具/金币、是否可达目标图仍属【待核】**，勿以本表当作实机到达验收。
- **`Core.useTransport(bx,by)`** raw 1025155：`this['gate']['allow']('useTransport') && this['net']['notify']('useTransport',[bx,by]);`。`RPC_DELAY` 没有 `useTransport`（`allow` 对未知键恒 true）；`funcdelay.gen.js` 另有 `useTransport:0x1f4`（500ms）延迟配置（旧静态笔记，未在本次函数表执行核对），若真有 CD 属另一表；`notify` 不是 `call`，不会返回服务器结果。相关付费 RPC：`Core.useItemGoldTid(bx)` 约 raw 1025267 `notify('useItemGold',[{'tid':bx}])`；`Core.useItemGold(bx,by)` raw 约 1025377 `notify('useItemGold',[{'tid':bx,'mid':by}])`；`useGuildTransport/useTransportGroup` 等也是写通道。
- **`LinkEventUtil.js`**：`LinkEvents` 类定义约 raw 2399031；实机只读 `a.links` 含上述键。聊天链接处理在 `handled(...)` raw≈2404318（动态路径到 2402796），`case 'MA'` raw≈2405079/2405083 分支 `return !this.inLine(aV,'DAILYACT_U',0xf) || (this.transToMap(Number(aV['id'])), true)`；`transToMap` raw≈2401202 定义/其他引用 raw 2405137 起。env 的 `useTransport:(b0,b1)=>aW.useTransport(b0,b1)` raw≈2399609、`useItemGold` raw≈2399659、`useGuildTransport` raw≈2399707、`busy` raw≈2399793、`leadsTeam` raw≈2400031、`useTransportGroup` raw≈2400250。`busy()`=`inBattle || player.taskSweep?.()??false`；`leadsTeam()` 看本队 leader 且存在非暂离其他队员。聊天里的地图链接是 UI 入口，自动点它可能发传送，不是数据读取。
- **`UseItemHost.js`**：`case 'map'` raw 6963070，`E.askMap(text(['PLAYER_S',0x11]),G,H=>{const I=j(H,G); I ? C.group ? D.send('useTransportGroup',[I]) : D.useTransport(I,true) : blue(...)})`（raw 6963206/6963241）。此处 `true` 只是该项使用宿主分支，不代表定时道具 `single` 分支；使用道具本身可能是消耗。
- 到达确认不能看 `notify` 返回值。既有笔记建议只读观察 `a.mapId===target && Number(g.player.data.posMapId)===target && a.inBattle===false` 等状态再算到达；本表没有实测 flag 语义/成功回执。`inInstance` 可辅助静态判断，但服务端可能另有限制。

---

### 2.5 移动与 NPC（PlayerMove / NpcStore / NpcClicker / mapWorld）

**入口对象路径 → 实例所在**

```text
a = sm.current (WorldScreen)；a.move(PlayerMove)  a.npcs(NpcStore)  a.clicker(NpcClicker)
a.mapWorld() 每次新建临时适配器（不是单例、不是 Core.world、不是 a.world 快照）
a.move.walker : Walker；a.player/Core.player 同一 Player 对象
```

#### 2.5.1 `PlayerMove`（`move.js` raw [2940099,2956435)；导出 raw 2947120）

- 静态构造 raw≈2947120：`b('PlayerMove',class{constructor(am,an,ao,ap=0){ d(this,'walker',...); d(this,'walkable',true); ... this.env=am; this.walker=new ae(an,ao,ap,{'stopped':()=>this.onStopWalk()})…}}`。WorldScreen raw 7509441 `new ch({state,hit,center,stage,viewport,mapSize,send,notice,drawRoute,clearRoute,pressed,...}, player.posX, player.posY, dir)`；`env.send` raw≈7509882 `fH=>this.net.notify(fH.method,fH.args)`；保存 raw 7511341。实机只读 `a.move.walkable=true,paused=false`；`a.move.walker={posX:3000,posY:1800,objX:3000,objY:1800}`（该次只读时点，不是常量）。

| 方法 | raw | 参数/行为 | 读/写/风险 | 证据 |
|---|---:|---|---|---|
| `routeTo(x,y)` | 2952571 | 坐标数值化；`state=check()`；`if(!walkable \|\| state.inBattle) return;`；`getRoute(... env.hit())` → `walker.moveRoute=…,lastMoveRoute=…` → `sendCall(ah(...))` → 可选 `env.drawRoute` → `rememberStart;startWalk` | 写移动器并**发 `udcr` notify 真实移动**；战斗/不可走时静默返回；返回 `undefined` 不是到达确认 | 【静态】；原型存在/字段【实机只读】 |
| `closeTo(x,y)` | 2953609 | 类似；用 `getCloseToRoute` 算到目标附近的路径（飞行时用 env.mapSize）；写 `moveRoute/lastMoveRoute`、`sendCall`、可选 drawRoute、`rememberStart/startWalk`；同样战斗/!walkable return | 写移动；发 `udcr`；返回 undefined；`mapWorld().closeTo` 转发到它；既有官方移动链已实机走过（交接），但无“到达”返回值，需自己只读确认位置/停步 | 【静态】+【实机已验证】移动路径交接 |
| `walkRoute(route)` | 2953386 | 直接设并发送给定路线（raw 构造包 `ah`） | 移动写入口；不要直接造路线替代官方寻路 | 【静态】 |
| `walkTarget / stickTo / stop / pause / resume / update / onStopWalk / setHooks` 等 | — | 移动器内部目标/停走/帧更新/回调 | 内部生命周期/控制；不列脚本入口 | 【静态】原型部分；未逐项详查 |
| 字段 `walker` / `walkable` / `env` | 构造 raw≈2947120 | `walker` 有 `posX,posY,objX,objY,moveRoute,lastMoveRoute…`；`walkable` 是否可走；`env` 是 WorldScreen 回调环境 | 读 `walker.posX/Y/objX/objY` 是实时位置首选；不要改 walker/env/直接写 `moveRoute` | 【静态】+【实机只读】 |

- 普通走路载荷（`move.js` 内 `ah(...)`，raw约2946190–2946280）形如 `{'method':'udcr','args':[{'id':am,'route':an?ag(an):null,'x':aa(ao),'y':aa(ap)}]}`；经 `env.send` → `WorldScreen.net.notify('udcr',[...])`，**不是 `Core.ask/net.call`**。只挂 `Core.net.call` 截不到走步。`Player.data.posX/Y/obj` 由 WorldScreen 同步更新（raw≈7511071）；静态 `Player.posX` 是 data 的 getter（3607344 等），实时优先 `move.walker`。
- `mapWorld()` raw 7478924 返回普通对象：`map()=>stage.mapInfo`、`ground()=>stage.groundFrame()`、`player()` 用 `move.walker.posX/Y` 回退 `player.posX/Y` 并带 name；`npcs()=>npcs.all()`（数组，无 `.byId`）；`npcVersion()`；`gates()`；`auctionLine()`；`lineId()`；`routeTo/closeTo` 转发 `this.move`（raw≈7479621/7479727）；`clearTargets()` 清 clicker.target 和 targetIP；`targetNpc(npc)` 设 clicker.target；`targetGate(id)` 设 targetIP。临时适配器每次新对象；读地图/NPC/位置用其只读方法可选，但移动仍走 `a.move`/mapWorld 转发并会发包。`a.world` 是服务端世界快照，`a.game.world` 是 `WorldNet`，两者都不是 mapWorld。 

#### 2.5.2 `NpcStore`（`npcs.js` raw [3111453,3116032)；类 raw 3112774）

- 静态构造：`byId=new Map()` raw 3112820、`listVersion=0,posVersion=0,hidden=new Map(),quests=()=>[],rowNameFirst=()=>false,onState=null,table=x,line=y`。WorldScreen raw 7402501 `this.npcs=new NpcStore(fI, fF.line)`；raw 7402593 注入 `this.npcs.quests=()=>[...game.quests.book.questList.values()].map(gv=>({id:Number(gv.data.id),finishNpc:Number(gv.data.finishNpc)}))`。实机只读自有键/值：`byId` Map<number,npcEntry>、`hidden` Map、`listVersion`、`posVersion`、`quests` 函数、`rowNameFirst`、`onState`、`table`、`line`；read-only map31 时 `byId.size=27,hidden.size=0`（时点值）。

| 成员 | raw | 行为/参数 | 读/写/风险 | 证据 |
|---|---:|---|---|---|
| `load(entries,f=Math.random)` | 3113034 | `byId.clear(); hidden.clear()` 后遍历 entries 转 `entry(Number(key),row)`；`waits(entry)` 则放 `hidden`，否则 `byId.set(id,entry)`；返回可见 values 数组 | 覆盖本地可见表；由服务器连接/刷图 push 驱动，脚本不要手调 | 【静态】 |
| `waits(x)` / `recheck()` | 3113420 / 3113478 | `waits`: `v===-1 && !npcVisible(x,quests())`；隐藏只在 hidden；`recheck` 重新评估隐藏条目迁回 byId | 内部可见性过滤；`byId/all/get` 只给可见项；不要绕 hidden 取未刷新怪 | 【静态】 |
| `get(id)` | 3113967 | `this.byId.get(id)`；`byId` 键是服务器 NPC 实例 id（Number），不是模板 nid | 纯读；不存在/隐藏返 undefined | 【静态】+【实机只读】方法存在 |
| `all()` | 3114009 | `[...this.byId.values()]` 返回可见 NPC 数组（新数组、元素引用） | 纯读；遍历时复制数组；不要改元素当服务端状态写入 | 【静态】+【实机只读】 |
| `entry(x,z)` | 3114056 | 生成 NPC 条目：`id,nid,name,sentName,x,y,resCode,type,row,busy,v,colorCode,lv,subType,state:-1,…`；`row=rowOf(id,nid,isBoss)` 取模板；name 优先 `sentName`，lv Boss 用发送/模板规则 | 内部构造新对象；`entry` 不是实体写接口 | 【静态】+【实机只读】字段 |
| `add(x,y)` | 3115411 | 新 entry 放 byId 或 hidden，更新版本 | 本地写；由 `onNpcOn/onBossOn/onCreateBoss` 等 push 路径调用，勿手调 | 【静态】 |
| `remove(id)` | 3115622 | 从 byId/hidden 删并更新版本/通知 | 本地写；由 `onNpcOff/onBossOff` 等 push 驱动 | 【静态】 |
| `moveTo(id,x,y)` | 3115686 | 找 byId 条目更新 x/y、posVersion/回调 | 本地写；由 `onNpcPos/onNpcMove` 等服务器 push 驱动；脚本不应改坐标 | 【静态】 |
| `setState(id,state)` / `setBusy(id,busy)` | 3115805 / 3115939 | 改条目 state / busy | 本地写；由 push/交互驱动；读取可，不可写 | 【静态】 |

- **NPC 条目 vs 模板**：实机只读 map31 的 `byId` 值类型字段：`id,nid,name,sentName,x,y,resCode,type,row,busy,v,colorCode,lv,subType,state`。`id=server 实例 id`、`nid=模板 id`，比如该地图 5 个同模板战斗 NPC 共享同一 `nid` 但各有独立 `id/x/y`。实读 type 分布（时点）：1×11、2×7、7×1、8×1、9×1、10×5、19×1；其中 type10 的5个是普通 BATTLE 型 NPC，不是悬赏目标怪；它们 `busy=false`、条目无 `hp/maxHp/creatureId/kind`。`row` 是 npc 模板行（id,name,type,subType,shopId,classId,lv,resCode,posMapId,…）。随机任务怪/其他地图目标未在本批只读出现，只可依据官方推送进 NpcStore 后再由实时 `name/subType/type/lv` 核对。
- **可见/类型**：`NPC_TYPE` 全表见 §2.7；打怪类 `type===10`（BATTLE）或 `===15`（BOSS）；`WALK=25` 巡逻/行走 NpcClicker 直接 ignored；`UNSUPPORTED_TYPES=new Set([DOTA=28])`。`npcVisible` 对 BATTLE 的 subType 非 `'all'` 时要求包含任务 id/finishNpc（字符串 includes）；`'all'` 或匹配才可见。`byId` 是公开 Map 但缺隐藏项，优先 `get(id)/all()` 或 `g.npcOnMap(id)`；不要写 byId。
- **更新源（WorldScreen.listenNpc raw≈7580592 起）**：push `onCreateNpcs`、`onNpcReload`、`onNpcOn`、`onNpcOff`、`onBossOn`/`onBossOff`、`onCreateBoss`、`onNpcPos`、`onSetNpcState`、`onNpcBusy/onNpcFree`、`onAllNpcMsg`/`setBuildNpcState` 等进入 showNpcs/spawnNpc/dropNpc/npcs.*；活体坐标/忙碌状态以 `a.npcs.get(id)` 最新值或 `all()` 为准，不是静态 npc 表坐标。`WorldScreen.wireQuestNet` raw 7568967 `npcClass` 读 `npcs.get(id)?.row?.classId`、`g.npcOnMap=id=>!!npcs.get(id)`。

#### 2.5.3 `NpcClicker`（`npcClick.js` raw [3099096,3101289)；类 raw 3099702）

- 实机只读 `a.clicker`：自有 `target=null,retried=false,env={state,pos,closeTo,face,allow,send,busy,groupNotice,ask,hula,triple}`；原型 `constructor,click,link,clearTarget,onStopped,run,doClick`。**只读看到对象/方法，未调用 `click()`**。静态常量 raw：`CLICK_DISTANCE` 3099484=250；`BOSS_STRONG_GAP` 3099511=5；`BOSS_WEAK_GAP` 3099538=10；`bossQuestion(v,w)`：`v<=0`→null；`v-5>w`→`'strong'`；`w-10>v`→`'weak'`；否则 null。

| 方法/字段 | raw | 行为/参数 | 读/写或风险 | 证据 |
|---|---:|---|---|---|
| `click(v)` | 3099798（原型起始附近） | `retried=false; return this.run(v)`；返回状态字符串 | **交互写操作**：可能发 clickNpc/clickBoss 或触发行走；不是只读查询 | 【静态】+原型/`click` 名【实机只读】 |
| `run(v)` | ≈3100257（定义；旧记有片段偏移） | 若 `v.type===NPC_TYPE.WALK`→`'ignored'`；`w.state()` 非 `normal` 或 dead/非 leader 队伍条件→ignored/group；设 `this.target=v`；距离 `hypot(pos - v)>250`→`w.closeTo(v.x,v.y)` 返回 `'walk'`；`v.busy`→busy 提示返回 `'busy'`；`face(...)`；HULA/TRIPLE_TOWN 分支；`UNSUPPORTED_TYPES.has(v.type)`→unsupported；BOSS 且 `lv>0` 触发等级差警告→`env.ask(...)` 返回 `'asked'`；否则 `doClick(v)` | 会写 target、调用 closeTo/face/confirm 等；不保证距离判定后立即发点击 | 【静态】 |
| `doClick(v)` | 3101088 | `w= v.type===NPC_TYPE.BOSS ? 'clickBoss':'clickNpc'`；`env.allow(w)` 为真→`env.send(w,[v.id])`、`this.target=null` 返回 `'sent'`；否则 `'throttled'` | 发 `clickNpc`/`clickBoss` notify；`'sent'` 仅表示通知派发，不表示服务端响应/命中/进入战斗；BOSS warning 需用户确认，不由脚本代点 | 【静态】 |
| `clearTarget()` | ≈3099944（定义） | `this.target=null`（具体另可能重置 retried） | 只清待点击目标；不取消任务/退出战斗；未必要不要调 | 【静态】+原型名【实机只读】 |
| `onStopped()` / `link(v)` | ≈3100004 / ≈3099855 | stop 后重试逻辑/链接 NPC；内部 | 写 retried/target 可能再 click；不手调 | 【静态】 |
| `target/retried/env` | 构造 raw≈3099702字段 | target 当前待点对象；env 见上，state/pos/closeTo/face 来自 WorldScreen；`env.ask` 为弹窗确认；`env.allow` 绑定世界 gate | 只读 `target` 可以；不要改 env/target 或绕过 clicker 直发 notify | 【静态】+【实机只读】 |

- 实机只读 `a.clicker.target=null`，`a.clicker.env.closeTo` 来自 WorldScreen 的 `a.move.closeTo`；`npcClick` 的 `env.send` 也是 notify。服务器 push `onBattleStart` 才启动 `battle.start`；客户端没有可直接 `attackNpc` 的 WorldScreen 方法（只读确认这些名字 undefined）。`RPC_DELAY` 中 clickNpc/clickBoss=1100ms、hitNpc=2100ms；clicker 经 `env.allow`（WorldScreen gate）检查，实际 `a.gate` 与 `Core.gate` 是否同一实例本批未运行时确认，按同表保守节流。不要自造 `hitNpc`：它是 walkNpc 的 onEnter 碰撞回调（巡逻怪碰你时），不是主动攻击。
- 当前普通玩家主动交互顺序静态为：`a.clicker.click(liveNpc)` → 若远 `'walk'`（内部 closeTo）→ 到位后再次 click → face/allow → `net.notify('clickNpc',[npc.id])` → 服务器回包/ push。因实机只在非战斗城里看过对象，不声称怪物点击/战斗循环已在 0.17.2 实机验收。

---

### 2.6 界面与启动（ScreenManager / Flow / MMOGame / DevHandle）

**入口对象路径 → 层级**

```text
MMOGame.start() → async boot() → 初始化引擎/资源/同步 → 构造 Flow/ScreenManager 等 → Flow.start/openWorld
正常世界：Flow.screens (ScreenManager) ─ current === get active() ─ WorldScreen(a)
WorldScreen.game(Core)  WorldScreen.player  WorldScreen.ui(资源/模板加载器)  WorldScreen.world(快照)
没有 globalThis.__mc / __mc.screens / Core.active / Core.move 等 0.16.7 路径；旧对象表仅历史。
```

| 模块 / 成员 | raw | 事实 | 读写/风险 | 证据 |
|---|---:|---|---|---|
| `ScreenManager` 类 | 4034188 | 构造 `this.stage=g,this.shown=h,current=null,popups=[],overlays=[]` | 屏幕管理器 UI 对象 | 【静态】 |
| `get active` | 4034327 | `return this.current`；实机只读捕获到的 `ScreenManager.current.name==='world'`，`current===active` 为同一 WorldScreen；不同时刻可能登录/选角/读图其它屏，需查 `name`、`game?.quests` 等存在性 | 纯读 getter；捕获入口由既有只读探针 `Object.getOwnPropertyDescriptor`/包装 getter 等方式，不是全局暴露；本表不给操作脚本 | 【静态】+【实机只读】 |
| `show(g)` | 4034367 | `closePopups()`；旧 current `onHide`/销毁 root；`this.current=g; place(g); shown?.(this,g.name)` | 写/销毁切换屏幕；不要脚本调 `show` 造世界 | 【静态】 |
| `popup/closePopups/overlay/place` | ≈4034673 / 4034730附近 / 4034876 / 4035039 | 管理弹窗/遮罩层布局和 `onShow/onHide` | UI 内部；不要动 | 【静态】 |
| `Flow` | 导出约 1790322；模块 raw 1788538 | 构造保存 `this.screens=ao`（raw≈1790765）；持有 UI、session、options、world 等；运行期只读经捕获到 `screens`；静态有 `openWorld/openMock/loadWorldTables/lineHost…` | 业务编排；不暴露全局 | 【静态】+【实机只读】捕获 |
| `Flow.openWorld(...)` | raw≈1807553（`async['openWorld']`） | 加载世界表、造网络适配器 `aw`（约 raw1807652；有 `notify/call/onPush` 并转 `Flow.session`）；约 raw1807889 `new WorldScreen(...)`；给 `game.lineHost` 绑定/ auto；`this.screens.show(az)` 约 raw180849x；`await az.load()`。WorldScreen/Core 的 `net` 引用同一适配器 | 正常开世界/换线会新建 Core/WorldScreen；脚本缓存的 `g/a` 换线后可能失效；只读重建引用，不调用 openWorld | 【静态】 |
| `Flow.lineHost.change / kept / restore` | `kept` raw1809420；`restore` raw1807954 / openMock raw1808824 | 换线取旧 `game.auto.kept()`；新 WorldScreen 后条件 `ar && az.game.auto.restore(ar)`；初始进入通常不传旧快照，新 `AutoState` 默认关；不是磁盘/服务器恢复 | 内部世界切换；不要脚本调 restore/changeLine | 【静态】 |
| `Flow.openMock` | raw≈1808653起 | 用 Mock 网络 `new a8()` 创建 mock WorldScreen，供 UI/开发离线；不是线上网络入口，但它也会 `screens.show(au)` | 非线上 | 【静态】 |
| `MMOGame` | 模块 raw 2822839；导出 a0('MMOGame',…) 约 raw2827136 | `class extends a2` 经装饰器包装，`start()` raw≈2827183：设引擎设置、注册启动探针、资源/同步/OTA 准备、调用 `this.boot().catch(...)`；`async boot` 紧随约28279xx 起初始化渲染/资源/下载/网络/Flow 等 | 启动闭包极长；本表只索引骨架，不运行；其启动内部原生/OTA细节未逐段详析 | 【静态】 |
| `devHandle` import/调用 | import raw≈2825228；调用 raw≈2832711 | MMOGame setter `aL=bi['devHandle']`，在 boot 尾部以对象 `{'flow':…,'screens':…,'ui':…,'setLanguage':…,'probeLines':…,'sync':…?}` 调 `aL(obj)`；空函数直接忽略返回 undefined | 无副作用；不是可操作句柄 | 【静态】 |
| `DevHandle.js` | 模块 [1299887,1300203) | 完整导出：`a('devHandle',function(d){return;})`（符号 raw≈1300057）；`a('DEV_HANDLE',c)`（raw≈1300161；c 来自 env 的 `DEBUG`）；另只做 `cclegacy._RF.push(...,'DevHandle')` 调试跟踪。**模块文本无 `release` 名称，MMOGame 中也无；全 bundle `a('release'` 导出模式未命中** | 旧称“DevHandle release 空函数”不准确；应记 `devHandle` 空函数，`DEV_HANDLE=DEBUG` 不是旧 `__mc` 接口。不要把 `globalThis.__mcBoot/__mcVoiceEvent/__mcRestartVM` 当游戏对象 | 【静态】；实机 `__mc` 不存在为既有观测【实机只读】/交接 |

- 实机只读 `a.ui`（WorldScreen.ui）是资源/模板加载器类对象，能读到 `handlerTable,swapper,templatesLoad,questLoad,creatureTable,mapCreatureLoad,mapCreatureTipLoad,npcLoad,…`；`g.ui` 是 118 个左右混合设置标量键的对象（值随版本/状态变），不能把它当 ScreenManager，也不藏公告板候选。`g.ui` 的 `bs1..bs10/p1..p9/bt1..bt5` 是自动设置/阈值，`WorldScreen.buildBattle` 的 setting 访问器读它们；不手改。
- 旧版：0.16.7 的 `MMOGame.js` 挂 `globalThis.__mc`（旧 `screens.active`/flow 等），旧脚本 `moli_bounty_runtime.js` 报 `no_mc`，本文不把旧路径当 0.17.2 入口。现有可运行方式为既有探针捕获 `ScreenManager` 引用；此处仅索引来源。

---

### 2.7 其它：限流、常量表、数据表关系

#### 2.7.1 `rpcGate.js`（raw [4019498,4020385)）

- `RPC_DELAY` raw≈4019750，完整解码（静态逐项）：`equipOn/equipOff/repairAll/repair/moveItem/moveItemNum/dropItem:0x44c(1100ms)`、`useItem:0x320(800ms)`、`clickNpc/clickBoss/npcFuncClick/npcFuncOther:0x44c`、`hitNpc:0x834(2100ms)`、`sceneChange:0x44c`、`cbom:0x3e8(1000ms)`、`bagSort:0xbb8(3000ms)`、`addPracticeExp:0xc8(200ms)`、`addPracticeExpBatch:0x1f4(500ms)`、`uc/gtg:0x7918(31000ms)`。**没有 `cb`、`useTransport`、`useItemGold`、`initQuestManager`、`takeQuest`、`finishQuest`、`initCB`、`takeCBQuest`、`initCBByItem` 等项。** 旧笔记 `cb:0x3e8(?)` 删除，按“未配置本地限流”记，不推测其他 CD。
- 类 `RpcGate` raw 4020119：`constructor(g=Date.now){last=new Map(); this.now=g;}`；`allow(g)` raw 4020204：`h=f[g]; if(!h)return true; i=now(); j=last.get(g); return !(j!==undefined && i-j<=h) && (last.set(g,i),true)`。配置之外恒 true；同键在上次允许后 `<=delay` 拒绝，不更新 `last`（被拒后不延长冷却）；各键独立 Map。
- 挂载：`Core.gate = new RpcGate()`（Core 构造 raw≈1004060 附近 `a1(this,'gate',new ba())`；实机只读 g 有 gate）。`Core.send(bx,by)` raw≈1024380：`return !!gate.allow(bx) && (net.notify(bx,by).catch(err=>{if(!isRpcDrop(err)) throw err;}), true)`，即被 gate 拒时返回 false 且不发；允许时同步返回 true，方法本身不等待异步 notify 结果。`Core.ask(bx,by)` raw≈1024505：`gate.allow(bx) ? net.call(bx,by).catch(err=>{if(!isRpcDrop(err)) throw err;}) : Promise.resolve(undefined)`；被 gate 拒时 resolve undefined 不发，网络拒绝可能 reject，可忽略的 RPC drop 错误返回 undefined。**因此 undefined 或已返回的 true 都不是服务端成功回执；不能把 ask 的 catch 当吞掉所有错误。**
- `QuestNet` 的 9 处任务调用直接 `net.call`，不经过 `Core.gate`；移动 `udcr` 走 `PlayerMove.env.send→WorldScreen.net.notify`（也不见 gate.allow 在行走函数入口）；`clicker.click` 的 `env.allow` 来自 WorldScreen gate（静态使用 `allow('clickNpc'/'clickBoss')` 表查询；是否与 `Core.gate` 同一实例待核）；`Core.useTransport` 明确调 gate.allow('useTransport')，因未配置该项恒 true。`funcdelay.gen.js` 是另一张 CD 配置表，不等同 `RPC_DELAY`。

#### 2.7.2 常用常量（值均来自原文/实机只读；raw 为字面量起点）

| 常量 | 值 | 来源 / raw | 证据 |
|---|---|---|---|
| `ST_QUEST` | `{ENOUGH_LEVEL:101,CAN_TAKE:102,IS_TAKE:103,CAN_FINISH:104}` | `npcTalk.js` 注入（模块 [3132286,3134834)），`QuestNet`/`quests`/`callBoard` 等使用；实机只读常量对象 | 【静态】+【实机只读】 |
| `QUEST_TYPE` | `{NEWHAND:1,MAIN:2,CLASS:3,WORLD:4,BUSINESS:5,ACTIVITY:6,LOOP:7,CHALLENGE:8,CALLBOARD:9,GROWUP:10,GUILD:11,LUCKY:12}` | `quests.js` 字面量 raw 3874243；悬赏=`CALLBOARD=9`；实机只读值一致 | 【静态】+【实机只读】 |
| `MAX_QUEST_NUM` | `0x19=25` | `quests.js` 字面量 raw 3874423；`QuestNet.take`/QuestPanel UI 用 | 【静态】+【实机只读】 |
| `QUEST_REQUIRE` | `{ITEM:1,CREATURE:2,PET:3}` | `questTable.js` 字面量 raw 3880101；`fullData`/`requireRows` 用 | 【静态】+【实机只读】 |
| `QUEST_AWARD` | `{ITEM:1,PET:2,SKILL:3}` | `questTable.js` 字面量 raw 3880161 | 【静态】+【实机只读】 |
| `QUEST_PRE` | `{ITEM:1,QUEST:2}` | `questTable.js` 字面量 raw 3880213 | 【静态】 |
| `CURRENCY` | `{MONEY:0,GOLD:1,MONEY_BIND:2,GOLD_BIND:3,MONEYALL:7,EXPBATTLE:9,ACTPOINT:10}` | `quests.js` 字面量 raw 3874608；任务模板 `moneyType=2` 按此是 `MONEY_BIND` 而非 `MONEY`；实际发放看 `entry.award`/服务器，不要仅据模板字段断言奖励 | 【静态】+只读库模板字段 |
| `NPC_TYPE` | `{QUEST:1,SHOP:2,MAIL:3,PLAN:4,AUCTION:5,SKILL:6,BANK:7,HEAL:8,TRANSPORT:9,BATTLE:10,CLASS_QUEST:11,MATERIAL:12,CALLBOARD:13,ANSWER:14,BOSS:15,TUTOR:16,GUILD:17,BUILD:18,QUEST_BATTLE:19,BOTH_BATTLE:20,FISH_POOL:21,PLANT:22,HERB:23,GATHER:24,WALK:25,SYNCHRO:26,HULA:27,DOTA:28,TRIPLE_TOWN:29}` | `npcs.js` raw≈3111718；实机只读对象值一致 | 【静态】+【实机只读】 |
| `MAX_CALLBOARD_QUEST_NUM` / `ITEM_CALLBOARD` / `NO_FLAG_NOTE` | `1000` / 六色旗 id 见 §2.2 / 提示索引见 §2.2 | `callBoard.js` raw 745710/745650/745747 附近；运行实读一致 | 【静态】+【实机只读】 |
| `ACTION` / `SEND_DELAY` / `TIME_MAX` | 见 §2.3.2；`SEND_DELAY=4000ms`，`TIME_MAX=25` | `battleCommand.js` raw 524665/524840/524864 | 【静态】 |
| `QUEST_REQUIRE`相关约束 | `entry.require[].kind`、`entry.data.type=9`、`entry.state=104` 等是不同维度 | 见 entry 字段地图 | 【静态】+【实机只读】 |

#### 2.7.3 静态数据表关系（SQLite 只读核对）

- 文件路径见 §0；`sqlite3.connect('file:…?mode=ro',uri=True)` 只读。表规模（本库实测）：`quest` **5532** 行；`quest_require` **4777**；`quest_award` **1444**；`creature` **2045**；`map_creature` **1192**；`map` **239**；`npc` **2015**；`npc_creature` **2028**；`creature_loot` **1678**。表列均为 TEXT（SQLite 存储类型），比较/计算前按 Number 归一。
- 关系（按字段名/实际取值与客户端读取路径；非数据库外键，unchecked）：
  `quest.id` ← `quest_require.qid` / `quest_award.qid` / `quest.preQuest`；`quest_require.kind=2` 时 `itemId → creature.id`；`quest_require.kind=1` 时 `itemId/type → item_template.id`（模板名称）；`kind=3` → `creature`/宠物模板；`creature.id ← map_creature.cid → map_creature.mid → map.id`；`npc_creature.nid/cid` 是 NPC 表与怪物模板的关系；`creature_loot.cid → creature.id`，其 `type=29`、`itemId`、`rate`、`quality`、`qid`、`b` 是掉落候选字段（客户端掉落语义/type29 枚举未追踪，不能当任务奖励表）。
- 主要列（`PRAGMA table_info`）：`quest(id,name,startNpc,finishNpc,type,subType,minLevel,maxLevel,isRebirth,info,qtest,startText,completeText,awardExpRe,moneyNum,moneyType,reqClass,at,color,gender,lm,rt,rn,preQuestType,scriptGiveUp,aScriptText)`；`quest_require(id,qid,kind,type,itemId,num,q)`；`quest_award(id,qid,kind,type,itemId,num,q,b)`；`creature(id,name,qLevel,iconCode,resCode,…,classId,catchable,life,useLv,skill,…,showAble,aiid)`等；`map_creature(id,mid,cid,qLevel,level,startRate,endRate,uniqueFlag,bossFlag,exp,expMulti,expSet,battleMode,withCloud)`；`map(id,name,m,t,flyable,airSafe,safeX,safeY,safeFlag,copyFlag,type,level,width,height,pk,g… )`；`creature_loot(id,cid,type,itemId,rate,quality,qid,b)`。
- 实读样本（只读静态）：`quest_require` 中项目当前 9 个进行中悬赏 qid（1475/1476/1477/1479/1482/1484/1485/1486/1487）共 **12** 行，全部 `kind=2,type=12,q=1`，没有 kind3：目标 `307×20`、`308×20`、`310×20`、`313×1`、`311×15 + 313×1`、`310×15 + 308×15`、`307×15 + 311×15`、`313×1`、`313×1`（分别对应 qid 顺序）。全部 `minLevel=70,maxLevel=79,reqClass='all',gender=2,at=1,type=9,subType='9-7',moneyType=2,moneyNum=0,finishNpc=295,startNpc=-1`是模板快照，角色当前任务/交接口径以实机 book 为准。
- `creature`/`map_creature` 目标模板：`307 巨峰神子`（resCode 2060100001079，useLv70，catchable6，map28 5行，level76–80，bossFlag0，uniqueFlag0）；`308 麻布老虎`（2060100001073，useLv60，catchable4，5行，76–79，boss0/unique0）；`310 蚀志鬼草`（2060100001080，catchable4，5行，76–79，0/0）；`311 伐木矮人`（2060100001071，catchable4，5行，76–80，0/0）；`313 矮人工头`（2060100001071，catchable0，1行，level80，uniqueFlag1，bossFlag2，exp6311）；map_creature 在 mid28 共 **27行**，cid 集合 `{307,308,310,311,313,484,485}`，所有 `mid=28`，余项见静态库。`313` 与 `311` resCode 相同不能仅凭 resCode 区分。
- `map` 元数据实读：28 `云麓山脉`：`flyable=1,airSafe=1,safeFlag=0,copyFlag=0,type=2,level=70,width=3000,height=2000,level等`；10 `精灵城`：`flyable=1,airSafe=1,safeFlag=1,copyFlag=0,type=2,level=10,width=2800,height=2000`；31 `仙朵拉城`：`flyable=1,airSafe=1,safeFlag=1,copyFlag=0,type=2,level=10,width=4500,height=2500`（纠正旧记4000宽）。`npc` 表中 id295 精灵治安官 `type=1,posMapId=10,posX=903,posY=837`；id446 仙朵拉守卫队长 `type=1,posMapId=31,posX=3535,posY=1801`（静态坐标；运行时 NpcStore 另按服务器实例）。`npc` 表 type=10 在 map28 的固定行不含 307/308/310/311/313 这些随机任务怪名；随机怪由服务器 `onCreateNpcs/onNpcOn` 下发到 `NpcStore`，不是表里固定坐标，不可把模板坐标当实时。
- `creature_loot` 实读：全表 `type=29` 共1678行；目标 cid 307/308/310/311/313 合计 **19** 行（307×2、308×4、310×2、311×1、313×10），字段 `id,cid,type,itemId,rate,quality,qid,b`；例如307有两行cid=307 type29 rate不同，310等类似；是否掉、掉率如何解释、与任务奖励关系未在客户端代码核实→只作掉落数据候选索引，不是“打怪必掉某物品”或奖励证明。该库无显式索引/外键定义（查询 sqlite_master 索引为空）。

#### 2.7.4 其它数据相关模块简注

- `slots.js`：`Core.slots` 是客户端槽位模型。`SlotStore`（raw4197842）字段 `rows` Map（id→row）、`bySid` Map（sid→row）、`listeners`、`inited` 等；原型 `init,put,add,setStack,remove,removeAtSid,reseat,setSid,move,swap,stackInto,stack,sort,onChange,emit`，getters `all/byId/at/get`。`GameDataCache` raw4200443字段 `rows/stale/pending/loadedAt/templates/listeners/waiting/gdc...`，原型 `key,has,get,shown,age,set,drop,templateOf,request,onData`。只读了解即可：`init/set/add/remove/move/swap/stack*/sort` 会改本地背包显示/模型，不能当查询；`templates.js` `TemplateTable.get(id)` 解析 packed cols/rows、缓存到 `cache`，`size`/`ids()` 只读；`Templates.get(type,id)` 只在 `type=29(ITEM_TEMPLATE)`→item 表、`type=19(EQUIPT_TEMPLATE)`→equipt 表返回值（其他类型 undefined），所以 `Core.templates.get` 若传入非模板 type 不一定有数据，需从运行时确认实际包装/资源加载器；本表未调用模板加载网络。
- `itemNet.js`/`Core.items`：仅定位到模块/构造与若干片段；`useItem/onUsePackageByMoney` 等使用类路径未在实机调用，属高风险的消耗业务，不提供详细调用法；后续如需物品读法优先看官方只读 `Core.itemNum(type,id)`/SlotStore 等接口（本表未逐项实测）。本模块原型方法清单【待补】。

---

## 3. 主要官方调用链速查（每条 1–2 行）

1. **finish 交付链**：`g.quests.finish(entry, y, z)` → `at===2&&y<=0`/`awardsFit` 本地守卫 → `net.call('finishQuest',[{'i':data.id,'s':y,'n'?:z}])` → 回执 D → `await onFinishQuest(D)` → 仅 `D.flag===true` 时 `book.logFinished(qid)`、更新 `qn`、`book.remove(qid)`。成功看 raw 回执/移除/日志及新只读，**不看 finish 布尔返回**；主仓实机交付有验收记录，at2 参数边界仍按运行条目核实。
2. **initCB 读板链**：`CallBoardPanel.initView()` → `g.ask('initCB',[])` → `Core.ask` gate→`net.call` → 回执 `{f,data,n,t}` → `answerPlan(q,row=>tables.chaFullData(row))` → `kind:'list'` 的 `Map<key,entry>` → `boardRows(map)` 行（`{key,text,color,quest}`）；`canShowTake` 只判 `Number(state)===102`。纯函数不产候选，本批未实际调用 RPC；`initCBByItem` 是另一会耗旗/券的刷新链，不走这里。
3. **takeCBQuest 接取链**：面板 `takeQuest(row)` → `takePlan(book.qn,row.key)` 若未达1000 → `args:[row.key]` → `g.ask('takeCBQuest',[key])` → 回执 `{f,i,info?}` → `afterTake(panel.quests,reply)` 只删本地候选 key；真正入簿由 push `onAddChaQuest`→`chaFullData/book.add` 或后续官方 `init`，验收看 `book.questList.get(真实qid).state===103` 且 `qn` 更新。不是 `g.quests.take`（后者 `takeQuest` 用于普通 NPC 任务）。
4. **useTransport 传送链**：`g.useTransport(mapId,flag)` → `gate.allow('useTransport')`→`net.notify('useTransport',[mapId,flag])`（无回执）。UI `MapTransport.single`：`TIMED_PASSES` 任一持有→`go2(q,false)`；普通/高级传送道具→确认→`go2(q,true)`；都无→确认→`withGold→env.useItemGold(ITEM_TRANSPORT=1036,q)`；`UseItemHost` `'map'` 道具→组队 `useTransportGroup` 或 `useTransport(id,true)`。**免费定时分支是 false**；服务端 flag/扣费语义待核，到达靠后续只读地图/位置确认。
5. **closeTo 移动链**：`a.move.closeTo(x,y)`（或 `a.mapWorld().closeTo` 转发）→ `!walkable||check().inBattle` 则 return → `getCloseToRoute`/`getRoute`→写 walker moveRoute/lastMoveRoute → `sendCall(ah(...))`→`env.send`→`a.net.notify('udcr',[{'id':…,'route':…,'x':…,'y':…}])`→drawRoute/rememberStart/startWalk。返回 undefined 不是到达回执；监看 walker/玩家位置、inBattle 和后续状态。
6. **startAuto 链（静态状态机 + 只读 `toString()`；实际调用尚无回执）**：`g.auto.startAuto()` 无参只置 `shown=true,auto=true,played=0` 并发本地 emit；官方底栏 `UserBarCanvas.autoBattleChange()` 等价 `startAuto()+hidePanel()`（最终 shown=false 但 auto=true）。进战后：服务器 push `onBattleStart`→`WorldScreen.battle.start`→`BattleStage.attachRound`→`BattleRound.startNewRound`→`d.auto && playerRoundStart(state)==='auto'`→`autoPlayer()/autoPet()`→`playerAuto/petAuto(autoEnv())`→`sendAuto`→`commander.battleCmd(...)`→`sendCmds/sendNow`→`net.notify('battleUpdateCmd',[cmds])`。`startAuto` 本身不寻路/不遇敌/不吃卷轴；自动逻辑按已设 bs*/p* 可能选技能或道具，属后续战斗行为。
7. **（补充）点击→战斗链**：`a.clicker.click(liveNpc)` → 若远 `env.closeTo(npc.x,npc.y)` 返回 `'walk'` → 到距≤250且非 busy、非 boss 等级警示/或确认后 → `doClick` → `env.allow/clickNpc|clickBoss`→`net.notify(method,[npc.id])` 返回 `'sent'`；之后只有服务器 push `onBattleStart` 才 `battle.start`/`enterBattle` 置 `inBattle=true`。`'sent'`/`'walk'` 不是开战或命中证据。

---

## 4. 已知风险与边界（只写事实）

| 事项 | 事实 / 风险 | 依据 |
|---|---|---|
| 传送付费分支 | `MapTransport.withGold/groupWithGold`、`Core.useItemGoldTid/useItemGold`、`useGuildTransport/useTransportGroup` 是金币/券/组队/高级道具写通道；客户端存在确认弹窗/`goldLocked/busy`守卫但不代表免费 | 静态 §2.4；本表未调用 |
| 传送 flag 与扣道具 | `single` 免费定时传 false、普通/高级传 true，`UseItemHost` map 传 true；服务端如何解释 flag、是否扣定时道具/普通道具/金币、跨地图限制未在0.17.2实机核对；不能把传 false 当天然免费或有回执 | 静态原文 +【待核】 |
| `Core.useTransport` 无 Promise | `notify` 单向；gate 无该键限流；`funcdelay`另有500ms配置未由网关强制执行，实际是否有 CD 未知；到达需另只读校验地图/乘客状态 | 静态 §2.4 |
| 自动开关/计数副作用 | `startAuto` 本身仅本地三字段+emit、无网络/扣费/弹窗；`played` 被清零；`stopAuto` 会关 auto并清 shown/played；`hidePanel` 只隐藏面板保留 auto/played；`pressAuto(V)` 调 startAuto+spendRound(+1)；`restore` 直接写/无校验；`startAuto` 实际调用无0.17.2回执 | 静态 +只读 toString §2.3.1；不要把“开关无消耗”推广到后续自动选技能/道具 |
| 自动战斗消耗/限额 | 内置 `playerAuto/petAuto` 可依 `game.ui` 的 bs*/p* 选技能（可能耗MP）、道具（可能耗背包）、防御/普攻等；不改设置/不叠发；`startAuto` 不等于自动遇敌/寻路/点怪；不保证每回合必胜 | 静态 §2.3.1；实际行为随已有设置/战斗态 |
| `round.pressUnit` | 非只读选择器：只有 `cmdMode===true`且非自动且`cmdState==='attack'`且`valid(target)`时同源手动普攻发 `ACTION.attack=-10`；其他 cmdState 可走技能/道具/捕捉；自动 ON时内置会自行发指令，不应叠加；0.17.2 未进战斗实测，目标/回合需实时校验 | 静态 §2.3.2；旧笔记明确未运行 |
| 战斗指令/道具/退出接口 | `Commander.battleCmd/sendAuto`、`BattleRound.openItems/useItemByTemplate/timeOut/catchSelect`、`BattleSkills.press`、`BattleHost.useItemByTemplate/clear/dispose/leaveStage` 等会发指令/退出/耗资源/改变状态；不能当只读探针 | 静态 §2.3.2–2.3.3 |
| `clicker.click` | 会设 target/触发 closeTo/弹窗/发 `clickNpc` 或 `clickBoss` notify；`'sent'`≠命中/进战；远距返回`'walk'`不自动重入；BOSS 等级差返回`'asked'`需用户确认、不代点；rate 1100/2100ms 仅静态表，世界 gate 同一性待核；`hitNpc` 是碰撞回调非主动攻击 | 静态 §2.5.3；实机只读对象未调用 |
| `closeTo/routeTo` 返回值 | undefined，不发 Promise；成功调用只代表路径已交移动器/notify，非“已到达”；战斗/!walkable时直接return什么都不发；实时位置优先 walker；真实移动有既有实机交接但本表未新测 | 静态 §2.5.1 |
| `finish` 返回值/守卫 | `at===2&&y<=0` 本地 false 不发包；`awardsFit` 否返回 false；catch 也 true；服务端 flag:false 时外层也 true；at!==2 才带 `n:z??-1`。成功 raw `flag:true`+book变化+新只读；at2 的 y 语义需真实选择/用户决策，不机械 -1 | 静态+主仓验收 §2.1 |
| 公告板资源/成功 | `initCB` 无参查询候选但会发包；`initCBByItem([0..5])` 刷新可能耗令旗/券；`takeCBQuest([key])` 客户端只查 qn<1000，是否扣令旗/券由服务器；`afterTake` 仅删候选不写book；`initCB` 返回 `t!=list` 时不要强清/重试；真实调用本批未做 | 静态 §2.2 |
| 任务簿/进度状态 | `qn`不是条目数，book可能含非悬赏；`questLog`是历史已完成字符串，不含当前悬赏；`state/questKill.num`由服务器行/ push更新，`creatureKill`只减num不改state；不要伪造state/写book/手动setKill；tables异步未就绪 replace 不生效；`canTake`本地静态不产候选 | 静态+实机只读 §2.1 |
| `NpcStore`/creatures | `NpcStore.get/all/byId`只见可见NPC（hidden是等待NPC）；怪物/商店/传送等全混在NpcStore类型中，条目无HP/creatureId，名字以sentName为准；不要把模板nid当实例id；`a.creatures`与battle.w.store是模型缓存，不是怪表；表坐标静态非实时，随机任务怪可能只在服务器push后出现 | 静态+实机只读 §2.5.2/2.3.5 |
| 静态SQLite | 模板/怪物/掉落/地图为本地构建数据；不代表服务器当前掉落/角色背包/悬赏板当次候选/实时刷怪；`quest_award`非已得奖励，`creature_loot.type=29`语义未核；部分数值/TEXT类型不能直接当 JS number；旧 map31 width 已纠正 | 只读查询 §2.7.3【静态】 |
| `rpcGate`/限频 | 表只对列出的键、仅经该 RpcGate 实例才限流；无 cb/useTransport/任务RPC项不等于无其他CD/服务端限频；`Core.ask` 拒绝/吞错返回 undefined≠服务端拒绝；QuestNet直调net.call绕Core.gate；换线/新WorldScreen旧gate引用失效 | 静态 §2.7.1 |
| 旧 `__mc` / DevHandle | 0.17.2无静态全局`__mc`；`DevHandle.devHandle`空函数无可操作能力；`DEV_HANDLE=DEBUG`；`__mcBoot/__mcVoiceEvent/__mcRestartVM` 是native内部全局不当API；不要用旧0.16.7脚本路径/旧auto stats当新版 | 静态+既有只读 §2.6 |

---

## 5. 维护说明与证据缺口

### 5.1 来源与只读口径

| 来源（均不在主仓跟踪范围或另文档） | 用途 | 级别 |
|---|---|---|
| 客户端 bundle `…/ota/0.17.2/assets/main/index.f1eb2.js` | 本表大部分 raw/导出/方法/分支；独立重建 `_mca/_mcb` 扫描核验 | 【静态】 |
| `D:/harness工作区/.tmp/rev0172-notes.md`（47KB） | Core/QuestNet/QuestBook/QuestTables/Player/WorldScreen/NpcStore/PlayerMove/对象图/9处net.call | 【静态】+部分运行观测 |
| `D:/harness工作区/.tmp/rev0172-loop-notes.md`（63KB） | CallBoard/callBoard/questManager/MapTransport/LinkEvents/自动/Encounter/静态SQLite；**其§2 TIMED_PASSES→true记录已由本表原文纠正为false** | 【静态】 |
| `D:/harness工作区/.tmp/runtime-loop-notes.md`（27KB） | 0.17.2实机只读对象键/原型方法/常量/字段样本（角色Lv74，map31等时点值，不代表永久） | 【实机只读】 |
| `D:/harness工作区/.tmp/rev-auto-0172-notes.md`（40.8KB，20:57） | AutoState源码+`toString()`一致、startAuto/stopAuto精确副作用、Encounter.onFrame/cbom/cb（本表从原文纠正RPC_DELAY无cb）、autoTask/autoExp区分 | 【静态】+【实机只读】 |
| `D:/harness工作区/mcgame-data/build/mcgame_data.sqlite` | 本表只读PRAGMA/count/样本/目标行核对；表结构/规模/目标关联 | 【静态】只读库 |
| `D:/harness工作区/mcgame-kit/docs/脚本字段与调用手册.md`、`D:/harness工作区/bounty-eb59/runtime/static-analysis.md`、`REPORT-runtime-scout.md`、`D:/Git/11/magict/docs/自动悬赏接口与字段.md` §2 | 0.16.7/旧对象历史参考，仅概念对照；不用于0.17.2 raw/行为断言 | 【旧版】 |
| 主仓交接/开发日志及同批 [JS模块解析_0.17.2.md](JS模块解析_0.17.2.md) | `finish`等真实验收/策略；总览已写 `useTransport(mapId,false)` 既有验证但未澄清免费分支，两者以原始 bundle 静态为准，实机回执另行核对 | 【实机已验证】交接依赖 |

### 5.2 下次客户端更新怎么重新核对

1. 先确认实际 OTA 版本目录/文件名/字节数/SHA-256 是否仍为本文件；换包后所有 raw 偏移、混淆局部变量名（`bw/fC/au/bl` 等）与模块边界都可能漂移，本文版本号 0.17.2 不可套用到热更。
2. 只读重建字符串解密：`_mca()` 表、旋转次数（本次 170 且校验 `_mcb(0x442)`/`_mcb(0x16ea)`）、`_mcb/_mcid` 及模块内别名；先解出 `System.register` 模块名和区间，再在模块内按方法名/导出名/字符串原文定位。不要用解码替换后的文本偏移当原 raw。
3. 先核对高价值锚点：`Core.js`（`Core`/`new QuestNet`/`new AutoState`/`useTransport`）、`questNet.js`（`async finish`/`onFinishQuest`/9处 `net.call`）、`callBoard.js`（`answerPlan`/`takePlan`/`afterTake`/常量）、`mapTrans.js`（`single/go2/withGold`布尔字面量）、`battleAuto.js`（AutoState/`startAuto`/`stopAuto`）、`WorldScreen.js`（wireQuestNet/`mapWorld`/构造函数字段）、`rpcGate.js` 表；任何一项位置变化都以新版实际代码重新比对并更新表，不沿用旧 raw。
4. 运行时只读优先取实际 `System.get(...)` 模块导出、`Object.keys/getOwnPropertyNames(proto)`、`toString()`；需要写方法的实机验收必须另立授权任务、以官方回执/新只读确认为准。不要将本文偏移当成运行时地址、不要靠改 bundle/注入替代官方入口。

### 5.3 仍缺证据 / 后续可补

- **CallBoardPanel/callBoard**：`initCB/initCBByItem/takeCBQuest` 及 `afterTake`/push更新全链在本批只静态+只读原型/源码；没有新板面回执/真实接取回执，刷新扣旗/券与接收服务器限制待实测。
- **自动战斗执行面**：`startAuto` 无0.17.2实际调用回执（仅静态一致+只读`toString()`）；BattleHost/BattleStage/BattleRound/BattleSkills/Commander 大多是静态，`a.battle.stage.round`未有真实战斗实例观察，`pressUnit`/自动决策/消耗/结束流程/state103→104推送链待实机只读观察（只读，不主动写）。
- **MapTransport/LinkEvents**：运行时 `a.links.transport` 与 `MapTransport` 类同一性未确认；`Core.useTransport` flag 服务端语义/计时道具/金币分支扣费未实测；`LinkEvents.handled` 各分支/`UseItemHost` 其它道具类型未逐项读全。
- **界面/引导与其它**：`Flow`/`MMOGame` 大量启动闭包仅骨架索引，未细读OTA/同步/引导阶段；`CallBoardTouch`/`TouchCallBoard`导出类名及若干函数raw未逐一定位；`Core.templates` 具体包装类未确认；`slots.GameDataCache`/`itemNet`原型/最终物品读法未逐项核；`WorldScreen`265成员只列核心相关，战/活动/挂机类未展开；旧0.16.7文档中的 `__mc`对象表只作历史，不补作0.17.2证据。
- **数据语义**：`creature_loot.type=29`掉落语义/真实掉率、`moneyType`实际奖励、任务运行时 state 推送路径、服务器当前背包/公告板与静态模板差异未在本表证明；需代码追踪+只读查询/授权实机回执后再升证据级别。

---

*本文为唯一写入产物 `docs/JS模块详表_0.17.2.md`（初版，2026-12-18）；不修改代码、不提交 git、不写游戏目录/runs。若本表与旧 `.tmp` 笔记冲突，以文中标注的原始 bundle 字符/独立只读查询为准，并请同步修订总览/维护记录。*
