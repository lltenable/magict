'use strict';
// Offline projection only. No dependency on the previous JSON output or on a player database.
const fs = require('node:fs');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');
const { randomUUID } = require('node:crypto');
const assert = require('node:assert/strict');

// Keep existing display labels stable, including labels explicitly marked as uncertain.
const purposes = {
  creature: '怪物模板', creature_skill: '怪物与技能关联', map_creature: '地图与怪物关联',
  npc: 'NPC 模板与商店关联', quest: '任务名称、等级与起止 NPC', quest_award: '任务奖励',
  quest_require: '任务目标条件', sceneitem_instance: '场景物件位置', sceneitem_template: '场景物件模板',
  skill: '技能等级与使用条件', quest_loop: '循环任务与刷新', title: '称号（推定）', quest_pre: '任务前置条件',
  buff: '状态效果与目标类型', feast: '宴会（推定）', achievement: '成就与奖励', achievement_require: '成就条件',
  mineral_template: '矿物模板与消耗', diary: '日记与跳转（推定）', fairy_tempalte: '精灵属性模板（推定）',
  stars_template: '星级属性模板（推定）', pet_soul: '宠物魂属性与经验', mount_dress: '坐骑装扮与资源',
  medal: '勋章等级与属性', pet_talent: '宠物天赋与属性', artifact: '神器等级与属性（推定）',
  recipe: '配方分类与开放标记', sublimation: '升华属性（推定）', sublimation_pet: '宠物升华属性（推定）',
  awakening: '觉醒属性与点数', awakening_skill: '觉醒技能与点数消耗', deco_hole: '装饰孔位与升级消耗（推定）',
  deco_rune: '装饰符文与升级（推定）', deco_show: '装饰展示与套装（推定）', rune_chip: '符文碎片与数量',
  pet_stone: '宠物石升级与分解', map: '地图名称与尺寸', creature_loot: '怪物与掉落条件',
  equipt_template: '装备模板', item_template: '物品模板', npc_creature: 'NPC 与怪物关联（推定）',
  npc_skill: 'NPC 与技能关联（推定）', shop: '商店（推定）', shop_slot: '商店货位（推定）',
};

function number(value, min = 1) {
  assert(/^-?\d+$/.test(String(value)), '缺少整数或数字格式无效');
  const n = Number(value);
  assert(n >= min && n <= 2147483647, '数字超出索引范围');
  return n;
}

function indexTables(db) {
  const physical = new Set(db.prepare("SELECT name FROM sqlite_schema WHERE type='table' AND name <> '_tables'").all().map(x=>x.name));
  const ids = new Set();
  const cols = db.prepare('SELECT name FROM pragma_table_info(?)');
  const tables = db.prepare('SELECT id,name,declared_rows,parsed_rows,columns FROM _tables').all().map(row => {
    const id = number(row.id), name = row.name;
    assert(/^[a-zA-Z_]\w*$/.test(name) && physical.delete(name) && !ids.has(id), '表名或编号不唯一');
    ids.add(id);
    const declared = number(row.declared_rows, 0);
    const actual = db.prepare(`SELECT count(*) AS n FROM "${name}"`).get().n;
    const fields = cols.all(name).map(c=>c.name).sort();
    assert(actual === number(row.parsed_rows, 0) && fields.length === number(row.columns), '表行列与元数据不符');
    const purpose = Object.hasOwn(purposes, name) ? purposes[name] : '未知（需核实）';
    return { id, name, declared, actual, complete: declared === actual, fields, purpose };
  });
  assert(!physical.size && tables.every(t=>t.complete), '业务表不全或截断');
  return tables.sort((a,b)=>a.id-b.id);
}

function project(db) {
  const tables = indexTables(db);
  function keyed(sql) {
    const rows = new Map();
    for (const row of db.prepare(sql).iterate()) {
      const id = number(row.id);
      assert(!rows.has(id), '业务主键重复');
      rows.set(id, row);
    }
    return rows;
  }
  function names(table) {
    const result = new Map();
    for (const [id, row] of keyed(`SELECT id,name FROM "${table}"`)) {
      const text = row.name?.replace(/[\x00-\x1f\x7f]+/g,' ').trim();
      if (text) result.set(id, text);
    }
    return result;
  }
  const maps = names('map'), creatures = names('creature'), npcs = names('npc'), items = names('item_template');
  const pairs = new Map(), candidates = new Map();
  for (const r of keyed('SELECT id,mid,cid,bossFlag,uniqueFlag FROM map_creature').values()) {
    const mapId = number(r.mid), monsterId = number(r.cid), key = `${mapId}:${monsterId}`;
    const name = creatures.get(monsterId);
    assert(name, '地图关系缺少怪物模板');
    const pair = pairs.get(key) ?? { mapId, mapName: maps.get(mapId) ?? '', monsterId, name,
      flags: monsterId === 483 ? '共享模板483' : '无特殊标记', rows: 0 };
    if (number(r.bossFlag,0) || number(r.uniqueFlag,0)) pair.flags = '特殊标记';
    pair.rows++;
    pairs.set(key, pair);
    if (!candidates.has(monsterId)) candidates.set(monsterId, new Set());
    candidates.get(monsterId).add(mapId);
  }
  for (const [key, name] of [['16:288','光舞幻蝶'],['35:294','愤怒之王']]) {
    const row = pairs.get(key);
    assert(row?.name === name && row.flags === '特殊标记', '已确认精英需人工复核');
    row.flags += ' · 已确认精英';
  }
  const monsters = [...pairs.values()].sort((a,b)=>a.mapId-b.mapId || a.monsterId-b.monsterId);
  const quests = new Map();
  for (const [id, row] of keyed('SELECT id,name,minLevel,finishNpc FROM quest')) {
    const name = row.name?.trim();
    assert(name, '任务名称为空');
    const level = number(row.minLevel);
    const npc = npcs.get(number(row.finishNpc,-1)) ?? null;
    quests.set(id, { id, name, level, npc, objectives: [] });
  }
  const exceptions = [];
  for (const [id, row] of keyed('SELECT id,qid,kind,type,itemId,num FROM quest_require')) {
    const qid = row.qid == null || row.qid === '' ? null : number(row.qid);
    const task = quests.get(qid);
    if (!task) {
      exceptions.push({ id, qid, reason: qid === null ? '缺少任务编号' : '任务不存在' });
      continue;
    }
    const kind = number(row.kind), type = number(row.type), targetId = number(row.itemId), count = number(row.num);
    const kill = kind === 2 && type === 12, collect = kind === 1 && type === 29;
    const category = kill ? '击杀' : collect ? '收集' : '其他';
    const name = (kill ? creatures : collect ? items : null)?.get(targetId) ?? null;
    const locations = kill ? [...(candidates.get(targetId) ?? [])].sort((a,b)=>a-b) : [];
    task.objectives.push({ id, kind, type, targetId, name, count, maps: locations, category });
  }
  const tasks = [...quests.values()].sort((a,b)=>a.id-b.id);
  for (const task of tasks) task.objectives.sort((a,b)=>a.id-b.id);
  exceptions.sort((a,b)=>a.id-b.id);
  return { TableIndex: tables, QuestCatalog: tasks, CreatureCatalog: monsters, UnlinkedConditions: exceptions };
}

function verify({ TableIndex: tables, QuestCatalog: tasks, CreatureCatalog: monsters, UnlinkedConditions: exceptions }) {
  const objectives = tasks.flatMap(t=>t.objectives);
  assert.deepEqual([tables.length,tasks.length,objectives.length,monsters.length,exceptions.length],[86,5532,4657,358,120]);
  assert.equal(objectives.length + exceptions.length, tables.find(t=>t.name==='quest_require').actual);
  assert.deepEqual(exceptions.filter(e=>e.qid===null).map(e=>e.id),[8780]);
  assert.deepEqual([...new Set(monsters.filter(m=>!m.mapName).map(m=>m.mapId))],[100,437,620]);
  assert.deepEqual(monsters.filter(m=>m.flags==='共享模板483').map(m=>m.mapId),[16,35]);
  const objectivesFor = id => tasks.find(q=>q.id===id).objectives;
  const mixed = objectivesFor(3981).filter(o=>o.maps.includes(620));
  assert.deepEqual(mixed.map(o=>o.id),[3855,3856,3857,3859,3860]);
  for (const o of mixed) assert.deepEqual(o.maps,[48,620]);
  assert.deepEqual([1415,1420,1429].flatMap(objectivesFor).map(o=>[o.id,o.name,o.count,o.maps]),[
    [1580,'野猪肉',20,[]],[1588,'蝴蝶',15,[16]],[1589,'獠牙之主',15,[35]],[1598,'獠牙之主',20,[35]]]);
  return { tables:tables.length, tasks:tasks.length, linked:objectives.length, unlinked:exceptions.length,
    pairs:monsters.length, empty:tasks.filter(q=>!q.objectives.length).length,
    single:objectives.filter(o=>o.maps.length===1).length, multi:objectives.filter(o=>o.maps.length>1).length };
}

function main() {
  const [source, output, check] = process.argv.slice(2);
  assert(source && output && process.argv.length <= 5 && (!check || check==='--check'), '用法：node tools/build-static.cjs <sqlite> <候选目录> [--check]');
  const db = new DatabaseSync(source, { readOnly: true, allowExtension: false });
  let result;
  try {
    db.exec('PRAGMA query_only=ON; PRAGMA trusted_schema=OFF; BEGIN');
    assert.equal(db.prepare('PRAGMA quick_check').get().quick_check, 'ok');
    result = project(db);
  } finally { db.close(); }
  const summary = verify(result);
  const repositoryData = path.resolve(__dirname,'../Data');
  if (!check) {
    assert.notEqual(path.resolve(output).toLowerCase(),repositoryData.toLowerCase(),'禁止直接覆盖仓库 Data');
    fs.mkdirSync(output,{recursive:true});
  }
  const directory = fs.realpathSync(output);
  if (!check && fs.existsSync(repositoryData)) assert.notEqual(directory.toLowerCase(), fs.realpathSync(repositoryData).toLowerCase(), '禁止直接覆盖仓库 Data');
  for (const [name,rows] of Object.entries(result)) {
    const file = path.join(directory,`${name}.json`);
    const text = '[\n'+rows.map(r=>'  '+JSON.stringify(r)).join(',\n')+'\n]\n';
    assert.notEqual(file.toLowerCase(),fs.realpathSync(source).toLowerCase());
    if (check) {
      if (fs.readFileSync(file,'utf8').replace(/\r\n/g,'\n')!==text) throw new Error(`${name} 与重建结果不一致`);
    } else {
      const temporary = file+'.'+randomUUID()+'.tmp';
      try { fs.writeFileSync(temporary,text,{flag:'wx'}); fs.renameSync(temporary,file); }
      finally { fs.rmSync(temporary,{force:true}); }
    }
  }
  console.log(check?'CHECK OK':'BUILD OK',JSON.stringify(summary));
}
try { main(); } catch (error) { console.error('静态索引处理失败：',error.message); process.exitCode=1; }
