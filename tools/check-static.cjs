'use strict';
// node tools/check-static.cjs <旧Data目录> <新Data目录>  (Node 24+)
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { tmpdir } = require('node:os');
const { execFileSync } = require('node:child_process');

function read(dir, file) {
  const rows = JSON.parse(fs.readFileSync(path.join(dir, file + '.json'), 'utf8'));
  assert.ok(Array.isArray(rows), `${file} 必须为数组`);
  return rows;
}
function unique(rows, key, label) {
  const index = new Map();
  for (const row of rows) {
    const id = key(row);
    assert.ok(!index.has(id), `${label} 重复：${id}`);
    index.set(id, row);
  }
  return index;
}
function byId(rows, label) {
  return unique(rows, row => {
    assert.ok(Number.isSafeInteger(row.id) && row.id > 0, `${label} 编号无效：${row.id}`);
    return row.id;
  }, label);
}
const pair = row => `${row.mapId}:${row.monsterId}`;
const sum = (rows, key) => rows.reduce((n, row) => n + row[key], 0);
const sorted = rows => [...rows].sort((a,b) => a-b);

function inspect(dir, baseline) {
  const tables = read(dir, 'TableIndex');
  const index = unique(tables, t => t.name, '表名');
  byId(tables, '表');
  assert.equal(index.size, baseline ? 39 : 86, '业务表数');
  assert.ok(!index.has('_tables'), '不应计入元数据表');
  for (const t of tables) {
    assert.ok(Number.isSafeInteger(t.actual) && t.actual >= 0 && Array.isArray(t.fields) && t.fields.length, t.name);
    assert.equal(t.complete, t.actual === t.declared, t.name);
    if (!baseline) assert.equal(t.complete, true, t.name);
  }
  assert.equal(sum(tables, 'actual'), baseline ? 41995 : 115625, '业务总行数');
  const quests = read(dir, 'QuestCatalog');
  const tasks = byId(quests, '任务');
  assert.equal(tasks.size, baseline ? 2455 : 5532, '任务总数');
  assert.equal(index.get('quest').actual, tasks.size);
  assert.equal(index.get('quest_require').actual, 4777);
  const linked = quests.filter(q => q.objectives.length);
  assert.equal(linked.length, baseline ? 1564 : 3847, '有条件的任务数');
  const conditions = byId(quests.flatMap(q => q.objectives.map(o => ({ ...o, qid: q.id }))), '条件');
  assert.equal(conditions.size, baseline ? 2086 : 4657, '已关联条件数');
  const creatures = read(dir, 'CreatureCatalog');
  const relations = unique(creatures, pair, '地图怪物关系');
  assert.equal(relations.size, baseline ? 341 : 358, '地图怪物关系数');
  assert.equal(sum(creatures, 'rows'), baseline ? 1123 : 1192, '地图怪物覆盖行数');
  assert.equal(index.get('map_creature').actual, 1192);
  const maps = new Map();
  for (const c of creatures) {
    assert.ok([c.mapId,c.monsterId,c.rows].every(n => Number.isSafeInteger(n) && n > 0), pair(c));
    if (!maps.has(c.monsterId)) maps.set(c.monsterId, []);
    maps.get(c.monsterId).push(c.mapId);
  }
  assert.deepEqual(creatures.filter(c => c.flags.includes('精英')).map(pair).sort(), ['16:288','35:294']);
  if (!baseline) {
    assert.deepEqual(sorted(new Set(creatures.filter(c => c.mapName === '').map(c => c.mapId))), [100,437,620]);
    assert.equal(new Set(creatures.map(c => c.mapId)).size, 83);
    const collection = [...conditions.values()].filter(o => o.category === '收集');
    assert.equal(collection.length, 2051, '收集条件数');
    assert.deepEqual(sorted(collection.filter(o => !o.name).map(o => o.targetId)), [3831,3832], '缺名收集编号');
    assert.equal(conditions.get(1580).name, '野猪肉');
    const tower = tasks.get(3981).objectives;
    assert.deepEqual(sorted(tower.map(o => o.id)), [3855,3856,3857,3859,3860]);
    for (const o of tower) assert.deepEqual(o.maps, [48,620], `3981 条件 ${o.id}`);
  }
  for (const o of conditions.values()) {
    const label = `任务 ${o.qid} 条件 ${o.id}`;
    assert.ok([o.kind,o.type,o.targetId,o.count].every(Number.isSafeInteger) && o.count > 0, label);
    const category = o.kind === 2 && o.type === 12 ? '击杀' : o.kind === 1 && o.type === 29 ? '收集' : '其他';
    assert.equal(o.category, category, label);
    assert.deepEqual(sorted(o.maps), category === '击杀' ? sorted(maps.get(o.targetId) || []) : [], label);
  }
  return { tasks, conditions, relations, quests };
}

function compare(old, next) {
  for (const [id, q] of old.tasks) {
    const n = next.tasks.get(id);
    assert.ok(n, `缺少旧任务 ${id}`);
    // 新增条件也会使原 counts 简写无法完整覆盖，不能只比较旧 ID 是否仍存在。
    assert.deepEqual(sorted(n.objectives.map(o => o.id)), sorted(q.objectives.map(o => o.id)), `旧任务 ${id} 条件集合`);
    for (const k of ['name','level','npc']) assert.equal(n[k], q[k], `旧任务 ${id} ${k}`);
  }
  for (const [id, o] of old.conditions) {
    const n = next.conditions.get(id);
    assert.ok(n, `缺少旧条件 ${id}`);
    for (const k of ['qid','kind','type','targetId','count','category']) assert.equal(n[k], o[k], `旧条件 ${id} ${k}`);
    for (const map of o.maps) assert.ok(n.maps.includes(map), `旧条件 ${id} 缺少地图 ${map}`);
  }
  for (const [key,c] of old.relations) {
    const n = next.relations.get(key);
    assert.ok(n, `缺少旧关系 ${key}`);
    for (const k of ['rows','flags','name']) assert.equal(n[k], c[k], `旧关系 ${key} ${k}`);
  }
}

function anomalies(dir, next) {
  const rows = byId(read(dir, 'UnlinkedConditions'), '未关联条件');
  assert.equal(rows.size, 120);
  for (const [id,row] of rows) {
    assert.ok(!next.conditions.has(id), `异常条件 ${id} 同时关联了任务`);
    if (id === 8780) {
      assert.equal(row.qid, null);
      assert.equal(row.reason, '缺少任务编号');
    } else {
      assert.ok(Number.isSafeInteger(row.qid) && !next.tasks.has(row.qid), `未关联条件 ${id} qid 异常`);
      assert.equal(row.reason, '任务不存在');
    }
  }
  assert.ok(rows.has(8780));
  assert.equal(rows.size + next.conditions.size, 4777);
}

// 仅复制仓库中的可信引擎代码；候选目录中只读取 JSON。每次独立进程避免复用旧目录缓存。
function replay(dir, quests) {
  const root = fs.mkdtempSync(path.join(tmpdir(), 'static-check-'));
  try {
    const runtime = path.join(root, 'Runtime');
    fs.mkdirSync(runtime);
    fs.mkdirSync(path.join(root, 'Data'));
    for (const file of ['master.mts','navigation.mts','catalog.mts','state.mts','demo.jsonl','linked.jsonl'])
      fs.copyFileSync(path.join(__dirname, '../Runtime', file), path.join(runtime, file));
    for (const file of ['QuestCatalog.json','CreatureCatalog.json'])
      fs.copyFileSync(path.join(dir, file), path.join(root, 'Data', file));
    const command = (type, text) => text === undefined ? { type } : { type, payload: { text } };
    const step = command('replay.next');
    const linked = fs.readFileSync(path.join(runtime, 'linked.jsonl'), 'utf8');
    const commands = [command('replay.demo'), ...Array(8).fill(step), command('replay.load', linked), step, step, step];
    const snapshot = quests => JSON.stringify({ accountId:'a',serverId:'s',characterId:'c',kind:'snapshot',revision:1,quests });
    const valid = quests.filter(q => q.objectives.length);
    const batches = [];
    for (let i=0; i<valid.length; i+=128) {
      const batch = valid.slice(i,i+128);
      batches.push(batch);
      commands.push(command('replay.load', snapshot(batch.map(q => ({ id:String(q.id),
        counts:Object.fromEntries(q.objectives.map(o => [o.id,o.count])) })))), step);
    }
    const empty = quests.find(q => !q.objectives.length);
    for (const bad of [{id:String(empty.id),counts:{}}, {id:'1420',counts:{1588:1}}, {id:'1420',counts:{1588:1,8780:1}}])
      commands.push(command('replay.load', snapshot([bad])), command('engine.status'));
    const input = commands.map((cmd,i) => JSON.stringify({ id:String(i), ...cmd })).join('\n');
    const output = execFileSync(process.execPath, ['master.mts'], { cwd:runtime, input, encoding:'utf8', timeout:30000, maxBuffer:16*1024*1024 });
    const replies = output.trim().split('\n').map(line => JSON.parse(line));
    assert.equal(replies.length, commands.length);
    replies.forEach((reply,i) => {
      assert.equal(reply.id,String(i));
      const negative = i >= commands.length-6 && commands[i].type === 'replay.load';
      assert.equal(reply.ok,!negative,`命令 ${i}: ${reply.error ?? '未拒绝异常'}`);
      if (negative) assert.deepEqual(replies[i+1].data,replies[i-1].data,'导入失败后应保留原状态');
    });
    assert.equal(replies[8].data.position,8);
    assert.equal(replies[8].data.total,8);
    assert.equal(replies[8].data.states.length,3);
    [11,12,15].forEach((count,i) => {
      const [a,b] = replies[10+i].data.states[0].quests;
      assert.deepEqual([a.id,b.id,a.objectives[1].progress,b.objectives[0].progress],['1420','1429',count,count]);
    });
    batches.forEach((batch,i) => {
      const result = replies[14+i*2].data.states[0].quests;
      assert.equal(result.length,batch.length);
      batch.forEach((q,j) => {
        assert.equal(result[j].id,String(q.id));
        assert.deepEqual(result[j].objectives.map(o => [o.type,o.progress,o.required,!!o.map]),
          q.objectives.map(o => [({击杀:'kill',收集:'collect',其他:'other'})[o.category],o.count,o.count,o.maps.length===1]),`展开 ${q.id}`);
      });
    });
    console.log(`回放通过：旧示例 8 步，联动 3 步，展开 ${valid.length} 项，异常回滚 3 次`);
  } finally { fs.rmSync(root, {recursive:true,force:true}); }
}

try {
  const args = process.argv.slice(2);
  if (args.length !== 2) throw new Error('用法：node tools/check-static.cjs <旧Data目录> <新Data目录>');
  const [before,after] = args;
  const old = inspect(before,true);
  console.log('旧基线通过：2455 任务，2086 条件，341 地图怪物关系');
  const next = inspect(after,false);
  compare(old,next);
  anomalies(after,next);
  replay(after,next.quests);
  console.log('PASS：86 表 / 115625 行；5532 任务 / 4657 条件 / 120 异常；358 关系 / 2 精英；3981 五项均保留 48、620');
} catch (error) {
  console.error('FAIL:',error.message);
  process.exitCode = 1;
}
