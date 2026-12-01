import assert from 'node:assert/strict';
import test from 'node:test';
import {captureStatus, makeLightQueue} from '../light-controls.js';

function lightClock() {
  let now = 0, id = 0;
  const timers = new Map();
  return {
    now: () => now,
    setTimer(fn, delay) {
      timers.set(++id, {fn, time: now + delay});
      return id;
    },
    clearTimer(key) { timers.delete(key); },
    async advance(time) {
      for (const [key, entry] of timers) {
        if (entry.time > time) continue;
        now = entry.time;
        timers.delete(key);
        entry.fn();
        await Promise.resolve();
      }
      now = time;
      await Promise.resolve();
    },
  };
}

test('drag requests keep a 200 ms interval and retain the released tail', async () => {
  const clock = lightClock(), output = [];
  const queue = makeLightQueue(value => { output.push([clock.now(), value]); return true; }, () => {}, clock);
  queue.offer(0);
  for (let t = 10; t <= 930; t += 10) {
    await clock.advance(t);
    queue.offer(t / 10);
  }
  queue.offer(93); // Release commits the same latest input.
  await clock.advance(1200);
  assert.deepEqual(output.map(entry => entry[0]), [0, 200, 400, 600, 800, 1000]);
  assert.equal(output.at(-1)[1], 93);
  assert.equal(queue.value, null);
});

test('one request remains in flight and a failed latest write is not retried', async () => {
  const clock = lightClock(), emitted = [], results = [];
  let finish;
  const queue = makeLightQueue(value => {
    emitted.push(value);
    if (value === 20) return new Promise(resolve => { finish = resolve; });
    throw new Error('fixture write failed');
  }, accepted => { if (accepted !== undefined) results.push(accepted); }, clock);
  queue.offer(20);
  queue.offer(51);
  await clock.advance(300);
  queue.offer(87);
  assert.deepEqual(emitted, [20]);
  finish(true);
  await Promise.resolve();
  assert.deepEqual(emitted, [20, 87]);
  assert.deepEqual(results, [true, false]);
  await clock.advance(1000);
  assert.deepEqual(emitted, [20, 87]);
});

test('clearing unavailable or unmounted controls cannot emit an old tail', async () => {
  const clock = lightClock(), emitted = [];
  const queue = makeLightQueue(value => { emitted.push(value); return true; }, () => {}, clock);
  queue.offer(10);
  await clock.advance(30);
  queue.offer(16);
  queue.clearPending();
  await clock.advance(40);
  queue.offer(18);
  queue.dispose();
  await clock.advance(500);
  queue.offer(50);
  assert.deepEqual(emitted, [10]);
});

test('archive hint reflects only bridge state and remains true before the first scan', () => {
  assert.equal(captureStatus(undefined), '照片存本机');
  assert.equal(captureStatus({archive_enabled: false, archive_pending: 7}), '照片存本机');
  assert.equal(captureStatus({archive_enabled: true, archive_ready: false, archive_pending: 0}), '照片存本机 · 正在核对云盘');
  assert.equal(captureStatus({archive_enabled: true, archive_ready: false, archive_pending: 3}), '照片存本机 · 云盘待同步 3');
  assert.equal(captureStatus({archive_enabled: true, archive_ready: true, archive_pending: 0}), '云盘已同步');
});
