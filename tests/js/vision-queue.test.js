import test from 'node:test';
import assert from 'node:assert/strict';

import { shouldKeepScreenshotQueue } from '../../web/js/vision-queue.js';

test('keeps screenshots after a timeout result', () => {
    assert.equal(shouldKeepScreenshotQueue({ success: false, error: 'timeout' }), true);
});

test('keeps screenshots when the client watchdog flags them', () => {
    assert.equal(shouldKeepScreenshotQueue({ success: false, keepQueue: true }), true);
});

test('clears screenshots after a successful analysis', () => {
    assert.equal(shouldKeepScreenshotQueue({ success: true, analysis: 'ok' }), false);
});

test('clears screenshots after a non-timeout failure', () => {
    assert.equal(shouldKeepScreenshotQueue({ success: false, error: 'rate_limited' }), false);
});

test('handles a missing result', () => {
    assert.equal(shouldKeepScreenshotQueue(null), false);
    assert.equal(shouldKeepScreenshotQueue(undefined), false);
});
