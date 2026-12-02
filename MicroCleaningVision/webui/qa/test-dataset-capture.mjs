import assert from 'node:assert/strict';
import {readdir, readFile, writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import test from 'node:test';
import {sha, startQA} from './qa-delta12.mjs';

const sizes = [{width: 1024, height: 600}, {width: 1280, height: 720}];
const required = {
  part_id: 'part-browser',
  design_id: 'design-03',
  batch_id: 'batch-07',
  resin_batch: 'resin-09',
};
const roles = ['pre_develop', 'golden_clean', 'post_spray', 'recheck'];

test('Mock live dataset capture opens, photographs all roles and closes from the panel',
  {timeout: 90000}, async t => {
    const qa = await startQA('dataset-capture', {viewport: sizes[0]});
    t.after(() => qa.close());
    const {page} = qa;
    page.setDefaultTimeout(8000);
    const panel = page.locator('mcv-live-view .live-dataset');
    const toggle = page.locator('[data-dataset-toggle]');
    const open = panel.locator('[data-dataset-open]');
    const close = panel.locator('[data-dataset-close]');
    const capture = panel.locator('[data-dataset-capture]');
    const groupLabel = panel.locator('[data-dataset-group]');
    const focus = panel.locator('[data-dataset-focus]');
    const role = panel.locator('select[name="role"]');
    const checks = [];

    await qa.choose('camera.open');
    await qa.wait(s => s.camera && Boolean(s.frame));
    await qa.navigate('detect');
    await page.waitForFunction(() => document.querySelector('.live-frame img')?.naturalWidth > 0);
    const ordinary = page.getByRole('button', {name: '拍照存证', exact: true});
    assert.equal(await ordinary.isEnabled(), true);

    await toggle.click();
    await open.scrollIntoViewIfNeeded();
    assert.equal(await open.isVisible(), true);
    const part = panel.locator('[name="part_id"]');
    await part.fill(required.part_id);
    await part.focus();
    // A successful bridge mutation publishes a new state while the operator edits.
    await qa.intent('light.set', {percent: 63});
    await qa.sync();
    assert.equal(await part.inputValue(), required.part_id);
    assert.equal(await part.evaluate(input => document.activeElement === input), true);
    for (const [field, value] of Object.entries(required)) {
      await panel.locator('[name="' + field + '"]').fill(value);
    }
    await qa.capture('dataset-registration-1024x600.png');
    await open.click();
    const opened = await qa.wait(s => !!s.dataset?.group);
    const groupId = opened.dataset.group.group_id;
    await qa.sync();
    assert.match(await groupLabel.innerText(), /grp-\d{8}-part-browser-\d+/);

    const photos = [];
    for (const value of roles) {
      await role.selectOption(value);
      const [response] = await Promise.all([
        page.waitForResponse(response => response.url().endsWith('/api/intents') &&
          response.request().postDataJSON()?.intent === 'dataset.capture'),
        capture.click(),
      ]).catch(async error => {
        const ui = await panel.evaluate(element => {
          const control = element.closest('mcv-dataset-capture-panel');
          return {pending: control.pending, online: control.data.online, groupId: control.groupId,
            hasSend: Boolean(control.data.send),
            role: element.querySelector('[name="role"]')?.value,
            disabled: element.querySelector('[data-dataset-capture]')?.disabled};
        });
        throw new Error(JSON.stringify({error: error.message, ui, pageErrors: qa.pageErrors,
          intents: qa.intents.filter(intent => intent.name?.startsWith('dataset.'))}));
      });
      assert.equal(response.status(), 200, await response.text());
      const after = await qa.wait(s => s.dataset?.last_photo?.role === value);
      photos.push(after.dataset.last_photo);
      await qa.sync();
      await page.waitForFunction(() => /合格|偏糊/.test(document.querySelector('[data-dataset-focus]')?.textContent));
      assert.match(await focus.innerText(), /\d+(?:\.\d+)?/);
    }

    for (const viewport of sizes) {
      await page.setViewportSize(viewport);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), viewport.width);
      const layout = {
        preview: await page.locator('.live-frame').boundingBox(),
        panel: await panel.evaluate(element => {
          const container = element.closest('mcv-dataset-capture-panel');
          const {x, y, width, height} = container.getBoundingClientRect();
          const css = getComputedStyle(container);
          return {x, y, width, height, overflowY: css.overflowY, touchAction: css.touchAction,
            fitsWidth: container.clientWidth === container.scrollWidth};
        }),
      };
      assert.ok(layout.preview.x + layout.preview.width <= layout.panel.x, JSON.stringify(layout));
      assert.ok(layout.preview.y >= 0 && layout.panel.y >= 0);
      assert.equal(layout.panel.overflowY, 'auto');
      assert.equal(layout.panel.touchAction, 'pan-y');
      assert.equal(layout.panel.fitsWidth, true);
      const controls = {};
      for (const [name, control] of Object.entries({role, capture, close})) {
        await control.scrollIntoViewIfNeeded();
        const rect = await control.boundingBox();
        assert.ok(rect && rect.height >= 44 && rect.width >= 44 &&
          rect.x >= 0 && rect.y >= 0 && rect.x + rect.width <= viewport.width + .5 &&
          rect.y + rect.height <= viewport.height + .5, JSON.stringify({name, viewport, rect}));
        controls[name] = rect;
      }
      checks.push({viewport, layout, controls});
      await qa.capture(`dataset-four-roles-${viewport.width}x${viewport.height}.png`);
    }

    await panel.locator('[data-dataset-metadata] summary').click();
    await panel.locator('[name="operator"]').fill('测试操作员');
    await panel.locator('[name="scale_um_per_px"]').fill('0.2854');
    await panel.locator('[name="notes"]').fill('Mock 浏览器联调');
    await close.click();
    await qa.wait(s => s.dataset?.group === null);
    await qa.sync();
    assert.deepEqual(qa.intents.filter(intent => intent.name === 'dataset.capture')
      .map(({args, source}) => ({...args, source})),
    roles.map(value => ({role: value, group_id: groupId, source: 'browser'})));
    assert.equal(new Set(photos.map(photo => photo.file)).size, 4);
    assert.deepEqual(qa.pageErrors, []);

    const groupPath = join(qa.bridgeRoot, 'camera-captures', 'dataset_inbox', groupId);
    const names = await readdir(groupPath);
    assert.equal(names.length, 9);
    const group = JSON.parse(await readFile(join(groupPath, 'group.json'), 'utf8'));
    for (const [key, value] of Object.entries(required)) assert.equal(group[key], value);
    assert.equal(group.operator, '测试操作员');
    assert.equal(group.scale_um_per_px, 0.2854);
    assert.equal(group.notes, 'Mock 浏览器联调');
    const files = {};
    for (const name of names) files[name] = sha(await readFile(join(groupPath, name)));
    for (const photo of photos) {
      const sidecarPath = join(groupPath, photo.file.replace(/\.png$/, '.json'));
      const sidecar = JSON.parse(await readFile(sidecarPath, 'utf8'));
      assert.equal(sidecar.file, photo.file);
      assert.equal(sidecar.role, photo.role);
      assert.equal(sidecar.source, 'mock');
      assert.equal(sidecar.light_percent, 63);
      assert.equal(sidecar.focus_score, photo.focus_score);
    }
    await writeFile(join(qa.output, 'dataset-capture.json'), JSON.stringify({
      ...qa.metadata, group, photos, files, checks, captures: qa.captures, pageErrors: qa.pageErrors,
    }, null, 2) + '\n');
    console.log('Dataset capture artifacts: ' + qa.output);
  });
