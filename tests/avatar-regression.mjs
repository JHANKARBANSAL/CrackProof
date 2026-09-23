import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { patchAgoraSdp } from '../ui/patchAgoraSdp.mjs';
import { deadline, ConnectionTimeout } from '../ui/src/voice/deadline.js';

test('installed Agora parser accepts Chrome ICE extension without changing SDP tokens', async () => {
  const original = await readFile('node_modules/agora-rtc-sdk-ng/AgoraRTC_N-production.js', 'utf8');
  const parse = source => {
    const method = source.match(/parseIceOptions\(e\)\{.*?this\.attributes\.iceOptions=t\}/)[0];
    // Exercise the installed SDK method with the two SDP character grammars.
    const Parser = new Function('E', `return class { ${method} }`)(character => /[a-zA-Z0-9+/]/.test(character || ''));
    const parser = new Parser();
    parser.attributes = {};
    parser.atEnd = e => e._cur >= e.attValue.length;
    parser.extractOneOrMore = (e, predicate) => { const start = e._cur; while (!parser.atEnd(e) && predicate(e.attValue[e._cur])) e._cur++; return e.attValue.slice(start, e._cur); };
    parser.consumeToken = (text, offset) => { while (offset < text.length && /[a-zA-Z0-9+/_-]/.test(text[offset])) offset++; return offset; };
    parser.extract = (e, fn) => { const start = e._cur; e._cur = fn(e.attValue, e._cur); return e.attValue.slice(start, e._cur); };
    parser.consumeAttributeSpace = e => { if (e.attValue[e._cur] !== ' ') throw new Error('Invalid space'); e._cur++; };
    parser.parseIceOptions({ attValue: 'trickle goog-sped-v1', _cur: 0 });
    return parser.attributes.iceOptions;
  };
  assert.throws(() => parse(original), /Invalid space/);
  assert.deepEqual(parse(patchAgoraSdp(original)), ['trickle', 'goog-sped-v1']);
  assert.throws(() => patchAgoraSdp('SDK parser changed'), /Review/);
});

test('stalled connections time out and cancellation settles immediately', async () => {
  await assert.rejects(deadline(new Promise(() => {}), 'Network timed out', null, 10), ConnectionTimeout);
  const controller = new AbortController();
  const pending = deadline(new Promise(() => {}), 'Network timed out', controller.signal);
  controller.abort();
  await assert.rejects(pending, /cancelled/);
  assert.equal(await deadline(Promise.resolve('connected'), 'timeout'), 'connected');
});
