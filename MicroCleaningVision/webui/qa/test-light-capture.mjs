import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import test from 'node:test';
import {startQA} from './qa-delta12.mjs';

const sizes = [{width: 1024, height: 600}, {width: 1280, height: 720}];

test('Mock live lighting controls, failure feedback and in-viewport photos', {timeout: 90000}, async t => {
  const qa = await startQA('light-capture', {viewport: sizes[0]});
  t.after(() => qa.close());
  const {page} = qa;
  const card = page.locator('.live-light');
  const power = card.getByRole('switch', {name: '照明电源'});
  const range = card.getByRole('slider', {name: '照明亮度'});
  const status = card.getByRole('status');
  const note = page.locator('.capture-status');
  const photo = page.getByRole('button', {name: '拍照存证', exact: true});
  const checks = [];
  const sent = () => qa.intents.filter(intent => intent.name === 'light.set').map(intent => intent.args.percent);

  async function captureState(kind) {
    await page.waitForFunction(() => !document.querySelector('mcv-live-view')?.classList.contains('d6-view-enter'));
    for (const viewport of sizes) {
      await page.setViewportSize(viewport);
      // Account for the compositor before recording image/controls dimensions.
      await page.locator('.live-frame img').evaluate(image => image.decode());
      const [frame, light, action, slider] = await Promise.all([
        page.locator('.live-frame').boundingBox(), card.boundingBox(), photo.boundingBox(), range.boundingBox(),
      ]);
      for (const rect of [frame, light, action, slider]) {
        assert.ok(rect && rect.x >= 0 && rect.y >= 0 &&
          rect.x + rect.width <= viewport.width + 0.5 && rect.y + rect.height <= viewport.height + 0.5,
        JSON.stringify({viewport, rect, kind}));
      }
      assert.ok(frame.width >= viewport.width * 0.93 && frame.height >= viewport.height * 0.45,
        'the live image remains the main work area');
      assert.ok(action.height >= 44 && slider.height >= 44);
      assert.equal(await photo.isEnabled(), true);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), viewport.width);
      await qa.capture(`light-${kind}-${viewport.width}x${viewport.height}.png`);
      checks.push({kind, viewport, frame, light, action, slider});
    }
  }

  await qa.choose('camera.open');
  await qa.wait(s => s.camera && Boolean(s.frame));
  await qa.navigate('detect');
  await page.waitForFunction(() => document.querySelector('.live-frame img')?.naturalWidth > 0);
  assert.equal(await power.isEnabled(), true);
  assert.equal(await range.isEnabled(), true);
  assert.equal(await card.getAttribute('aria-disabled'), 'false');
  assert.equal(await power.getAttribute('aria-checked'), 'false');
  assert.match(await status.innerText(), /预设/);
  assert.equal(await note.innerText(), '照片存本机');
  assert.deepEqual(sent(), []);

  await power.click();
  await qa.wait(s => s.light.enabled && s.light.percent === 50);
  assert.equal(await range.inputValue(), '50');
  await captureState('available');

  await range.focus();
  await page.keyboard.press('End');
  await qa.wait(s => s.light.percent === 100);
  assert.equal(sent().at(-1), 100);
  await power.click();
  await qa.wait(s => !s.light.enabled && s.light.percent === 0);
  await power.click();
  await qa.wait(s => s.light.enabled && s.light.percent === 100);
  assert.equal(sent().at(-1), 100, 'the switch recalls the last positive level');

  const box = await range.boundingBox();
  await page.mouse.move(box.x + box.width - 8, box.y + box.height / 2);
  await page.mouse.down();
  for (const fraction of [.8, .66, .58, .42, .3]) {
    await page.mouse.move(box.x + box.width * fraction, box.y + box.height / 2, {steps: 3});
  }
  const tail = Number(await range.inputValue());
  await page.mouse.up();
  assert.ok(tail > 0 && tail < 50);
  await qa.wait(s => s.light.percent === tail);
  assert.equal(sent().at(-1), tail);

  await page.route('**/api/intents', async route => {
    const intent = route.request().postDataJSON();
    if (intent?.intent === 'light.set') {
      return route.fulfill({status: 503, json: {message: 'Mock write failure', error: 'LIGHT_UNAVAILABLE'}});
    }
    return route.continue();
  });
  const beforeFailure = sent().length;
  await range.focus();
  await page.keyboard.press('Home');
  await page.waitForFunction(() => document.querySelector('.light-status')?.textContent.includes('亮度发送失败'));
  assert.equal(await card.getAttribute('data-light-error'), 'true');
  await qa.sync();
  assert.match(await status.innerText(), /亮度发送失败/);
  assert.equal(sent().length, beforeFailure + 1);
  assert.equal((await qa.state()).light.percent, tail);

  await page.locator('#toast .toast').waitFor({state: 'detached'});
  await qa.navigate('work');
  await qa.navigate('detect');
  // Paint a missing-board snapshot in a fresh view of the same Mock session.
  await page.evaluate(() => {
    const live = document.querySelector('mcv-live-view');
    live.data = {...live.data, state: {...live.data.state,
      light: {...live.data.state.light, available: false},
      capture: {...live.data.state.capture, archive_enabled: true, archive_ready: true, archive_pending: 2},
    }};
  });
  assert.equal(await power.isDisabled(), true);
  assert.equal(await range.isDisabled(), true);
  assert.equal(await card.getAttribute('aria-disabled'), 'true');
  assert.match(await status.innerText(), /灯光不可用/);
  assert.equal(await note.innerText(), '照片存本机 · 云盘待同步 2');
  await captureState('unavailable');
  assert.equal(sent().length, beforeFailure + 1);
  assert.deepEqual(qa.pageErrors, []);
  await writeFile(join(qa.output, 'light-capture.json'), JSON.stringify({
    ...qa.metadata, unavailableFixture: 'Mock state injection into the rendered view', failureFixture: 'HTTP 503',
    checks, captures: qa.captures, sent: sent(), tail, pageErrors: qa.pageErrors,
  }, null, 2) + '\n');
  console.log('Light/capture artifacts: ' + qa.output);
});
