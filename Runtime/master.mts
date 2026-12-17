import { readFileSync } from 'node:fs';
import { once } from 'node:events';
import { GameStateStore } from './state.mts';
import { expandQuests } from './catalog.mts';
import { calculateRoute, NavigationError } from './navigation.mts';

const maxBytes = 1024 * 1024;
// An escaped JSON string can take six bytes per input character (\uXXXX).
const maxLineBytes = 6 * maxBytes + 4096;
type ReplayEvent = Parameters<GameStateStore['apply']>[0];
class ReplayError extends Error {}

const store = new GameStateStore();
let events: ReplayEvent[] = [];
let position = 0;
let source = '未加载';

function load(text: unknown, label: string) {
    if (typeof text !== 'string') throw new ReplayError('请提供 JSONL 文本。');
    if (Buffer.byteLength(text, 'utf8') > maxBytes) throw new ReplayError('回放文件不能超过 1 MiB。');

    const draft = new GameStateStore();
    const next: ReplayEvent[] = [];
    let lineNumber = 0;
    for (const line of text.split('\n')) {
        lineNumber++;
        if (!line.trim()) continue;
        let event: ReplayEvent;
        try {
            event = JSON.parse(line.trim());
        } catch {
            throw new ReplayError(`第 ${lineNumber} 行不是有效 JSON。`);
        }
        try {
            event = expandQuests(event);
            draft.apply(event);
        } catch {
            throw new ReplayError(`第 ${lineNumber} 行事件无效，请检查字段、首条快照及版本顺序。`);
        }
        next.push(event);
    }
    if (!next.length) throw new ReplayError('回放文件中没有事件。');

    // Commit only after validating the entire sequence in a separate store.
    store.clear();
    events = next;
    position = 0;
    source = label;
}

function isObject(value: unknown): value is Record<string, unknown> {
    return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function reply(line: Buffer) {
    let id = '';
    try {
        let request: unknown;
        try {
            request = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(line));
        } catch {
            throw new ReplayError('请求不是有效的 UTF-8 JSON。');
        }
        if (!isObject(request) || typeof request.id !== 'string') throw new ReplayError('请求缺少字符串 id。');
        id = request.id;
        const payload = request.payload;
        if (payload !== undefined && !isObject(payload)) throw new ReplayError('payload 必须为对象。');
        switch (request.type) {
            case 'route.calculate':
                return { id, ok: true, data: calculateRoute(payload) };
            case 'engine.ping':
            case 'engine.status':
                break;
            case 'replay.demo': {
                let text: string;
                try {
                    text = readFileSync(new URL('./demo.jsonl', import.meta.url), 'utf8');
                } catch {
                    throw new ReplayError('无法读取示例回放。');
                }
                load(text, '示例回放');
                break;
            }
            case 'replay.load':
                load(payload?.text, '文件回放');
                break;
            case 'replay.next':
                if (!events.length) throw new ReplayError('请先加载回放。');
                if (position >= events.length) throw new ReplayError('回放已结束，请重置后再单步。');
                store.apply(events[position]);
                position++;
                break;
            case 'replay.reset':
                if (!events.length) throw new ReplayError('请先加载回放。');
                store.clear();
                position = 0;
                break;
            default:
                throw new ReplayError('不支持的命令。');
        }
        return { id, ok: true, data: { source, position, total: events.length, states: store.list() } };
    } catch (error) {
        return { id, ok: false, error: error instanceof ReplayError || error instanceof NavigationError ? error.message : '回放处理失败。' };
    }
}

// Discard an oversized frame until its newline, then resume with the next command.
let chunks: Buffer[] = [];
let length = 0;
async function finishLine() {
    const response = length > maxLineBytes
        ? { id: '', ok: false, error: '请求行过长。' }
        : reply(Buffer.concat(chunks, length));
    chunks = [];
    length = 0;
    if (!process.stdout.write(JSON.stringify(response) + '\n')) await once(process.stdout, 'drain');
}

for await (const chunk of process.stdin) {
    let start = 0;
    while (start < chunk.length) {
        const lf = chunk.indexOf(10, start);
        const end = lf < 0 ? chunk.length : lf;
        length += end - start;
        if (length <= maxLineBytes) chunks.push(chunk.subarray(start, end));
        if (lf < 0) break;
        await finishLine();
        start = lf + 1;
    }
}
if (length) await finishLine();
