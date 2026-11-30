"""Isolated source/detector IPC replay; all clocks originate in the same Linux kernel."""
from pathlib import Path
import json,sys,time,socket,threading,queue,os,resource,traceback
from collections import Counter
import numpy as np
from pipeline import Pipeline
R=Path('/work');OUT=Path('/outputs');IPC='/ipc/replay.sock'
def dump(p,x):p.write_text(json.dumps(x,indent=2,allow_nan=False))
def cgroup():
 out={}
 for name in ('cpu.max','memory.max','memory.current','memory.events','cpu.stat'):
  p=Path('/sys/fs/cgroup')/name;out[name]=p.read_text().strip() if p.exists() else None
 return out
def boot():return Path('/proc/sys/kernel/random/boot_id').read_text().strip()
def driver(spec):
 rows=[json.loads(s) for s in (Path('/inputs')/spec['record']['file']).read_text().splitlines()][:spec.get('limit_frames',10**9)];sock=socket.socket(socket.AF_UNIX);deadline=time.monotonic()+15
 while True:
  try:sock.connect(IPC);break
  except (FileNotFoundError,ConnectionRefusedError):
   if time.monotonic()>deadline:raise TimeoutError('Detector not ready')
   time.sleep(.05)
 origin=time.monotonic_ns()+300000000;late=[];sent=0
 try:
  sock.sendall((json.dumps({'origin_ns':origin,'boot_id':boot(),'speed':spec['speed']})+'\n').encode())
  for r in rows:
   due=origin+round(r['source_s']/spec['speed']*1e9);remain=(due-time.monotonic_ns())/1e9
   if remain>0:time.sleep(remain)
   now=time.monotonic_ns();late.append(max(0,now-due));packet={**r,'sent_ns':now,'due_ns':due}
   if spec.get('fault')=='checksum' and r['seq']==5:
    b=bytearray.fromhex(r['raw_hex']);b[-1]^=1;packet['raw_hex']=b.hex()
   sock.sendall((json.dumps(packet)+'\n').encode());sent+=1
 finally:
  sock.close();dump(OUT/'source.json',{'frames_planned':len(rows),'frames_sent':sent,'max_scheduling_late_ns':max(late,default=0),'p95_scheduling_late_ns':float(np.percentile(late,95)) if late else None,'origin_ns':origin,'boot_id':boot(),'speed':spec['speed'],'operational_realtime':spec['speed']==1,'fault_injection':spec.get('fault')})
def detector(spec):
 pipe=Pipeline(spec['candidate']);warm={'elapsed_s':31,'epoch_complete':True,'n_baseline_signals':4,'cn0_mean_dbhz':40.,'cn0_matched_drop_db':0.,'cn0_drop_fraction':0.}
 for _ in range(20):pipe.decision(warm)
 before=cgroup();rss_warm=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024;fifo=queue.Queue(maxsize=spec.get('queue_capacity',4096));errors=[];received=0;max_queue=0
 server=socket.socket(socket.AF_UNIX);server.bind(IPC);server.listen(1);dump(OUT/'detector_ready.json',{'status':'READY','boot_id':boot(),'warmup_complete':True});conn,_=server.accept();file=conn.makefile('rb');header=json.loads(file.readline());assert header['boot_id']==boot();origin=header['origin_ns'];trace=(OUT/'trace.jsonl').open('w');times=[];statuses=Counter();cpu0=time.process_time_ns();clock0=time.monotonic_ns();processed=0;first_arrival=None
 def reader():
  nonlocal received,max_queue
  try:
   for line in file:
    arrival=time.monotonic_ns();msg=json.loads(line);msg['arrival_ns']=arrival;msg['enqueue_ns']=time.monotonic_ns()
    try:fifo.put_nowait(msg)
    except queue.Full:raise RuntimeError('QUEUE_OVERFLOW_NO_SILENT_DROP')
    received+=1;max_queue=max(max_queue,fifo.qsize())
  except BaseException as exc:errors.append(repr(exc))
  finally:fifo.put(None)
 thread=threading.Thread(target=reader,daemon=True);thread.start();failure=None
 try:
  while True:
   item=fifo.get(timeout=20)
   if item is None:break
   start=time.monotonic_ns()
   if first_arrival is None:first_arrival=item['arrival_ns']
   if item['seq']!=processed:raise ValueError('Sequence lost/reordered')
   if spec.get('test_worker_hold_s'):time.sleep(spec['test_worker_hold_s'])
   epoch=pipe.decode(bytes.fromhex(item['raw_hex']),item['format']);row=pipe.features(epoch);assert abs(row['elapsed_s']-item['source_s'])<1e-9
   positive,score,status=pipe.decision(row);event=pipe.det.update(row['elapsed_s'],positive);ready=time.monotonic_ns();elapsed_exec=(ready-origin)/1e9
   if event is not None:event['ready_s']=elapsed_exec
   timing={'ingress_ns':item['enqueue_ns']-item['arrival_ns'],'queue_wait_ns':start-item['enqueue_ns'],'processing_ns':ready-start,'software_e2e_ns':ready-item['arrival_ns'],'model_only_ns':pipe.last_model_ns}
   assert timing['software_e2e_ns']==timing['ingress_ns']+timing['queue_wait_ns']+timing['processing_ns'] and all(v>=0 for v in timing.values())
   out={'seq':processed,'source_s':row['elapsed_s'],'arrival_execution_s':(item['arrival_ns']-origin)/1e9,'ready_execution_s':elapsed_exec,'status':status,'score':score,'decision':positive,'state':pipe.det.state,'alarm_latched_while_unavailable':positive is None and pipe.det.current is not None,'queue_depth':fifo.qsize(),**timing}
   trace.write(json.dumps(out,allow_nan=False)+'\n');times.append(out);statuses[status]+=1;processed+=1
  thread.join(timeout=2)
  if errors:raise RuntimeError(';'.join(errors))
 except BaseException as exc:failure=repr(exc)
 finally:
  trace.close();conn.close();server.close();after=cgroup();cpu=time.process_time_ns()-cpu0;wall=time.monotonic_ns()-clock0
  dump(OUT/'result.json',{'status':'COMPLETE' if failure is None else 'FAILED','failure':failure,'received':received,'processed':processed,'max_queue_depth':max_queue,'states':dict(statuses),'candidate':spec['candidate'],'speed':spec['speed'],'cpu_process_ns':cpu,'elapsed_process_window_ns':wall,'cpu_pct_one_core':cpu/wall*100,'process_peak_rss_mib_includes_runtime_reader_and_metrics':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,'process_peak_rss_after_warmup_mib':rss_warm,'cgroup_before':before,'cgroup_after':after,'events':pipe.det.events,'physical_delay_claim':False,'software_deadline_misses_1s':sum(t['software_e2e_ns']>10**9 for t in times),'instrumentation_in_process_resource_totals':True,'timing_boundary':'completeIPCenvelope read by detector -> JSONdispatch/nativeCRCdecode/causalfeatures/encoding/inference/FSM -> eventready; physicaltransport excluded','percentiles_ms':{k:{str(p):float(np.percentile([t[k]/1e6 for t in times],p)) for p in (50,95,99)} for k in ('queue_wait_ns','processing_ns','software_e2e_ns','model_only_ns')} if times else {},'available_inference_e2e_p95_ms':float(np.percentile([t['software_e2e_ns']/1e6 for t in times if t['status']=='AVAILABLE'],95)) if any(t['status']=='AVAILABLE' for t in times) else None,'execution_delay_to_reference_s':[e['ready_s']-spec['record']['reference_s'] for e in pipe.det.events] if spec['speed']==1 and spec['record']['reference_s'] is not None else None,'operational_realtime':spec['speed']==1,'fault_injection':spec.get('fault'),'boot_id':boot()})
 if failure:raise RuntimeError(failure)
def main():
 OUT.mkdir(exist_ok=True);spec=json.loads(Path('/spec/spec.json').read_text());mode=sys.argv[1]
 try:driver(spec) if mode=='driver' else detector(spec)
 except BaseException as e:
  dump(OUT/(mode+'.failure.json'),{'failure':repr(e),'fault_injection':spec.get('fault')});raise
if __name__=='__main__':main()
