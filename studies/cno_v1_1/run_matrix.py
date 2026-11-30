"""User-started resource pilot; no automatic retries or hidden trial exclusions."""
from pathlib import Path
import json,subprocess,uuid,time,hashlib
import os,argparse
C=Path(os.environ['CNO_RUN_ROOT']).resolve();R=C;P=Path(__file__).resolve().parent;BASE=P.parents[1]
IMAGE=os.environ.get('CNO_IMAGE','gnss-cno:1.1.0')
def invoke(cmd,timeout=120):return subprocess.run(cmd,capture_output=True,text=True,timeout=timeout)
def main():
 protocol=json.loads((R/'local_freeze.json').read_text())
 for path,h in protocol['files'].items():
  target=(R/path[4:]) if path.startswith('run/') else (BASE/path[5:])
  assert hashlib.sha256(target.read_bytes()).hexdigest()==h,path
 mode=__import__('sys').argv[1:]
 if mode not in (['--smoke'],['--run']):raise ValueError('Choose --smoke for integration or --run for the100trialmatrix')
 trials=C/('smoke' if mode==['--smoke'] else 'runs');trials.mkdir(exist_ok=False);records=json.loads((R/'input_manifest.json').read_text())['records'];report=[]
 plan=json.loads((P/'config/plan.json').read_text());cases=plan['cases'] if mode==['--run'] else [plan['smoke_case']]
 for case in cases:
  (C/('run_status.json' if mode==['--run'] else 'smoke_status.json')).write_text(json.dumps({'status':'RUNNING','completed':len(report),'total':len(cases),'current':case['id'],'controller_pid':__import__('os').getpid(),'automatic_retry':False},indent=2))
  folder=trials/case['id'];folder.mkdir();spec={**case,'record':{**next(r for r in records if r['recording_id']==case['rid']),'reference_s':case['reference_s']}};(folder/'spec.json').write_text(json.dumps(spec,indent=2));tag=uuid.uuid4().hex[:10];volume='nulp-ready-ipc-'+tag;dn='nulp-ready-det-'+tag;sn='nulp-ready-src-'+tag
  assert invoke(['docker','volume','create',volume]).returncode==0
  common=['--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges:true','--tmpfs','/tmp:size=64m','-e','PYTHONPATH=/base/src','-e','OMP_NUM_THREADS=1','-e','OPENBLAS_NUM_THREADS=1','-e','MKL_NUM_THREADS=1','-v',volume+':/ipc','-v',str(P)+':/work:ro','-v',str(folder)+':/outputs','-v',str(folder)+':/spec:ro','-v',str(R/'inputs')+':/inputs:ro','-v',str(R/'models')+':/models:ro','-v',str(P/'decoder')+':/decoder:ro','-v',str(BASE)+':/base:ro']
  proc=None
  try:
   log=(folder/'detector.log').open('w');cmd=['docker','run','--name',dn,'--cpus',str(case['cpu']),'--memory',str(case['memory_mib'])+'m','--memory-swap',str(case['memory_mib'])+'m']+common+['--entrypoint','python',IMAGE,'/work/replay.py','detector'];proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT)
   ready_deadline=time.monotonic()+180
   while not (folder/'detector_ready.json').exists():
    if proc.poll() is not None:raise RuntimeError('Detector exited during initialization')
    if time.monotonic()>ready_deadline:raise TimeoutError('Detector initialization exceeded180s')
    time.sleep(.1)
   src=invoke(['docker','run','--name',sn]+common+['--entrypoint','python',IMAGE,'/work/replay.py','driver'],timeout=int(spec['record']['duration_s'])+180);(folder/'source.log').write_text(src.stdout+src.stderr);detcode=proc.wait(timeout=120);log.close()
   di=json.loads(invoke(['docker','inspect',dn]).stdout)[0];si=json.loads(invoke(['docker','inspect',sn]).stdout)[0];ins={'detector':{'State':di['State'],'NanoCpus':di['HostConfig']['NanoCpus'],'Memory':di['HostConfig']['Memory'],'MemorySwap':di['HostConfig']['MemorySwap']},'source':{'State':si['State'],'NanoCpus':si['HostConfig']['NanoCpus'],'Memory':si['HostConfig']['Memory']}};(folder/'container_receipt.json').write_text(json.dumps(ins,indent=2));assert not di['State']['OOMKilled'];assert ins['detector']['NanoCpus']==round(case['cpu']*1e9) and ins['detector']['Memory']==case['memory_mib']*1024**2;assert ins['source']['NanoCpus']==0
   result=json.loads((folder/'result.json').read_text());expected=min(case.get('limit_frames',10**9),spec['record']['frames'])
   if case['expected_failure']:
    assert detcode!=0 and result['status']=='FAILED';message=result['failure'];assert ('checksum-valid' in message if case.get('fault')=='checksum' else 'QUEUE_OVERFLOW' in message)
   else:
    assert detcode==0 and src.returncode==0 and result['status']=='COMPLETE';source=json.loads((folder/'source.json').read_text());assert result['processed']==result['received']==source['frames_sent']==expected
    assert source['boot_id']==result['boot_id'];assert result['cgroup_after']['memory.max']==str(case['memory_mib']*1024**2);quota,period=map(int,result['cgroup_after']['cpu.max'].split());assert abs(quota/period-case['cpu'])<1e-6
    if case['id']=='stress_sweep_SVM':assert result['states'].get('UNSEEN_MISSINGNESS')==600 and not result['events']
    if case['speed']==1:
     assert source['max_scheduling_late_ns']<=100000000
   report.append({'id':case['id'],'check':'PASS','expected_failure':case['expected_failure'],'software_resource_measurement':mode==['--run'],'integration_only':mode==['--smoke'],'physical_functional_validation':False,'processed':result['processed'],'status':result['status']});print(case['id'],'PASS',flush=True)
  finally:
   if proc is not None and proc.poll() is None:invoke(['docker','rm','-f',dn]);proc.wait(timeout=20)
   for name in (dn,sn):invoke(['docker','rm','-f',name])
   invoke(['docker','volume','rm',volume])
 (C/('run_status.json' if mode==['--run'] else 'smoke_status.json')).write_text(json.dumps({'status':'COMPLETE','completed':len(report),'total':len(cases)},indent=2))
 (C/('run_summary.json' if mode==['--run'] else 'smoke_summary.json')).write_text(json.dumps({'status':'PASS','checks':report,'long_matrix_started':mode==['--run'],'mode':'SOFTWARE_RESOURCE_PILOT; NOT_PHYSICAL_VALIDATION' if mode==['--run'] else 'INTEGRATION_ONLY'},indent=2));print('PILOT_COMPLETE',flush=True)
if __name__=='__main__':
 try:main()
 except BaseException as exc:
  status_path=C/('smoke_status.json' if '--smoke' in __import__('sys').argv else 'run_status.json')
  status=json.loads(status_path.read_text()) if status_path.exists() else {}
  status.update(status='FAILED',error=repr(exc),automatic_retry=False)
  status_path.write_text(json.dumps(status,indent=2))
  raise
