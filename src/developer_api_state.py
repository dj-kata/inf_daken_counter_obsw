"""App-side v1 state. Call only on the Qt thread; submitted values are owned."""
from __future__ import annotations

from functools import wraps
import logging
from time import monotonic, time_ns
from uuid import uuid4

TOPICS = ("screen", "select", "play", "result")
JUDGMENTS = ("pg", "gr", "gd", "bd", "pr", "cb")
HEARTBEAT = 2.0
FRAME_TIMEOUT = 1.0
RESULT_BRIDGE_SECONDS = 10.0
logger = logging.getLogger(__name__)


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
                option=None, dead=None, previous=None, chart_changed=None)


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
        self._last_frame_at = 0.
        self._result_serial = 0
        self._result_context = None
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
        key = (self.mode, self.capture_ready, self.layout, self._play_id if self._playing else None)
        if key == self._screen_key:
            return
        self._screen_key = key
        self._emit("screen", dict(mode=key[0], capture_ready=key[1], layout=key[2]),
                   key[3], ordered=True)

    @_guard
    def frame(self, ready, token=None):
        """One existing capture sample; a reused Spout sample never renews observation time."""
        now = monotonic()
        fresh = bool(ready and (token is None or token != self._frame_token))
        if fresh:
            self._frame_token = token
            self._last_frame_at = now
        available = bool(ready and (fresh or now - self._last_frame_at < FRAME_TIMEOUT))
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
        elif not fresh and self._playing and now - self._last_play_publish >= HEARTBEAT:
            self._emit_play(now)
        return fresh

    @_guard
    def transition(self, mode, layout, play_sequence):
        layout = layout if mode == "play" else None
        if mode == self.mode:
            if layout != self.layout:
                self.layout = layout
                if self._playing:
                    self._play_layout = layout
                self._screen()
            return
        old = self.mode
        self.mode, self.layout = mode, layout
        if self._playing and mode != "play":
            self._playing = False
            self._emit_play(ordered=True)
            self._awaiting_result = (self._play_id, self._play_music, monotonic())
        if mode == "play":
            self._play_music = self._play_candidate or self._prior_result
            if self._play_music and layout and self._play_music["style"] != layout[:2].upper():
                self._play_music = None
            self._play_layout = layout
            self._play_candidate = self._prior_result = self._awaiting_result = None
            self._playing = True
            self._play_id = f"{self.session_id}-{play_sequence}"
            self._counts = self._observed = None
            self._valid = False
            self._emit_play(ordered=True)
        elif mode in ("select", "option"):
            self._awaiting_result = self._prior_result = None
            if mode == "select":
                self._play_candidate = None
        if old == "select" and mode != "select" and self._selection is not None:
            self._selection = None
            self._emit("select", {"music": None}, ordered=True)
        if mode == "result":
            self._result_serial += 1
            waiting = self._awaiting_result
            play_id, provisional = (waiting[:2] if waiting and monotonic() - waiting[2] <= RESULT_BRIDGE_SECONDS
                                    else (None, None))
            self._result_context = (self._result_serial, play_id, provisional)
            self._awaiting_result = self._play_candidate = self._prior_result = None
            self._emit("result", _outcome("pending"), play_id, ordered=True)
        elif old == "result":
            self._result_context = None
            self._emit("result", _outcome("inactive"), ordered=True)
        self._screen()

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
        if detail is None:
            return
        tracked = self._records.pop(id(row), None)
        if tracked is None or status != "saved":
            return
        _, context = tracked
        _, play_id, provisional = context
        music = _music(row, detail.songinfo, "result", detail.level)
        current = context is self._result_context
        if current:
            self._prior_result = music
        last_score = _number(row.pre_score)
        last_bp = _number(row.pre_bp)
        last_lamp = _name(row.pre_lamp)
        previous = None
        if last_lamp not in (None, "noplay") or last_score or (last_bp is not None and last_bp < 99999999):
            previous = dict(ex_score=last_score if last_score or last_lamp not in (None, "noplay") else None,
                            bp=last_bp if last_bp is not None and last_bp < 99999999 else None,
                            lamp=last_lamp if last_lamp != "noplay" else None)
        option = row.option
        self._emit("result", dict(
            status="confirmed", music=music,
            judge={name: int(getattr(row.judge, name)) for name in JUDGMENTS} if row.judge is not None else None,
            ex_score=_number(row.score), bp=_number(row.bp), lamp=_name(row.lamp),
            option=dict(arrange=option.arrange, battle=option.battle, gauge=_name(getattr(option, "option_gauge", None)),
                        assist=option.assist, flip=option.flip, allscratch=option.allscratch,
                        regularspeed=option.regularspeed) if option is not None else None,
            dead=row.dead if isinstance(row.dead, bool) else None, previous=previous,
            chart_changed=_identity(provisional) != _identity(music) if provisional and music else None,
        ), play_id, ordered=True, event_only=not current)
