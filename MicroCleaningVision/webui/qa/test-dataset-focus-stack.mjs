import assert from 'node:assert/strict';
import {mkdir, readFile, readdir, writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import test from 'node:test';
import {sha, startQA} from './qa-delta12.mjs';

const viewport = {width: 1024, height: 600};
const registration = {
  part_id: 'focus-browser',
  design_id: 'design-focus',
  batch_id: 'batch-focus',
  resin_batch: 'resin-focus',
};
const photoFields = [
  'file', 'role', 'captured_at', 'stage_x', 'stage_y', 'stage_z', 'focus_score',
  'exposure_us', 'gain', 'light_percent', 'source', 'mean_gray', 'p95_gray', 'saturation_ratio',
];

async function touchTarget(control) {
  await control.scrollIntoViewIfNeeded();
  const rect = await control.boundingBox();
  assert.ok(rect && rect.width >= 44 && rect.height >= 44 &&
    rect.x >= 0 && rect.y >= 0 && rect.x + rect.width <= viewport.width + .5 &&
    rect.y + rect.height <= viewport.height + .5, JSON.stringify(rect));
  return rect;
}

test('Mock browser opens and publishes a focus stack through the existing motion gates',
  {timeout: 90000}, async t => {
    const qa = await startQA('dataset-focus-stack', {viewport});
    t.after(() => qa.close());
    const {page} = qa;
    const archiveDir = join(qa.output, 'archive-fixture');
    await mkdir(archiveDir);
    await writeFile(join(qa.output, 'kiosk.json'), JSON.stringify({archive_dir: archiveDir}));
    const restart = await qa.restartBridge();
    page.setDefaultTimeout(8000);
    await page.waitForFunction(session => document.querySelector('mcv-shell')?.state?.session === session,
      (await qa.state()).session);
    const panel = page.locator('mcv-live-view .live-dataset');
    const scanButton = panel.locator('[data-dataset-scan]');
    const closeButton = panel.locator('[data-dataset-close]');
    const scanStatus = panel.locator('[data-dataset-scan-status]');
    const exposureStatus = panel.locator('[data-dataset-exposure]');
    const role = panel.locator('[name="role"]');

    await qa.choose('camera.open');
    await qa.wait(s => s.camera && Boolean(s.frame));
    await qa.navigate('detect');
    await page.locator('[data-dataset-toggle]').click();
    const groupType = panel.locator('[name="group_type"]');
    assert.equal(await groupType.inputValue(), 'process');
    await groupType.selectOption('focus_stack');
    for (const [name, value] of Object.entries(registration)) {
      await panel.locator(`[name="${name}"]`).fill(value);
    }
    await panel.locator('[data-dataset-open]').click();
    const opened = await qa.wait(s => s.dataset?.group?.group_type === 'focus_stack');
    const groupId = opened.dataset.group.group_id;
    await qa.sync();
    assert.equal(await role.isHidden(), true);
    assert.equal(await scanButton.isDisabled(), true);
    assert.match(await panel.locator('[data-dataset-scan-ready]').innerText(), /人工归零/);
    assert.equal(await closeButton.innerText(), '结束未完成组');
    assert.equal(await page.getByRole('button', {name: '拍照存证', exact: true}).isEnabled(), true);
    assert.deepEqual(qa.intents.filter(intent => ['arm', 'jog', 'dataset.scan'].includes(intent.name)), []);

    // The existing motion intents prepare this Mock fixture's center at Z = 100 µm.
    await qa.navigate('jog');
    await qa.choose('zero');
    await qa.answer();
    await qa.choose('arm', {mode: 'session'});
    await qa.wait(s => s.armed && s.arm_mode === 'session');
    await qa.intent('jog', {direction: 'UP', steps: 100});
    const centered = await qa.wait(s => s.confirmation || (!s.busy && s.position.z_steps === 100));
    if (centered.confirmation) await qa.answer();
    await qa.wait(s => !s.busy && s.position.z_steps === 100);
    await qa.navigate('detect');
    await qa.sync();
    assert.equal(await scanButton.isEnabled(), true);
    const startRect = await touchTarget(scanButton);

    const [scanResponse] = await Promise.all([
      page.waitForResponse(response => response.url().endsWith('/api/intents') &&
        response.request().postDataJSON()?.intent === 'dataset.scan'),
      scanButton.click(),
    ]);
    assert.equal(scanResponse.status(), 200, await scanResponse.text());
    await qa.wait(s => s.dataset?.scan?.status === 'running', 8000);
    await qa.sync();
    assert.equal(await scanButton.isDisabled(), true);
    assert.equal(await closeButton.isDisabled(), true);
    assert.match(await scanStatus.innerText(), /正在对焦扫描.*\d+\/21 张/);
    await qa.capture('focus-stack-running-1024x600.png');

    const acceptedConfirmations = [];
    let previousConfirmation = null;
    let result;
    for (;;) {
      result = await qa.wait(s => s.dataset?.scan?.status !== 'running' ||
        (s.confirmation && s.confirmation.id !== previousConfirmation));
      if (result.dataset.scan.status !== 'running') break;
      previousConfirmation = result.confirmation.id;
      acceptedConfirmations.push(result.confirmation.kind);
      await qa.sync();
      await page.locator('mcv-confirm').getByRole('button', {name: '确认', exact: true}).click();
    }
    assert.equal(result.dataset.scan.status, 'complete', JSON.stringify(result.dataset.scan));
    assert.deepEqual([result.dataset.scan.captured, result.dataset.scan.total], [21, 21]);
    assert.deepEqual(acceptedConfirmations, Array(21).fill('motion'));
    assert.equal(result.dataset.exposure.status, 'qualified');
    assert.ok(result.dataset.exposure.frames.length >= 1 && result.dataset.exposure.frames.length <= 5);
    await qa.sync();
    assert.match(await scanStatus.innerText(), /对焦扫描完成.*21\/21 张/);
    assert.match(await exposureStatus.innerText(), /自动调光合格/);
    const settings = result.dataset.scan.settings;
    assert.equal(await panel.locator('[data-dataset-scan-settings]').innerText(),
      `本组拍摄参数 · 灯光 ${settings.light_percent}% · 曝光 ${settings.exposure_us} μs · 增益 ${settings.gain}`);
    assert.match(await panel.locator('[data-dataset-focus]').innerText(), /对焦帧 · 清晰度 \d/);
    assert.equal(await closeButton.innerText(), '关组');
    assert.equal(await closeButton.isEnabled(), true);
    const closeRect = await touchTarget(closeButton);
    assert.deepEqual(await readdir(archiveDir), []);
    await qa.capture('focus-stack-completed-1024x600.png');
    await closeButton.click();
    await qa.wait(s => s.dataset?.group === null && s.dataset.archive_ready && s.dataset.archive_pending === 0);

    const groupPath = join(qa.bridgeRoot, 'camera-captures', 'dataset_inbox', groupId);
    const group = JSON.parse(await readFile(join(groupPath, 'group.json'), 'utf8'));
    assert.equal(group.group_type, 'focus_stack');
    assert.equal(group.group_id, groupId);
    const entries = await readdir(groupPath);
    assert.equal(entries.length, 43);
    const archivePath = join(archiveDir, 'dataset_inbox', groupId);
    assert.deepEqual((await readdir(archivePath)).sort(), entries.toSorted());
    const hashes = {};
    for (const name of entries) {
      hashes[name] = sha(await readFile(join(groupPath, name)));
      assert.equal(sha(await readFile(join(archivePath, name))), hashes[name]);
    }
    const frames = [];
    for (const name of entries.filter(name => name !== 'group.json' && name.endsWith('.json'))) {
      const sidecar = JSON.parse(await readFile(join(groupPath, name), 'utf8'));
      assert.deepEqual(Object.keys(sidecar).sort(), photoFields.toSorted());
      assert.equal(sidecar.role, 'focus_frame');
      assert.equal(sidecar.source, 'mock');
      assert.deepEqual([sidecar.stage_x, sidecar.stage_y], [0, 0]);
      for (const name of ['focus_score', 'mean_gray', 'p95_gray', 'saturation_ratio', 'light_percent', 'exposure_us', 'gain']) {
        assert.ok(Number.isFinite(sidecar[name]), `${name} must be numeric`);
      }
      assert.equal(`${sidecar.file.slice(0, -4)}.json`, name);
      assert.ok(hashes[sidecar.file]);
      frames.push({...sidecar, sha256: hashes[sidecar.file]});
    }
    frames.sort((a, b) => a.stage_z - b.stage_z);
    assert.deepEqual(frames.map(frame => Math.round(frame.stage_z * 1000)),
      Array.from({length: 21}, (_, index) => 50 + index * 5));
    assert.equal(new Set(frames.map(frame => JSON.stringify([frame.light_percent, frame.exposure_us, frame.gain]))).size, 1);
    assert.deepEqual(qa.pageErrors, []);
    assert.deepEqual(qa.intents.filter(intent => intent.name === 'dataset.scan'), [
      {name: 'dataset.scan', args: {group_id: groupId}, source: 'browser'},
    ]);
    await writeFile(join(qa.output, 'dataset-focus-stack.json'), JSON.stringify({
      ...qa.metadata, restart, group, viewport, startRect, closeRect, acceptedConfirmations,
      scan: result.dataset.scan, exposure: result.dataset.exposure, frames, archivePath, hashes, captures: qa.captures,
    }, null, 2) + '\n');
    console.log(`Dataset focus-stack artifacts: ${qa.output}`);
  });
