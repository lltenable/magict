import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { calculateRoute, NavigationError } from '../navigation.mts';

const home = process.env.MOLI_ROUTE_HOME || 'D:/harness工作区/mcgame-ws-probe';
const external = ['route_lib2.cjs', 'backup/index.ce3ab.js.orig', 'hit-9.hit', 'hit-31.hit', 'hit-35.hit'];
const skip = external.every(file => existsSync(join(home, file))) ? false : '缺少本地原版资源或三张测试地图';
const bytes = (...runs: number[]) => Buffer.from([72,73,84,49,8,0,8,0,8,0,0,0,...runs]).toString('base64');
const tiny = { mapId: 9, start: [2,2], goal: [2,2], hitBase64: bytes(0,64) };
const request = (payload: object) => ({ type: 'route.calculate', payload });
function run(commands: object[], root = home) {
    const input = commands.map((cmd, i) => JSON.stringify({ id: String(i), ...cmd })).join('\n');
    const output = execFileSync(process.execPath, [fileURLToPath(new URL('../master.mts', import.meta.url))],
        { input, encoding: 'utf8', env: { ...process.env, MOLI_ROUTE_HOME: root } });
    return output.trim().split('\n').map(line => JSON.parse(line));
}

test('无效参数、非规范 Base64、尺寸、游程和多余尾部均在加载前拒绝', () => {
    const bad = [bytes(), bytes(65), bytes(63), bytes(0,0,64), bytes(64,1), bytes(128), bytes(128,128,128,128,0),
        bytes(64).replace(/^./, 'Q'), tiny.hitBase64 + ' ', 'x'.repeat(6 * 1024 * 1024)];
    for (const offset of [4,6,8]) {
        const data = Buffer.from(tiny.hitBase64, 'base64');
        data[offset] = 0;
        bad.push(data.toString('base64'));
    }
    for (const patch of [...bad.map(hitBase64 => ({ hitBase64 })), { mapId: '9' }, { mapId: 0 }, { start: [1.5,2] },
        { goal: [-1,0] }, { goal: [1,2,3] }, { path: 'other' }, { hitBase64: null }])
        assert.throws(() => calculateRoute({ ...tiny, ...patch }), NavigationError);
});

test('缺少离线资源时寻路失败，不影响旧回放及错误信封', () => {
    const [demo, result, next] = run([{ type: 'replay.demo' }, request(tiny), { type: 'replay.next' }],
        fileURLToPath(new URL('./absent-route-home', import.meta.url)));
    assert.equal(demo.ok, true);
    assert.equal(result.id, '1');
    assert.equal(result.ok, false);
    assert.match(result.error, /离线寻路资源/);
    assert.equal(next.data.position, 1);
});

test('三张 HIT1 实图原版关键点逐点一致，拒绝障碍和越界端点', { skip }, () => {
    const samples = [
        [9,[2020,1460],[[1920,1300],[1740,1120],[1720,1140],[1580,1140],[1200,900],[860,900]]],
        [31,[3780,1260],[[2760,660],[2280,580],[2180,580],[2040,660],[1520,660],[1260,520],[540,660]]],
        [35,[2260,1100],[[2220,780],[1860,580],[1780,580],[1680,660],[1580,660],[1440,800],[1300,860],[1120,860],[860,660],[340,660]]],
    ] as const;
    const maps = samples.map(([mapId,start,points]) => ({ mapId, start, goal: points.at(-1),
        hitBase64: readFileSync(join(home, `hit-${mapId}.hit`), 'base64') }));
    const results = run([...maps.map(request), request({ ...maps[0], goal: [0,0] }), request({ ...maps[1], start: [4574,0] })]);
    samples.forEach(([, , expected], i) => {
        assert.equal(results[i].ok, true);
        assert.deepEqual(results[i].data.points, expected);
        assert.equal(results[i].data.cacheHit, false);
        assert.ok(results[i].data.elapsedMs >= 0);
    });
    for (const result of results.slice(3)) assert.match(result.error, /不可通行/);
});

test('同点返回单点，按内容复用，最近访问刷新 LRU，第四张淘汰最旧地图', { skip }, () => {
    const commands = [0,1,2,0,3,0,1].map((offset, i) => request({ ...tiny, mapId: i === 3 ? 35 : 9,
        hitBase64: bytes(offset, 64 - offset) }));
    const results = run(commands);
    assert.deepEqual(results.map(row => row.data.cacheHit), [false,false,false,true,false,true,false]);
    for (const row of results) assert.deepEqual(row.data.points, [[2,2]]);
});
