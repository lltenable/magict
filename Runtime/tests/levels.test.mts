import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { availableTracks, levelProgress, levelThreshold } from '../levels.mts';

test('character thresholds use strict-less-than boundary semantics', () => {
    assert.equal(levelProgress('character', 73).level, 2);
    assert.equal(levelProgress('character', 32677789).level, 50);
    assert.equal(levelProgress('character', 253643068).level, 74);
    assert.equal(levelProgress('character', 72).level, 1);
    assert.equal(levelProgress('character', 73).experienceToNext, 285);
    assert.equal(levelThreshold('character', 50), 32677789);
});
test('rebirth tracks are separate and use their own boundaries', () => {
    assert.equal(levelProgress('characterRebirth', 500).level, 2);
    assert.equal(levelProgress('characterRebirth', 499).level, 1);
    assert.equal(levelProgress('pet', 37).level, 2);
    assert.ok(!availableTracks.includes('petRebirth'));
});
test('every threshold has correct before, at, after and reverse lookup', () => {
    const catalog = JSON.parse(readFileSync(new URL('../../Data/LevelCatalog.json', import.meta.url), 'utf8')) as Record<string, number[]>;
    for (const track of availableTracks) {
        const values = catalog[track];
        assert.equal(levelProgress(track, 0).experienceToNext, values[1]);
        assert.equal(levelProgress(track, Number.MAX_SAFE_INTEGER).nextThreshold, null);
        for (let i = 0; i < values.length; i++) {
            const t = values[i];
            assert.equal(levelProgress(track, t).level, i + 1);
            assert.equal(levelThreshold(track, i + 1), t);
            if (t > 0) assert.equal(levelProgress(track, t - 1).level, i === 0 ? 1 : i);
            assert.equal(levelProgress(track, t + 1).level, i + 1);
        }
    }
});
test('rejects negative, fractional and unsafe experience values', () => {
    for (const exp of [-1, 1.5, Number.MAX_SAFE_INTEGER + 1, Infinity, NaN])
        assert.throws(() => levelProgress('character', exp), TypeError);
});
