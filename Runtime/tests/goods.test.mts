import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

type Good = { id: number; name: string; kind: number; type: number; description: string;
    itemLevel: number; reqLevel: number; classes: string[]; attributes: string[] };
type Drop = { id: number; monsterId: number; monsterName: string | null; type: number; itemId: number;
    itemName: string | null; questId: number; questName: string | null; rate: number; quality: number; b: number };
const { items, equipment, drops }: { items: Good[]; equipment: Good[]; drops: Drop[] } =
    JSON.parse(readFileSync(new URL('../../Data/GoodsCatalog.json', import.meta.url), 'utf8'));

test('物品、装备和掉落按各自编号唯一且升序排列，保留分类、描述和职业限制', () => {
    assert.deepEqual([items.length,equipment.length,drops.length], [6568,1891,1678]);
    for (const rows of [items,equipment,drops]) {
        let previous = -1;
        for (const row of rows) {
            assert.ok(Number.isSafeInteger(row.id) && row.id > previous);
            previous = row.id;
        }
    }
    for (const row of [...items,...equipment]) {
        assert.ok(row.name.length > 0 && typeof row.description === 'string');
        assert.ok([row.kind,row.type,row.itemLevel,row.reqLevel].every(Number.isSafeInteger));
        for (const values of [row.classes,row.attributes])
            assert.ok(Array.isArray(values) && values.every(s => typeof s === 'string' && s.length > 0));
    }
});

test('同编号 2107 分别查询物品与装备，保留装备属性原码', () => {
    assert.equal(items.find(row => row.id === 2107)?.name,'上等龙爪');
    const belt = equipment.find(row => row.id === 2107)!;
    assert.equal(belt.name,'灵魂腰带');
    assert.equal(belt.reqLevel,155);
    assert.deepEqual(belt.classes,['2 灵魂乐手']);
    assert.deepEqual(belt.attributes.slice(0,2),['主属性 #6 = 453','主属性 #7 = 547']);
});

test('293 獠牙之主保留两条野猪肉任务关联、野猪牙及无任务行', () => {
    const rows = drops.filter(d => d.monsterId === 293);
    assert.ok(rows.every(d => d.monsterName === '獠牙之主'));
    assert.deepEqual(rows.map(d => [d.id,d.itemId,d.itemName,d.questId,d.questName,d.rate]), [
        [2952,1021,'野猪肉',1415,'野猪肉',6000],
        [2953,1022,'野猪牙',1416,'野猪牙',6000],
        [4953,1021,'野猪肉',2506,'疯狂的石头21-2',4000],
        [5678,5470,'魔物之心（巨形尖牙）',-1,null,500],
    ]);
});

test('掉落按物品表关联，保留缺失名称的编号及独立无任务标记', () => {
    const itemNames = new Map(items.map(i => [i.id,i.name]));
    for (const row of drops) {
        assert.equal(row.type,29);
        assert.equal(row.itemName,itemNames.get(row.itemId));
        assert.ok([row.monsterId,row.itemId,row.questId,row.rate,row.quality,row.b].every(Number.isSafeInteger));
    }
    assert.deepEqual(drops.filter(d => d.monsterName === null).map(d => d.monsterId),[666]);
    assert.equal(drops.filter(d => d.questId > 0 && d.questName === null).length,10);
    assert.equal(drops.filter(d => d.questId === -1 && d.questName === null).length,1138);
});
