from urllib.request import Request,build_opener,ProxyHandler
from time import perf_counter, sleep
import json, statistics, argparse
parser=argparse.ArgumentParser(description='仅在独立服务的待处理样本上重放首批本地任务')
parser.add_argument('--port',type=int,required=True)
port=parser.parse_args().port
client = build_opener(ProxyHandler({}))
def call(path, payload=None):
    data=None if payload is None else json.dumps(payload).encode()
    q=Request(f'http://127.0.0.1:{port}/api/'+path, data=data,headers={'X-CSRF':csrf,'Content-Type':'application/json'})
    return json.load(client.open(q,timeout=120))
csrf=''
state=call('state')
csrf=state['csrf']
rows=[r for r in state['items'] if r['source']=='legacy' and r['material']=='resin'][:12]
if len(rows)!=12 or any(r['status']!='pending' for r in rows):
    raise SystemExit('需要 12 张未处理的独立测试库样本。已处理或人工版本不会被重复提交。')
ids=[r['id'] for r in rows]
start=perf_counter()
print('submitted',call('process',dict(ids=ids,mode='local')),flush=True)
for _ in range(480):
    jobs={r['id']:r for r in call('state')['jobs']}
    if all(jobs[k]['state'] in ['done','error'] for k in ids):
        break
    sleep(.25)
print('wall_seconds',round(perf_counter()-start,3))
stats=[]
for n,k in enumerate(ids,1):
    j=jobs[k];r=call('item/'+k)
    meta=r['provenance']
    stats.append(dict(n=n,job_seconds=j['seconds'],seconds=r['seconds'],status=r['status'],error=j['error'],instances=len(r['instances']),masks=meta.get('mask_count',0),boxes=meta.get('box_only',0),load=round(meta.get('load_seconds',0),3)))
print(json.dumps(stats,ensure_ascii=False))
print('sum_seconds',sum(r['job_seconds'] for r in stats),'warm_median',statistics.median(r['job_seconds'] for r in stats[1:]),'masks',sum(r['masks'] for r in stats))
if any(k['status']!='draft' or k['error'] for k in stats):
    raise SystemExit('未全部生成草稿')
