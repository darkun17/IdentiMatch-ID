from dataclasses import dataclass, field
import secrets
import time
import numpy as np
from .vision import Observation, cosine
from .config import Settings

@dataclass
class Challenge:
    # Port of the original MediaPipe blink/yaw state machine. Server owns the state.
    order: list[str] = field(default_factory=lambda: ['BASELINE','BLINK',*secrets.SystemRandom().sample(['TURN_LEFT','TURN_RIGHT'],2),'FRONTAL'])
    started: float = field(default_factory=time.monotonic)
    index: int = 0
    consecutive: int = 0
    blinks: int = 0
    closed: bool = False
    reference: float = 0.
    samples: list[float] = field(default_factory=list)
    anchor: np.ndarray | None = None
    last: float = 0.
    passed: list[str] = field(default_factory=list)
    failed: str | None = None

    @property
    def done(self): return self.index>=len(self.order)
    @property
    def stage(self): return 'DONE' if self.done else self.order[self.index]

    def reset_partial(self):
        self.consecutive=0; self.closed=False; self.blinks=0; self.samples.clear()

    def advance(self):
        self.passed.append(self.stage); self.index+=1; self.reset_partial()

    def feed(self, obs: Observation, embedding: np.ndarray, s: Settings, now: float):
        if self.done or self.failed: return
        if now-self.started>s.challenge_timeout: self.failed='CHALLENGE_EXPIRED'; return
        if self.last and now-self.last>s.max_frame_gap: self.reset_partial()
        self.last=now
        if self.anchor is not None and cosine(self.anchor,embedding)<s.continuity_threshold:
            self.failed='IDENTITY_CONTINUITY_FAILED'; return
        opened=max(obs.blink_left,obs.blink_right)<s.blink_open
        closed=min(obs.blink_left,obs.blink_right)>s.blink_closed
        delta=obs.yaw-self.reference
        if self.stage=='BASELINE':
            if opened and abs(obs.yaw)<s.baseline_max_yaw:
                if self.anchor is None: self.anchor=embedding.copy()
                self.samples.append(obs.yaw); self.consecutive+=1
                if self.consecutive>=s.hold_frames:
                    self.reference=float(np.mean(self.samples)); self.advance()
            else: self.reset_partial()
        elif self.stage=='BLINK':
            if abs(delta)>s.frontal_delta: self.reset_partial(); return
            if closed: self.closed=True
            elif opened and self.closed:
                self.closed=False; self.blinks+=1
                if self.blinks>=s.blink_count: self.advance()
        else:
            # Direction labels refer to the subject's left/right, not image coordinates.
            valid=(delta>s.turn_delta if self.stage=='TURN_LEFT' else delta<-s.turn_delta if self.stage=='TURN_RIGHT' else abs(delta)<s.frontal_delta and opened)
            self.consecutive=self.consecutive+1 if valid else 0
            if self.consecutive>=s.hold_frames: self.advance()
