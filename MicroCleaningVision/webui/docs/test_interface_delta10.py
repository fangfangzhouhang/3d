"""Executable Delta 10 contract against the real Mock Bridge, no hardware."""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import re
import tempfile
import time
import unittest
from uuid import uuid4

from demo.web_bridge import Bridge, IntentError, VERSION

DOC = Path(__file__).with_name('interface-delta10.md')
SPEC = json.loads(re.search(r'<!-- DELTA10_SCHEMA_BEGIN -->\s*```json\s*(.*?)\s*```\s*<!-- DELTA10_SCHEMA_END -->', DOC.read_text(encoding='utf-8'), re.S).group(1))


class InterfaceDelta10Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='mcv_delta10_contract_')
        self.root = Path(self.temp.name)
        self.config = self.root/'kiosk.json'
        self.config.write_text('{}\n',encoding='utf-8')
        self.bridge = Bridge(self.root,timeout=2,tick=.005,config_path=self.config)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.bridge.close)

    def wait(self,predicate,timeout=10):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            state=self.bridge.snapshot()
            if predicate(state): return state
            time.sleep(.005)
        self.fail('Bridge did not reach expected state')

    def send(self,intent,args=None):
        return self.bridge.submit(dict(protocol=VERSION,request_id=str(uuid4()),intent=intent,args=args or {}))

    def answer(self,value=True):
        pending=self.wait(lambda s:s['confirmation'])['confirmation']
        self.send('confirm',dict(id=pending['id'],answer=value))
        return self.wait(lambda s:not s['busy'] and not s['confirmation'])

    def zero(self):
        self.send('zero');return self.answer()

    def contract(self,action,args):
        payload=dict(protocol=SPEC['protocol'],request_id=str(uuid4()),action=action,args=args)
        self.assertEqual(set(payload),set(SPEC['request']))
        result=self.bridge.treatment_action(payload)
        self.assertEqual(set(result),set(SPEC['response']))
        self.assertEqual((result['protocol'],result['request_id'],result['action']),(SPEC['protocol'],payload['request_id'],action))
        self.assertIn(result['status'],('ok','pending'))
        if action=='move': self.schema(result['data'],'move_response')
        elif action=='state' and args==dict(all=True): self.schema(result['data'],'all_response')
        else: self.schema(result['data'],'state')
        return result

    def schema(self,value,kind):
        if kind.startswith('='):
            self.assertIsInstance(value,str);self.assertEqual(value,kind[1:]);return
        if kind=='state': return self.schema(value,'platform' if value.get('id') is None else 'target_state')
        if kind in SPEC and isinstance(SPEC[kind],dict):
            self.assertIsInstance(value,dict)
            self.assertEqual(set(value),set(SPEC[kind]),(kind,value))
            for key,type_name in SPEC[kind].items(): self.schema(value[key],type_name)
            return
        if kind.endswith('[]'):
            self.assertIsInstance(value,list)
            for item in value:self.schema(item,kind[:-2])
            return
        if '|null' in kind:
            if value is None:return
            return self.schema(value,kind.replace('|null',''))
        if kind=='null':self.assertIsNone(value)
        elif kind=='boolean':self.assertIs(type(value),bool)
        elif kind=='integer':self.assertIs(type(value),int)
        elif kind=='number':self.assertIn(type(value),(int,float));self.assertTrue(math.isfinite(value))
        elif kind=='string':self.assertIsInstance(value,str)
        elif kind=='object':self.assertIsInstance(value,dict)
        else:self.assertIn(value,kind.split('|'))

    def scan(self):
        self.send('camera.open');self.send('detect')
        self.wait(lambda s:s['phase']=='review' and not s['busy'])
        self.send('target.review',dict(id='T4',included=False))
        self.send('target.add',dict(gx=17.4,gy=11.9))

    def round(self,number=1):
        self.send('clean' if number==1 else 'recheck.rewash');self.answer()
        return self.wait(lambda s:s['phase']=='recheck_decision' and not s['busy'] and len(s['rounds'])==number)

    def ready(self):
        self.zero();self.scan();self.round();return self.contract('enter',dict(id='T3'))['data']

    def move(self,x,y,answer=True):
        self.contract('move',dict(phase='arm'))
        before=copy.deepcopy(self.bridge.snapshot()['position'])
        submitted=self.contract('move',dict(phase='submit',x_steps=x,y_steps=y))
        pending=self.wait(lambda s:s['confirmation'])['confirmation']
        self.assertEqual(self.bridge.snapshot()['position'],before)
        self.contract('move',dict(phase='confirm',confirmation_id=pending['id'],answer=answer))
        self.wait(lambda s:not s['busy'] and not s['confirmation'])
        return submitted

    def test_contract_enter_state_platform_exception_returns_only_four_fields(self):
        self.zero()
        entered=self.contract('enter',dict(id=None))['data']
        self.assertEqual(entered['mode'],'platform')
        self.assertIsNone(entered['id'])
        self.assertEqual(set(entered),{'id','mode','position','ledger_sequence'})
        self.assertEqual(self.contract('state',dict(id=None))['data'],entered)
        self.assertEqual(self.contract('state',dict(all=True))['data'],dict(platform=entered,targets=[]))
        self.move(32,-16)
        moved=self.contract('state',dict(id=None))['data']
        self.assertEqual((moved['position']['x_steps'],moved['position']['y_steps']),(32,-16))
        self.assertEqual(moved['ledger_sequence'],entered['ledger_sequence']+1)
        self.assertEqual(self.bridge.snapshot()['targets'],[])

    def test_contract_target_move_spray_recheck_and_all_fields_match_document(self):
        entered=self.ready()
        self.assertEqual(entered['id'],'T3')
        self.assertEqual(entered['mode'],'target')
        self.assertAlmostEqual(entered['alignment']['distance_mm'],math.hypot(.45,-.30))
        initial_history=copy.deepcopy(entered['target']['history'])
        self.move(-128,-96)
        moved=self.contract('state',dict(id='T3'))['data']
        self.assertEqual((moved['position']['x_steps'],moved['position']['y_steps']),(-128,-96))
        self.assertEqual(moved['ledger_sequence'],entered['ledger_sequence']+1)
        self.assertEqual(moved['target']['history'],initial_history)
        sprayed=self.contract('spray',dict(id='T3'))['data']
        self.assertEqual(len(sprayed['target']['history']),len(initial_history)+1)
        self.assertEqual(sprayed['target']['history'][-1]['source'],'处理台点喷')
        self.assertEqual(sprayed['target']['spray_count'],entered['target']['spray_count']+1)
        self.assertAlmostEqual(sprayed['target']['residual'],122*.30)
        self.assertEqual(sprayed['position'],moved['position'])
        self.assertEqual(sprayed['ledger_sequence'],moved['ledger_sequence'])
        checked=self.contract('recheck',dict(id='T3'))['data']
        self.assertEqual(checked['target']['history'][-1]['source'],'单目标复检')
        self.assertEqual(checked['target']['history'][:-1],sprayed['target']['history'])
        self.assertEqual(checked['target']['residual'],sprayed['target']['residual'])
        all_state=self.contract('state',dict(all=True))['data']
        self.assertEqual(next(t for t in all_state['targets'] if t['id']=='T3'),checked)

    def test_contract_reentry_and_new_bridge_restore_position_sequence_and_history(self):
        self.ready();self.move(-128,-96);self.contract('spray',dict(id='T3'))
        before=self.contract('state',dict(id='T3'))['data']
        self.contract('enter',dict(id='T6'))
        self.assertEqual(self.contract('enter',dict(id='T3'))['data'],before)
        self.bridge.close()
        self.bridge=Bridge(self.root,timeout=2,tick=.005,config_path=self.config)
        self.addCleanup(self.bridge.close)
        self.assertEqual(self.contract('enter',dict(id='T3'))['data'],before)
        self.assertEqual(self.contract('state',dict(id='T3'))['data'],before)

    def test_contract_rejected_confirmation_does_not_move_or_increment_ledger(self):
        before=self.ready();self.move(32,16,answer=False)
        self.assertEqual(self.contract('state',dict(id='T3'))['data'],before)
        self.assertFalse(self.bridge.snapshot()['armed'])

    def test_contract_request_fields_types_and_unlisted_actions_are_rejected(self):
        self.ready()
        bad=[('enter',{}),('enter',dict(id='T3',snapshot={})),('state',dict(id='T3',all=True)),
            ('state',dict(all=False)),('spray',dict(id=None)),('recheck',dict(id=None)),
            ('move',dict(phase='arm',x_steps=32)),('move',dict(phase='submit',x_steps=True,y_steps=0)),
            ('move',dict(phase='submit',x_steps=1.5,y_steps=0)),('move',dict(phase='submit',x_steps=0,y_steps=0)),
            ('move',dict(phase='confirm',confirmation_id='missing',answer='yes')),('private',{})]
        for action,args in bad:
            with self.subTest(action=action,args=args),self.assertRaises(IntentError):self.contract(action,args)
        original=dict(protocol=SPEC['protocol'],request_id=str(uuid4()),action='state',args=dict(id='T3'))
        for field in SPEC['request']:
            malformed={key:value for key,value in original.items() if key!=field}
            with self.subTest(missing=field),self.assertRaises(IntentError):self.bridge.treatment_action(malformed)
        with self.assertRaises(IntentError):self.bridge.treatment_action(dict(original,private=True))

    def test_contract_each_axis_cap_and_each_segment_requires_new_arm_and_confirmation(self):
        before=self.ready();self.contract('move',dict(phase='arm'))
        with self.assertRaises(IntentError):self.contract('move',dict(phase='submit',x_steps=20001,y_steps=0))
        self.assertEqual(self.contract('state',dict(id='T3'))['data']['position'],before['position'])
        self.move(20000,-20000)
        at_cap=self.contract('state',dict(id='T3'))['data']
        self.assertEqual((at_cap['position']['x_steps'],at_cap['position']['y_steps']),(20000,-20000))
        self.assertFalse(self.bridge.snapshot()['armed'])
        self.move(160,-96)
        final=self.contract('state',dict(id='T3'))['data']
        self.assertEqual((final['position']['x_steps'],final['position']['y_steps']),(20160,-20096))
        self.assertEqual(final['ledger_sequence'],before['ledger_sequence']+2)

    def test_unentered_script_two_round_numbers_remain_75_then_98(self):
        self.scan();first=self.round()
        self.assertEqual(first['recheck']['mean_rate_display'],75)
        expected={'T1':(120,0,100),'T2':(86,3,97),'T3':(210,122,42),'T5':(64,0,100),'T6':(150,98,35)}
        for row in first['recheck']['per_target']:self.assertEqual((row['area_before'],row['area_after'],row['rate_display']),expected[row['id']])
        second=self.round(2)
        self.assertEqual(second['recheck']['mean_rate_display'],98)
        self.assertEqual([(r['id'],r['area_after'],r['rate_display']) for r in second['recheck']['per_target']],[('T3',8,96),('T6',0,100)])

    def test_main_adjust_unequal_axes_survive_process_restart_then_original_commit(self):
        self.zero();base=copy.deepcopy(self.bridge.snapshot()['position'])
        self.send('adjust.enter');self.contract('enter',dict(id=None));self.move(128,-96)
        original=self.bridge.snapshot()
        self.assertEqual(original['position'],base,'main ledger remains frozen until original commit')
        self.assertEqual(original['adjustment']['delta_steps'],dict(x=128,y=-96))
        projection=self.contract('state',dict(id=None))['data']
        self.bridge.close();self.bridge=Bridge(self.root,timeout=2,tick=.005,config_path=self.config);self.addCleanup(self.bridge.close)
        restored=self.bridge.snapshot()
        self.assertTrue(restored['adjustment']['active'])
        self.assertEqual(restored['adjustment']['delta_steps'],dict(x=128,y=-96))
        self.assertEqual(restored['adjustment']['provisional_position'],original['adjustment']['provisional_position'])
        self.assertEqual(self.contract('state',dict(id=None))['data'],projection)
        self.send('adjust.next');self.send('adjust.commit');final=self.bridge.snapshot()
        self.assertIsNone(final['adjustment'])
        self.assertEqual((final['position']['x_steps'],final['position']['y_steps']),(128,-96))
        self.assertEqual(final['adjustment_history'][-1]['outcome'],'committed')
        self.assertEqual(final['targets'],[])

    def test_main_adjust_restored_unequal_intent_can_cancel_back_to_original_ledger(self):
        self.zero();base=copy.deepcopy(self.bridge.snapshot()['position'])
        self.send('adjust.enter');self.contract('enter',dict(id=None));self.move(128,-96)
        self.bridge.close();self.bridge=Bridge(self.root,timeout=2,tick=.005,config_path=self.config);self.addCleanup(self.bridge.close)
        self.send('adjust.next');self.send('adjust.cancel')
        self.assertTrue(self.bridge.snapshot()['adjustment']['cancelling'])
        self.send('arm');self.send('adjust.cancel');self.answer();final=self.bridge.snapshot()
        self.assertIsNone(final['adjustment'])
        self.assertEqual(final['position'],base)
        self.assertEqual(final['adjustment_history'][-1]['cancelled_delta_steps'],dict(x=128,y=-96))
        self.assertEqual(final['adjustment_history'][-1]['outcome'],'cancelled')

    def test_main_adjust_confirm_and_cancelling_reject_new_moves_and_consume_arm(self):
        self.zero();self.send('adjust.enter');self.contract('enter',dict(id=None));self.move(128,-96)
        self.send('adjust.next')
        for phase in ('confirm','cancelling'):
            if phase=='cancelling':self.send('adjust.cancel')
            before=self.contract('state',dict(id=None))['data']
            self.contract('move',dict(phase='arm'))
            self.assertTrue(self.bridge.snapshot()['armed'])
            with self.subTest(phase=phase),self.assertRaises(IntentError):
                self.contract('move',dict(phase='submit',x_steps=32,y_steps=8))
            self.assertFalse(self.bridge.snapshot()['armed'])
            after=self.contract('state',dict(id=None))['data']
            self.assertEqual(after['position'],before['position'])
            self.assertEqual(after['ledger_sequence'],before['ledger_sequence'])
        self.contract('move',dict(phase='arm'))
        with self.assertRaises(IntentError):self.contract('move',dict(phase='unlisted'))
        self.assertFalse(self.bridge.snapshot()['armed'])
        self.contract('move',dict(phase='arm'))
        with self.assertRaises(IntentError):self.contract('move',dict(phase='arm',private=True))
        self.assertFalse(self.bridge.snapshot()['armed'])


if __name__=='__main__':unittest.main()
