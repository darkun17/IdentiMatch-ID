from dataclasses import replace
from io import BytesIO
import numpy as np
import pytest
from PIL import Image
from app.config import Settings
from app.vision import Observation, VisionError, select_document_row, decode
from app.guided import GuidedChallenge
from app import main
from test_api import client, image, new, send

S=Settings(); A=np.array([1.,0.]); B=np.array([0.,1.])

def test_document_secondary_keeps_full_landmark_row():
    mainrow=np.array([100,100,150,190,*range(10),.96],np.float32)
    ghost=np.array([710,100,55,70,*range(10),.9],np.float32)
    assert np.array_equal(select_document_row(np.array([ghost,mainrow]),1000,S),mainrow)
    other=ghost.copy(); other[2:4]=[140,190]
    with pytest.raises(VisionError): select_document_row(np.array([mainrow,other]),1000,S)
    with pytest.raises(VisionError): select_document_row(np.array([ghost,mainrow,other]),1000,S)
    mainrow[0]=700; ghost[0]=100
    with pytest.raises(VisionError): select_document_row(np.array([ghost,mainrow]),1000,S)

def test_webp_decode():
    f=BytesIO(); Image.new('RGB',(100,100),'blue').save(f,'WEBP')
    assert decode(f.getvalue(),S).shape==(100,100,3)

def advance(c,s=S):
    for t in [1,1.2,1.4]: c.feed(Observation(0,0,0),A,s,t)
    assert c.stage==c.mode or c.stage=='STABLE'

def test_smile_then_timed_capture():
    c=GuidedChallenge(mode='SMILE',started=0); advance(c)
    c.feed(Observation(0,0,0,.8),A,S,1.6); assert c.gesture_peak
    c.feed(Observation(0,0,0,.1),A,S,1.8); assert c.active_passed
    for t in np.arange(2,6.8,.2): c.feed(Observation(0,0,0),A,S,float(t))
    assert c.ready and c.progress==1 and c.active_passed

def test_blink_once_and_reset_on_gap():
    c=GuidedChallenge(started=0); advance(c)
    c.feed(Observation(0,.8,.8),A,S,1.6); c.feed(Observation(0,0,0),A,S,1.8)
    assert c.active_passed
    for t in [2.0,2.3,2.6]: c.feed(Observation(0,0,0),A,S,t)
    assert c.stage=='COUNTDOWN'
    c.feed(Observation(0,0,0),A,S,6.)
    assert not c.ready and c.stage=='STABLE'

def test_accessible_motion_not_liveness():
    c=GuidedChallenge(mode='ACCESSIBLE',started=0); advance(c)
    for t in np.arange(1.6,6,.2): c.feed(Observation(0,0,0),A,S,float(t))
    assert not c.ready and not c.active_passed
    for t in np.arange(6,11,.2): c.feed(Observation(.03,0,0),A,S,float(t))
    assert c.ready and not c.active_passed

def test_static_active_and_continuity():
    c=GuidedChallenge(mode='SMILE',started=0); advance(c)
    for t in np.arange(1.6,10,.2): c.feed(Observation(0,0,0),A,S,float(t))
    assert not c.ready and not c.active_passed
    c.feed(Observation(0,0,0),B,S,10)
    assert c.failed=='IDENTITY_CONTINUITY_FAILED'

def test_manual_preview_and_confirm(client,image):
    p=new(client); send(client,p+'/document',image)
    assert client.post(p+'/challenge?mode=ACCESSIBLE').status_code==200
    assert client.post(p+'/confirm').status_code==409
    r=send(client,p+'/capture',image).json(); assert r['capture_pending'] and not r['liveness_verified']
    obj=main.sessions[p.split('/')[-1]]; assert obj.result is None and obj.doc is not None
    assert client.delete(p+'/capture').json()['discarded']; assert obj.pending is None and obj.doc is not None
    client.post(p+'/challenge?mode=ACCESSIBLE'); send(client,p+'/capture',image)
    result=client.post(p+'/confirm').json()['result']
    assert result['status']=='LOW_CONFIDENCE' and result['liveness']['status']=='NOT_VERIFIED' and not result['validado']
    assert obj.doc is None and obj.pending is None

def test_auto_pending_then_confirm(client,image,monkeypatch):
    p=new(client); send(client,p+'/document',image); client.post(p+'/challenge?mode=SMILE')
    obj=main.sessions[p.split('/')[-1]]; c=obj.challenge
    # State progression is tested separately; prepare a synthetic completed gesture.
    import time
    now=time.monotonic(); c.anchor=A.copy(); c.stage='COUNTDOWN'; c.passed=['BASELINE','SMILE']; c.stable_since=now-5; c.countdown_since=now-3.2; c.last=now-.2
    r=send(client,p+'/frame',image).json(); assert r['capture_pending'] and r['liveness_verified'] and obj.result is None
    result=client.post(p+'/confirm').json()['result']; assert result['status']=='MATCH' and result['capture_mode']=='CAMERA_AUTO'

def test_webp_api_and_mode_validation(client):
    p=new(client); f=BytesIO(); Image.new('RGB',(200,200),'white').save(f,'WEBP')
    assert client.post(p+'/document',content=f.getvalue(),headers={'Content-Type':'image/webp'}).json()['accepted']
    assert client.post(p+'/challenge?mode=BAD').status_code==422
