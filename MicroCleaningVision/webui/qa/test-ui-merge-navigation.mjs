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

test('the cover separates development from capture and every operational route keeps a reachable stop without navigation intents', { timeout: 120_000 }, async t => {
  const qa = await startQA('ui-merge-navigation', { viewport: { width: 1280, height: 800 } });
  t.after(() => qa.close());
  const { page } = qa;
  page.setDefaultTimeout(8000);
  const header = page.locator('#header header');
  const logo = header.locator('button[data-logo]');
  const flow = header.locator('nav.d8-flow');
  const flowHelp = flow.locator('details.d8-flow-help');
  const flowHelpToggle = flowHelp.locator('summary');
  const visibleFlowReasons = flowHelp.locator('.d8-flow-reason:visible');
  const flowButton = step => flow.locator('button[data-action="flow.nav"]').nth(step - 1);
  const tool = label => header.getByRole('button', { name: label, exact: true });
  const cover = page.locator('#content mcv-home');
  const coverBrand = cover.locator('button[data-logo]');
  const start = cover.getByRole('button', { name: '正式显影', exact: true });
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
  const flowHelpChecks = {};
  const coverChecks = {};
  const headerChildren = page.locator('#header *');

  async function navigateOnly(action, id) {
    const before = await qa.state();
    const postCount = posts.length;
    await action();
    await waitForRoute(page, id);
    assert.equal((await qa.state()).phase, before.phase, `navigation to ${id} rewrote bridge phase`);
    assert.deepEqual(posts.slice(postCount), [], `navigation to ${id} submitted a POST`);
  }

  async function assertCoverHasNoHeader() {
    await cover.waitFor({ state: 'visible' });
    assert.equal(await headerChildren.count(), 0, 'home must have no rendered header controls');
  }

  async function enterFromCover() {
    await assertCoverHasNoHeader();
    await navigateOnly(() => start.click(), 'work');
    await header.waitFor({ state: 'visible' });
    if (['idle','live'].includes((await qa.state()).phase)) {
      await page.locator('.work-mock-scan').waitFor();
      assert.equal(await header.locator('.step-menu summary .step-count').innerText(), '1 / 6');
      await navigateOnly(() => header.locator('.tools-menu summary').click(), 'work');
      await navigateOnly(() => header.getByRole('button',{name:'返回脚本演示',exact:true}).click(), 'work');
    }
    assert.equal(await flowButton(1).getAttribute('aria-current'), 'step', 'Start always selects scan');
  }

  async function auditManualReturn(origin) {
    const manual = page.locator('mcv-jog .manual-control-heading');
    await manual.waitFor({ state: 'visible' });
    // The compact manual view owns its own STOP and must return to its caller.
    assert.equal(await header.isVisible(), false);
    assert.equal(await page.locator('button.global-stop:visible').count(), 1);
    await manual.locator('button.global-stop[data-action="stop"]').click({ trial: true });
    assert.equal(await manual.locator('[data-bridge-mode]').innerText(), '模拟');
    assert.equal(await manual.locator('[data-motor-power]').textContent(), '', 'mock must not claim physical power');
    assert.equal(await manual.locator('[data-arm-status]').innerText(), '未武装');
    assert.equal(await manual.locator('[data-axis-reading]:visible').count(), 3);
    await navigateOnly(() => manual.locator('button.manual-exit[data-action="tool.back"]').click(), origin);
    await header.waitFor({ state: 'visible' });
    await header.locator('button.global-stop[data-action="stop"]').click({ trial: true });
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
    await assertCoverHasNoHeader();
    exits.push(id);
  }

  async function workflowState() {
    return flow.locator('button[data-action="flow.nav"]').evaluateAll(buttons => buttons.map(button => ({
      args: JSON.parse(button.dataset.args),
      disabled: button.disabled,
      current: button.getAttribute('aria-current') === 'step',
      label: button.textContent.trim(),
      reason: button.title,
    })));
  }

  async function auditFlowHelp(disabledSteps) {
    assert.equal(await flowHelp.count(), 1, 'a single disclosure explains unavailable steps');
    assert.equal(await flowHelpToggle.getAttribute('aria-label'), '流程说明');
    assert.equal(await flowHelp.getAttribute('open'), null);
    assert.equal(await flow.locator('.d8-flow-reason:visible').count(), 0);
    const closedHeight = (await header.boundingBox()).height;

    await navigateOnly(async () => {
      await flowHelpToggle.focus();
      await page.keyboard.press('Enter');
      await visibleFlowReasons.last().waitFor();
      const reasons = await visibleFlowReasons.evaluateAll(nodes => nodes.map(node => ({
        reason: node.textContent.trim(),
        item: node.closest('li')?.textContent.trim(),
      })));
      assert.equal(reasons.length, disabledSteps.length);
      for (const [index, step] of disabledSteps.entries()) {
        const row = reasons[index];
        assert.ok(row.reason.includes(step.reason), step.label);
        assert.ok(row.item?.replace(/\s+/g, '').includes(step.label.replace(/\s+/g, '')), step.label);
      }
      assert.equal((await header.boundingBox()).height, closedHeight, 'opening help must not move the workspace');
      const [panel, safety] = await Promise.all([
        flow.locator('.d8-flow-help-panel').boundingBox(),
        page.locator('mcv-work mcv-safety .safety-pill').boundingBox(),
      ]);
      assert.ok(panel && safety && panel.y >= safety.y + safety.height, 'workflow help must leave the safety notice visible');
      await page.screenshot({ path: join(qa.output, 'workflow-help-open.png'), animations: 'disabled' });
      await flowHelpToggle.click();
      assert.equal(await visibleFlowReasons.count(), 0);
      await flowHelpToggle.click();
      await visibleFlowReasons.last().waitFor();
      await page.keyboard.press('Space');
      assert.equal(await visibleFlowReasons.count(), 0);
    }, 'work');

    flowHelpChecks.closedByDefault = true;
    flowHelpChecks.keyboardAndPointer = true;
    flowHelpChecks.lockedSteps = disabledSteps.map(({ label, reason }) => ({ label, reason }));
  }

  async function openMaintenance({ refreshWhileHeld = false } = {}) {
    await assertCoverHasNoHeader();
    const brand = await coverBrand.elementHandle();
    const box = await brand.boundingBox();
    assert.ok(box);
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    const lock = page.getByRole('dialog', { name: '维护解锁' });
    try {
      if (refreshWhileHeld) {
        await page.evaluate(() => document.querySelector('mcv-shell').load());
        assert.equal(await brand.evaluate(node => node.isConnected), true, 'state refresh must preserve the held cover brand');
        await assertCoverHasNoHeader();
        coverChecks.heldBrandSurvivedRefresh = true;
      }
      await lock.waitFor({ state: 'visible' });
    } finally {
      await page.mouse.up();
      await brand.dispose();
    }
    await waitForRoute(page, 'home');
    // Same synthetic PIN written by startQA into its isolated fixture config.
    await lock.locator('input[aria-label="维护 PIN"]').fill('062814');
    await lock.getByRole('button', { name: '确认', exact: true }).click();
    const menu = page.getByRole('dialog', { name: '维护菜单' });
    await menu.waitFor({ state: 'visible' });
    return menu;
  }

  await auditAndExit('work');
  assert.deepEqual(await cover.locator('button:not([data-logo])').allTextContents(), ['正式显影', '数据采集']);
  assert.equal(await coverBrand.count(), 1);
  assert.match(await coverBrand.innerText(), /微觅智造/);
  assert.equal(await coverBrand.getAttribute('data-action'), null);
  await cover.evaluate(node => Promise.allSettled(node.getAnimations().map(animation => animation.finished)));
  coverChecks.placement = await cover.evaluate(node => ({
    coverTop: node.getBoundingClientRect().top,
    contentTop: node.parentElement.getBoundingClientRect().top,
    contentScroll: node.parentElement.scrollTop,
    windowScroll: window.scrollY,
  }));
  assert.deepEqual(coverChecks.placement, { coverTop: 0, contentTop: 0, contentScroll: 0, windowScroll: 0 });
  await navigateOnly(() => coverBrand.click(), 'home');
  await assertCoverHasNoHeader();
  assert.equal(await page.getByRole('dialog', { name: '维护解锁' }).count(), 0, 'short brand tap must not unlock maintenance');
  coverChecks.shortBrandTapKeptHome = true;
  await page.screenshot({ path: join(qa.output, 'cover-no-header.png'), animations: 'disabled' });
  await enterFromCover();
  await page.screenshot({ path: join(qa.output, 'cover-start-scan.png'), animations: 'disabled' });
  exits.push('home');
  phases.idle = await workflowState();
  assert.deepEqual(phases.idle.map(step => step.args), workflow);
  assert.deepEqual(phases.idle.map(step => step.current), [true, false, false, false, false]);
  assert.deepEqual(phases.idle.map(step => step.disabled), [false, true, true, true, true]);
  assert.ok(phases.idle.slice(1).every(step => step.reason));
  await auditFlowHelp(phases.idle.filter(step => step.disabled));

  await navigateOnly(() => tool('手动控制').click(), 'jog');
  await auditManualReturn('work');
  assert.equal(await flowButton(1).getAttribute('aria-current'), 'step');
  exits.push('jog');
  await navigateOnly(() => logo.click(), 'home');
  await assertCoverHasNoHeader();

  await navigateOnly(() => cover.getByRole('button', { name: '数据采集', exact: true }).click(), 'capture');
  const intake = page.locator('mcv-live-view .capture-view');
  await intake.locator('[data-open-picker]').waitFor({ state: 'visible' });
  assert.equal(await header.locator('.capture-heading').innerText(), '数据采集');
  assert.equal(await flow.count(), 0, 'collection must not expose development steps');
  await header.locator('button.global-stop[data-action="stop"]').click({ trial: true });
  await navigateOnly(() => intake.getByRole('button', { name: '手动粗调', exact: true }).click(), 'jog');
  await auditManualReturn('capture');
  await intake.locator('[data-open-picker]').waitFor({ state: 'visible' });
  await navigateOnly(() => intake.locator('[data-action="tool.back"]').click(), 'home');
  await assertCoverHasNoHeader();
  exits.push('capture');
  await enterFromCover();
  await navigateOnly(() => tool('实时画面').click(), 'detect');
  await auditAndExit('detect');
  await page.evaluate(() => document.querySelector('mcv-shell').navigate('gallery'));
  await page.getByText('请先解锁维护菜单', { exact: true }).waitFor();
  await waitForRoute(page, 'home');
  const maintenance = await openMaintenance({ refreshWhileHeld: true });
  await navigateOnly(() => maintenance.getByRole('button', { name: '清洗监控', exact: true }).click(), 'monitor');
  await auditAndExit('monitor');
  await openMaintenance();
  await navigateOnly(() => maintenance.getByRole('button', { name: /组件展示/ }).click(), 'gallery');
  await auditAndExit('gallery');

  await enterFromCover();
  await navigateOnly(async () => {
    await header.locator('button[data-action="logs"]').click();
    await page.locator('.drawer').waitFor({ state: 'visible' });
    await header.locator('button[data-action="logs"]').click();
    await page.locator('.drawer').waitFor({ state: 'hidden' });
  }, 'work');
  await header.locator('button[data-action="logs"]').click();
  await page.locator('.drawer').waitFor({ state: 'visible' });
  await navigateOnly(() => logo.click(), 'home');
  await assertCoverHasNoHeader();
  assert.equal(await page.locator('.drawer').count(), 0, 'home must close the header log drawer');
  coverChecks.closedLogDrawer = true;
  await enterFromCover();
  await qa.choose('camera.open');
  await qa.choose('detect');
  await qa.wait(state => state.phase === 'review' && !state.busy);
  await qa.sync();
  await auditAndExit('review');
  await enterFromCover();
  await navigateOnly(() => flowButton(2).click(), 'review');
  await navigateOnly(() => qa.choose('panorama.mark-toggle'), 'annotation');
  await auditAndExit('annotation');
  await enterFromCover();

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
  await enterFromCover();

  await navigateOnly(() => flowButton(2).click(), 'review');
  await qa.choose('treatment.open', { id: 'T3' });
  await auditAndExit('treatment');
  await enterFromCover();
  await navigateOnly(() => flowButton(2).click(), 'review');
  await qa.choose('treatment.open', { id: 'T3' });
  await waitForRoute(page, 'treatment');
  const slideEntry = page.locator('mcv-treatment [data-treatment-id="T3"] button[data-action="slide.open"]');
  await slideEntry.click();
  await auditAndExit('slide-align');

  assert.deepEqual([...exits].sort(), Object.keys(registry).sort(), 'every registered route needs an exercised exit');
  assert.deepEqual(qa.pageErrors, []);
  await writeFile(join(qa.output, 'ui-merge-navigation.json'), JSON.stringify({ registry, exits, phases, coverChecks, flowHelpChecks }, null, 2) + '\n');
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
  await mode.filter({ hasText: /^实机$/ }).waitFor({ state: 'visible' });
  assert.equal(await page.evaluate(() => document.querySelector('mcv-shell').state.mode), 'real');
  assert.equal(await camera.isVisible(), false);
  await mode.click();
  await camera.waitFor({ state: 'visible' });
  assert.notEqual(await camera.textContent(), beforeCamera);
  assert.match(await camera.textContent(), /等待画面|实时/);
  await mode.click();
  assert.equal(await camera.isVisible(), false);
  state = { ...snapshot, revision: state.revision + 1 };
  await page.evaluate(() => document.querySelector('mcv-shell').load());
  await mode.filter({ hasText: /^MOCK$/ }).waitFor({ state: 'visible' });
  assert.equal(await camera.textContent(), beforeCamera);
  assert.deepEqual(qa.pageErrors, []);
});
