import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { expandQuests } from '../catalog.mts';
import { GameStateStore } from '../state.mts';

const snap = { accountId: 'a', serverId: 's', characterId: 'c', revision: 1, kind: 'snapshot' };
const legacy = { id: 'old', progress: 0, required: 1 };
function run(...commands: (string | { text: string })[]) {
    const input = commands.map((cmd, i) => JSON.stringify({ id: String(i),
        ...(typeof cmd === 'string' ? { type: cmd } : { type: 'replay.load', payload: cmd }) })).join('\n');
    const output = execFileSync(process.execPath, [fileURLToPath(new URL('../master.mts', import.meta.url))],
        { input, encoding: 'utf8', cwd: new URL('./', import.meta.url) });
    return output.trim().split('\n').map(line => JSON.parse(line));
}

test('逆序条件编号关联，1420 和 1429 同一目标的候选标签一致，旧任务原样保留', () => {
    const text = `{"accountId":"a","serverId":"s","characterId":"c","revision":1,"kind":"snapshot","quests":[{"id":"1420","counts":{"1589":11,"1588":15}},{"id":"1429","counts":{"1598":4}},${JSON.stringify(legacy)}]}`;
    const [load, next] = run({ text }, 'replay.next');
    assert.equal(load.ok, true);
    const [pair, single, old] = next.data.states[0].quests;
    assert.deepEqual(pair, { id: '1420', name: '野猪和蝴蝶', turnIn: { npc: '仙朵拉守卫队长', map: '未知' },
        objectives: [
            { name: '蝴蝶', type: 'kill', required: 15, progress: 15, map: '候选：玉蜂林 #16' },
            { name: '獠牙之主', type: 'kill', required: 15, progress: 11, map: '候选：冰石雪原 #35' },
        ] });
    assert.deepEqual(single.objectives, [{ ...pair.objectives[1], required: 20, progress: 4 }]);
    assert.deepEqual(old, legacy);
});

test('普通收集不猜掉落，多候选不选图，名称及 NPC 缺失时不虚构', () => {
    const result = new GameStateStore().apply(expandQuests({ ...snap, quests: [
        { id: '1415', counts: { 1580: 1 } }, { id: '1850', counts: { 20: 0, 21: 1, 22: 2, 23: 3 } },
        { id: '1691', counts: { 1839: 1, 1840: 0 } }, { id: '69', counts: { 52: 0 } },
    ] }));
    const [collect, multi, named, unnamed] = result.quests!;
    assert.ok('objectives' in collect && 'objectives' in multi && 'objectives' in named && 'objectives' in unnamed);
    assert.deepEqual(collect.objectives, [{ name: '野猪肉', type: 'collect', required: 20, progress: 1 }]);
    assert.ok(multi.objectives.every(o => o.type === 'kill' && !('map' in o)));
    assert.deepEqual(named.objectives, [
        { name: '年', type: 'collect', required: 1, progress: 1 },
        { name: '新', type: 'collect', required: 1, progress: 0 },
    ]);
    assert.ok(!('turnIn' in named));
    assert.deepEqual(unnamed.objectives, [{ name: '目标 #43', type: 'other', required: 1, progress: 0 }]);
});

test('3981 五个击杀条件保留地图 48 和 620，展开时不擅自选择其中之一', () => {
    const entries = JSON.parse(readFileSync(new URL('../../Data/QuestCatalog.json', import.meta.url), 'utf8'));
    const quest = entries.find((q: { id: number }) => q.id === 3981);
    assert.deepEqual(quest.objectives.map((o: { id: number }) => o.id), [3855, 3856, 3857, 3859, 3860]);
    for (const objective of quest.objectives) assert.deepEqual(objective.maps, [48, 620]);
    const result = new GameStateStore().apply(expandQuests({ ...snap, quests: [
        { id: '3981', counts: { 3855: 1, 3856: 0, 3857: 0, 3859: 0, 3860: 0 } },
    ] }));
    const [expanded] = result.quests!;
    assert.ok('objectives' in expanded);
    assert.equal(expanded.objectives.length, 5);
    assert.ok(expanded.objectives.every(o => o.type === 'kill' && !('map' in o)));
});

test('拒绝错码、缺项、多项、非数值、越界、混合字段和无条件任务', () => {
    const valid = { id: '1420', counts: { 1588: 15, 1589: 11 } };
    for (const quest of [
        ...[1420, '01420', 'unknown'].map(id => ({ ...valid, id })),
        { id: '1', counts: {} }, { ...valid, name: '额外' },
        ...[[], null, 0, {}, { 1588: 15 }, { 286: 15, 293: 11 }, { 1588: 15, 1598: 11 },
            { ...valid.counts, 1598: 0 }].map(counts => ({ ...valid, counts })),
        ...['1', false, null, -1, 0.5, 16].map(value => ({ ...valid, counts: { 1588: value, 1589: 11 } })),
    ]) assert.throws(() => new GameStateStore().apply(expandQuests({ ...snap, quests: [quest] })), TypeError);
});

test('简写增量预校验失败保留示例状态和游标，仍可继续', () => {
    const text = [snap, { ...snap, revision: 2, kind: 'delta', quests: [{ id: '1420', counts: { 1588: 1 } }] }]
        .map(row => JSON.stringify(row)).join('\n');
    const [demo, before, bad, after, next] = run('replay.demo', 'replay.next', { text }, 'engine.status', 'replay.next');
    assert.equal(demo.ok, true);
    assert.equal(bad.ok, false);
    assert.match(bad.error, /第 2 行/);
    assert.deepEqual(after.data, before.data);
    assert.equal(next.data.position, 2);
});
