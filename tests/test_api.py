from io import BytesIO
import numpy as np
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from app import main
from app.vision import Face, Observation, VisionError

class FakeEngine:
    def load(self): pass
    def face(self,img,document=False,preview=False):
        return Face(np.array([1.,0.],dtype=np.float32),{'passed':True,'reasons':[],'face_width':200,'face_height':200,'brightness':120,'sharpness':100},'data:image/jpeg;base64,TEST' if preview else '')
    def observe(self,img): return Observation(0.,0.,0.)

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main,'engine',FakeEngine())
    with TestClient(main.app) as c: yield c

@pytest.fixture
def image():
    b=BytesIO(); Image.new('RGB',(200,200),'white').save(b,'PNG'); return b.getvalue()

def new(c): return '/api/v1/sessions/'+c.post('/api/v1/sessions').json()['session_id']
def send(c,p,image): return c.post(p,content=image,headers={'Content-Type':'image/png'})

def test_ui_and_health(client):
    assert client.get('/').status_code==200
    assert client.get('/static/app.js').status_code==200
    assert client.get('/api/v1/health').json()['ready']

def test_upload_never_approves_liveness(client,image):
    p=new(client); assert send(client,p+'/document',image).json()['accepted']
    r=send(client,p+'/selfie',image).json()['result']; assert r['status']=='LOW_CONFIDENCE'; assert r['similarity_score']==1.; assert not r['validado']; assert r['liveness']['status']=='NOT_VERIFIED'
    sid=p.split('/')[-1]; assert main.sessions[sid].doc is None and main.sessions[sid].challenge is None
    assert client.get(p+'/result').status_code==401
    assert send(client,p+'/selfie',image).status_code==409
    assert client.delete(p).json()['deleted']; assert sid not in main.sessions

def test_validation(client,image):
    p=new(client); assert client.post(p+'/challenge').status_code==409
    assert send(client,p+'/document',b'bad').status_code==422
    assert client.post(p+'/document',content=image,headers={'Content-Type':'text/plain'}).status_code==415
    assert client.post('/api/v1/sessions',headers={'Origin':'https://example.com'}).status_code==403
    assert send(client,p+'/document',image).status_code==200
    assert client.post(p+'/challenge').json()['stage']=='BASELINE'
    assert send(client,p+'/frame',image).status_code==200

def test_expire(client,image):
    p=new(client); sid=p.split('/')[-1]; send(client,p+'/document',image); main.sessions[sid].expires=0
    assert client.post(p+'/challenge').status_code==404
    assert sid not in main.sessions

def test_missing_model(monkeypatch,client):
    def fail(): raise VisionError('MODELS_NOT_INSTALLED')
    monkeypatch.setattr(main.engine,'load',fail)
    assert not client.get('/api/v1/health').json()['ready']
    assert client.post('/api/v1/sessions').status_code==503
