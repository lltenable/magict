# 本地角色状态回放

这里的状态来自随附的合成示例或手工选择的本地 JSONL 文本，不代表在线角色。引擎不连接游戏、不执行操作、不读取账号凭证。请只使用合成或已脱敏的测试数据，标识符使用代号。

## 快速试用

使用 Node.js 26（实测 v26.15.0），无需安装依赖。在此目录运行 `node master.mts`，依次输入以下四行，每行回车后读取一条 JSON 响应。

```jsonl
{"id":"1","type":"engine.ping"}
{"id":"2","type":"replay.demo"}
{"id":"3","type":"replay.next"}
{"id":"4","type":"engine.status"}
```

初始来源为“未加载”。第二行加载本目录的 `demo.jsonl`，返回“示例回放”、位置 0、总数 8 和空状态。第三行应用第一条快照，第四行只查看结果。再发 7 次 `replay.next` 可看到 2 个账号、2 个区服、3 个角色在地图 35、9、31 的合成状态变化。两个账号在同一区服使用同一个角色 ID，生命值、任务进度互不覆盖。读取到标准输入 EOF 时退出，进程结束后不保存进度。

## 命令及响应

标准输入、输出均为 UTF-8 JSONL。请求 `id` 是调用方提供的字符串，`type` 是命令名，`payload` 如提供必须是对象。每行返回一个对象；无法识别请求 ID 时返回空字符串。请不要把敏感信息放在 ID 中。

| 命令 | 行为 |
| --- | --- |
| `engine.ping`、`engine.status` | 返回当前完整状态，不推进 |
| `replay.demo` | 加载随附合成数据并回到位置 0 |
| `replay.load` | 从 `payload.text` 导入 JSONL 字符串，来源标为“文件回放”，不接受文件路径代替文本 |
| `replay.next` | 应用下一条；未加载或已结束返回错误，不循环 |
| `replay.reset` | 保留来源和数据集，清空角色状态并回到位置 0；未加载返回错误 |

成功示例：`{"id":"2","ok":true,"data":{"source":"示例回放","position":0,"total":8,"states":[]}}`。`position` 为已应用的事件数，`states` 为所有已出现角色的最新合并结果。失败示例：`{"id":"3","ok":false,"error":"请先加载回放。"}`。错误不回显事件正文、异常堆栈或文件路径。

## 离线寻路（独立命令）

`route.calculate` 不推进回放。请求的 `payload` 仅允许四项：正整数 `mapId`、完整 HIT1 文件的标准 Base64 字符串 `hitBase64`（解码后最多 4 MiB，地图最多 32 Mi 像素）、非负整数像素坐标 `start: [x,y]` 和 `goal: [x,y]`。两端必须在图内且可走。下例可在本目录运行：

```powershell
$env:MOLI_ROUTE_HOME = 'D:/harness工作区/mcgame-ws-probe'
$hit = [Convert]::ToBase64String([IO.File]::ReadAllBytes("$env:MOLI_ROUTE_HOME/hit-35.hit"))
@{id='r1';type='route.calculate';payload=@{mapId=35;hitBase64=$hit;start=@(2260,1100);goal=@(340,660)}} | ConvertTo-Json -Compress -Depth 5 | node master.mts
```

成功的 `data` 包含 `points`（原版 `getRoute` 关键点，不额外插入起点；同点返回单点）、`elapsedMs`（含校验、首次加载与计算的毫秒数）和 `cacheHit`。只按 HIT1 内容 SHA-256 复用最近访问的 3 张解码地图，不缓存路线。关键点检查不代替逐段通行校验。失败返回 `{id,ok:false,error}`。

`MOLI_ROUTE_HOME` 默认值如上，需在启动前设定。首次有效寻路请求才从该目录读取 `route_lib2.cjs` 和 `backup/index.ce3ab.js.orig`，校验固定长度及 SHA-256 后使用内存中同一份数据。请求不能指定代码路径。外部文件不随项目分发，缺失或版本不匹配时拒绝寻路，其他回放命令不受影响。`node --test` 在资源目录同时具备上述两文件及 `hit-9.hit`、`hit-31.hit`、`hit-35.hit` 时执行实图与缓存测试；缺少资源时标为跳过。

## 文件回放

文件由中控选择、读取，整段文本作为 `payload.text` 传入。下例是一个请求，内层两条事件之间的换行为转义的 `\n`：

```jsonl
{"id":"5","type":"replay.load","payload":{"text":"{\"accountId\":\"A\",\"serverId\":\"S\",\"characterId\":\"C\",\"revision\":1,\"kind\":\"snapshot\",\"hp\":90,\"maxHp\":100}\n{\"accountId\":\"A\",\"serverId\":\"S\",\"characterId\":\"C\",\"revision\":2,\"kind\":\"delta\",\"hp\":75}"}}
```

- 原始文本按 UTF-8 计最多 1 MiB，忽略空白行，支持 LF、CRLF 和开头的 BOM。外层命令行上限为 6 MiB + 4096 字节。空文件拒绝导入。全部事件依序在临时状态库中通过后才替换当前数据集；失败保留原来源、进度和角色状态。
- 每条事件必须有 `accountId`、`serverId`、`characterId`、`revision`、`kind`。前三项共同标识角色。每个角色首条为 `snapshot`，后续快照版本必须增大并整体替换；`delta` 版本必须恰好加 1，省略字段保留原值，切换地图时清除旧坐标。
- 最多 512 个角色，单个数组最多 512 项。标识符与文本为非空字符串，最长 128 个 UTF-16 代码单元，不含控制字符。未知字段会被拒绝。

## 可选角色字段

下表字段均直接放在事件顶层，旧回放无需补字段。快照省略表示未知，不等于零。除战斗属性外，所有数值（含版本和数组内数值）均为非负安全整数，最大为 `9007199254740991`，例如 `experience: 6717506267` 不会截断为 32 位。

| 类别 | 字段 |
| --- | --- |
| 文本 | `name`、`origin`、`mapName` |
| 等级与资源 | `level`、`experience`、`nextExperience`、`hp`、`maxHp`、`mp`、`maxMp`、`sp`、`maxSp` |
| 基础属性 | `strength`、`stamina`、`agility`、`intelligence`、`energy`、`potential` |
| 货币与容量 | `money`、`moneyBind`、`gold`、`goldBind`、`bagUsed`、`bagCapacity`、`petUsed`、`petCapacity` |
| 地图与坐标 | `mapId`、`x`、`y`、`displayX`、`displayY` |
| 战斗属性（非负有限数，可含小数） | `attack`、`defence`、`magicAttack`、`magicDefence`、`hit`、`dodge`、`speed`、`critical`、`combo`、`counter`、`reborn`、`breakReborn`、`defy`、`resistDefy`、`resistCritical`、`criticalDamage`、`physicalReduction`、`magicReduction`、`physicalBoost`、`magicBoost`、`physicalMitigation`、`magicMitigation` |
| 列表与战斗状态 | `items` 为 `{id,count}` 数组，`quests` 为下述新旧任务混合数组；数组整体替换。`battle` 为 `{active,round}` 或 `null`，`active` 为布尔值。 |

`mapId` 改变时先清除旧 `mapName` 和两套坐标，再写入本次事件给出的字段。原始坐标与显示坐标独立，不互相推算，也不判断是否可通行。

合并后若上下限均已知，`hp`、`mp`、`sp` 不得超过各自最大值，`bagUsed`、`petUsed` 不得超过对应容量，任务进度不得超过目标。校验失败不消耗版本号。在此目录运行 `node --test` 可执行离线测试。

## 按条件 ID 导入任务进度

把下面一行作为文件回放导入，推进一次。任务 1420 的条件 1588 是蝴蝶（15/15），1589 是獠牙之主（11/15）。键的顺序无关紧要。

```jsonl
{"accountId":"A","serverId":"S","characterId":"C","revision":1,"kind":"snapshot","quests":[{"id":"1420","counts":{"1589":11,"1588":15}}]}
```

- 简写只允许 `id` 和 `counts`。任务 ID 为目录中的十进制字符串，`counts` 的键必须逐一对应全部条件行 ID，不是目标 ID 或数组下标。进度为 0 到所需数量的整数，不能用字符串、布尔值或 `null`。未知任务、无条件任务、缺项、多项、错码、混加字段或越界均使整次导入失败，保留上次回放及位置。
- 首次遇到简写时才读取相对引擎模块的 `../Data/QuestCatalog.json` 和 `../Data/CreatureCatalog.json`，成功后在进程内缓存。缺少资料不影响原有格式和内置示例。简写可与下述格式混排，展开后仍按原规则校验；增量传入 `quests` 时仍需提供完整任务列表。
- 从资料填写任务名、目标名（缺失显示“目标 #编号”）、所需数量与类型。有交付 NPC 时交付地图标为“未知”。仅击杀目标有唯一地图候选时显示“候选：地图名 #编号”；无候选或多个候选时省略地图。普通收集保持 `collect`，不推断击杀或掉落来源。

## 多目标任务（仅离线回放）

以下合成快照可作为一行 JSONL。交付地点和奖励仅用于展示，不执行游戏操作。

```jsonl
{"accountId":"A","serverId":"S","characterId":"C","revision":1,"kind":"snapshot","quests":[{"id":"q0","progress":1,"required":2},{"id":"q1","name":"药师委托","category":"悬赏","objectives":[{"name":"采集草药","map":"河谷","required":3,"progress":1},{"name":"送信","required":1,"completed":true}],"turnIn":{"npc":"药师","map":"村庄"},"reward":{"money":0,"experience":6717506267,"itemKnown":false}}]}
```

- 旧任务仍为 `{id,progress,required}`。新任务必填 `id`、`name` 和 `objectives`（1–32 项），可选文本 `category`。同一数组内任务 ID 不可重复，新旧格式混排也一样。不同角色可以复用 ID，不同任务的同名目标分别记录。
- 每个目标可选 `type`，仅接受 `kill`（击杀）、`killCollect`（击杀收集）、`collect`（普通收集）或 `other`（其他）。省略表示类型未知，不等于 `other`，也不根据名称推断。例如上面的“采集草药”未标类型；显式标注可写成 `{"name":"采集草药","type":"collect","required":3,"progress":1}`。
- 仅 `killCollect` 表示每击杀一次获得一件指定掉落，`progress` 记录已收集件数，不再叠加击杀数。`collect` 不指定击杀来源，不能据此推算击杀次数。导入 `tests/drop.jsonl` 后连续推进两次：虚构的雾蝶鳞粉从 1/3 变为 2/3，普通采集的星露草保持 1/3。回放只读取显式进度，不自动增加物品。
- 每个目标必填文本 `name` 和正安全整数 `required`，可选文本 `map`。`progress` 必须是 0 到 `required` 之间的整数；仅在 `completed: true` 时可省略。两者同时给出时，`completed` 必须是布尔值，且仅当进度达到目标时为真。
- 可选 `turnIn` 必须同时包含文本 `npc` 和 `map`。可选 `reward` 中的 `money`、`experience` 为非负安全整数，`itemKnown` 为布尔值，均可省略。
- 增量中不传 `quests` 表示不变；传入时整个任务数组替换，不能只发送变化的目标。传 `[]` 清空。任一任务或目标无效时整条事件不提交。
