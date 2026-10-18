import json
import threading
import time

from fastapi.testclient import TestClient

from forge.geography import centered_bbox
from forge.job_timing import JobTiming, features, load_history, predict


def request():return {'bbox':centered_bbox(43.65,-79.38,250),'source':'demo','engine':'arnis','meters_per_block':2}


def test_measured_phase_durations_finish_and_calibrate_next_identical_build(tmp_path):
    clock=[0.];payload=request();timer=JobTiming(payload,clock=lambda:clock[0])
    clock[0]=6;timer.advance(20,'model','Generating world')
    clock[0]=26;timer.advance(80,'preview','Building preview')
    snapshot=timer.snapshot()
    assert snapshot['steps'][0]['elapsed_seconds']==6 and snapshot['steps'][1]['elapsed_seconds']==20
    assert snapshot['steps'][2]['status']=='active'
    clock[0]=34;timer.finish();timer.save_sample(tmp_path,[])
    assert timer.snapshot()['remaining_seconds']==0 and timer.snapshot()['elapsed_seconds']==34
    expected,samples,measured=predict(payload,load_history(tmp_path))
    assert expected==[6,20,8] and samples==1 and measured
    assert all(step['status']=='complete' for step in timer.snapshot()['steps'])


def test_slow_task_never_claims_zero_seconds_remaining_and_marks_revision():
    clock=[0.];timer=JobTiming(request(),clock=lambda:clock[0]);timer.advance(20,'model','Generating')
    clock[0]=120;timer.advance(75,'model','Placing details');timing=timer.snapshot()
    assert timing['remaining_low_seconds']>0 and timing['remaining_high_seconds']>timing['remaining_low_seconds']
    assert timing['revising_estimate'] and timing['steps'][1]['elapsed_seconds']==120


def test_estimator_keeps_demo_and_live_histories_separate():
    payload=request();history=[]
    for value in (10,12,14):history.append({'features':features(payload),'total':value+2,'phases':[1,value,1]})
    live={**payload,'source':'live'}
    history.append({'features':features(live),'total':900,'phases':[300,300,300]})
    expected,samples,measured=predict(payload,history)
    assert expected==[1,12,1] and samples==3 and measured


def test_real_phase_measurements_take_priority_over_old_guessed_phase_splits():
    payload=request();prior={'features':features(payload),'total':10,'phases':None}
    measured={'features':features(payload),'total':40,'phases':[6,25,9]}
    expected,samples,has_phases=predict(payload,[prior]*7+[measured])
    assert expected==[6,25,9] and samples==1 and has_phases


def test_corrupt_history_and_unfinished_samples_do_not_break_generation(tmp_path):
    (tmp_path/'generation-timings.json').write_text('[{"features": {},"total":"bad"}]')
    assert load_history(tmp_path)==[]
    timer=JobTiming(request());timer.save_sample(tmp_path,[])
    assert json.loads((tmp_path/'generation-timings.json').read_text())[0]['total']=='bad'


def test_failed_phase_does_not_complete_future_steps_or_calibrate_success(tmp_path):
    timer=JobTiming(request());timer.advance(20,'model','Generating');timer.finish(False)
    assert [s['status'] for s in timer.snapshot()['steps']]==['complete','failed','pending']
    timer.save_sample(tmp_path,[])
    assert not (tmp_path/'generation-timings.json').exists()


def test_live_job_status_exposes_advancing_timers_and_records_success(tmp_path,monkeypatch):
    from forge import app as module
    monkeypatch.setattr(module,'DATA',tmp_path);monkeypatch.setattr(module,'JOBS',tmp_path/'jobs')
    module.JOBS.mkdir();started=threading.Event();release=threading.Event()
    def generate(payload,output,cache,progress):
        progress(8,'geography','Trying backup map service');started.set()
        assert release.wait(3)
        progress(20,'model','Generating');progress(80,'preview','Exporting')
        return {'stats':{},'report':{'limitations':[]}}
    monkeypatch.setattr(module,'generate',generate)
    with TestClient(module.app) as client:
        job=client.post('/api/generate',json=request()).json()['id']
        try:
            assert started.wait(2)
            first=client.get('/api/jobs/'+job).json()
            assert first['status']=='running' and first['timing']['steps'][0]['status']=='active'
            time.sleep(.02)
            second=client.get('/api/jobs/'+job).json()
            assert second['timing']['elapsed_seconds']>=first['timing']['elapsed_seconds']
        finally:release.set()
        for _ in range(100):
            state=client.get('/api/jobs/'+job).json()
            if state['status']=='complete':break
            time.sleep(.01)
        assert state['status']=='complete' and state['timing']['remaining_seconds']==0
    assert load_history(tmp_path)[-1]['phases'] is not None
