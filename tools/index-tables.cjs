'use strict';
const fs = require('node:fs');
const path = require('node:path');

// 用途仅用于检索，不解读枚举值或缩写字段。
const purposes = new Map(Object.entries({
  npc: 'NPC 模板与商店关联', creature: '怪物模板', creature_skill: '怪物与技能关联',
  map_creature: '地图与怪物关联', sceneitem_template: '场景物件模板', sceneitem_instance: '场景物件位置',
  quest: '任务名称、等级与起止 NPC', quest_pre: '任务前置条件', quest_require: '任务目标条件',
  quest_award: '任务奖励', quest_loop: '循环任务与刷新', achievement: '成就与奖励',
  achievement_require: '成就条件', awakening: '觉醒属性与点数', awakening_skill: '觉醒技能与点数消耗',
  fairy_tempalte: '精灵属性模板（推定）', mineral_template: '矿物模板与消耗', title: '称号（推定）',
  diary: '日记与跳转（推定）', feast: '宴会（推定）', pet_soul: '宠物魂属性与经验',
  buff: '状态效果与目标类型', skill: '技能等级与使用条件', medal: '勋章等级与属性',
  deco_rune: '装饰符文与升级（推定）', pet_talent: '宠物天赋与属性', rune_chip: '符文碎片与数量',
  recipe: '配方分类与开放标记', pet_stone: '宠物石升级与分解', deco_show: '装饰展示与套装（推定）',
  deco_hole: '装饰孔位与升级消耗（推定）', stars_template: '星级属性模板（推定）',
  mount_dress: '坐骑装扮与资源', artifact: '神器等级与属性（推定）',
  sublimation: '升华属性（推定）', sublimation_pet: '宠物升华属性（推定）',
}));

// 只识别此导出的单表 XML 子集。不解析实体、外部资源或脚本。
function attributes(text) {
  const result = new Map();
  const attr = /\s+([A-Za-z_]\w*)\s*=\s*(?:"([^"<]*)"|'([^'<]*)')/y;
  let pos = 0;
  while (pos < text.length) {
    attr.lastIndex = pos;
    const m = attr.exec(text);
    if (!m) return text.slice(pos).trim() ? null : result;
    if (result.has(m[1])) return null;
    result.set(m[1], m[2] ?? m[3]);
    pos = attr.lastIndex;
  }
  return result;
}

function number(value) {
  if (!/^\d+$/.test(value) || Number(value) > 2147483647) throw new Error();
  return Number(value);
}

function inspectTable(body) {
  if (typeof body !== 'string') return null;
  const open = /^\s*(?:<\?xml\s[^>]*\?>\s*)?<table\b([^<>]*)>/.exec(body);
  if (!open) return null;
  const header = attributes(open[1]);
  if (!header?.has('id') || !header.has('rows') || !header.has('name')) return null;
  const name = header.get('name');
  if (!/^[A-Za-z_]\w{0,63}$/.test(name)) throw new Error();
  const id = number(header.get('id')), declared = number(header.get('rows'));
  const fields = new Set();
  let actual = 0, valid = true;
  const content = body.slice(open[0].length);
  const close = /<\/table\s*>\s*$/.exec(content);
  const rows = close ? content.slice(0, close.index) : content;
  for (const line of rows.split(/\r\n?|\n/)) {
    if (!line.trim()) continue;
    const match = /^\s*<r\b([^<]*)\/>\s*$/.exec(line);
    const attrs = match && attributes(match[1]);
    if (!attrs?.has('id')) { valid = false; continue; }
    for (const key of attrs.keys()) fields.add(key);
    actual++;
  }
  return { id, name, declared, actual, complete: !!close && valid && actual === declared,
    fields: [...fields].sort(), purpose: purposes.get(name) ?? '未知（需核实）' };
}

function indexTables(entries) {
  if (!Array.isArray(entries)) throw new Error();
  const tables = entries.map(entry => inspectTable(entry?.response_body)).filter(Boolean);
  if (!tables.length) throw new Error();
  return tables.sort((a, b) => a.id - b.id || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
}

module.exports = { indexTables, inspectTable };
if (require.main === module) {
  try {
    const [, , source, option] = process.argv;
    if (!source || (option && option !== '--check')) throw new Error();
    const tables = indexTables(JSON.parse(fs.readFileSync(source, 'utf8').replace(/^\uFEFF/, '')));
    const output = path.resolve(__dirname, '../Data/TableIndex.json');
    const data = '[\n' + tables.map(t => '  ' + JSON.stringify(t)).join(',\n') + '\n]\n';
    if (option === '--check') {
      if (fs.readFileSync(output, 'utf8').replace(/\r\n/g, '\n') !== data) throw new Error();
    } else {
      fs.mkdirSync(path.dirname(output), { recursive: true });
      fs.writeFileSync(output, data, 'utf8');
    }
    console.log({ tables: tables.length, complete: tables.filter(t => t.complete).length,
      declared: tables.reduce((s,t) => s+t.declared, 0), actual: tables.reduce((s,t) => s+t.actual, 0),
      unknown: tables.filter(t => !purposes.has(t.name)).length });
  } catch {
    console.error('索引失败：请检查输入格式、文件权限或索引一致性。');
    process.exitCode = 1;
  }
}
