"""Re-run isolated audit from the immutable commits. Requires Python 3.12, local git and pytest."""
import argparse, collections, hashlib, io, json, os, pathlib, subprocess, sys, tarfile, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent
BASE = 'b748f3d7f489eb739fb0a40815ee22520bbdc078'
CASES = {
'xy-auto-calibration':'6f62ae0ad4c66ac05023a06b6778f3c54707e627',
'stitch-alignment':'5c727a2e663defbf8da6af3676afccbecd512dee',
'recheck-ledger':'be42d93bc0092b46b3756342c49123017b3c045d',
'autofocus-scoring':'37b45ced63760d892e7ed4148706457ab6e8cea4',
}
def archive(repo,revision,out):
    # Only project runtime, tests and immutable fixtures. No delivery documents or logs.
    names = ['data','demo','firmware','main.py','microcleaning','requirements','requirements.txt','scripts','test','test_cam1.jpg','tools','webui']
    paths=['MicroCleaningVision/'+name for name in names]
    data = subprocess.check_output(['git','--no-optional-locks','-C',repo,'archive',revision,'--',*paths,':(exclude)MicroCleaningVision/webui/docs'])
    with tarfile.open(fileobj=io.BytesIO(data),mode='r:') as tar:
        tar.extractall(out,filter='data')
    return out / 'MicroCleaningVision'
def run(repo,rev,cmd,log):
    with tempfile.TemporaryDirectory(prefix='blind-audit-offline_', dir=os.environ.get('AUDIT_TMP')) as tmp:
        folder = Path(tmp).resolve()
        if any((parent/".git").exists() for parent in folder.parents) and "-q" in cmd and "--tb=short" in cmd:
            raise RuntimeError("Temporary path is under a Git root. Choose another AUDIT_TMP directory.")
        # Restore only the root boundary expected by RunArchiveExporter in a temporary source tree.
        tree=folder/'isolated-source'
        tree.mkdir()
        (tree/'.git').mkdir()
        src = archive(repo,rev,tree)
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str,[ROOT/'isolation',src])), TMPDIR=str(folder), HOME=str(folder),
                   PYTHONDONTWRITEBYTECODE='1', OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1',
                   MCV_IMAGE_BROWSER=os.environ.get('MCV_IMAGE_BROWSER', str(ROOT/'browser.sh')))
        proc = subprocess.run([sys.executable,'-B','-c','import sitecustomize as s; assert s.OFFLINE_GUARD'],env=env,cwd=src,check=True)
        proc = subprocess.run([sys.executable,'-B',*cmd],env=env,cwd=src,stdout=subprocess.PIPE,stderr=subprocess.STDOUT, text=True)
        log.write_text(proc.stdout,encoding='utf-8')
        if proc.returncode:
            raise RuntimeError(f'{cmd} exited {proc.returncode}, see {log}')
        return proc.stdout
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workspace',type=Path,default=Path('/workspace'),help='Parent of four worktrees or one Git repo containing all commits')
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--only',choices=list(CASES))
    p.add_argument('--lane',choices=['primary','secondary'])
    p.add_argument('--mode',choices=['all','regression','probes','stress','identity','restart'],default='all')
    args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    def repo(name):
        tree=args.workspace/name
        return (tree if (tree/'.git').exists() else args.workspace).resolve()
    def collect(name,rev,label):
        f=args.out/(label+'-ids.txt')
        out=run(repo(name),rev,['-m','pytest','test','-q','--collect-only','-p','no:cacheprovider'],f)
        ids=sorted(x for x in out.splitlines() if x.startswith('test/') and '::' in x)
        content='\n'.join(ids)+'\n'
        f.write_text(content,encoding='utf-8')
        return collections.Counter(ids),hashlib.sha256(content.encode()).hexdigest()
    if args.mode in ['identity','all','regression']:
        base,digest=collect(args.only or next(iter(CASES)),BASE,'base')
        assert base.total()==974,base.total()
    failed=[]
    for name,rev in CASES.items():
        if args.lane and (list(CASES).index(name)%2==0)!=(args.lane=="primary"):
            continue
        if args.only and args.only!=name:
            continue
        print(name,rev,flush=True)
        def execute(cmd,suffix):
            return run(repo(name),rev,cmd,args.out/(name+'-'+suffix+'.txt'))
        if args.mode in ['identity','all','regression']:
            ids,branch_digest=collect(name,rev,name)
            diff={ 'base':BASE,'head':rev, 'base_count':base.total(), 'count':ids.total(), 'base_sha256':digest, 'sorted_ids_sha256':branch_digest, 'missing':list((base-ids).elements()),'new':list((ids-base).elements()) }
            (args.out/(name+'-identity.json')).write_text(json.dumps(diff,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
            assert not diff['missing'],diff['missing']
        if args.mode in ['all','regression']:
            try:
                print(execute(["-m","pytest","test","-q","-p","no:cacheprovider","--tb=short"],"regression")[-180:],flush=True)
            except RuntimeError as e:
                print(e,flush=True)
                failed.append(name)
        if args.mode in ['all','stress'] and name=='recheck-ledger':
            print(execute(['-m','pytest','-q','-s','-p','no:cacheprovider','test/vision/test_recheck_ledger.py::PixelRecheck::test_rates_and_decisions'],'original120'),flush=True)
        if args.mode in ['all','stress'] and name=='autofocus-scoring':
            print(execute(['-m','pytest','-q','-s','-p','no:cacheprovider','test/test_autofocus_scoring.py::test_search_accuracy','test/test_autofocus_scoring.py::test_phase_and_width_sweep'],'original72'),flush=True)
        if args.mode in ['all','stress'] and name=='stitch-alignment':
            for script in ['stitch_stress','stitch_fullsize']:
                print(execute([f'test/{script}.py'],script),flush=True)
        if args.mode in ['all','restart'] and name=='stitch-alignment':
            print(execute([str(ROOT/'restart.py')],'restart'),flush=True)
        if args.mode in ['all','probes'] and name=='stitch-alignment':
            print(execute([str(ROOT/'seam_noise.py')],'noise'),flush=True)
        if args.mode in ['all','probes']:
            print(execute([str(ROOT/(name+'.py'))],'independent'),flush=True)
    if failed: raise SystemExit("Regression errors: "+", ".join(failed))
if __name__=='__main__':
    main()
