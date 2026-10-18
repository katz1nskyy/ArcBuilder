"""Measured local phase durations and honest, adaptive completion ranges."""
import json
import math
import statistics
import threading
import time

from .scaling import arnis_dimensions

PHASE_NAMES=('Fetch map data','Generate world','Export files')


def features(request):
    width,depth=arnis_dimensions(request['bbox'],request.get('meters_per_block',2))
    return {'engine':request.get('engine','arnis'),'source':request.get('source','live'),
        'area':width*depth,'terrain':bool(request.get('terrain')),
        'interior':bool(request.get('arnis',{}).get('interior'))}


def load_history(data):
    path=data/'generation-timings.json'
    try:
        values=json.loads(path.read_text(encoding='utf8'))
        if isinstance(values,list):return [v for v in values[-60:] if _valid_sample(v)]
    except (OSError,ValueError,TypeError):pass
    # Older runs recorded only total time. They are useful initial priors, not
    # falsely presented as measured per-phase times.
    result=[]
    for path in sorted((data/'jobs').glob('*/report.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:40]:
        try:
            r=json.loads(path.read_text(encoding='utf8'));source=r.get('source','')
            kind='live' if 'OpenStreetMap contributors' in source else 'demo' if 'Synthetic' in source or r.get('name')=='Forge Gardens' else None
            if kind is None:continue
            terrain=r.get('terrain',{});terrain=terrain.get('requested',False) if isinstance(terrain,dict) else 'flat' not in str(terrain).lower()
            sample={'features':{'engine':'arnis' if r.get('engine') else 'legacy','source':kind,
                'area':r['bounds']['width']*r['bounds']['depth'],'terrain':bool(terrain),'interior':None},
                'total':r['elapsed_seconds'],'phases':None}
            if _valid_sample(sample):result.append(sample)
        except (OSError,ValueError,TypeError,KeyError):continue
    return result


def _valid_sample(sample):
    try:
        f=sample['features'];total=float(sample['total'])
        phases=sample.get('phases')
        return isinstance(f,dict) and f.get('area',0)>0 and math.isfinite(total) and 0<total<7200 and (
            phases is None or len(phases)==3 and all(math.isfinite(float(v)) and float(v)>=0 for v in phases))
    except (TypeError,ValueError,KeyError):return False


def predict(request,history):
    target=features(request);factor=target['area']/15625
    prior=[12,max(2,3*factor)*(1.5 if target['terrain'] else 1)*(1.2 if target['interior'] else 1),max(1,2*factor)]
    if target['source']=='demo':prior=[.2,max(.6,factor),max(.5,factor)]
    nearest=[]
    for sample in history:
        if not _valid_sample(sample):continue
        f=sample['features']
        if f.get('engine')!=target['engine'] or f.get('source')!=target['source']:continue
        distance=abs(math.log(f['area']/target['area']))+(.8 if f.get('terrain')!=target['terrain'] else 0)
        if f.get('interior') is not None and f['interior']!=target['interior']:distance+=.3
        if distance<=2:nearest.append((distance,sample))
    # Once real phase measurements exist, do not let guessed phase splits from
    # older total-only reports outvote those measurements.
    measured_nearest=[item for item in nearest if item[1].get('phases') is not None]
    nearest=sorted(measured_nearest or nearest,key=lambda v:v[0])[:8]
    if not nearest:return prior,0,False
    rows=[];measured=False
    for distance,sample in nearest:
        ratio=target['area']/sample['features']['area']
        values=sample.get('phases')
        if values is not None:measured=True
        else:values=[sample['total']*weight for weight in (.12,.65,.23)]
        rows.append([values[0],values[1]*ratio**.7,values[2]*ratio**.8])
    return [max(.1,statistics.median(row[i] for row in rows)) for i in range(3)],len(nearest),measured


class JobTiming:
    def __init__(self,request,history=(),clock=time.monotonic):
        self.request=request;self.clock=clock;self.started=clock();self.started_at=time.time()
        self.expected,self.samples,self.measured=predict(request,history)
        self.phase=0;self.phase_started=self.started;self.durations=[None]*3
        self.percent=0;self.finished=None;self.succeeded=False;self.network_wait=False;self.lock=threading.RLock()

    def advance(self,percent,stage,message):
        with self.lock:
            now=self.clock();self.percent=max(self.percent,min(99,float(percent)))
            phase=0 if self.percent<20 else 1 if self.percent<80 else 2
            if phase>self.phase:
                self.durations[self.phase]=now-self.phase_started
                for i in range(self.phase+1,phase):self.durations[i]=0
                self.phase=phase;self.phase_started=now
            if phase==0 and any(word in message.lower() for word in ('retry','recover','backup','unreachable')):self.network_wait=True
            if stage=='engine' and 'download' in message.lower():self.expected[0]=max(self.expected[0],90)

    def finish(self,success=True):
        with self.lock:
            self.finished=self.clock();self.durations[self.phase]=self.finished-self.phase_started
            self.durations=[v or 0 for v in self.durations];self.succeeded=success
            if success:self.percent=100

    def snapshot(self):
        with self.lock:
            now=self.finished if self.finished is not None else self.clock()
            elapsed=max(0,now-self.started);phase_elapsed=max(0,now-self.phase_started)
            done=self.finished is not None;expected=list(self.expected)
            # Milestones provide a secondary rate estimate, not a claim that all
            # tasks take equal time. If a long subtask exceeds the estimate,
            # keep a range and explicitly announce that it is being revised.
            start,end=((0,20),(20,80),(80,100))[self.phase]
            fraction=max(0,min(.99,(self.percent-start)/(end-start)))
            if phase_elapsed>=5 and fraction>=.2:
                expected[self.phase]=max(expected[self.phase],phase_elapsed/fraction)
            overdue=not done and phase_elapsed>self.expected[self.phase]*1.6+5
            remaining=max(2 if overdue else 1,expected[self.phase]-phase_elapsed)+sum(expected[self.phase+1:])
            low=.65 if self.samples>=3 and self.measured else .45
            high=1.6 if self.samples>=3 and self.measured else 2.4
            upper=remaining*high
            if self.phase==0 and self.network_wait:upper=max(upper,90-phase_elapsed+sum(expected[1:]))
            steps=[]
            for i,name in enumerate(PHASE_NAMES):
                status='complete' if done and self.succeeded or i<self.phase else 'failed' if done and i==self.phase else 'active' if i==self.phase else 'pending'
                steps.append({'name':name,'status':status,'elapsed_seconds':round(self.durations[i] or (phase_elapsed if i==self.phase else 0),1),
                    'expected_seconds':round(expected[i],1),
                    'progress':100 if status=='complete' else round(fraction*100) if status=='active' and i>0 else None})
            return {'elapsed_seconds':round(elapsed,1),'remaining_seconds':0 if done else round(remaining),
                'remaining_low_seconds':0 if done else max(1,round(remaining*low)),
                'remaining_high_seconds':0 if done else max(2,round(upper)),
                'revising_estimate':overdue,'sample_count':self.samples,
                'basis':'measured local phases' if self.measured else 'earlier local total runtimes' if self.samples else 'initial area-based estimate',
                'phase':self.phase,'steps':steps}

    def save_sample(self,data,history):
        if self.finished is None or not self.succeeded:return
        sample={'features':features(self.request),'total':self.finished-self.started,'phases':self.durations}
        if not _valid_sample(sample):return
        try:
            path=data/'generation-timings.json';temporary=path.with_suffix('.tmp')
            temporary.write_text(json.dumps([*history,sample][-60:]),encoding='utf8');temporary.replace(path)
        except OSError:pass
