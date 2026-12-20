"""App-side v1 state. Call only on the Qt thread; submitted values are owned."""
from __future__ import annotations

from dataclasses import dataclass
from functools import wraps
import logging
from time import monotonic, time_ns
from uuid import uuid4

TOPICS = ("screen", "select", "play", "result")
JUDGMENTS = ("pg", "gr", "gd", "bd", "pr", "cb")
HEARTBEAT = 2.0
FRAME_TIMEOUT = 1.0
RESULT_BRIDGE_SECONDS = 10.0
CAPTURE_CONTINUITY_SECONDS = 2.0
RESULT_RESUME_SECONDS = 1.0
logger = logging.getLogger(__name__)


def capture_continues(previous, sample_at, now):
    return (previous is not None and previous <= sample_at < previous + CAPTURE_CONTINUITY_SECONDS
            and now < sample_at + CAPTURE_CONTINUITY_SECONDS)


def _guard(fn):
    @wraps(fn)
    def safe(self, *args, **kwargs):
        try:
            return fn(self, *args, **kwargs)
        except Exception:
            # Don't log arguments or payloads.
            logger.warning("Developer API state update failed: %s", fn.__name__, exc_info=True)
    return safe


def _ms():
    return time_ns() // 1_000_000


def _name(value):
    return getattr(value, "name", None)


def _number(value):
    return int(value) if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _music(row, song, source, level=None):
    style, difficulty = _name(row.play_style), _name(row.difficulty)
    if not (row.title and style in ("sp", "dp") and difficulty):
        return None
    return {
        "title": str(row.title), "style": style.upper(), "difficulty": difficulty.upper(),
        "level": _number(getattr(song, "level", None)) or _number(level),
        "notes": _number(getattr(row, "notes", None)) or _number(getattr(song, "notes", None)),
        "source": source,
    }


def _identity(music):
    return None if music is None else (music["title"], music["style"], music["difficulty"])


def _outcome(status):
    return dict(status=status, music=None, judge=None, ex_score=None, bp=None, lamp=None,
                option=None, dead=None, previous=None, chart_changed=None, confirmation_sequence=None)


@dataclass(eq=False)
class _ResultContext:
    play_id: str | None
    provisional: dict | None
    confirmed: dict | None = None


class DeveloperApiState:
    def __init__(self, transport):
        self.transport = transport
        self.session_id = uuid4().hex
        self.sequences = dict.fromkeys(TOPICS, 0)
        self.mode = "init"
        self.capture_ready = False
        self.layout = None
        self._screen_key = None
        self._selection = None
        self._play_candidate = None
        self._prior_result = None
        self._playing = False
        self._play_id = None
        self._awaiting_result = None
        self._play_music = None
        self._counts = None
        self._valid = False
        self._observed = None
        self._last_play_publish = 0.
        self._frame_token = None
        self._last_frame_at = None
        self._play_disconnected = False
        self._play_restarts = 0
        self._result_context = None
        self._result_resume = None
        self._result_has_state = False
        self._records = {}
        self._initial = None
        self._play_layout = None

    def _emit(self, topic, data, play_id=None, *, ordered=False, event_only=False):
        seq = self.sequences[topic] + 1
        self.sequences[topic] = seq
        envelope = {
            "version": 1, "type": topic, "session_id": self.session_id,
            "play_id": play_id, "sequence": seq, "timestamp_ms": _ms(), "data": data,
        }
        if self._initial is not None:
            self._initial.append((topic, envelope))
        else:
            self.transport.submit(topic, envelope, ordered=ordered, event_only=event_only)

    def initial(self):
        entries = self._initial = []
        try:
            self.seed()
        finally:
            self._initial = None
        return entries

    @_guard
    def seed(self):
        self._screen()
        self._emit("select", {"music": None}, ordered=True)
        self._emit_play(ordered=True)
        self._emit("result", _outcome("inactive"), ordered=True)

    def _screen(self):
        key = (self.mode, self.capture_ready, self.layout,
               self._play_id if self._playing and not self._play_disconnected else None)
        if key == self._screen_key:
            return
        self._screen_key = key
        self._emit("screen", dict(mode=key[0], capture_ready=key[1], layout=key[2]),
                   key[3], ordered=True)

    @_guard
    def frame(self, ready, token=None, *, sampled_at=None, now=None):
        """Reuse of a received sample does not renew capture continuity."""
        now = monotonic() if now is None else now
        sample_at = now if sampled_at is None else sampled_at
        last = self._last_frame_at
        fresh = bool(ready and (token is None or token != self._frame_token)
                     and now < sample_at + CAPTURE_CONTINUITY_SECONDS)
        if last is not None and not capture_continues(last, sample_at if fresh else last, now):
            self._last_frame_at = last = None
            self._awaiting_result = self._play_candidate = self._prior_result = None
            self._result_resume = None
            if self._playing:
                self._play_disconnected = True
            elif self.mode == "result":
                self._result_context = None
                self._result_has_state = False
                self._emit("result", _outcome("unavailable"), ordered=True)
        if not ready and self.mode == "result" and self._result_context is not None:
            self._result_context = None
            self._result_has_state = False
            self._prior_result = None
            self._emit("result", _outcome("unavailable"), ordered=True)
        if fresh:
            self._frame_token = token
            self._last_frame_at = sample_at
        available = bool(ready and (fresh or last is not None and now < last + FRAME_TIMEOUT))
        if available != self.capture_ready:
            self.capture_ready = available
            self._screen()
        if not available:
            if self._playing:
                self._observe(None, now)
            elif self.mode == "select":
                self._change_select(None)
            elif self.mode in ("init", "option"):
                self._awaiting_result = self._play_candidate = self._prior_result = None
                self._result_resume = None
        elif not fresh and self._playing and now - self._last_play_publish >= HEARTBEAT:
            self._emit_play(now)
        return fresh

    def _start_play(self, layout, play_id, music):
        self._playing = True
        self._play_id, self._play_layout, self._play_music = play_id, layout, music
        self._play_disconnected = False
        self._counts = self._observed = None
        self._valid = False
        self._emit_play(ordered=True)

    @_guard
    def transition(self, mode, layout, play_sequence, *, result_handled=False, result_transition_at=None):
        layout = layout if mode == "play" else None
        old = self.mode
        if mode == old:
            if self._playing and self._play_disconnected and self.capture_ready:
                self._playing = self._valid = False
                self._emit_play(ordered=True)
                self._play_restarts += 1
                self.layout = layout
                self._start_play(layout, f"{self.session_id}-{play_sequence}-r{self._play_restarts}", None)
                self._screen()
            elif layout != self.layout:
                self.layout = layout
                if self._playing:
                    self._play_layout = layout
                self._screen()
            elif mode == "result" and self._result_context is None and self.capture_ready:
                self._enter_result(None, None, handled=result_handled)
            return

        self.mode, self.layout = mode, layout
        if self._playing:
            self._playing = False
            if self._play_disconnected:
                self._valid = False
            else:
                self._awaiting_result = (self._play_id, self._play_music, monotonic())
            self._emit_play(ordered=True)
        if old == "result":
            if mode == "init" and self._result_context is not None:
                now = monotonic() if result_transition_at is None else result_transition_at
                self._result_resume = (self._result_context, now + RESULT_RESUME_SECONDS)
            else:
                self._result_resume = None
            self._result_context = None
            self._result_has_state = False
            self._emit("result", _outcome("inactive"), ordered=True)
        if mode == "play":
            music = self._play_candidate or self._prior_result
            if music and layout and music["style"] != layout[:2].upper():
                music = None
            self._play_candidate = self._prior_result = self._awaiting_result = self._result_resume = None
            self._start_play(layout, f"{self.session_id}-{play_sequence}", music)
        elif mode in ("select", "option"):
            self._awaiting_result = self._prior_result = self._result_resume = None
            if mode == "select":
                self._play_candidate = None
        if old == "select" and mode != "select" and self._selection is not None:
            self._selection = None
            self._emit("select", {"music": None}, ordered=True)
        if mode == "result":
            now = monotonic() if result_transition_at is None else result_transition_at
            resume = self._result_resume
            waiting = self._awaiting_result
            self._awaiting_result = self._play_candidate = self._prior_result = self._result_resume = None
            if resume and now <= resume[1]:
                self._result_context = context = resume[0]
                if context.confirmed is not None:
                    self._prior_result = context.confirmed["music"]
                    self._result_has_state = True
                    self._emit("result", context.confirmed, context.play_id, ordered=True)
                else:
                    self._emit_result_status(result_handled)
            else:
                play_id, provisional = (waiting[:2] if waiting and now - waiting[2] <= RESULT_BRIDGE_SECONDS
                                        else (None, None))
                self._enter_result(play_id, provisional, handled=result_handled)
        self._screen()

    def _enter_result(self, play_id, provisional, *, handled):
        self._result_context = _ResultContext(play_id, provisional)
        self._emit_result_status(handled)

    def _emit_result_status(self, handled):
        self._result_has_state = handled
        self._emit("result", _outcome("unavailable" if handled else "pending"),
                   None if handled else self._result_context.play_id, ordered=True)

    @_guard
    def result_already_handled(self):
        # An API restart or a long loss can leave the app's save guard set
        # without a trustworthy confirmation in this API session.
        if self._result_context is not None and not self._result_has_state:
            self._emit_result_status(True)

    @_guard
    def select(self, result=None, song=None):
        self._change_select(_music(result, song, "select") if result is not None else None)

    def _change_select(self, music):
        self._play_candidate = music
        if self._selection != music:
            self._selection = music
            self._emit("select", {"music": music}, ordered=music is None)

    @_guard
    def judge(self, judge):
        if self._playing:
            self._observe(judge, monotonic())

    def _observe(self, judge, now):
        counts = tuple(int(getattr(judge, name)) for name in JUDGMENTS) if judge is not None else None
        was_valid = self._valid
        self._valid = counts is not None
        changed = counts is not None and counts != self._counts
        if counts is not None:
            self._observed = _ms()
            self._counts = counts
        if changed or self._valid != was_valid or now - self._last_play_publish >= HEARTBEAT:
            self._emit_play(now, ordered=self._valid != was_valid)

    def _emit_play(self, now=None, *, ordered=False):
        counts = self._counts
        self._last_play_publish = now if now is not None else monotonic()
        self._emit("play", dict(
            active=self._playing, valid=self._valid, layout=self._play_layout,
            observed_at_ms=self._observed, music=self._play_music,
            judge=dict(zip(JUDGMENTS, counts)) if counts is not None else None,
            ex_score=2 * counts[0] + counts[1] if counts is not None else None,
            bp=counts[3] + counts[4] if counts is not None else None,
        ), self._play_id, ordered=ordered)

    @_guard
    def track_result(self, row):
        if self._result_context is not None:
            self._records[id(row)] = (row, self._result_context)

    @_guard
    def result_status(self, row, detail, status):
        tracked = self._records.pop(id(row), None)
        if tracked is None or detail is None or status != "saved":
            return
        _, context = tracked
        # Re-entering the same result can leave more than one tracked row.
        # Keep the original confirmation even when another row saves later.
        if context.confirmed is not None:
            return
        play_id, provisional = context.play_id, context.provisional
        music = _music(row, detail.songinfo, "result", detail.level)
        current = context is self._result_context
        if current:
            self._prior_result = music
            self._result_has_state = True
        last_score = _number(row.pre_score)
        last_bp = _number(row.pre_bp)
        last_lamp = _name(row.pre_lamp)
        previous = None
        if last_lamp not in (None, "noplay") or last_score or (last_bp is not None and last_bp < 99999999):
            previous = dict(ex_score=last_score if last_score or last_lamp not in (None, "noplay") else None,
                            bp=last_bp if last_bp is not None and last_bp < 99999999 else None,
                            lamp=last_lamp if last_lamp != "noplay" else None)
        option = row.option
        context.confirmed = dict(
            status="confirmed", confirmation_sequence=self.sequences["result"] + 1, music=music,
            judge={name: int(getattr(row.judge, name)) for name in JUDGMENTS} if row.judge is not None else None,
            ex_score=_number(row.score), bp=_number(row.bp), lamp=_name(row.lamp),
            option=dict(arrange=option.arrange, battle=option.battle, gauge=_name(getattr(option, "option_gauge", None)),
                        assist=option.assist, flip=option.flip, allscratch=option.allscratch,
                        regularspeed=option.regularspeed) if option is not None else None,
            dead=row.dead if isinstance(row.dead, bool) else None, previous=previous,
            chart_changed=_identity(provisional) != _identity(music) if provisional and music else None,
        )
        self._emit("result", context.confirmed, play_id, ordered=True, event_only=not current)
