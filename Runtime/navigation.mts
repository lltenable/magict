import { createHash } from 'node:crypto';
import { readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';

export class NavigationError extends Error {}
const home = process.env.MOLI_ROUTE_HOME || 'D:/harness工作区/mcgame-ws-probe';
const maxBytes = 4 * 1024 * 1024;
const hash = (bytes: Buffer) => createHash('sha256').update(bytes).digest('hex');
type Point = [number, number];
type Hit = { mapWidth: number; mapHeight: number; checkHitTest(x: number, y: number): boolean };
type Route = (x: number, y: number, gx: number, gy: number, hit: Hit) => unknown;
const cache = new Map<string, Hit>();

function verified(file: string, size: number, digest: string) {
    const full = path.join(home, file);
    if (statSync(full).size !== size) throw new NavigationError('离线寻路资源长度不符。');
    const bytes = readFileSync(full);
    if (hash(bytes) !== digest) throw new NavigationError('离线寻路资源 SHA-256 不匹配。');
    return bytes.toString('utf8');
}

function initialize() {
    try {
        const loader = verified('route_lib2.cjs', 1639, '2c187893d705ccbe64e026badfc67f51da50b16813c4f1faa792179d09fa6658');
        const bundle = verified('backup/index.ce3ab.js.orig', 7626602, 'a7cc2dbd2021f462c1b014b7b977dbdfb30859e0c9c7dab688f0196968f68928');
        // 只使用已经校验的内存内容，避免校验后由外部加载器再次读盘。
        const module = { exports: {} as { loadBundle(file: string): { load(name: string): any } } };
        vm.compileFunction(loader, ['module', 'require'])(module, (name: string) => {
            if (name === 'fs') return { readFileSync: () => bundle };
            if (name === 'vm') return vm;
            if (name === 'path') return path;
            throw new NavigationError('离线加载器依赖不符。');
        });
        const { load } = module.exports.loadBundle('index.ce3ab.js.orig');
        const { getRoute }: { getRoute: Route } = load('chunks:///_virtual/route.js');
        const { HitMap }: { HitMap: { decode(bytes: Uint8Array): Hit } } = load('chunks:///_virtual/hitmap.js');
        return { getRoute, HitMap };
    } catch (error) {
        if (error instanceof NavigationError) throw error;
        throw new NavigationError('无法加载离线寻路资源，请检查 MOLI_ROUTE_HOME 和文件版本。');
    }
}
let engine: ReturnType<typeof initialize> | undefined;

function validateHit(bytes: Buffer) {
    if (bytes.length < 13 || bytes.readUInt32BE(0) !== 0x48495431) throw new NavigationError('缺少 HIT1 文件头。');
    const width = bytes.readUInt16LE(4), height = bytes.readUInt16LE(6), length = bytes.readUInt32LE(8);
    const pixels = width * height;
    if (!pixels || pixels > 32 * 1024 * 1024 ||
        (length !== Math.ceil(pixels / 8) && length !== Math.floor((pixels + width + 8) / 8)))
        throw new NavigationError('HIT1 尺寸或位图长度无效。');
    let remaining = length * 8, i = 12;
    while (remaining > 0) {
        const first = i === 12;
        let run = 0;
        for (let shift = 0; ; shift += 7) {
            if (i >= bytes.length || shift > 21) throw new NavigationError('HIT1 游程截断或过长。');
            const part = bytes[i++];
            run |= (part & 127) << shift;
            if (part < 128) break;
        }
        if ((!first && !run) || run > remaining) throw new NavigationError('HIT1 游程无效。');
        remaining -= run;
    }
    if (i !== bytes.length) throw new NavigationError('HIT1 末尾有多余数据。');
    return { width, height };
}

function point(value: unknown): value is Point {
    return Array.isArray(value) && value.length === 2 && value.every(n => Number.isSafeInteger(n) && n >= 0);
}

export function calculateRoute(payload?: Record<string, unknown>) {
    const begin = performance.now();
    const { mapId, hitBase64, start, goal } = payload ?? {};
    if (!payload || Object.keys(payload).length !== 4 || typeof mapId !== 'number' || !Number.isSafeInteger(mapId) || mapId <= 0 ||
        !point(start) || !point(goal) || typeof hitBase64 !== 'string') throw new NavigationError('地图编号、坐标或寻路参数无效。');
    if (hitBase64.length > 4 * Math.ceil(maxBytes / 3)) throw new NavigationError('HIT1 文件超过 4 MiB。');
    const bytes = Buffer.from(hitBase64, 'base64');
    if (bytes.length > maxBytes || bytes.toString('base64') !== hitBase64) throw new NavigationError('HIT1 Base64 编码或长度无效。');
    const key = hash(bytes);
    let hit = cache.get(key);
    const cacheHit = hit !== undefined;
    try {
        if (!hit) {
            const { width, height } = validateHit(bytes);
            engine ??= initialize();
            hit = engine.HitMap.decode(new Uint8Array(bytes));
            if (hit.mapWidth !== width || hit.mapHeight !== height) throw new NavigationError('原版地图解码尺寸不符。');
            if (cache.size >= 3) cache.delete(cache.keys().next().value!);
        } else cache.delete(key);
        cache.set(key, hit);
        const grid = hit;
        const walkable = (p: Point) => p[0] < grid.mapWidth && p[1] < grid.mapHeight && grid.checkHitTest(...p);
        if (!walkable(start) || !walkable(goal)) throw new NavigationError('起点或终点越界或不可通行。');
        const points = start[0] === goal[0] && start[1] === goal[1] ? [start] : engine!.getRoute(...start, ...goal, grid);
        if (!Array.isArray(points) || !points.length) throw new NavigationError('原版算法未找到可用路线。');
        if (points.length > 65536 || !points.every(p => point(p) && walkable(p)))
            throw new NavigationError('原版路径关键点越界、过多或不可通行。');
        return { points, elapsedMs: Math.round(performance.now() - begin), cacheHit };
    } catch (error) {
        if (error instanceof NavigationError) throw error;
        throw new NavigationError('原版离线寻路计算失败。');
    }
}
