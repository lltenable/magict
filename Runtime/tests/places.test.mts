import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

type Entity = { id: number; name: string };
type Pair = { monsterId: number; name: string | null; rows: number };
const data: {
    version: number;
    maps: (Entity & { width: number; height: number; level: number })[];
    npcs: (Entity & { mapId: number | null; x: number; y: number; qidRaw: string })[];
    quests: (Entity & { startNpc: number; finishNpc: number })[];
    loops: (Entity & { npcId: number })[];
    mapCreatures: (Pair & { mapId: number })[];
    npcCreatures: (Pair & { npcId: number })[];
} = JSON.parse(readFileSync(new URL('../../Data/PlaceCatalog.json', import.meta.url), 'utf8'));
const { maps, npcs, quests, loops, mapCreatures, npcCreatures } = data;
const npcIds = new Set(npcs.map(n => n.id));
const mapIds = new Set(maps.map(m => m.id));

test('原表实体按数字 ID 排序，保留重名位置、空名称及空与零地图之别', () => {
    assert.equal(data.version, 1);
    assert.deepEqual([maps.length, npcs.length, quests.length, loops.length], [239, 2015, 5532, 11]);
    for (const entities of [maps, npcs, quests, loops]) {
        let last = 0;
        for (const row of entities) {
            assert.ok(Number.isInteger(row.id) && row.id > last);
            last = row.id;
        }
    }
    assert.equal(npcs.filter(n => n.name === '').length, 9);
    assert.equal(npcs.filter(n => n.mapId === null).length, 19);
    assert.equal(npcs.filter(n => n.mapId === 0).length, 45);
    assert.deepEqual(npcs.filter(n => [2016,2619,2620].includes(n.id)).map(n => [n.name, n.mapId]),
        [75,611,612].map(id => ['PK赛传送使者', id]));
    assert.ok(npcs.every(n => Number.isInteger(n.x) && Number.isInteger(n.y) && typeof n.qidRaw === 'string'));
});

test('按接取和交付字段分别关联 NPC 位置，保留双角色及独立循环任务', () => {
    assert.deepEqual(quests[0], { id: 1, name: '开始实习', startNpc: 240, finishNpc: 231 });
    assert.deepEqual([quests[0].startNpc, quests[0].finishNpc].map(id => {
        const n = npcs.find(row => row.id === id)!;
        return [n.name, maps.find(m => m.id === n.mapId)?.name, n.x, n.y];
    }), [['新手指导员','出云村',275,1052], ['村长史托菲','出云村',389,893]]);
    assert.equal(quests.filter(q => npcIds.has(q.startNpc)).length, 2621);
    assert.equal(quests.filter(q => npcIds.has(q.finishNpc)).length, 4931);
    assert.equal(quests.filter(q => npcIds.has(q.startNpc) && q.startNpc === q.finishNpc).length, 1484);
    assert.deepEqual(loops[0], { id: 1, name: '60环任务', npcId: 48 });
});

test('地图与 NPC 怪物独立聚合；缺图不丢失关系也不生成地图', () => {
    assert.equal(new Set(mapCreatures.map(r => `${r.mapId}:${r.monsterId}`)).size, 358);
    assert.equal(new Set(npcCreatures.map(r => `${r.npcId}:${r.monsterId}`)).size, 743);
    assert.equal(mapCreatures.reduce((n,r) => n + r.rows, 0), 1192);
    assert.equal(npcCreatures.reduce((n,r) => n + r.rows, 0), 2028);
    assert.ok(npcCreatures.every(r => npcIds.has(r.npcId)));
    assert.deepEqual(npcCreatures.find(r => r.npcId === 1126 && r.monsterId === 737),
        { npcId: 1126, monsterId: 737, name: '使者护法', rows: 9 });
    assert.deepEqual(mapCreatures.filter(r => !mapIds.has(r.mapId)).map(r => r.mapId),
        [100,100,437,437,620,620,620,620,620,620,620,620]);
    assert.equal(npcs.filter(n => n.mapId === 100).length, 212);
});
