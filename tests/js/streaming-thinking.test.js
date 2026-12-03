import test from 'node:test';
import assert from 'node:assert/strict';

import { StreamingMarkdownParser } from '../../web/js/streaming-markdown-parser.js';

test('stripped thinking blocks do not leak into the pending slice', () => {
    const parser = new StreamingMarkdownParser();
    const html = parser.processChunk(
        '<think>**draft** text</think >\nFinal **answer** here'
    );

    assert.ok(html.includes('Final'));
    assert.ok(!html.includes('</think'));
    assert.ok(!html.includes('draft'));
});
