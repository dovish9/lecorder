import test from 'node:test';
import assert from 'node:assert/strict';
import {createLive} from '../../web/static/dashboard/live.js';

test('failed live draft keeps its audio connection and sends fresh PCM after recovery', async () => {
  let node, closed = false, pcmUploads = [];
  const interval = [];
  let live = {session_id:'session', state:'streaming', input_generation:0};
  globalThis.AudioContext = class {
    audioWorklet = {addModule: async () => {}};
    createMediaStreamSource() { return {connect() {}, disconnect() {}}; }
    async resume() {}
    async close() { closed = true; }
  };
  globalThis.AudioWorkletNode = class {
    messages = [];
    port = {postMessage: data => this.messages.push(data)};
    constructor() { node = this; }
    connect() {}
    disconnect() {}
  };
  globalThis.fetch = async (url, options) => {
    if (options.method === 'PUT') pcmUploads.push(url);
    return Response.json({live});
  };
  const app = {recordingStartedAt:Date.now(), aiControl:{enabled:true}};
  const controller = createLive({app, every: fn => interval.push(fn)});
  const heartbeat = async () => {
    interval[0]();
    await new Promise(resolve => setImmediate(resolve));
  };
  await controller.startLive('recording', {});
  live = {...live, state:'failed', error:'VAD failed'};
  await heartbeat();
  assert.equal(closed, false);
  assert.equal(node.messages.at(-1).aiEnabled, false);
  node.port.onmessage({data:{generation:0, start:16000, pcm:new Int16Array(2)}});
  assert.equal(pcmUploads.length, 0);
  live = {...live, state:'preparing', error:'', input_generation:1};
  await heartbeat();
  assert.deepEqual(node.messages.at(-1), {aiEnabled:true, generation:1});
  node.port.onmessage({data:{generation:1, start:48000, pcm:new Int16Array(2)}});
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(pcmUploads.length, 1);
  assert.match(pcmUploads[0], /start=48000&generation=1$/);
  controller.stopLive();
  assert.equal(closed, true);
});
