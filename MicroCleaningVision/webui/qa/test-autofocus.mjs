import assert from 'node:assert/strict';
import {readFile, writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import test from 'node:test';
import {startQA} from './qa-delta12.mjs';

const viewport = {width: 1024, height: 600};
const registration = {
  part_id: 'autofocus-browser',
  design_id: 'design-focus',
  batch_id: 'batch-focus',
  resin_batch: 'resin-focus',
};
const targets = [{id: 'V-browser', x_pulses: 10, y_pulses: 0}];

test('Mock browser starts autofocus in a process group and displays the published view result',
  {timeout: 100000}, async t => {
    const qa = await startQA('autofocus', {viewport});
    t.after(() => qa.close());
    const {page} = qa;
    page.setDefaultTimeout(8000);

    await qa.choose('camera.open');
    await qa.wait(s => s.camera && Boolean(s.frame));
    await qa.navigate('jog');
    await qa.choose('zero');
    await qa.answer();
    await qa.choose('arm', {mode: 'session'});
    await qa.wait(s => s.armed && s.arm_mode === 'session');
    // Mock at 1000 pulses/mm. Keep the whole default ±100 µm window inside Z travel.
    await qa.intent('jog', {direction: 'UP', steps: 200});
    const centered = await qa.wait(s => s.confirmation || (!s.busy && s.position.z_steps === 200));
    if (centered.confirmation) await qa.answer();
    await qa.wait(s => !s.busy && s.position.z_steps === 200);

    await qa.navigate('detect');
    await page.locator('[data-dataset-toggle]').click();
    const panel = page.locator('mcv-live-view .live-dataset');
    for (const [name, value] of Object.entries(registration)) {
      await panel.locator(`[name="${name}"]`).fill(value);
    }
    await panel.locator('[data-dataset-open]').click();
    const opened = await qa.wait(s => s.dataset?.group?.group_type === 'process');
    const groupId = opened.dataset.group.group_id;
    await qa.sync();
    await panel.locator('[data-dataset-autofocus] > summary').click();
    const begin = panel.locator('[data-dataset-autofocus-start]');
    assert.equal(await begin.isDisabled(), true);
    const role = 'pre_develop';
    await panel.locator('[name="role"]').selectOption(role);
    const input = panel.locator('[name="autofocus_coordinates"]');
    await input.fill('[{"id":"V1","x_pulses":0.5,"y_pulses":0}]');
    await begin.click();
    assert.match(await panel.locator('[data-dataset-autofocus-error]').innerText(), /整数脉冲/);
    assert.equal(qa.intents.some(intent => intent.name === 'dataset.autofocus'), false);
    await input.fill(JSON.stringify(targets));
    await begin.scrollIntoViewIfNeeded();
    const beginRect = await begin.boundingBox();
    assert.ok(beginRect && beginRect.height >= 44 && beginRect.width >= 44 &&
      beginRect.y >= 0 && beginRect.y + beginRect.height <= viewport.height + .5, JSON.stringify(beginRect));

    const [response] = await Promise.all([
      page.waitForResponse(response => response.url().endsWith('/api/intents') &&
        response.request().postDataJSON()?.intent === 'dataset.autofocus'),
      begin.click(),
    ]);
    assert.equal(response.status(), 200, await response.text());
    const running = await qa.wait(s => s.dataset?.autofocus?.status === 'running');
    const {batch_id: batchId} = running.dataset.autofocus;
    await qa.sync();
    assert.match(await panel.locator('[data-dataset-autofocus-status]').innerText(), /运行中 · 已处理 0\/1/);
    assert.equal(await panel.locator('[data-dataset-capture]').isDisabled(), true);
    assert.equal(await panel.locator('[data-dataset-close]').isDisabled(), true);
    assert.equal(await page.locator('button.global-stop').isEnabled(), true);
    await qa.capture('autofocus-running-1024x600.png');

    const confirmations = [];
    let previousId = null;
    let result;
    for (;;) {
      result = await qa.wait(s => s.dataset?.autofocus?.status !== 'running' ||
        (s.confirmation && s.confirmation.id !== previousId));
      if (result.dataset.autofocus.status !== 'running') break;
      previousId = result.confirmation.id;
      confirmations.push(result.confirmation.kind);
      await qa.sync();
      await page.locator('mcv-confirm').getByRole('button', {name: '确认', exact: true}).click();
    }

    const summary = result.dataset.autofocus;
    assert.equal(summary.status, 'complete', JSON.stringify(summary));
    assert.deepEqual([summary.processed, summary.completed], [1, 1]);
    assert.ok(confirmations.length >= 2 && confirmations.every(kind => kind === 'motion'));
    const [view] = summary.views;
    assert.equal(view.id, targets[0].id);
    assert.equal(view.status, 'focused');
    assert.ok(Number.isFinite(view.z_focus_um) && Math.abs(view.z_focus_um - 215) <= 5);
    assert.equal(view.recognition, 'not_connected');
    assert.match(view.photo, /^mock-.*\.png$/);
    await qa.sync();
    assert.match(await panel.locator('[data-dataset-autofocus-status]').innerText(), /已处理 1\/1 · 成功 1/);
    const resultsText = await panel.locator('[data-dataset-autofocus-views]').innerText();
    assert.match(resultsText, /V-browser · 已拍正式图/);
    assert.match(resultsText, /焦点 Z \d+ μm.*识别模型未连接/);
    assert.equal(await panel.locator('[data-dataset-close]').isEnabled(), true);
    await qa.capture('autofocus-complete-1024x600.png');

    await panel.locator('[data-dataset-close]').click();
    await qa.wait(s => s.dataset?.group === null);
    const root = join(qa.bridgeRoot, 'camera-captures');
    const report = JSON.parse(await readFile(join(root, 'dataset_reports', groupId, `${batchId}.json`), 'utf8'));
    assert.equal(report.status, 'complete');
    assert.equal(report.views[0].photo, view.photo);
    const groupDir = join(root, 'dataset_inbox', groupId);
    const photoStem = view.photo.slice(0, -4);
    const sidecar = JSON.parse(await readFile(join(groupDir, `${photoStem}.json`), 'utf8'));
    assert.equal(sidecar.file, view.photo);
    assert.equal(sidecar.role, role);
    assert.equal(sidecar.source, 'mock');
    assert.ok(Math.abs(sidecar.stage_z * 1000 - view.z_focus_um) < 0.001);
    const recognition = JSON.parse(await readFile(join(groupDir, `${photoStem}.recognition`, 'recognition.json'), 'utf8'));
    assert.deepEqual(recognition, []);
    assert.deepEqual(qa.intents.filter(intent => intent.name === 'dataset.autofocus'), [
      {name: 'dataset.autofocus', args: {group_id: groupId, role, targets}, source: 'browser'},
    ]);
    assert.deepEqual(qa.pageErrors, []);
    await writeFile(join(qa.output, 'autofocus-browser.json'), JSON.stringify({
      ...qa.metadata, viewport, beginRect, report, sidecar, recognition, confirmations, captures: qa.captures,
    }, null, 2) + '\n');
    console.log(`Autofocus browser artifacts: ${qa.output}`);
  });
