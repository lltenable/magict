import test from 'node:test';
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { GameStateStore } from '../state.mts';

const snap = { accountId: 'a', serverId: 's', characterId: 'c', revision: 1, kind: 'snapshot' } as const;
const delta = { ...snap, revision: 2, kind: 'delta' } as const;

test('10 账号各 3 角色反序交错更新，角色编号跨账号复用', () => {
  const store = new GameStateStore();
  const roles = Array.from({ length: 30 }, (_, i) => ({ ...snap, accountId: `a${Math.floor(i / 3)}`,
    characterId: String(i % 3), hp: i, name: `角色${i}` }));
  for (const role of roles) store.apply(role);
  for (let i = 29; i >= 0; i--) store.apply({ ...delta, accountId: roles[i].accountId,
    characterId: roles[i].characterId, hp: 100 + i });
  assert.deepEqual(store.list(), roles.map((role, i) => ({ ...role, kind: 'delta', revision: 2, hp: 100 + i })));
});

test('跨区同名、键含分隔符不串号', () => {
  const store = new GameStateStore();
  const roles = [snap, { ...snap, serverId: 's|b' }, { ...snap, serverId: 's', characterId: 'b|c' }];
  roles.forEach(role => store.apply(role));
  assert.deepEqual(store.list(), roles);
});

test('无快照、过期、重复、跳版不提交，补齐后可继续，快照可跳版', () => {
  const store = new GameStateStore();
  assert.throws(() => store.apply(delta), /snapshot/);
  assert.deepEqual(store.list(), []);
  store.apply(snap);
  for (const e of [snap, { ...snap, revision: 0 }, { ...delta, revision: 1 }, { ...delta, revision: 3 }]) {
    assert.throws(() => store.apply(e), /revision/);
    assert.deepEqual(store.list(), [snap]);
  }
  store.apply(delta);
  store.apply({ ...delta, revision: 3 });
  store.apply({ ...snap, revision: 10 });
  store.clear();
  assert.deepEqual(store.list(), []);
  assert.throws(() => store.apply(delta));
  assert.deepEqual(store.apply(snap), snap);
});

test('同图保留坐标，切图仅保留新坐标，快照清除旧字段', () => {
  const store = new GameStateStore();
  store.apply({ ...snap, name: '甲', mapId: 5, x: 8, y: 9 });
  assert.equal(store.apply({ ...delta, mapId: 5, x: 0 }).y, 9);
  assert.deepEqual(store.apply({ ...delta, revision: 3, mapId: 0, y: 2 }),
    { ...delta, revision: 3, name: '甲', mapId: 0, y: 2 });
  assert.deepEqual(store.apply({ ...snap, revision: 4 }), { ...snap, revision: 4 });
});

test('嵌套数据与输入、返回值及列表隔离；数组整替换，战斗可清空', () => {
  const store = new GameStateStore();
  const input = { ...snap, items: [{ id: 'i', count: 7 }], quests: [{ id: 'q', progress: 1, required: 2 }],
    battle: { active: true, round: 2 } };
  const expected = structuredClone(input);
  const result = store.apply(input);
  input.items[0].count = 0;
  const first = result.quests![0];
  assert.ok('progress' in first);
  first.progress = 0;
  const copy = store.list();
  copy[0].battle!.round = 9;
  copy.pop();
  assert.deepEqual(store.list(), [expected]);
  const replacement = { ...delta, items: [], quests: [{ id: 'z', progress: 0, required: 3 }], battle: null };
  assert.deepEqual(store.apply(replacement), replacement);
  assert.deepEqual(result.items, expected.items);
});

test('拒绝非法字段、数值、结构及超长输入，失败不消耗版本', () => {
  const store = new GameStateStore();
  const original = { ...snap, hp: 5, maxHp: 10, mp: 3, maxMp: 6 };
  store.apply(original);
  for (const bad of [null, [], {}, ...[ { accountId: ' ' }, { serverId: 1 }, { characterId: '' },
    { revision: Number.MAX_SAFE_INTEGER + 1 }, { revision: -1 }, { kind: 'update' }, { level: NaN },
    { hp: 11 }, { maxHp: 4 }, { mp: Infinity }, { maxMp: 2 }, { x: 0.5 }, { y: -1 }, { mapId: '1' },
    { name: 'a'.repeat(129) }, { name: undefined }, { extra: 1 }, { items: new Array(2) },
    { items: Array(513).fill({ id: 'i', count: 1 }) }, { items: [{ id: 'i', count: -1 }] },
    { quests: [{ id: 'q', progress: 2, required: 1 }] }, { quests: [{ id: 'q', required: 1 }] },
    { battle: { active: 1, round: 1 } }, { battle: { active: true, round: 0, extra: true } },
  ].map(patch => ({ ...delta, ...patch }))]) {
    assert.throws(() => store.apply(bad));
    assert.deepEqual(store.list(), [original]);
  }
  assert.equal(store.apply({ ...delta, hp: 0 }).hp, 0);
});

const target = { name: '采集草药', map: '河谷', required: 3, progress: 1, completed: false };
const bounty = {
  id: 'q1', name: '委托一', category: '悬赏', objectives: [target, { name: '送信', required: 1, completed: true }],
  turnIn: { npc: '药师', map: '村庄' }, reward: { money: 0, experience: 6717506267, itemKnown: false },
};
const legacyQuest = { id: 'q0', progress: 1, required: 2 };

test('掉落样本每次击杀收集一件，普通采集进度独立', () => {
  const store = new GameStateStore();
  const lines = readFileSync(new URL('./drop.jsonl', import.meta.url), 'utf8').trim().split('\n');
  assert.equal(lines.length, 2);
  for (const [index, line] of lines.entries()) {
    const quest = store.apply(JSON.parse(line)).quests![0];
    assert.ok('objectives' in quest);
    assert.deepEqual(quest.objectives.map(o => [o.type, o.progress, o.required]),
      [['killCollect', index + 1, 3], ['collect', 1, 3]]);
  }
});

test('同名目标保留显式类型，缺省不猜测，非法类型不提交', () => {
  const store = new GameStateStore();
  const objectives = [target, ...['kill', 'killCollect', 'collect', 'other'].map(type => ({ ...target, type }))];
  const initial = { ...snap, quests: [legacyQuest, { ...bounty, objectives }] };
  assert.deepEqual(store.apply(initial), initial);
  for (const type of ['unknown', 'Kill', 'collect ', '', 1, null, false, undefined]) {
    const quest = { ...bounty, objectives: [{ ...target, type }] };
    assert.throws(() => store.apply({ ...delta, quests: [quest] }), TypeError);
    assert.deepEqual(store.list(), [initial]);
  }
  const replacement = { ...delta, quests: [bounty] };
  assert.deepEqual(store.apply(replacement), replacement);
});

test('混合新旧任务，跨任务同名目标、跨角色同 ID 独立；增量整表替换', () => {
  const store = new GameStateStore();
  const other = { ...bounty, id: 'q2', objectives: [{ ...target, progress: 3, completed: true }] };
  const input = structuredClone({ ...snap, quests: [legacyQuest, bounty, other] });
  const expected = structuredClone(input);
  const result = store.apply(input);
  const second = { ...snap, characterId: 'c2', quests: [bounty] };
  store.apply(second);
  input.quests.length = 0;
  const q = result.quests![1];
  assert.ok('objectives' in q);
  q.objectives[0].name = '改名';
  q.reward!.experience = 0;
  const copy = store.list()[0].quests![1];
  assert.ok('objectives' in copy);
  copy.turnIn!.npc = '其他人';
  assert.deepEqual(store.list(), [expected, second]);
  const replacement = { ...delta, quests: [{ ...other, objectives: [{ name: target.name, required: 3, progress: 0 }] }] };
  store.apply(replacement);
  assert.deepEqual(store.list(), [replacement, second]);
  assert.deepEqual(store.apply({ ...delta, revision: 3, quests: [] }).quests, []);
});

test('逐目标校验进度与完成标记，拒绝异常结构和重复任务 ID，失败不提交', () => {
  const store = new GameStateStore();
  const initial = { ...snap, quests: [bounty] };
  store.apply(initial);
  const invalidTargets = [null, { name: '甲', required: 2 }, { name: '甲', required: 1, completed: false },
    ...[{ name: '' }, { map: 'a'.repeat(129) }, { required: 0, progress: 0, completed: true }, { required: 1.5 },
      { progress: -1 }, { progress: 4 }, { progress: 1.5 }, { progress: 3 }, { completed: true },
      { completed: 0 }, { extra: true }].map(p => ({ ...target, ...p }))];
  const bad = [
    [legacyQuest, legacyQuest], [bounty, bounty], [bounty, { ...legacyQuest, id: bounty.id }],
    ...invalidTargets.map(t => [{ ...bounty, objectives: [target, t] }]),
    ...[{ objectives: [] }, { objectives: Array(33).fill(target) }, { objectives: new Array(2) },
      { name: '' }, { category: 1 }, { progress: 1 }, { turnIn: { npc: '甲' } }, { turnIn: { npc: '甲', map: '' } },
      { reward: { itemKnown: 1 } }, { reward: { money: -1 } }, { reward: { experience: Infinity } },
      { reward: { unknown: true } }].map(p => [{ ...bounty, ...p }]),
  ];
  for (const quests of bad) {
    assert.throws(() => store.apply({ ...delta, quests }), TypeError);
    assert.deepEqual(store.list(), [initial]);
  }
  const accepted = { ...delta, quests: [{ ...bounty, objectives: Array(32).fill(target) }] };
  assert.deepEqual(store.apply(accepted), accepted);
});

const integers = {
  sp: 1, maxSp: 5, experience: 6717506267, nextExperience: 7000000000,
  strength: 7, stamina: 8, agility: 9, intelligence: 10, energy: 11, potential: 12,
  money: Number.MAX_SAFE_INTEGER, moneyBind: 14, gold: 15, goldBind: 16,
  bagUsed: 17, bagCapacity: 18, petUsed: 2, petCapacity: 3, displayX: 21, displayY: 22,
};
const fractions = {
  attack: 1.125, defence: 2.11, magicAttack: 3.1, magicDefence: 4.1, hit: 5.1, dodge: 6.1,
  speed: 7.1, critical: 8.1, combo: 9.1, counter: 10.1, reborn: 11.1, breakReborn: 12.1,
  defy: 13.1, resistDefy: 14.1, resistCritical: 15.1, criticalDamage: 16.1,
  physicalReduction: 17.1, magicReduction: 18.1, physicalBoost: 19.1, magicBoost: 20.1,
  physicalMitigation: 21.1, magicMitigation: 0.000001,
};

test('新旧角色并存，经验和小数经 JSON 往返及增量合并不丢失', () => {
  const store = new GameStateStore();
  const full = { ...snap, ...integers, ...fractions, origin: '北方', mapName: '村庄' };
  const legacy = { ...snap, accountId: 'legacy', hp: 5 };
  store.apply(JSON.parse(JSON.stringify(full)));
  store.apply(legacy);
  store.apply({ ...delta, attack: 0, money: 0 });
  assert.deepEqual(JSON.parse(JSON.stringify(store.list())), [{ ...full, ...delta, attack: 0, money: 0 }, legacy]);
  assert.deepEqual(store.apply({ ...snap, revision: 3 }), { ...snap, revision: 3 });
});

test('逐字段拒绝越界整数、非法小数与空文本', () => {
  const store = new GameStateStore();
  store.apply(snap);
  for (const key of Object.keys(integers)) {
    for (const n of [-1, 0.25, Number.MAX_SAFE_INTEGER + 1])
      assert.throws(() => store.apply({ ...delta, [key]: n }), TypeError, key);
  }
  for (const key of Object.keys(fractions)) {
    for (const n of [-0.01, NaN, Infinity, '2.5', null])
      assert.throws(() => store.apply({ ...delta, [key]: n }), TypeError, key);
  }
  for (const key of ['origin', 'mapName'])
    assert.throws(() => store.apply({ ...delta, [key]: ' ' }), TypeError);
  assert.deepEqual(store.list(), [snap]);
});

test('SP 与背包、宠物容量双向检查，失败可在相同版本修正', () => {
  const store = new GameStateStore();
  store.apply({ ...snap, ...integers });
  for (const patch of [{ sp: 6 }, { maxSp: 0 }, { bagUsed: 19 }, { bagCapacity: 16 },
    { petUsed: 4 }, { petCapacity: 1 }]) {
    assert.throws(() => store.apply({ ...delta, ...patch }), RangeError);
    assert.deepEqual(store.list(), [{ ...snap, ...integers }]);
  }
  const patch = { ...delta, sp: 6, maxSp: 6, bagUsed: 18, petUsed: 3 };
  assert.deepEqual(store.apply(patch), { ...integers, ...patch });
});

test('同图双坐标互不推算，切图清除旧地图名和两套坐标', () => {
  const store = new GameStateStore();
  const start = { ...snap, mapId: 5, mapName: '旧图', x: 10, y: 11, displayX: 20, displayY: 21 };
  store.apply(start);
  const move = { ...delta, mapId: 5, x: 0, displayY: 0 };
  assert.deepEqual(store.apply(move), { ...start, ...move });
  const change = { ...delta, revision: 3, mapId: 7, displayX: 0 };
  assert.deepEqual(store.apply(change), change);
  const next = { ...delta, revision: 4, mapId: 9, mapName: '新图', displayY: 2 };
  assert.deepEqual(store.apply(next), next);
});

test('角色达到容量后仍允许已有角色更新，清空后释放容量', () => {
  const store = new GameStateStore();
  for (let i = 0; i < 512; i++) store.apply({ ...snap, characterId: String(i) });
  assert.throws(() => store.apply(snap), RangeError);
  assert.equal(store.apply({ ...delta, characterId: '0' }).revision, 2);
  assert.equal(store.list().length, 512);
  store.clear();
  assert.deepEqual(store.apply(snap), snap);
});
