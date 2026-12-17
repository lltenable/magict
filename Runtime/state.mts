const stats = [
  'level', 'hp', 'maxHp', 'mp', 'maxMp', 'mapId', 'x', 'y', 'displayX', 'displayY',
  'sp', 'maxSp', 'experience', 'nextExperience', 'strength', 'stamina', 'agility',
  'intelligence', 'energy', 'potential', 'money', 'moneyBind', 'gold', 'goldBind',
  'bagUsed', 'bagCapacity', 'petUsed', 'petCapacity',
] as const;
const decimals = [
  'attack', 'defence', 'magicAttack', 'magicDefence', 'hit', 'dodge', 'speed', 'critical',
  'combo', 'counter', 'reborn', 'breakReborn', 'defy', 'resistDefy', 'resistCritical',
  'criticalDamage', 'physicalReduction', 'magicReduction', 'physicalBoost', 'magicBoost',
  'physicalMitigation', 'magicMitigation',
] as const;
const texts = ['name', 'origin', 'mapName'] as const;

const objectiveTypes = ['kill', 'killCollect', 'collect', 'other'] as const;
export type QuestObjective = { name: string; map?: string; type?: typeof objectiveTypes[number]; required: number } &
  ({ progress: number; completed?: boolean } | { completed: true; progress?: never });
export type Quest = { id: string; progress: number; required: number } | {
  id: string; name: string; category?: string; objectives: QuestObjective[];
  turnIn?: { npc: string; map: string };
  reward?: { money?: number; experience?: number; itemKnown?: boolean };
};

export type GameState = Partial<Record<typeof stats[number] | typeof decimals[number], number>> &
  Partial<Record<typeof texts[number], string>> & {
  accountId: string; serverId: string; characterId: string;
  revision: number; kind: 'snapshot' | 'delta';
  items?: { id: string; count: number }[];
  quests?: Quest[];
  battle?: { active: boolean; round: number } | null;
};

const MAX_ROLES = 512, MAX_ROWS = 512, MAX_TEXT = 128;
type Fields = Record<string, unknown>;
const required = ['accountId', 'serverId', 'characterId', 'revision', 'kind'];
const allowed = [...required, ...stats, ...decimals, ...texts, 'items', 'quests', 'battle'];
const limits = [
  ['hp', 'maxHp'], ['mp', 'maxMp'], ['sp', 'maxSp'],
  ['bagUsed', 'bagCapacity'], ['petUsed', 'petCapacity'],
] as const;

function check(ok: unknown, message: string): asserts ok {
  if (!ok) throw new TypeError(message);
}

// 仅接受普通数据字段，拒绝访问器、隐式继承的必填字段及未知键。
function fields(value: unknown, keys: string[], mandatory = keys): asserts value is Fields {
  check(value !== null && typeof value === 'object' && !Array.isArray(value), '需要对象');
  const proto = Object.getPrototypeOf(value);
  check(proto === null || proto === Object.prototype, '对象原型无效');
  for (const key of Reflect.ownKeys(value)) {
    check(typeof key === 'string' && keys.includes(key), '未知字段');
    const desc = Object.getOwnPropertyDescriptor(value, key);
    check(desc?.enumerable && 'value' in desc && desc.value !== undefined, `字段无效: ${key}`);
  }
  for (const key of mandatory) check(Object.hasOwn(value, key), `缺少字段: ${key}`);
}

function text(value: unknown, key: string): asserts value is string {
  check(typeof value === 'string' && value.length <= MAX_TEXT && value.trim().length > 0 &&
    !/[\x00-\x1f\x7f]/u.test(value), `文本无效: ${key}`);
}

function integer(value: unknown, key: string): asserts value is number {
  check(typeof value === 'number' && Number.isSafeInteger(value) && value >= 0, `数值无效: ${key}`);
}

function* rows(value: unknown, key: string, min = 0, max = MAX_ROWS): Generator<unknown> {
  check(Array.isArray(value) && value.length >= min && value.length <= max &&
    Reflect.ownKeys(value).length === value.length + 1, `数组无效或长度越界: ${key}`);
  for (let i = 0; i < value.length; i++) {
    const desc = Object.getOwnPropertyDescriptor(value, i);
    check(desc?.enumerable && 'value' in desc, `数组元素无效: ${key}`);
    yield desc.value;
  }
}

function objective(row: unknown) {
  fields(row, ['name', 'map', 'type', 'required', 'progress', 'completed'], ['name', 'required']);
  if ('type' in row) check(objectiveTypes.some(type => type === row.type), '目标类型无效');
  text(row.name, 'name');
  if ('map' in row) text(row.map, 'map');
  integer(row.required, 'required');
  check(row.required > 0, '目标数量必须为正');
  if ('progress' in row) {
    integer(row.progress, 'progress');
    check(row.progress <= row.required, '目标进度超出上限');
    if ('completed' in row) check(row.completed === (row.progress === row.required), '完成标记与进度矛盾');
  } else check(row.completed === true, '目标缺少进度或完成标记');
}

function quests(value: unknown) {
  const seen = new Set<string>();
  for (const row of rows(value, 'quests')) {
    if (row !== null && typeof row === 'object' && Object.hasOwn(row, 'objectives')) {
      fields(row, ['id', 'name', 'category', 'objectives', 'turnIn', 'reward'], ['id', 'name', 'objectives']);
      text(row.name, 'name');
      if ('category' in row) text(row.category, 'category');
      for (const target of rows(row.objectives, 'objectives', 1, 32)) objective(target);
      if ('turnIn' in row) {
        fields(row.turnIn, ['npc', 'map']);
        text(row.turnIn.npc, 'npc');
        text(row.turnIn.map, 'map');
      }
      if ('reward' in row) {
        fields(row.reward, ['money', 'experience', 'itemKnown'], []);
        for (const key of ['money', 'experience']) if (key in row.reward) integer(row.reward[key], key);
        if ('itemKnown' in row.reward) check(typeof row.reward.itemKnown === 'boolean', 'itemKnown 无效');
      }
    } else {
      fields(row, ['id', 'progress', 'required']);
      integer(row.progress, 'progress');
      integer(row.required, 'required');
      check(row.progress <= row.required, '任务进度超出目标');
    }
    text(row.id, 'id');
    check(!seen.has(row.id), '任务 id 重复');
    seen.add(row.id);
  }
}

function validate(event: unknown): asserts event is GameState {
  fields(event, allowed, required);
  for (const key of ['accountId', 'serverId', 'characterId']) text(event[key], key);
  integer(event.revision, 'revision');
  check(event.kind === 'snapshot' || event.kind === 'delta', 'kind 无效');
  for (const key of texts) if (key in event) text(event[key], key);
  for (const key of stats) if (key in event) integer(event[key], key);
  for (const key of decimals) {
    if (!(key in event)) continue;
    const n = event[key];
    check(typeof n === 'number' && Number.isFinite(n) && n >= 0, `数值无效: ${key}`);
  }
  if ('items' in event) {
    for (const item of rows(event.items, 'items')) {
      fields(item, ['id', 'count']);
      text(item.id, 'id');
      integer(item.count, 'count');
    }
  }
  if ('quests' in event) quests(event.quests);
  if ('battle' in event && event.battle !== null) {
    fields(event.battle, ['active', 'round']);
    check(typeof event.battle.active === 'boolean', 'active 无效');
    integer(event.battle.round, 'round');
  }
}

export class GameStateStore {
  #states = new Map<string, GameState>();

  apply(event: unknown): GameState {
    validate(event);
    const key = JSON.stringify([event.accountId, event.serverId, event.characterId]);
    const prev = this.#states.get(key);
    if (prev && event.revision <= prev.revision) throw new Error('revision 重复或过期');
    if (!prev && this.#states.size >= MAX_ROLES) throw new RangeError('角色数量超限');

    let next = structuredClone(event);
    if (event.kind === 'delta') {
      if (!prev) throw new Error('首条事件必须是 snapshot');
      if (event.revision !== prev.revision + 1) throw new Error('delta revision 不连续');
      const base = { ...prev };
      if (next.mapId !== undefined && next.mapId !== base.mapId) {
        delete base.x;
        delete base.y;
        delete base.displayX;
        delete base.displayY;
        delete base.mapName;
      }
      next = { ...base, ...next };
    }
    // 先检查合并后的跨字段约束，再一次性提交；失败不消耗版本号。
    for (const [current, max] of limits) {
      const n = next[current], limit = next[max];
      if (n !== undefined && limit !== undefined && n > limit) throw new RangeError(`${current} 超出上限`);
    }
    const result = structuredClone(next);
    this.#states.set(key, next);
    return result;
  }

  list(): GameState[] { return structuredClone([...this.#states.values()]); }
  clear(): void { this.#states.clear(); }
}
