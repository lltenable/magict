import { readFileSync } from 'node:fs';

export type Track = 'character' | 'characterRebirth' | 'pet' | 'petRebirth';
type Catalog = Partial<Record<Track, number[]>>;
const catalog: Catalog = JSON.parse(readFileSync(new URL('../Data/LevelCatalog.json', import.meta.url), 'utf8'));
export const availableTracks = Object.keys(catalog) as Track[];
export function levelProgress(track: Track, exp: number) {
    if (!Number.isSafeInteger(exp) || exp < 0) throw new TypeError('经验必须是非负安全整数');
    const values = catalog[track];
    if (!Array.isArray(values) || !values.length) throw new TypeError('等级资料不可用');
    let lo = 0, hi = values.length;
    while (lo < hi) { const mid = (lo + hi) >>> 1; if (values[mid] < exp) lo = mid + 1; else hi = mid; }
    const found = values[lo] === exp ? lo : ~lo;
    const i = Math.max(0, found >= 0 ? found : (~found) - 1), next = values[i + 1] ?? null;
    return { level: i + 1, exp, threshold: values[i], nextThreshold: next, experienceToNext: next === null ? 0 : next - exp, isRebirth: track.endsWith('Rebirth') };
}
export function levelThreshold(track: Track, level: number) {
    if (!Number.isSafeInteger(level) || level < 1) throw new TypeError('等级必须是正整数');
    const values = catalog[track];
    if (!Array.isArray(values) || level > values.length) return null;
    return values[level - 1];
}
