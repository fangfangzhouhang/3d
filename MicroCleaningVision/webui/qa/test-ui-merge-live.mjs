import assert from 'node:assert/strict';
import {readFile, readdir, writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import test from 'node:test';
import {startQA, sha} from './qa-delta12.mjs';

test('live view renders the shared Mock preview, saves its exact PNG and links back into the workflow',
  {timeout: 90000}, async () => {
    const qa = await startQA('ui-merge-live');
    const {page} = qa;
    const intents = [];
    page.on('request', request => {
      if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/intents') {
        intents.push(request.postDataJSON().intent);
      }
    });
    const route = id => page.waitForFunction(id => document.querySelector('mcv-shell')?.route === id, id);
    const openLive = async () => {
      const tools = page.locator('#header .tools-menu summary');
      if (await tools.isVisible()) await tools.click();
      await page.locator('#header').getByRole('button', {name: '实时画面', exact: true}).click();
    };
    const live = page.locator('mcv-live-view');
    const photo = live.getByRole('button', {name: '拍照存证', exact: true});
    try {
      await openLive();
      await route('detect');
      assert.equal((await qa.state()).phase, 'idle');
      assert.deepEqual(intents, []);
      assert.equal(await photo.isDisabled(), true);
      assert.equal(await live.locator('img[data-camera-frame]').count(), 0);
      await live.getByRole('button', {name: '← 返回流程', exact: true}).click();
      await route('work');

      await qa.choose('camera.open');
      const preview = await qa.wait(state => state.camera && Boolean(state.frame));
      assert.equal(preview.phase, 'live');
      await openLive();
      await route('detect');
      const image = live.locator('img[data-camera-frame]');
      await image.waitFor({state: 'visible'});
      await page.waitForFunction(() => document.querySelector('mcv-live-view img[data-camera-frame]')?.naturalWidth > 0);
      assert.equal(await image.getAttribute('src'), preview.frame);
      assert.equal(await photo.isEnabled(), true);
      assert.equal(await live.locator('.live-actions button').count(), 3);

      const request = page.waitForResponse(response => response.request().method() === 'POST'
        && response.request().postDataJSON()?.intent === 'camera.capture');
      await photo.click();
      const response = await request;
      assert.equal(response.status(), 200);
      const receipt = await response.json();
      assert.equal(receipt.accepted, true);
      assert.equal(receipt.evidence, 'mock');
      assert.match(receipt.path, /^camera-captures\/mock-\d{8}T\d{6}Z-[a-f0-9]+\.png$/);
      const saved = await readFile(join(qa.bridgeRoot, receipt.path));
      assert.deepEqual(saved, Buffer.from(preview.frame.split(',')[1], 'base64'));
      assert.equal((await readdir(join(qa.bridgeRoot, 'camera-captures'))).length, 1);
      assert.equal((await qa.state()).phase, 'live');
      await qa.capture('ui-merge-live.png');

      await live.getByRole('button', {name: '去手动控制', exact: true}).click();
      await route('jog');
      await page.locator('mcv-jog').getByRole('button', {name: '退出', exact: true}).click();
      await route('work');
      await openLive();
      await route('detect');
      await live.getByRole('button', {name: '去自动对焦', exact: true}).click();
      await route('work');
      assert.equal((await qa.state()).phase, 'live');
      assert.deepEqual(intents, ['camera.open', 'camera.capture']);
      assert.deepEqual(qa.pageErrors, []);
      await writeFile(join(qa.output, 'ui-merge-live.json'), JSON.stringify({
        renderedSource: preview.evidence, receipt, sha256: sha(saved), intents,
      }, null, 2) + '\n');
      console.log(`Live view proof: ${qa.output}`);
    } finally {
      await qa.close();
    }
  });
