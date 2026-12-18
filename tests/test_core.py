from dataclasses import replace
from io import BytesIO
import numpy as np
import pytest
from PIL import Image
from app.config import Settings
from app.vision import decode, VisionError, cosine, Observation
from app.liveness import Challenge
from app.decision import decide
from app.ocr import valid_ec_id

s=Settings(); a=np.array([1.,0.]); b=np.array([0.,1.]);

def test_decisions():
    assert decide(.8,s,True)['validado'] is True
    assert decide(.6,s,True)['status']=='MATCH'
    assert decide(.4,s,True)['status']=='LOW_CONFIDENCE'
    assert decide(.399,s,True)['status']=='NO_MATCH'
    assert decide(.9,s,False)['status']=='LOW_CONFIDENCE'
    assert decide(.1,s,False)['status']=='NO_MATCH'
    assert decide(None,s,False,False,'LOW_LIGHT')['reason_code']=='LOW_LIGHT'
    assert decide(.99,s,True,False)['validado'] is False

@pytest.mark.parametrize('x,y,expected',[(a,a,1),(a,b,0),(a,-a,-1)])
def test_cosine(x,y,expected): assert cosine(x,y)==expected

def test_invalid_embedding():
    with pytest.raises(VisionError): cosine(a,np.zeros(2))

def test_decode():
    buf=BytesIO(); Image.new('RGB',(100,80),'red').save(buf,format='PNG'); img=decode(buf.getvalue(),s)
    assert img.shape==(80,100,3) and tuple(img[0,0])==(0,0,255)
    with pytest.raises(VisionError): decode(b'fake',s)
    with pytest.raises(VisionError): decode(buf.getvalue(),replace(s,max_image_pixels=100))

def test_liveness_complete():
    c=Challenge(order=['BASELINE','BLINK','TURN_LEFT','TURN_RIGHT','FRONTAL'],started=0); t=1
    for yaw,blink,n in [(0,0,3),(0,.8,1),(0,0,1),(0,.8,1),(0,0,1),(.2,0,3),(-.2,0,3),(0,0,3)]:
        for _ in range(n): c.feed(Observation(yaw,blink,blink),a,s,t); t+=.2
    assert c.done and not c.failed and len(c.passed)==5

def test_static_does_not_pass():
    c=Challenge(started=0)
    for i in range(40): c.feed(Observation(0,0,0),a,s,1+i*.2)
    assert c.stage=='BLINK' and not c.done

def test_continuity():
    c=Challenge(started=0); c.feed(Observation(0,0,0),a,s,1); c.feed(Observation(0,0,0),b,s,1.2)
    assert c.failed=='IDENTITY_CONTINUITY_FAILED'

def test_expiration():
    c=Challenge(started=0); c.feed(Observation(0,0,0),a,s,s.challenge_timeout+1); assert c.failed=='CHALLENGE_EXPIRED'

def test_gap_resets_partial():
    c=Challenge(started=0); c.feed(Observation(0,0,0),a,s,1); c.feed(Observation(0,0,0),a,s,1+s.max_frame_gap+.1)
    assert c.consecutive==1 and c.stage=='BASELINE'

def test_ec_checksum():
    assert valid_ec_id('1100000000') is False
    assert valid_ec_id('0000000000') is False
    # Synthetic checksum-valid numeric sequence, not asserted to be a real ID.
    assert valid_ec_id('0100000009') is True
