// Navigation only. Feed the shell the adjustment completion event, then hold
// the disarm reply so a premature change of either route or URL is observable.
import assert from 'node:assert/strict';
import test from 'node:test';
import {startQA} from './qa-delta12.mjs';

test('workflow exit waits for release on both routes, including after adjustment', async t => {
  const qa = await startQA('workflow-exit', {viewport:{width:800,height:480}});
  t.after(() => qa.close());
  await qa.unlockGallery();
  await qa.sync();
  const results = await qa.page.evaluate(async () => {
    const shell = document.querySelector('mcv-shell');
    shell.events.close();
    const original = window.fetch;
    const initial = shell.state;
    const snapshot = () => [shell.route,location.hash,shell.state.armed];
    const rows = [];
    for (const id of ['home','gallery','jog','detect']) {
      for (const adjustment of [true,false]) {
        const exit = ['home','gallery'].includes(id);
        for (const success of exit ? [false,true] : [true]) {
          const gate = Promise.withResolvers(), intents = [];
          window.fetch = async (url,options) => {
            if (url !== '/api/intents') return original(url,options);
            intents.push(JSON.parse(options.body).intent);
            await gate.promise;
            if (!success) return Response.json({message:'解除失败'},{status:409});
            return original(url,options);
          };
          shell.state = initial;
          await shell.navigate('work');
          shell.state = {...initial, armed:true,arm_mode:'session',arm_scope:'workflow',
            adjustment:{active:adjustment,step:'confirm'}};
          const navigation = shell.navigate(id);
          if (adjustment) {
            if (shell.overlay !== 'adjust-navigation') throw Error('Missing adjustment prompt');
            shell.overlay = null;
            shell.closeModal(false);
            shell.accept({...shell.state,adjustment:{active:false}});
          }
          const held = snapshot();
          gate.resolve();
          await navigation;
          // A pending destination resumes in the state handler, independently
          // of the promise that opened the original adjustment dialog.
          if (intents.length) {
            const limit = performance.now()+3000;
            while (performance.now()<limit && (success ? shell.route!==id :
              !shell.querySelector('mcv-toast')?.textContent.includes('解除失败'))) {
              await new Promise(resolve=>setTimeout(resolve,10));
            }
          }
          rows.push({id,adjustment,success,exit,held,after:snapshot(),intents,
            failed:shell.querySelector('mcv-toast')?.textContent.includes('解除失败')||false});
        }
      }
    }
    window.fetch = original;
    return rows;
  });
  assert.equal(results.length,12);
  for (const row of results) {
    const {id,success,exit,held,after,intents,failed} = row;
    const detail = JSON.stringify(row);
    assert.deepEqual(intents,exit ? ['disarm'] : [],detail);
    if (exit) assert.deepEqual(held,['work','#work',true],detail);
    if (!success) assert.ok(failed,detail);
    const destination = success ? id : 'work';
    assert.deepEqual(after,[destination,'#'+destination,!exit||!success],detail);
  }
  assert.deepEqual(qa.pageErrors,[]);
});
