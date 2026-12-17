'use strict';
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

const data = path.resolve(__dirname, '../Data');
const columns = new Map([
  ['quest', ['id', 'name', 'minLevel', 'finishNpc']],
  ['quest_require', ['id', 'qid', 'kind', 'type', 'itemId', 'num']],
  ['npc', ['id', 'name']], ['creature', ['id', 'name']],
]);

function integer(s) {
  if (!/^-?\d+$/.test(s)) return null;
  const n = Number(s);
  return n >= -2147483648 && n <= 2147483647 ? n : null;
}

function label(s) {
  const text = s.replaceAll('&gt;', '>').replaceAll('&#13;', ' ').trim();
  // Only accept display labels, never narrative, markup, script or link fields.
  if (!/^[\p{Script=Han}A-Za-z0-9【】 ()（）·|>！？“”\[\]ⅠⅡⅢ-]{1,64}$/u.test(text) || /\d{7}/.test(text)) return null;
  return text;
}

function attributes(line, wanted) {
  const result = Object.create(null);
  for (const [, key, value] of line.matchAll(/\s(\w+)="([^"]*)"/g)) {
    if (!wanted.includes(key)) continue;
    assert(!Object.hasOwn(result, key));
    result[key] = value;
  }
  return result;
}

// Restricted export dialect: a table root, one self-closing row per line.
function extractTables(source) {
  const tables = new Map();
  const entries = JSON.parse(fs.readFileSync(source, 'utf8').replace(/^\uFEFF/, ''));
  for (const entry of entries) {
    const body = entry?.response_body;
    if (typeof body !== 'string') continue;
    const header = body.match(/^\s*(?:<\?xml[^>]*\?>\s*)?<table\s[^>]*>/);
    if (!header) continue;
    const { name, rows } = attributes(header[0], ['name', 'rows']);
    const keys = columns.get(name);
    if (!keys) continue;
    assert(!tables.has(name)); // Ambiguous revisions must not be combined.
    const records = new Map();
    for (const line of body.split(/\r?\n/)) {
      if (!/^\s*<r\s[^<>]*\/>\s*$/.test(line)) continue;
      const row = attributes(line, keys);
      const id = integer(row.id);
      assert(id > 0 && !records.has(id));
      records.set(id, row);
    }
    const declared = integer(rows);
    const closed = /<\/table>\s*$/.test(body);
    assert(records.size > 0 && records.size <= declared && (!closed || records.size === declared));
    if (name === 'quest_require' || name === 'npc') assert(closed);
    console.log(name, { declared, complete: records.size, missing: declared - records.size, closed });
    tables.set(name, records);
  }
  assert.equal(tables.size, columns.size);
  return tables;
}

function build(source) {
  const tables = extractTables(source);
  const maps = new Map();
  for (const { mapId, monsterId, name } of JSON.parse(fs.readFileSync(path.join(data, 'CreatureCatalog.json'), 'utf8'))) {
    assert(Number.isSafeInteger(mapId) && mapId > 0);
    assert.equal(tables.get('creature').get(monsterId)?.name, name);
    if (!maps.has(monsterId)) maps.set(monsterId, new Set());
    maps.get(monsterId).add(mapId);
  }
  const candidates = id => Array.from(maps.get(id) ?? []).sort((a,b) => a-b);
  const quests = new Map();
  for (const [id, row] of tables.get('quest')) {
    const name = label(row.name);
    assert(name);
    const min = integer(row.minLevel);
    const npc = tables.get('npc').get(integer(row.finishNpc));
    quests.set(id, { id, name, level: min > 0 ? min : null, npc: npc ? label(npc.name) : null, objectives: [] });
  }
  let missingId = 0, unmatched = 0;
  const unknown = new Set();
  for (const [id, row] of tables.get('quest_require')) {
    const qid = integer(row.qid);
    if (qid === null || qid <= 0) { missingId++; continue; }
    const quest = quests.get(qid);
    if (!quest) { unmatched++; unknown.add(qid); continue; }
    const kind = integer(row.kind), type = integer(row.type);
    assert(kind !== null && type !== null);
    const targetId = integer(row.itemId), count = integer(row.num);
    const obj = { id, kind, type, targetId, name: null, count, maps: [], category: '其他' };
    if (kind === 2 && type === 12) {
      obj.category = '击杀';
      const creature = tables.get('creature').get(targetId);
      if (creature) obj.name = label(creature.name);
      obj.maps = candidates(targetId);
    } else if (kind === 1 && type === 29) {
      obj.category = '收集';
      // Explicit cross-references only; see docs/悬赏掉落核对.md. No generic item-to-creature ID join.
      if (targetId === 1021) obj.name = '野猪肉';
      if (targetId === 1022) obj.name = '野猪牙';
    }
    quest.objectives.push(obj);
  }
  const catalog = [...quests.values()].sort((a,b) => a.id-b.id);
  for (const quest of catalog) quest.objectives.sort((a,b) => a.id-b.id);
  const all = catalog.flatMap(q => q.objectives);
  assert.equal(all.length + missingId + unmatched, tables.get('quest_require').size);
  console.log({ tasks: catalog.length, empty: catalog.filter(q => !q.objectives.length).length,
    noNpc: catalog.filter(q => !q.npc).length, linked: all.length, unmatched, unknownQuestIds: unknown.size,
    missingId, unlinked: unmatched + missingId, unnamed: all.filter(o => !o.name).length,
    withMaps: all.filter(o => o.maps.length).length });
  for (const category of ['击杀', '收集', '其他']) {
    const subset = all.filter(o => o.category === category);
    console.log(category, { total: subset.length, named: subset.filter(o => o.name).length,
      mapped: subset.filter(o => o.maps.length).length });
  }
  return catalog;
}

try {
  const output = path.join(data, 'QuestCatalog.json');
  assert(process.argv[2] && path.resolve(process.argv[2]).toLowerCase() !== output.toLowerCase());
  const catalog = build(process.argv[2]);
  const text = '[\n' + catalog.map(q => '  ' + JSON.stringify(q)).join(',\n') + '\n]\n';
  if (process.argv[3] === '--check') assert(fs.readFileSync(output, 'utf8').replace(/\r\n/g, '\n') === text);
  else { assert.equal(process.argv.length, 3); fs.writeFileSync(output, text, 'utf8'); }
} catch {
  console.error('任务资料库生成或校验失败，请检查输入、静态表版本及怪物索引。');
  process.exitCode = 1;
}
