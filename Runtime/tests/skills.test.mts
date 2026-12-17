import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

type Good = { id: number; name: string };
type Profession = Good & { startSkillIds: number[]; skillIds: number[]; items: Good[]; equipment: Good[] };
type Skill = Good & {
  kind: number; type: number; kindName: string | null; typeName: string | null;
  level: number; reqLevel: number; reqClass: string; classIds: number[];
  description: string; info: string; useMp: string; useHp: string; useSp: string;
  buffId: number; buffName: string | null; buffRate: number; buffRound: string;
};
const { skills, classes }: { skills: Skill[]; classes: Profession[] } =
  JSON.parse(readFileSync(new URL('../../Data/SkillCatalog.json', import.meta.url), 'utf8'));
const byId = new Map(skills.map(s => [s.id,s]));

test('技能全量唯一，保留原始消耗、等级、效果和缺名记录', () => {
  assert.equal(skills.length,4922);
  assert.equal(byId.size,4922);
  for (const s of skills) {
    assert.ok([s.id,s.level,s.reqLevel,s.kind,s.type,s.buffId,s.buffRate].every(Number.isSafeInteger));
    assert.ok([s.name,s.useMp,s.useHp,s.useSp,s.description,s.info,s.buffRound].every(x => typeof x === 'string'));
  }
  const s = byId.get(1010)!;
  assert.deepEqual([s.name,s.typeName,s.level,s.reqLevel,s.useMp,s.useHp,s.useSp],
    ['开山之力','物理近战',1,1,'10.000','0.000','0.000']);
  assert.match(s.description,/110%/);
  assert.equal(byId.get(3803)?.name,'');
  assert.equal(skills.filter(s => s.kindName === null).length,137);
  assert.equal(skills.filter(s => s.typeName === null).length,279);
  assert.equal(skills.filter(s => s.buffId > 0 && s.buffName === null).length,4);
});

test('六职业只匹配完整职业码，保留未知原码并验证双向技能关联', () => {
  assert.deepEqual(classes.map(c => c.id),[1,2,3,4,5,6]);
  assert.deepEqual(classes.map(c => c.skillIds.length),[728,728,722,718,719,723]);
  assert.equal(skills.filter(s => s.classIds.length).length,1473);
  assert.equal(byId.get(10101)?.reqClass,'|1@|');
  assert.equal(skills.filter(s => s.reqClass === '|100|').length,3010);
  for (const s of skills) {
    const tokens = s.reqClass.split('|');
    assert.deepEqual(s.classIds,classes.filter(c => tokens.includes(String(c.id))).map(c => c.id));
  }
  for (const c of classes) {
    assert.deepEqual(c.skillIds,skills.filter(s => s.classIds.includes(c.id)).map(s => s.id));
  }
});

test('初始技能按职业表顺序记录，逐项可查', () => {
  assert.deepEqual(classes.map(c => c.startSkillIds),
    [[1010,1086],[2002,2012],[1892,1903],[1789,1819],[2114,2134],[2215,2225]]);
  for (const c of classes) for (const id of c.startSkillIds) assert.ok(byId.get(id)?.name);
});

test('逐职业物品和装备独立且唯一，同编号 2107 区分职业限制', () => {
  assert.deepEqual(classes.map(c => c.items.length),[5960,5959,5996,5958,5927,5949]);
  assert.deepEqual(classes.map(c => c.equipment.length),[872,852,814,816,848,834]);
  for (const c of classes) {
    for (const list of [c.items,c.equipment]) {
      assert.equal(new Set(list.map(g => g.id)).size,list.length);
      assert.ok(list.every(g => Number.isSafeInteger(g.id) && g.name.length > 0));
    }
    assert.equal(c.items.find(g => g.id === 2107)?.name,'上等龙爪');
    assert.equal(c.equipment.find(g => g.id === 2107)?.name,c.id === 2 ? '灵魂腰带' : undefined);
  }
});
