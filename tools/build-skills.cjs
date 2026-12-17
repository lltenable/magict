'use strict';
// Node 24+  node tools/build-skills.cjs <源库> [--check]
const { DatabaseSync } = require('node:sqlite');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

function integer(value) {
  assert.match(value, /^-?\d+$/, '静态库中的整数格式无效');
  const n = Number(value);
  assert.ok(n >= -2147483648 && n <= 2147483647, '字段超出 Int32 范围');
  return n;
}

function build(db) {
  const query = sql => db.prepare(sql).all();
  const classes = query(`SELECT id,name,classDescription,schoolDescription,startSkill
    FROM class ORDER BY CAST(id AS INTEGER)`).map(row => ({
    id: integer(row.id), name: row.name, description: row.classDescription,
    schoolDescription: row.schoolDescription,
    startSkillIds: row.startSkill.split('|').filter(Boolean).map(integer),
    skillIds: [], items: [], equipment: [],
  }));
  assert.equal(classes.length, 6, '职业表数量异常');
  assert.equal(new Set(classes.map(c => c.id)).size, classes.length, '职业 ID 重复');
  // 只识别两侧由 | 分隔的职业表主键。保留原文，不把 100、1@ 等特殊码解释成职业。
  const applicable = raw => classes.filter(c => raw.includes(`|${c.id}|`));
  const skills = query(`SELECT s.*, k.name kindName, t.name typeName, b.name buffName
    FROM skill s LEFT JOIN skill_kind k ON s.kind=k.id
    LEFT JOIN skill_type t ON s.type=t.id LEFT JOIN buff b ON s.buffId=b.id
    ORDER BY CAST(s.id AS INTEGER)`).map(row => {
    const id = integer(row.id);
    const linked = applicable(row.reqClass);
    for (const c of linked) c.skillIds.push(id);
    return {
      id, name: row.name, level: integer(row.level), reqLevel: integer(row.reqLevel),
      kind: integer(row.kind), kindName: row.kindName, type: integer(row.type), typeName: row.typeName,
      reqClass: row.reqClass, classIds: linked.map(c => c.id),
      description: row.description, info: row.info,
      useMp: row.useMp, useHp: row.useHp, useSp: row.useSp,
      useItemType: integer(row.useItemType), useItemId: integer(row.useItemId), useItemNum: integer(row.useItemNum),
      targetType: integer(row.targetType), targetNum: integer(row.targetNum),
      buffId: integer(row.buffId), buffName: row.buffName, buffRate: integer(row.buffRate), buffRound: row.buffRound,
    };
  });
  const skillIds = new Set(skills.map(s => s.id));
  assert.equal(skills.length, 4922, '技能数量异常');
  assert.equal(skillIds.size, skills.length, '技能 ID 重复');
  for (const c of classes) {
    for (const id of c.startSkillIds) assert.ok(skillIds.has(id), `职业 ${c.id} 缺少初始技能 ${id}`);
  }
  // 道具与装备模板编号可相同，分别建立职业索引。
  for (const [table, key] of [['item_template', 'items'], ['equipt_template', 'equipment']]) {
    const seen = new Set();
    for (const row of query(`SELECT id,name,reqClass FROM ${table} ORDER BY CAST(id AS INTEGER)`)) {
      const id = integer(row.id);
      assert.ok(!seen.has(id), `${table} 编号重复 ${id}`);
      seen.add(id);
      for (const c of applicable(row.reqClass)) c[key].push({ id, name: row.name });
    }
  }
  return { skills, classes };
}

function main([source, option, ...rest]) {
  if (!source || source.startsWith('-') || (option !== undefined && option !== '--check') || rest.length)
    throw new Error('用法：node tools/build-skills.cjs <源库> [--check]');
  const output = path.resolve(__dirname, '../Data/SkillCatalog.json');
  const db = new DatabaseSync(source, { readOnly: true });
  let data;
  try {
    db.exec('BEGIN');
    data = build(db);
  } finally { db.close(); }
  const text = JSON.stringify(data) + '\n';
  if (option === '--check') {
    if (fs.readFileSync(output, 'utf8').replace(/\r\n/g, '\n') !== text)
      throw new Error('SkillCatalog.json 与源库不一致');
  } else fs.writeFileSync(output, text);
  console.log(`${option ? '校验' : '生成'}成功，${data.skills.length} 个技能，${data.classes.length} 个职业`);
  for (const c of data.classes) console.log(`${c.name} 技能 ${c.skillIds.length}，物品 ${c.items.length}，装备 ${c.equipment.length}`);
}
try { main(process.argv.slice(2)); }
catch (error) { console.error(error.message); process.exitCode = 1; }
