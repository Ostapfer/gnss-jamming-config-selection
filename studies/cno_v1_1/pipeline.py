"""Versioned streaming wrapper: native frame -> causal CNO -> admitted inference -> events."""
import sys,json,pickle,hashlib,collections,time
from pathlib import Path
from statistics import mean,median
import numpy as np
sys.path.insert(0,'/decoder')
from signal_decoder import wire_frames,parse_nav_sig,parse_meas_epoch,WEEK_MS
from f1_features import valid_signals
from gnss_jamming.core import Detector
FIELDS=('cn0_mean_dbhz','cn0_matched_drop_db','cn0_drop_fraction')
class Pipeline:
 def __init__(self,candidate,models=Path('/models')):
  self.encoder=json.loads((models/'NO_ABSOLUTE_COUNT.encoder.json').read_text());self.cid=candidate;self.model=None;self.algorithm='RULE';self.threshold=5 if candidate=='RULE_PAIRED_DROP' else .5
  if not candidate.startswith('RULE_'):
   c=next(c for c in json.loads((models/'registry.json').read_text()) if c['candidate_id']=='NO_ABSOLUTE_COUNT__'+candidate);p=models/(c['candidate_id']+'.pkl');assert hashlib.sha256(p.read_bytes()).hexdigest()==c['model_sha256'];self.model=pickle.loads(p.read_bytes());self.algorithm=c['algorithm'];self.threshold=c['threshold']
  self.origin=None;self.previous=None;self.previous_tow=None;self.rollovers=0;self.samples=collections.defaultdict(list);self.baseline=None;self.det=Detector(2,2,1.5)
 def decode(self,raw,fmt):
  frames=list(wire_frames(raw,fmt,collections.Counter()))
  if len(frames)!=1 or frames[0][0]!=0 or len(frames[0][2])!=len(raw):raise ValueError('Expected one complete checksum-valid native frame')
  if fmt=='ubx':
   if frames[0][1]!=(1,67):raise ValueError('Not NAVSIG')
   tow,signals=parse_nav_sig(raw)
   if self.previous_tow is not None and self.previous_tow-tow>WEEK_MS//2:self.rollovers+=1
   self.previous_tow=tow;ns=(tow+self.rollovers*WEEK_MS)*1000000
  else:
   week,tow,signals,common=parse_meas_epoch(raw);ns=(week*WEEK_MS+tow)*1000000
  return {'timestamp_ns':ns,'signals':signals,'epoch_complete':True}
 def features(self,epoch):
  ns=epoch['timestamp_ns']
  if self.previous is not None and ns<=self.previous:raise ValueError('Nonincreasing receiver time')
  self.previous=ns
  if self.origin is None:self.origin=ns
  t=(ns-self.origin)/1e9;complete=epoch.get('epoch_complete',True);signals=valid_signals(epoch) if complete else {}
  if t<=30:
   for key,v in signals.items():self.samples[key].append(v)
  elif self.baseline is None:self.baseline={k:median(v) for k,v in self.samples.items() if len(v)>=25}
  base=self.baseline or {};matched=sorted(set(base)&set(signals));paired=t>30 and complete and len(base)>=4 and len(matched)>=3
  drops=[base[k]-signals[k] for k in matched] if paired else []
  return {'elapsed_s':t,'epoch_complete':complete,'cn0_mean_dbhz':mean(signals.values()) if signals else None,'cn0_matched_drop_db':mean(drops) if drops else None,'cn0_drop_fraction':sum(d>5 for d in drops)/len(drops) if drops else None,'n_valid_signals':len(signals) if complete else None,'n_baseline_signals':len(base),'n_matched_signals':len(matched) if t>30 else None,'evaluation_admitted':False}
 def decision(self,row):
  self.last_model_ns=0
  if row['elapsed_s']<=30:return None,None,'CALIBRATING'
  if not row['epoch_complete']:return None,None,'INCOMPLETE_EPOCH'
  if row['n_baseline_signals']<4:return None,None,'CALIBRATION_FAILURE'
  masks=[int(row[FIELDS[0]] is None),int(row[FIELDS[1]] is None)]
  if masks not in self.encoder['mask_patterns_seen']:return None,None,'UNSEEN_MISSINGNESS'
  if any(row[k] is None for k in FIELDS):return None,None,'FEATURES_UNAVAILABLE'
  if self.model is None:
   score=row['cn0_matched_drop_db'] if self.cid=='RULE_PAIRED_DROP' else row['cn0_drop_fraction'];positive=score>5 if self.cid=='RULE_PAIRED_DROP' else score>=.5
  else:
   x=[(row[k]-self.encoder['stats'][k]['center'])/self.encoder['stats'][k]['scale'] for k in FIELDS]+masks
   begin=time.perf_counter_ns()
   score=float(self.model.decision_function([x])[0]) if self.algorithm=='SVM' else float(self.model.predict_proba([x])[0,list(self.model.classes_).index(1)]);self.last_model_ns=time.perf_counter_ns()-begin;positive=score>=self.threshold
  return bool(positive),float(score),'AVAILABLE'
