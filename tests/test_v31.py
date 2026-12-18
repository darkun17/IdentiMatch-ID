from dataclasses import replace
import numpy as np
from app.config import Settings
from app.guided import GuidedChallenge
from app.vision import live_distance_reasons, Observation
from test_api import client, image, new, send


def test_short_edge_consistent_in_both_orientations():
    s=Settings()
    assert live_distance_reasons(253,342,1280,720,s)==[]
    assert live_distance_reasons(253,342,720,1280,s)==[]
    assert 'FACE_TOO_FAR' in live_distance_reasons(100,160,1280,720,s)
    assert 'FACE_TOO_NEAR' in live_distance_reasons(600,680,1280,720,s)


def test_countdown_requires_stability_and_two_seconds():
    s=replace(Settings(),guided_baseline_frames=3,guided_stable_seconds=1.5,guided_countdown_seconds=2.0)
    c=GuidedChallenge(mode='BLINK',started=0); a=np.array([1.,0.]); neutral=Observation(0,0,0)
    for t in [1,1.2,1.4]: c.feed(neutral,a,s,t)
    c.feed(Observation(0,.8,.8),a,s,1.6); c.feed(neutral,a,s,1.8)
    for t in [2,2.5,3,3.5,4,4.5,5]: c.feed(neutral,a,s,t)
    assert c.stage=='COUNTDOWN' and not c.ready
    c.feed(neutral,a,s,5.5)
    assert c.ready and 'STABLE' in c.passed and c.active_passed


def test_frame_timing_api(client,image):
    assert client.get('/api/v1/health').json()['min_frame_interval']>0
    p=new(client); send(client,p+'/document',image); client.post(p+'/challenge')
    response=send(client,p+'/frame',image).json()
    assert response['processing_ms']>=0
    assert response['stage'] in ('BASELINE','BLINK')
