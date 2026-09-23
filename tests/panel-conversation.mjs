// Component-level integration test: real React and recorder hook, fake external services.
import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import renderer, { act } from 'react-test-renderer';
import { build } from 'esbuild';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createRequire } from 'node:module';

test('one-to-one conversation speaks saved questions, captures answers and exits during recording', async () => {
  const directory = await mkdtemp(join(tmpdir(), 'crackproof-ui-'));
  let tree, events, recorder, stoppedTracks = 0, mediaClosed = 0;
  let transcriptionAttempts = 0;
  const originalInterval = globalThis.setInterval, originalNow = Date.now;
  let meterTick, volume = 0, clock = originalNow();
  globalThis.setInterval = (callback, delay) => delay === 100 ? (meterTick = callback, -1) : originalInterval(callback, delay);
  Date.now = () => clock;
  const calls = [], spoken = [];
  const profile = { target_role: 'Backend Developer', experience_level: 'Fresher', skills: ['SQL'], projects: [], job_description: '' };
  const personas = [{ id: 'technical', name: 'Technical Interviewer', focus: 'Core concepts' }];
  let state;
  const clone = data => JSON.parse(JSON.stringify(data));
  globalThis.fetch = async (path, options = {}) => {
    calls.push(path);
    const data = typeof options.body === 'string' ? JSON.parse(options.body) : {};
    let result = { ok: true };
    if (path === '/api/panels') result = { ok: true, profile, personas, sessions: [], total_turns: 6 };
    else if (path === '/api/avatars/config') result = { ok: true, ready: true, avatars: [{ id: 'portrait', name: 'Test avatar' }] };
    else if (path.endsWith('/start')) { state = { id: 'test-panel', profile, status: 'active', selected_persona: data.persona, current: null, turns: [] }; result.session = clone(state); }
    else if (path.endsWith('/advance')) {
      if (state.status === 'report_pending') { state.status = 'completed'; state.report = { summary: 'Saved report', feedback: [] }; }
      else state.current = { number: state.turns.length + 1, persona: 'technical', question: `Saved question ${state.turns.length + 1}?` };
      result.session = clone(state);
    } else if (path.endsWith('/prepare')) result.connection = { room_id: 'test-room', persona: 'technical', expires_at: Date.now() / 1000 + 1800 };
    else if (path.endsWith('/speak')) { spoken.push(state.current.question); events.onSpeaking(true); }
    else if (path.endsWith('/transcribe')) {
      transcriptionAttempts++;
      if (transcriptionAttempts === 1) result = { ok: false, message: 'Temporary transcription outage' };
      else result.transcript = 'An index speeds up reads with extra write cost.';
    }
    else if (path.endsWith('/answer')) { assert.equal(data.question_number, state.current.number); state.turns.push({ ...state.current, answer: data.answer }); state.current = null; result.session = clone(state); }
    else if (path.endsWith('/finish')) { state.status = 'report_pending'; state.current = null; result.session = clone(state); }
    return { ok: true, status: 200, json: async () => result };
  };
  class Recorder {
    static isTypeSupported() { return true; }
    constructor(stream) { recorder = this; this.stream = stream; this.mimeType = 'audio/webm'; this.state = 'inactive'; }
    start() { this.state = 'recording'; }
    stop() { this.state = 'inactive'; this.ondataavailable?.({ data: new Blob(['test audio']) }); this.onstop?.(); }
  }
  globalThis.MediaRecorder = Recorder;
  globalThis.React = React;
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { mediaDevices: { getUserMedia: async () => ({ getTracks: () => [{ stop: () => stoppedTracks++ }] }) } } });
  globalThis.window = { React, MediaRecorder: Recorder, speechSynthesis: { cancel() {} }, addEventListener() {}, removeEventListener() {},
    AudioContext: class { createAnalyser() { return { fftSize: 1024, getFloatTimeDomainData: samples => samples.fill(volume) }; } createMediaStreamSource() { return { connect() {} }; } async resume() {} async close() {} },
    CrackProofVoice: { connectAvatar: async (connection, target, callbacks) => { events = callbacks; events.onVideo(true); return { close: async () => mediaClosed++, waitForVideo: async () => {} }; } } };
  globalThis.document = { createElement: () => ({ remove() {} }), head: { appendChild: script => queueMicrotask(() => script.onload()) } };
  const flush = () => act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });
  const button = text => tree.root.findAllByType('button').find(item => item.children.join('').includes(text));
  try {
    const output = join(directory, 'panel.cjs');
    await build({ entryPoints: ['ui/src/screens/interview/PanelScreen.jsx'], bundle: true, platform: 'node', format: 'cjs', outfile: output });
    const { PanelScreen } = createRequire(import.meta.url)(output);
    await act(async () => { tree = renderer.create(React.createElement(PanelScreen, { onSetup() {}, onHistory() {}, isGuest: true }), { createNodeMock: () => ({}) }); });
    await act(async () => { tree.root.findByProps({ className: 'card panel-persona persona-choice' }).props.onClick(); });
    await flush(); await flush();
    assert.deepEqual(spoken, ['Saved question 1?']);
    assert.equal(state.selected_persona, 'technical');
    await act(async () => { events.onSpeaking(false); });
    await act(async () => { events.onSpeaking(false); await new Promise(resolve => setTimeout(resolve, 850)); });
    assert.equal(recorder.state, 'recording');
    await act(async () => { clock += 3000; meterTick(); });
    assert.equal(recorder.state, 'recording', 'initial silence does not submit an empty answer');
    await act(async () => {
      volume = 0.1;
      for (let frame = 0; frame < 10; frame++) { clock += 100; meterTick(); }
      volume = 0; clock += 2300; meterTick();
    });
    await flush(); await flush();
    assert.equal(state.turns.length, 0, 'failed transcription does not submit an answer');
    await act(async () => { button('Retry transcription of my recording').props.onClick(); });
    await flush(); await flush();
    assert.equal(state.turns.length, 1);
    assert.equal(state.turns[0].answer, 'An index speeds up reads with extra write cost.');
    assert.deepEqual(spoken, ['Saved question 1?', 'Saved question 2?']);
    assert.equal(calls.filter(path => path.endsWith('/connect')).length, 1, 'same interviewer stays connected');
    await act(async () => { events.onSpeaking(false); });
    await act(async () => { await new Promise(resolve => setTimeout(resolve, 850)); });
    assert.equal(recorder.state, 'recording');
    await act(async () => { button('End interview & save report').props.onClick(); });
    await flush();
    assert.equal(state.status, 'completed');
    assert.equal(state.turns.length, 1, 'exit cancels unfinished recording');
    assert.equal(calls.filter(path => path.endsWith('/transcribe')).length, 2);
    assert.ok(stoppedTracks >= 2);
    assert.ok(mediaClosed > 0);
    assert.ok(calls.some(path => path.endsWith('/stop')));
    assert.deepEqual(spoken, ['Saved question 1?', 'Saved question 2?'], 'exit does not re-speak');
  } finally {
    if (tree) await act(async () => tree.unmount());
    globalThis.setInterval = originalInterval; Date.now = originalNow;
    await rm(directory, { recursive: true, force: true });
  }
});
