"""Server-owned guided capture. Passive motion is a usability signal, not PAD."""

from dataclasses import dataclass, field
import time
import numpy as np
from .config import Settings
from .vision import Observation, cosine


@dataclass
class BestCandidate:
    score: float
    embedding: np.ndarray
    quality: dict
    preview: str
    yaw: float
    timestamp: float

    def clear(self) -> None:
        self.embedding.fill(0)


@dataclass
class GuidedChallenge:
    mode: str = 'BLINK'
    requested_mode: str | None = None
    allow_closed_eyes: bool = False
    started: float = field(default_factory=time.monotonic)
    anchor: np.ndarray | None = None
    last: float = 0.0
    stage: str = 'BASELINE'
    passed: list[str] = field(default_factory=list)
    baseline: list[float] = field(default_factory=list)
    reference: float = 0.0
    stable_since: float | None = None
    countdown_since: float | None = None
    gesture_peak: bool = False
    motion: bool = False
    initial: Observation | None = None
    failed: str | None = None
    progress: float = 0.0
    remaining: int | None = None
    ready: bool = False
    best: BestCandidate | None = None
    miss_since: float | None = None
    last_continuity_at: float = 0.0
    gesture_level: float = 0.0

    def __post_init__(self) -> None:
        if self.requested_mode is None:
            self.requested_mode = self.mode

    @property
    def active_passed(self) -> bool:
        return self.mode in ('BLINK', 'SMILE') and self.mode in self.passed and not self.failed

    def clear_best(self) -> None:
        if self.best is not None:
            self.best.clear()
            self.best = None

    def clear_secrets(self) -> None:
        if self.anchor is not None:
            self.anchor.fill(0)
            self.anchor = None
        self.clear_best()

    def reset_partial(self) -> None:
        self.stable_since = None
        self.countdown_since = None
        self.miss_since = None
        self.remaining = None
        self.ready = False
        self.gesture_level = 0.0
        self.clear_best()
        if self.stage == 'BASELINE':
            self.baseline.clear()
            self.progress = 0.0
        elif self.stage in ('BLINK', 'SMILE'):
            self.gesture_peak = False
            self.progress = 0.25
        else:
            self.stage = 'STABLE'
            self.progress = 0.55

    def handle_transient_miss(self, now: float, s: Settings) -> None:
        """Tolerate brief micro-movement or single blurry frame during gesture/stability/countdown."""
        if self.stage == 'BASELINE' or s.guided_grace_seconds <= 0:
            self.reset_partial()
            return
        if self.miss_since is None:
            self.miss_since = now
            return
        if now - self.miss_since > s.guided_grace_seconds:
            self.reset_partial()

    def needs_embedding(self, now: float, s: Settings) -> bool:
        return (
            self.anchor is None
            or self.stage in ('STABLE', 'COUNTDOWN', 'CAPTURE_READY')
            or (now - self.last_continuity_at >= s.continuity_check_interval)
        )

    def view(self, timeout_seconds: int | None = None, now: float | None = None) -> dict:
        data = {
            'stage': self.stage,
            'passed': list(self.passed),
            'mode': self.mode,
            'requested_mode': self.requested_mode or self.mode,
            'allow_closed_eyes': self.allow_closed_eyes,
            'progress': round(self.progress, 3),
            'countdown': self.remaining,
            'motion_detected': self.motion,
            'gesture_detected': self.gesture_peak,
            'gesture_level': round(self.gesture_level, 2),
            'active_passed': self.active_passed,
            'ready_to_capture': self.ready,
        }
        if timeout_seconds is not None:
            t = time.monotonic() if now is None else now
            data['remaining_timeout'] = max(0, int(np.ceil(timeout_seconds - (t - self.started))))
        return data

    def pose_warning(self, obs: Observation, s: Settings) -> str | None:
        if abs(obs.yaw) > s.baseline_max_yaw:
            return 'FACE_NOT_FRONTAL'
        if obs.has_pose_3d:
            if abs(obs.roll_deg) > s.max_roll_deg:
                return 'HEAD_TILTED'
            if abs(obs.pitch_deg) > s.max_pitch_deg:
                return 'FACE_NOT_FRONTAL'
        return None

    def record_best(
        self,
        obs: Observation,
        embedding: np.ndarray,
        quality: dict | None,
        preview: str,
        now: float,
    ) -> None:
        if not quality:
            return
        sharpness = float(quality.get('sharpness', 0.0))
        frontal_penalty = abs(obs.yaw - self.reference) * 400.0
        if obs.has_pose_3d:
            frontal_penalty += (abs(obs.pitch_deg) + abs(obs.roll_deg)) * 1.5
        rank = sharpness - frontal_penalty
        if max(obs.blink_left, obs.blink_right) < 0.25:
            rank += 25.0
        if self.best is None or rank > self.best.score:
            self.clear_best()
            self.best = BestCandidate(
                score=rank,
                embedding=embedding.copy(),
                quality=dict(quality),
                preview=preview,
                yaw=obs.yaw,
                timestamp=now,
            )

    def feed(
        self,
        obs: Observation,
        embedding: np.ndarray | None,
        s: Settings,
        now: float,
        quality: dict | None = None,
        preview: str = '',
    ) -> None:
        if self.failed:
            return
        if now - self.started > s.challenge_timeout:
            self.failed = 'CHALLENGE_EXPIRED'
            return
        if self.last and now - self.last > s.guided_max_gap:
            self.reset_partial()
        self.last = now

        has_emb = embedding is not None and embedding.size > 0
        if self.anchor is not None and has_emb:
            self.last_continuity_at = now
            if cosine(self.anchor, embedding) < s.continuity_threshold:
                self.failed = 'IDENTITY_CONTINUITY_FAILED'
                self.ready = False
                self.clear_best()
                return

        opened = max(obs.blink_left, obs.blink_right) < s.blink_open
        closed = min(obs.blink_left, obs.blink_right) > s.blink_closed
        pose_ok = self.pose_warning(obs, s) is None

        if self.initial is None:
            self.initial = obs
        elif (
            abs(obs.yaw - self.initial.yaw) >= s.guided_motion_delta
            or abs(obs.blink_left - self.initial.blink_left) >= 0.2
            or abs(obs.blink_right - self.initial.blink_right) >= 0.2
            or abs(obs.smile - self.initial.smile) >= 0.2
        ):
            self.motion = True

        require_open = self.mode == 'BLINK' or (self.mode == 'SMILE' and not self.allow_closed_eyes)

        if self.stage == 'BASELINE':
            if (
                not pose_ok
                or (require_open and not opened)
                or (self.mode == 'SMILE' and obs.smile > s.smile_release)
            ):
                self.reset_partial()
                return
            if self.anchor is None and has_emb:
                self.anchor = embedding.copy()
                self.last_continuity_at = now
            self.baseline.append(obs.yaw)
            self.progress = min(0.25, 0.25 * len(self.baseline) / s.guided_baseline_frames)
            if len(self.baseline) >= s.guided_baseline_frames:
                self.reference = float(np.mean(self.baseline))
                self.passed.append('BASELINE')
                self.stage = self.mode if self.mode != 'ACCESSIBLE' else 'STABLE'
                self.progress = 0.25 if self.stage != 'STABLE' else 0.55
            return

        frontal = abs(obs.yaw - self.reference) <= s.frontal_delta and pose_ok
        if self.stage in ('BLINK', 'SMILE'):
            gesture_frontal = abs(obs.yaw - self.reference) <= s.frontal_delta * 1.6 and abs(obs.yaw) <= s.baseline_max_yaw * 1.4
            if not gesture_frontal:
                self.handle_transient_miss(now, s)
                return
            self.miss_since = None
            if self.mode == 'BLINK':
                blink_val = min(obs.blink_left, obs.blink_right)
                self.gesture_level = float(np.clip(blink_val / max(0.05, s.blink_closed), 0.0, 1.0))
                peak = closed
                release = opened
            else:
                self.gesture_level = float(np.clip(obs.smile / max(0.05, s.smile_peak), 0.0, 1.0))
                peak = obs.smile >= s.smile_peak
                release = obs.smile <= s.smile_release
            if peak:
                self.gesture_peak = True
                self.progress = 0.45
            elif not self.gesture_peak:
                self.progress = 0.25 + 0.16 * self.gesture_level
            if release and self.gesture_peak:
                self.passed.append(self.mode)
                self.stage = 'STABLE'
                self.gesture_level = 1.0
                self.progress = 0.55
            return

        # Require sampled frontal stability (and open eyes unless inclusive closed-eyes mode is active).
        if (
            not frontal
            or (require_open and not opened)
            or (self.mode == 'ACCESSIBLE' and not self.motion)
        ):
            self.handle_transient_miss(now, s)
            return

        self.miss_since = None
        if has_emb:
            self.record_best(obs, embedding, quality, preview, now)

        if self.stable_since is None:
            self.stable_since = now
        duration = now - self.stable_since
        self.progress = 0.55 + 0.25 * min(1.0, duration / s.guided_stable_seconds)
        if duration < s.guided_stable_seconds:
            return

        if self.countdown_since is None:
            self.countdown_since = now
        self.stage = 'COUNTDOWN'
        elapsed = now - self.countdown_since
        self.remaining = max(1, int(np.ceil(s.guided_countdown_seconds - elapsed)))
        self.progress = 0.8 + 0.2 * min(1.0, elapsed / s.guided_countdown_seconds)
        if elapsed >= s.guided_countdown_seconds:
            self.ready = True
            self.remaining = None
            self.progress = 1.0
            self.stage = 'CAPTURE_READY'
            if 'STABLE' not in self.passed:
                self.passed.append('STABLE')
