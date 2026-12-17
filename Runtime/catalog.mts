import { readFileSync } from 'node:fs';
import type { Quest, QuestObjective } from './state.mts';

type Condition = {
    id: number; name: string | null; targetId: number; count: number;
    category: '击杀' | '收集' | '其他'; maps: number[];
};
type Entry = { id: number; name: string; npc: string | null; objectives: Condition[] };
type Creature = { monsterId: number; mapId: number; mapName: string };

function readCatalog() {
    const entries: Entry[] = JSON.parse(readFileSync(new URL('../Data/QuestCatalog.json', import.meta.url), 'utf8'));
    const creatures: Creature[] = JSON.parse(readFileSync(new URL('../Data/CreatureCatalog.json', import.meta.url), 'utf8'));
    const quests = new Map<string, Entry>();
    for (const entry of entries) {
        const key = String(entry.id);
        if (!Number.isSafeInteger(entry.id) || quests.has(key)) throw new TypeError('任务资料 ID 无效');
        quests.set(key, entry);
    }
    const maps = new Map<string, string>();
    for (const row of creatures) maps.set(`${row.monsterId}:${row.mapId}`, row.mapName);
    return { quests, maps };
}

let catalog: ReturnType<typeof readCatalog> | undefined;
function object(value: unknown): value is Record<string, unknown> {
    return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function expand(row: unknown): unknown {
    if (!object(row) || !Object.hasOwn(row, 'counts')) return row;
    const { id, counts } = row;
    if (Object.keys(row).length !== 2 || typeof id !== 'string' || !object(counts))
        throw new TypeError('任务简写格式无效');
    const { quests, maps } = catalog ??= readCatalog();
    const quest = quests.get(id);
    if (!quest?.objectives.length || Object.keys(counts).length !== quest.objectives.length)
        throw new TypeError('任务未知或条件数量不符');
    const seen = new Set<number>();
    const objectives = quest.objectives.map((condition): QuestObjective => {
        const key = String(condition.id);
        if (!Number.isSafeInteger(condition.id) || seen.has(condition.id) || !Object.hasOwn(counts, key))
            throw new TypeError('任务条件 ID 不匹配');
        seen.add(condition.id);
        const progress = counts[key];
        // 整数、上下限和其余字段由随后的 GameStateStore 统一校验。
        if (typeof progress !== 'number') throw new TypeError('进度必须为数字');
        const type = condition.category === '击杀' ? 'kill' : condition.category === '收集' ? 'collect' : 'other';
        const target: QuestObjective = {
            name: condition.name ?? `目标 #${condition.targetId}`, type, required: condition.count, progress,
        };
        if (type === 'kill' && condition.maps.length === 1) {
            const mapId = condition.maps[0];
            const name = maps.get(`${condition.targetId}:${mapId}`);
            target.map = `候选：${name ? name + ' ' : ''}#${mapId}`;
        }
        return target;
    });
    return { id, name: quest.name, objectives,
        ...(quest.npc ? { turnIn: { npc: quest.npc, map: '未知' } } : {}) } satisfies Quest;
}

// 仅在导入已解析的 JSON 后、临时状态库校验前调用。旧格式不依赖资料文件。
export function expandQuests(event: unknown): unknown {
    if (!object(event) || !Array.isArray(event.quests)) return event;
    return { ...event, quests: event.quests.map(expand) };
}
