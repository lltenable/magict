'use strict';
const fs = require('node:fs');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');

const [source, option, ...extra] = process.argv.slice(2);
if (!source || source.startsWith('--') || (option !== undefined && option !== '--check') || extra.length)
    throw new Error('用法：node tools/build-places.cjs <源库> [--check]');
const output = path.join(__dirname, '../Data/PlaceCatalog.json');

// 原库数字以 TEXT 保存；拒绝空串隐式变成 0、截断或溢出。
function integer(value) {
    const n = Number(value);
    if (!/^-?\d+$/.test(String(value)) || !Number.isInteger(n) || n < -2147483648 || n > 2147483647)
        throw new TypeError(`无效整数：${value}`);
    return n;
}

function build(db) {
    function entities(table, fields = '') {
        const rows = db.prepare(`SELECT id, name ${fields ? ', ' + fields : ''} FROM ${table} ORDER BY CAST(id AS INTEGER)`).all();
        let last = 0;
        for (const row of rows) {
            for (const key of Object.keys(row)) {
                if (key === 'name' || key === 'qidRaw') {
                    if (typeof row[key] !== 'string') throw new Error(`${table}.${key} 非文本`);
                } else if (key === 'mapId' && (row[key] === '' || row[key] === null)) row[key] = null;
                else row[key] = integer(row[key]);
            }
            if (row.id <= last) throw new Error(`${table} ID 无效或重复：${row.id}`);
            last = row.id;
        }
        if (!rows.length) throw new Error(`${table} 缺少数据`);
        return rows;
    }
    const creatures = new Map(entities('creature').map(c => [c.id, c.name]));
    // 直接从关联表读取，避免内连接丢失缺图记录；NPC 关联不外推为地图出现。
    function relations(table, field, key) {
        const rows = db.prepare(`SELECT ${field} AS owner, cid FROM ${table}`).all();
        const pairs = new Map();
        for (const row of rows) {
            const owner = integer(row.owner), monsterId = integer(row.cid);
            const pair = `${owner}:${monsterId}`;
            const entry = pairs.get(pair);
            if (entry) entry.rows++;
            else pairs.set(pair, { [key]: owner, monsterId, name: creatures.get(monsterId) ?? null, rows: 1 });
        }
        return [...pairs.values()].sort((a, b) => a[key] - b[key] || a.monsterId - b.monsterId);
    }
    return {
        version: 1,
        maps: entities('map', 'width, height, level'),
        npcs: entities('npc', 'posMapId AS mapId, posX AS x, posY AS y, qid AS qidRaw'),
        quests: entities('quest', 'startNpc, finishNpc'),
        loops: entities('quest_loop', 'nid AS npcId'),
        mapCreatures: relations('map_creature', 'mid', 'mapId'),
        npcCreatures: relations('npc_creature', 'nid', 'npcId'),
    };
}

const db = new DatabaseSync(source, { readOnly: true });
let catalog;
try {
    db.exec('BEGIN');
    catalog = build(db);
} finally { db.close(); }
const text = JSON.stringify(catalog, null, 2) + '\n';
if (option === '--check') {
    if (fs.readFileSync(output, 'utf8').replace(/\r\n/g, '\n') !== text) throw new Error('PlaceCatalog.json 与源库不一致');
} else fs.writeFileSync(output, text);
console.log(Object.entries(catalog).filter(([,v]) => Array.isArray(v)).map(([k,v]) => `${k}=${v.length}`).join(' '));
