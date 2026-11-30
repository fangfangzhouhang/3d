import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import test from 'node:test';
import { startQA } from './qa-delta12.mjs';

const workflow = [
  { id: 'work', step: 1 },
  { id: 'review', mode: 'review', step: 2 },
  { id: 'work', step: 3 },
  { id: 'review', mode: 'recheck', step: 4 },
  { id: 'report', step: 5 },
];

function waitForRoute(page, id) {
  return page.waitForFunction(expected => document.querySelector('mcv-shell')?.route === expected, id)
    .catch(error => { throw new Error(`route ${id} did not open`, { cause: error }); });
}

test('all kiosk routes have a persistent header and a working exit without navigation intents', { timeout: 120_000 }, async t => {
  const qa = await startQA('ui-merge-navigation', { viewport: { width: 1280, height: 800 } });
  t.after(() => qa.close());
  const { page } = qa;
  page.setDefaultTimeout(8000);
  const header = page.locator('#header header');
  const logo = header.locator('button[data-logo]');
  const flow = header.locator('nav.d8-flow');
  const flowButton = step => flow.locator('button[data-action="flow.nav"]').nth(step - 1);
  const tool = label => header.getByRole('button', { name: label, exact: true });
  const start = page.locator('#content').getByRole('button', { name: '开始', exact: true });
  const posts = [];
  page.on('request', request => {
    if (request.method() === 'POST') posts.push(new URL(request.url()).pathname);
  });
  const registry = await page.evaluate(async () => {
    const { pages } = await import('/pages.js');
    return Object.fromEntries([...pages].map(([id, route]) => [id, route.component]));
  });
  const exits = [];
  const phases = {};

  async function navigateOnly(action, id) {
    const before = await qa.state();
    const postCount = posts.length;
    await action();
    await waitForRoute(page, id);
    assert.equal((await qa.state()).phase, before.phase, `navigation to ${id} rewrote bridge phase`);
    assert.deepEqual(posts.slice(postCount), [], `navigation to ${id} submitted a POST`);
  }

  async function auditAndExit(id) {
    await waitForRoute(page, id);
    await page.locator(`#content ${registry[id]}`).waitFor({ state: 'visible' });
    assert.equal(await header.count(), 1, `${id} should have one header`);
    assert.equal(await page.locator('nav.d8-flow').filter({ visible: true }).count(), 1, `${id} should show the shared workflow once`);
    await tool('手动控制').click({ trial: true });
    await tool('实时画面').click({ trial: true });
    await header.locator('button.global-stop').click({ trial: true });
    await navigateOnly(() => logo.click(), 'home');
    exits.push(id);
  }

  async function workflowState() {
    return flow.locator('button[data-action="flow.nav"]').evaluateAll(buttons => buttons.map(button => ({
      args: JSON.parse(button.dataset.args),
      disabled: button.disabled,
      current: button.getAttribute('aria-current') === 'step',
      reason: button.parentElement.querySelector('.d8-flow-reason')?.textContent.trim() || '',
      visibleReason: Boolean(button.parentElement.querySelector('.d8-flow-reason')?.getClientRects().length),
    })));
  }

  async function openMaintenance() {
    const box = await logo.boundingBox();
    assert.ok(box);
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    const lock = page.getByRole('dialog', { name: '维护解锁' });
    await lock.waitFor({ state: 'visible' });
    await page.mouse.up();
    await waitForRoute(page, 'home');
    // Same synthetic PIN written by startQA into its isolated fixture config.
    await lock.locator('input[aria-label="维护 PIN"]').fill('062814');
    await lock.getByRole('button', { name: '确认', exact: true }).click();
    const menu = page.getByRole('dialog', { name: '维护菜单' });
    await menu.waitFor({ state: 'visible' });
    return menu;
  }

  await auditAndExit('work');
  await auditAndExit('home');
  assert.deepEqual(await page.locator('#content').getByRole('button').allTextContents(), ['开始']);
  await navigateOnly(() => start.click(), 'work');
  phases.idle = await workflowState();
  assert.deepEqual(phases.idle.map(step => step.args), workflow);
  assert.deepEqual(phases.idle.map(step => step.current), [true, false, false, false, false]);
  assert.deepEqual(phases.idle.map(step => step.disabled), [false, true, true, true, true]);
  assert.ok(phases.idle.slice(1).every(step => step.reason && step.visibleReason));

  await navigateOnly(() => tool('手动控制').click(), 'jog');
  await auditAndExit('jog');
  await navigateOnly(() => tool('实时画面').click(), 'detect');
  await auditAndExit('detect');
  await page.evaluate(() => document.querySelector('mcv-shell').navigate('gallery'));
  await page.getByText('请先解锁维护菜单', { exact: true }).waitFor();
  await waitForRoute(page, 'home');
  const maintenance = await openMaintenance();
  await navigateOnly(() => maintenance.getByRole('button', { name: '清洗监控', exact: true }).click(), 'monitor');
  await auditAndExit('monitor');
  await openMaintenance();
  await navigateOnly(() => maintenance.getByRole('button', { name: /组件展示/ }).click(), 'gallery');
  await auditAndExit('gallery');

  await navigateOnly(() => start.click(), 'work');
  await navigateOnly(async () => {
    await header.locator('button[data-action="logs"]').click();
    await page.locator('.drawer').waitFor({ state: 'visible' });
    await header.locator('button[data-action="logs"]').click();
    await page.locator('.drawer').waitFor({ state: 'hidden' });
  }, 'work');
  await qa.choose('camera.open');
  await qa.choose('detect');
  await qa.wait(state => state.phase === 'review' && !state.busy);
  await qa.sync();
  await auditAndExit('review');
  await navigateOnly(() => flowButton(2).click(), 'review');
  await navigateOnly(() => qa.choose('panorama.mark-toggle'), 'annotation');
  await auditAndExit('annotation');

  await navigateOnly(() => flowButton(2).click(), 'review');
  await qa.choose('clean');
  await qa.answer();
  await qa.wait(state => state.phase === 'recheck_decision' && !state.busy);
  await qa.choose('recheck.finish');
  await qa.wait(state => state.phase === 'done' && !state.busy);
  await qa.sync();
  await waitForRoute(page, 'report');
  phases.done = await workflowState();
  assert.deepEqual(phases.done.map(step => step.args), workflow);
  assert.deepEqual(phases.done.map(step => step.current), [false, false, false, false, true]);
  assert.ok(phases.done.every(step => !step.disabled));
  for (const step of workflow) {
    await navigateOnly(() => flowButton(step.step).click(), step.id);
    if (step.mode) await page.waitForFunction(mode => document.querySelector('mcv-shell')?.reviewMode === mode, step.mode);
    assert.equal(await flowButton(step.step).getAttribute('aria-current'), 'step');
  }
  await auditAndExit('report');

  await navigateOnly(() => flowButton(2).click(), 'review');
  await qa.choose('treatment.open', { id: 'T3' });
  await auditAndExit('treatment');
  await navigateOnly(() => flowButton(2).click(), 'review');
  await qa.choose('treatment.open', { id: 'T3' });
  await waitForRoute(page, 'treatment');
  const slideEntry = page.locator('mcv-treatment [data-treatment-id="T3"] button[data-action="slide.open"]');
  await slideEntry.click();
  await auditAndExit('slide-align');

  assert.deepEqual([...exits].sort(), Object.keys(registry).sort(), 'every registered route needs an exercised exit');
  assert.deepEqual(qa.pageErrors, []);
  await writeFile(join(qa.output, 'ui-merge-navigation.json'), JSON.stringify({ registry, exits, phases }, null, 2) + '\n');
  t.diagnostic(`Exercised all ${exits.length} registered routes; artifacts in ${qa.output}`);
});

test('header reads real and mock modes from successive bridge state responses', { timeout: 45_000 }, async t => {
  const qa = await startQA('ui-merge-bridge-badge');
  t.after(() => qa.close());
  const page = await qa.context.newPage();
  const snapshot = await qa.state();
  assert.equal(snapshot.mode, 'mock');
  let state = snapshot;
  await page.addInitScript(() => {
    // This case drives /api/state explicitly. A closed SSE response can race
    // those snapshots and legitimately switch the online label underneath it.
    window.EventSource = class extends EventTarget { close() {} };
  });
  await page.route('**/api/state', route => route.fulfill({ json: state }));
  await page.goto(`${qa.base}/#work`);
  const mode = page.locator('#header [data-bridge-mode]');
  const camera = page.locator('#header [data-camera-status]');

  await mode.filter({ hasText: /^MOCK$/ }).waitFor({ state: 'visible' });
  await camera.waitFor({ state: 'visible' });
  const beforeCamera = await camera.textContent();
  state = { ...state, revision: state.revision + 1, mode: 'real', camera: true, evidence: 'camera' };
  await page.evaluate(() => document.querySelector('mcv-shell').load());
  await mode.filter({ hasText: /^REAL$/ }).waitFor({ state: 'visible' });
  assert.notEqual(await camera.textContent(), beforeCamera);
  state = { ...snapshot, revision: state.revision + 1 };
  await page.evaluate(() => document.querySelector('mcv-shell').load());
  await mode.filter({ hasText: /^MOCK$/ }).waitFor({ state: 'visible' });
  assert.equal(await camera.textContent(), beforeCamera);
  assert.deepEqual(qa.pageErrors, []);
});
