'use strict';
// Node 24+，node tools/build-goods.cjs [静态库路径] [--check]
const { DatabaseSync } = require('node:sqlite');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

function integer(value) {
  assert.match(value, /^-?\d+$/, '静态资料中的整数无效');
  const n = Number(value);
  assert.ok(Number.isSafeInteger(n) && n >= -2147483648 && n <= 2147483647, '字段超出 Int32 范围');
  return n;
}

function build(db) {
  const all = sql => db.prepare(sql).all();
  const names = new Map(all('SELECT id,name FROM class').map(row => [row.id,row.name]));
  function good(row, equipment) {
    const classes = row.reqClass.split('|').filter(Boolean).map(id => names.has(id) ? `${id} ${names.get(id)}` : id);
    const attributes = [];
    function add(label, code, value) {
      if (code !== '0' || value !== '0') attributes.push(`${label} #${code} = ${value}`);
    }
    if (equipment) {
      add('主属性', row.mainProp1, row.mainPropNum1);
      add('主属性', row.mainProp2, row.mainPropNum2);
      add('属性', row.prop1, row.propNum1);
      add('属性', row.prop2, row.propNum2);
      add('激活属性', row.activePropType, row.activePropNum);
    } else {
      // proplNum 是原表的字段名。
      add('属性', row.propType, row.proplNum);
    }
    return {
      id: integer(row.id), name: row.name, kind: integer(row.kind), type: integer(row.type),
      description: row.description, itemLevel: integer(row.itemLevel), reqLevel: integer(row.reqLevel),
      classes, attributes,
    };
  }
  const items = all('SELECT * FROM item_template ORDER BY CAST(id AS INTEGER)').map(row => good(row,false));
  const equipment = all('SELECT * FROM equipt_template ORDER BY CAST(id AS INTEGER)').map(row => good(row,true));
  // 以掉落行作主键。类型 29 对应道具，避免用同编号装备补名或将无任务行过滤掉。
  const drops = all(`SELECT l.*,c.name monsterName,i.name itemName,q.name questName
    FROM creature_loot l
    LEFT JOIN creature c ON c.id=l.cid
    LEFT JOIN item_template i ON l.type='29' AND i.id=l.itemId
    LEFT JOIN quest q ON q.id=l.qid
    ORDER BY CAST(l.id AS INTEGER)`).map(row => ({
      id: integer(row.id), monsterId: integer(row.cid), monsterName: row.monsterName,
      type: integer(row.type), itemId: integer(row.itemId), itemName: row.itemName,
      questId: integer(row.qid), questName: row.questName,
      rate: integer(row.rate), quality: integer(row.quality), b: integer(row.b),
    }));
  for (const [rows, expected] of [[items,6568],[equipment,1891],[drops,1678]]) {
    assert.equal(rows.length, expected, '静态库行数不符');
    assert.equal(new Set(rows.map(r => r.id)).size, expected, '重复行编号');
  }
  return { items, equipment, drops };
}

function main(args) {
  const check = args.includes('--check');
  const files = args.filter(a => a !== '--check');
  if (files.length > 1 || files[0]?.startsWith('-')) throw new Error('用法：node tools/build-goods.cjs [静态库路径] [--check]');
  const source = files[0] ?? 'D:/harness工作区/mcgame-data/build/mcgame_data.sqlite';
  const file = path.resolve(__dirname, '../Data/GoodsCatalog.json');
  const db = new DatabaseSync(source, {readOnly:true});
  let data;
  try {
    db.exec('BEGIN');
    data = build(db);
  } finally { db.close(); }
  const json = JSON.stringify(data) + '\n';
  if (check) {
    if (fs.readFileSync(file,'utf8').replace(/\r\n/g,'\n') !== json) throw new Error('GoodsCatalog.json 与只读静态库不一致');
  } else {
    fs.writeFileSync(file,json);
  }
  console.log(`${check ? '校验' : '生成'}成功：物品 ${data.items.length}，装备 ${data.equipment.length}，掉落 ${data.drops.length}`);
}
try { main(process.argv.slice(2)); }
catch (error) { console.error(error.message); process.exitCode = 1; }
