"""RANDOM lane mapping analysis integrated with the main screen capture loop.

The note detector and 5040-permutation elimination are adapted, with the
author's permission, from RandomLaneAnalysis_OCR bundled in this workspace.
"""

from __future__ import annotations

import itertools
import json
import sqlite3
import threading
import time
from contextlib import closing
from dataclasses import dataclass
from functools import wraps
from pathlib import Path

import cv2
import numpy as np

from src.random_lane_templates import PlayStartRecognizer
from src.logger import get_logger

from src import performance as perf

logger = get_logger(__name__)


def _synchronized(method):
    @wraps(method)
    def wrapper(self, *args, **kwargs):
        began = perf.start()
        with self._lock:
            if not began or method.__name__ != "process_frame":
                return method(self, *args, **kwargs)
            perf.finish("lane.lock", began)
            stage = f"lane.{self.mode}"
            began = perf.start()
            try:
                return method(self, *args, **kwargs)
            finally:
                perf.finish(stage, began)
    return wrapper

LANES = tuple(range(1, 8))
REGULAR_LAYOUT = "1234567"
MIRROR_LAYOUT = "7654321"
LANE_BOUNDARIES_RATIO = (0.000, 0.153, 0.282, 0.436, 0.564, 0.718, 0.847, 1.000)

COLOR_RANGES = (
    ((85, 80, 80), (130, 255, 255)),
    ((0, 0, 145), (179, 80, 255)),
    ((3, 90, 70), (30, 255, 255)),
    ((130, 70, 60), (175, 255, 255)),
)
MIN_ACTIVE_PIXELS = 8
MIN_ACTIVE_RATIO = 0.035
# Saved REGULAR/MIRROR charts still use upstream rising edges without merging.
CHART_DATA_VERSION = 6
WHITE_LANE_MARGIN = 0.15
BLACK_LANE_MARGIN = 0.08
MORPH_KERNEL = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 1))

DEFAULT_ROI_1P = (165, 84, 343, 81)
DEFAULT_ROI_2P = (1920 - DEFAULT_ROI_1P[0] - DEFAULT_ROI_1P[2], 84, 343, 81)
DEFAULT_BAND = (55, 75)


def _layout_text(permutation) -> str:
    return "".join(str(permutation.index(random_lane) + 1) for random_lane in LANES)


class NoteDetector:
    def __init__(self, roi, band=DEFAULT_BAND):
        self.roi = tuple(map(int, roi))
        self.band = tuple(map(int, band))
        self.reset()

    def reset(self):
        self.last_lane_state = [False] * 7
        self.last_lane_evidence = [False] * 7
        self.subthreshold_onsets = frozenset()
        self.event_counter = 0

    def detect(self, rgb_image):
        x, y, width, height = self.roi
        band_y1 = max(0, min(height, self.band[0]))
        band_y2 = max(0, min(height, self.band[1]))
        band_image = rgb_image[y + band_y1:y + band_y2, x:x + width]
        if band_y2 <= band_y1 or band_image.size == 0:
            self.subthreshold_onsets = frozenset()
            return None, []

        hsv = cv2.cvtColor(band_image, cv2.COLOR_RGB2HSV)
        combined = None
        for low, high in COLOR_RANGES:
            mask = cv2.inRange(hsv, low, high)
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, MORPH_KERNEL)
            combined = mask if combined is None else cv2.bitwise_or(combined, mask)

        lane_state = []
        lane_evidence = []
        for lane_index in range(7):
            lane_x1 = round(LANE_BOUNDARIES_RATIO[lane_index] * width)
            lane_x2 = round(LANE_BOUNDARIES_RATIO[lane_index + 1] * width)
            margin_ratio = WHITE_LANE_MARGIN if lane_index + 1 in (1, 3, 5, 7) else BLACK_LANE_MARGIN
            margin = max(2, int((lane_x2 - lane_x1) * margin_ratio))
            lane_mask = combined[:, lane_x1 + margin:lane_x2 - margin]
            if lane_mask.size == 0:
                lane_state.append(False)
                lane_evidence.append(False)
                continue
            pixels = cv2.countNonZero(lane_mask)
            ratio = pixels / lane_mask.size
            evidence = pixels >= MIN_ACTIVE_PIXELS
            lane_evidence.append(evidence)
            lane_state.append(evidence and ratio >= MIN_ACTIVE_RATIO)

        rising_lanes = [
            index + 1
            for index, (old, new) in enumerate(zip(self.last_lane_state, lane_state))
            if new and not old
        ]
        # Weak evidence never becomes a rising edge by itself. Retain only
        # onsets so a long-lived highlight can't trigger a split repair.
        self.subthreshold_onsets = frozenset(
            index + 1
            for index, (previous, evidence, active) in enumerate(
                zip(self.last_lane_evidence, lane_evidence, lane_state)
            )
            if evidence and not previous and not active
        )
        self.last_lane_evidence = lane_evidence
        self.last_lane_state = lane_state
        if not rising_lanes:
            return None, []
        self.event_counter += 1
        return self.event_counter, rising_lanes


class NormalChartRecorder:
    def __init__(self):
        self.events = []
        self.seen_lanes = set()
        self.complete = False

    def add(self, lanes) -> bool:
        if self.complete:
            return True
        lanes = tuple(sorted(set(map(int, lanes))))
        if not lanes:
            return False
        self.events.append({"event_no": len(self.events) + 1, "event_lanes": list(lanes)})
        self.seen_lanes.update(lanes)
        self.complete = self.seen_lanes == set(LANES) and self._identity_is_unique()
        return self.complete

    def _identity_is_unique(self) -> bool:
        for permutation in itertools.permutations(LANES):
            if permutation == LANES:
                continue
            if all(
                {permutation[lane - 1] for lane in event["event_lanes"]}
                == set(event["event_lanes"])
                for event in self.events
            ):
                return False
        return True


def _required_normal_events(events):
    """Return only the prefix needed to identify a normal chart uniquely."""
    recorder = NormalChartRecorder()
    for event in events:
        if recorder.add(event.get("event_lanes", [])):
            return recorder.events
    return None


@dataclass(frozen=True, slots=True)
class _LaneObservation:
    """Unmerged evidence from one processed capture frame."""

    frame: int
    rising: frozenset[int]
    active: frozenset[int] = frozenset()
    weak_onsets: frozenset[int] = frozenset()


@dataclass(slots=True)
class _PendingSplit:
    first: _LaneObservation
    missing: frozenset[int]
    candidates: list[tuple[int, ...]]
    # Populated only after the expected missing key rises on the next frame.
    next_pair_index: int | None = None


class RandomMappingAnalyzer:
    def __init__(self, normal_events):
        self.normal_events = normal_events
        self.candidates = list(itertools.permutations(LANES))
        self.pair_index = 0
        self.layout = None
        self.failed = False
        self.failure_reason = None
        self._pending_split = None

    @property
    def waiting_for_split_frame(self):
        return self._pending_split is not None and self._pending_split.next_pair_index is None

    def add_observation(self, observation: _LaneObservation):
        """Recover one well-supported split chord, without changing exact matching."""
        if self.failed or self.layout:
            return
        pending = self._pending_split
        if pending is not None:
            if pending.next_pair_index is None:
                if (observation.frame == pending.first.frame + 1
                        and observation.rising == pending.missing
                        and pending.first.rising <= observation.active):
                    pending.next_pair_index = self.pair_index + 1
                    return
            elif not observation.rising:
                return
            else:
                verified = self._match(pending.next_pair_index, observation.rising, pending.candidates)
                pending.next_pair_index += 1
                if len(verified) == 1:
                    # Keep pre-split partial results until the exact suffix has
                    # corroborated a unique mapping. Never publish speculation.
                    self._pending_split = None
                    self.candidates = verified
                    split_event_no = self.pair_index + 1
                    self.pair_index = pending.next_pair_index
                    self.layout = _layout_text(verified[0])
                    logger.info("RANDOM同時押し分裂を補正 event=%s", split_event_no)
                    return
                if verified and pending.next_pair_index < len(self.normal_events):
                    pending.candidates = verified
                    return
            self._pending_split = None
            self.add(pending.first.rising)
            return

        if not observation.rising:
            return
        if (self.pair_index + 1 < len(self.normal_events)
                and len(observation.rising) + 1 == len(self.normal_events[self.pair_index]["event_lanes"])
                and len(observation.weak_onsets) == 1
                and observation.rising.isdisjoint(observation.weak_onsets)):
            combined = observation.rising | observation.weak_onsets
            candidates = self._match(self.pair_index, combined, self.candidates)
            if candidates:
                self._pending_split = _PendingSplit(observation, observation.weak_onsets, candidates)
                return
        self.add(observation.rising)

    def _match(self, pair_index, random_lanes, candidates):
        normal_lanes = self.normal_events[pair_index]["event_lanes"]
        return [
            permutation for permutation in candidates
            if {permutation[lane - 1] for lane in normal_lanes} == random_lanes
        ]

    def add(self, random_lanes):
        if self.failed or self.layout or self.pair_index >= len(self.normal_events):
            self.failed = self.layout is None
            if self.failed and self.failure_reason is None:
                self.failure_reason = "正規譜面データの末尾までに配置を確定できませんでした"
            return
        event_no = self.pair_index + 1
        normal_lanes = set(self.normal_events[self.pair_index]["event_lanes"])
        random_lanes = set(map(int, random_lanes))
        if len(normal_lanes) != len(random_lanes):
            self.candidates = []
            self.failure_reason = (
                f"イベント{event_no}: 正規{sorted(normal_lanes)} / RANDOM{sorted(random_lanes)}"
            )
        else:
            self.candidates = self._match(self.pair_index, random_lanes, self.candidates)
            if not self.candidates:
                self.failure_reason = (
                    f"イベント{event_no}: 正規{sorted(normal_lanes)} / RANDOM{sorted(random_lanes)}"
                )
        self.pair_index += 1
        if not self.candidates:
            self.failed = True
        elif len(self.candidates) == 1:
            self.layout = _layout_text(self.candidates[0])

    def get_partial_layout(self):
        """Project only facts shared by every surviving mapping, in display order.

        Digits identify original lanes; W/B identify only their key color, and
        ? means neither the lane nor its color is determined.
        """
        if not self.candidates:
            return None
        positions = [set() for _ in LANES]
        for permutation in self.candidates:
            for original, target in enumerate(permutation, 1):
                positions[target - 1].add(original)
        layout = []
        for originals in positions:
            if len(originals) == 1:
                layout.append(str(next(iter(originals))))
            elif all(lane % 2 for lane in originals):
                layout.append("W")
            elif all(lane % 2 == 0 for lane in originals):
                layout.append("B")
            else:
                layout.append("?")
        text = "".join(layout)
        return text if text != "???????" else None


class RandomLaneAnalysis:
    """Coordinates capture frames, chart persistence, and overlay state."""

    def __init__(self, enabled=False, db_path="random_lane.sqlite3",
                 detection_bands=None, template_folder="", state_callback=None):
        self._lock = threading.RLock()
        self.enabled = None
        self.db_path = Path(db_path)
        self.state_callback = state_callback
        self.detectors = {
            "1P": NoteDetector(DEFAULT_ROI_1P),
            "2P": NoteDetector(DEFAULT_ROI_2P),
        }
        self._next_sample = None
        self.mode = None
        self.side = None
        self.chart_key = None
        self.chart_meta = None
        self.recorder = None
        self.analyzer = None
        self.record_mirror = False
        self.result_layout = None
        self._play_context = None
        self._notification = None
        self._last_state = None
        self.capture_supported = True
        self.template_folder = None
        self.template_recognizer = None
        self.template_error = None
        self.set_template_folder(template_folder)
        self.set_detection_bands(detection_bands)
        self.set_enabled(enabled)

    @_synchronized
    def set_template_folder(self, folder):
        folder = str(folder or "").strip()
        self.template_folder = folder
        self.template_recognizer = None
        self.template_error = None
        self._reset_session(clear_result_layout=True)
        try:
            if not folder:
                raise ValueError("RANDOM配置認識のテンプレートフォルダを設定してください")
            self.template_recognizer = PlayStartRecognizer(folder)
        except (OSError, ValueError, cv2.error) as exc:
            self.template_error = f"RANDOM配置認識のテンプレートを利用できません: {exc}"
            logger.warning(self.template_error)
        if self.enabled:
            self._publish("unavailable" if self.template_error else "waiting",
                          message=self.template_error or "次のSPプレーを待っています")

    @_synchronized
    def set_detection_bands(self, bands=None):
        """Apply per-side bands for the next play, cancelling any active capture."""
        bands = bands or {}
        profiles = {}
        for side, roi in (("1P", DEFAULT_ROI_1P), ("2P", DEFAULT_ROI_2P)):
            top, bottom = map(int, bands.get(side, DEFAULT_BAND))
            if not (0 <= top < bottom <= 1080 - roi[1] and bottom - top <= 300):
                raise ValueError(f"Invalid {side} detection band: {(top, bottom)}")
            profiles[side] = (top, bottom)
        if all(self.detectors[side].band == band for side, band in profiles.items()):
            return
        for side, band in profiles.items():
            detector = self.detectors[side]
            x, y, width, _ = detector.roi
            detector.roi = (x, y, width, max(DEFAULT_ROI_1P[3], band[1]))
            detector.band = band
            detector.reset()
        self._reset_session(clear_result_layout=True)
        if self.enabled:
            self._publish("waiting" if self.capture_supported else "unavailable",
                          message="検出帯を変更しました。次のSPプレーから適用します")

    @_synchronized
    def set_enabled(self, enabled: bool):
        enabled = bool(enabled)
        if enabled == self.enabled:
            return
        self.enabled = enabled
        self._reset_session(clear_result_layout=True)
        if enabled:
            self._ensure_database()
            self._publish("unavailable" if self.template_error else "waiting",
                          message=self.template_error or "次のSPプレーを待っています")
        else:
            self._publish("disabled", message="RANDOM配置認識は無効です")

    @_synchronized
    def set_capture_supported(self, supported: bool, message=None):
        self.capture_supported = bool(supported)
        if self.enabled and not supported:
            if self.mode is not None:
                self._play_context = None
            self._reset_session()
            self._publish(
                "unavailable",
                message=message or "RANDOM配置認識用の映像入力を利用できません",
            )
        elif self.enabled and self._last_state and self._last_state.get("phase") == "unavailable":
            self._publish("unavailable" if self.template_error else "waiting",
                          message=self.template_error or message or "次のSPプレーを待っています")

    @_synchronized
    def start_play(self, *, title, style, difficulty, level, play_mode):
        self._first_event_start = perf.start()
        self._reset_session(clear_result_layout=True)
        self._play_context = None
        if not self.enabled:
            return
        if not self.capture_supported:
            self._publish("unavailable", message="RANDOM配置認識用の映像入力を利用できません")
            return
        if not title or style != "sp" or not difficulty or not play_mode:
            self._publish("unsupported", title=title, message="SPの曲名・譜面・プレイサイドを確認できません")
            return

        side = "1P" if play_mode.startswith("sp_1p") else "2P" if play_mode.startswith("sp_2p") else None
        if side is None:
            self._publish("unsupported", title=title, message="DPは現在対象外です")
            return
        if self.template_error or self.template_recognizer is None:
            self._publish("unavailable", message=self.template_error or "テンプレート未設定です")
            return

        self.side = side
        self.chart_key = self._chart_key(title, style, difficulty, side)
        self.chart_meta = {"title": title, "style": style, "difficulty": difficulty, "level": level}
        self._play_context = {
            "side": side,
            "chart_key": self.chart_key,
            "chart_meta": self.chart_meta.copy(),
            "option": "",
            "registered_key": None,
            "registered_events": None,
            "existing_events": None,
            "recording_identified": False,
            "analyzed_events": [],  # original observations, so a corrected chart can retry
        }
        self.detectors[side].reset()

        self.template_recognizer.reset()
        self.mode = "prepare"
        self._publish("preparing", title=title, chart=difficulty,
                      message="テンプレートでオプションとGET READYを確認中")

    def _start_arrangement(self, arrange):
        self.mode = None
        self.option_name = arrange
        if self._play_context is not None:
            self._play_context["option"] = arrange
        title = self.chart_meta["title"]
        difficulty = self.chart_meta["difficulty"]
        self.detectors[self.side].reset()
        logger.info("GET READY消失後にレーン解析開始: side=%s option=%s chart=%s",
                    self.side, arrange, self.chart_key)
        if arrange in ("REGULAR", "MIRROR"):
            self.result_layout = (
                REGULAR_LAYOUT if arrange == "REGULAR" else MIRROR_LAYOUT
            )
            existing_events = self._load_chart(self.chart_key)
            if self._play_context is not None:
                self._play_context["existing_events"] = existing_events
            self.mode = "record"
            self.recorder = NormalChartRecorder()
            self.record_mirror = arrange == "MIRROR"
            if existing_events:
                message = "登録済みの正規譜面データを確認中"
            else:
                message = (
                    "MIRROR譜面を正規配置へ変換して記録中"
                    if self.record_mirror
                    else "正規譜面データを記録中"
                )
            self._publish(
                "ready" if existing_events else "recording",
                title=title,
                chart=difficulty,
                layout=self.result_layout,
                message=message,
            )
        elif arrange in ("RANDOM", "R-RANDOM"):
            events = self._load_chart(self.chart_key)
            if not events:
                self._publish(
                    "needs_normal",
                    title=title,
                    chart=difficulty,
                    message="先にREGULARまたはMIRRORでこの譜面をプレーしてください",
                )
                return
            self.mode = "analyze"
            self.analyzer = RandomMappingAnalyzer(events)
            self._publish(
                "analyzing",
                title=title,
                chart=difficulty,
                message=f"{arrange}配置を解析中",
            )
        else:
            self._publish("unsupported", title=title, chart=difficulty, message=f"{arrange}は現在対象外です")

    @_synchronized
    def process_frame(self, image, generation=None, sequence=None):
        if generation is not None and self.mode is not None:
            if self._next_sample is not None and self._next_sample != (generation, sequence):
                self._abort_capture("映像が途切れたためこのプレーの配置認識を中止しました")
                return
            self._next_sample = (generation, sequence + 1)
        try:
            self._process_frame(image)
        except Exception:
            # A gap invalidates both split chords and the recorded chart prefix.
            self._abort_capture("解析エラーのためこのプレーの配置認識を中止しました")
            raise

    def _abort_capture(self, message):
        confirmed = self.mode == "observe" and self.analyzer and self.analyzer.layout
        self._reset_session(clear_result_layout=not confirmed)
        self._play_context = None
        self._publish("unavailable", message=message)

    def _process_frame(self, image):
        if not self.enabled or self.mode not in ("prepare", "record", "analyze", "observe") or self.side is None:
            return
        rgb = np.asarray(image)
        if rgb.ndim != 3 or rgb.shape[2] < 3:
            return
        if self.mode == "prepare":
            arrange = self.template_recognizer.observe(rgb[:, :, :3], self.side)
            if arrange is None:
                return
            self._start_arrangement(arrange)
            if self.mode not in ("record", "analyze"):
                return
        if self.mode == "record" and self.recorder.complete:
            return
        detector = self.detectors[self.side]
        event_no, lanes = detector.detect(rgb[:, :, :3])
        if lanes and perf.enabled:
            perf.count("lane.events")
            perf.finish("lane.first_event", self._first_event_start)
            self._first_event_start = 0
        if self.mode in ("analyze", "observe"):
            self._observation_frame += 1
            if lanes:
                observation = _LaneObservation(
                    self._observation_frame,
                    frozenset(lanes),
                    frozenset(i for i, active in enumerate(detector.last_lane_state, 1) if active),
                    detector.subthreshold_onsets,
                )
                if self._play_context is not None:
                    self._play_context["analyzed_events"].append(observation)
            else:
                if self.mode == "observe" or not self.analyzer.waiting_for_split_frame:
                    return
                observation = _LaneObservation(self._observation_frame, frozenset())
            if self.mode == "observe":
                return
        elif not lanes:
            return

        if self.mode == "record":
            if self.record_mirror:
                lanes = [8 - lane for lane in lanes]
            logger.info("正規譜面記録 event=%s lanes=%s", event_no, sorted(lanes))
            recording_complete = self.recorder.add(lanes)
        else:
            recording_complete = False

        if (self.mode == "record" and recording_complete
                and not self._play_context.get("recording_identified", False)):
            self._play_context["recording_identified"] = True
            if not self._play_context.get("existing_events"):
                self._publish(
                    "recording", **self.chart_meta,
                    layout=self.result_layout,
                    message=f"正規譜面データを取得中（{len(self.recorder.events)}イベント）",
                )
        elif self.mode == "analyze":
            pair_index = self.analyzer.pair_index
            normal_lanes = (
                self.analyzer.normal_events[pair_index]["event_lanes"]
                if pair_index < len(self.analyzer.normal_events)
                else []
            )
            candidates_before = len(self.analyzer.candidates)
            self.analyzer.add_observation(observation)
            if event_no is None and not self.analyzer.failed:
                return
            if event_no is not None:
                logger.info(
                    "RANDOM解析 event=%s normal=%s random=%s candidates=%d->%d",
                    event_no,
                    normal_lanes,
                    sorted(lanes),
                    candidates_before,
                    len(self.analyzer.candidates),
                )
            previous_layout = self.result_layout
            partial_layout = self.analyzer.get_partial_layout()
            if partial_layout:
                self.result_layout = partial_layout
            if self.analyzer.layout:
                self.result_layout = self.analyzer.layout
                self.mode = "observe"
                self._publish(
                    "confirmed", **self.chart_meta, layout=self.analyzer.layout,
                    message=f"RANDOM配置: {self.analyzer.layout}",
                )
            elif self.analyzer.failed:
                self.mode = "observe"
                reason = self.analyzer.failure_reason or "イベント列が一致しません"
                logger.warning("RANDOM配置を確定できませんでした: %s", reason)
                self._publish(
                    "failed",
                    **self.chart_meta,
                    layout=self.result_layout or "",
                    message=f"RANDOM配置を確定できませんでした（特定済みの部分は保持: {reason}）",
                )
            elif self.result_layout and self.result_layout != previous_layout:
                self._publish(
                    "partial", **self.chart_meta, layout=self.result_layout,
                    message="RANDOM配置の一部を特定しました",
                )

    @_synchronized
    def end_play(self):
        if not self.enabled:
            return
        try:
            self._finish_chart_recording()
        except Exception:
            logger.warning("正規譜面の保存に失敗", exc_info=True)
        finally:
            self._reset_session()
        if self.capture_supported:
            self._publish("waiting", message="プレー終了。次のSPプレーを待っています")

    def _finish_chart_recording(self):
        """Save only the uniquely identifying REGULAR/MIRROR event prefix."""
        if self.mode != "record" or self.recorder is None or self._play_context is None:
            return False
        events = self.recorder.events
        if not events or not self._play_context.get("recording_identified", False):
            logger.warning("正規譜面データは配置を一意に識別できないため保存しません")
            return False

        existing_events = self._play_context.get("existing_events") or []
        existing_required_events = _required_normal_events(existing_events)
        existing_is_minimal = existing_required_events == existing_events
        if (existing_events and existing_is_minimal
                and events == existing_required_events):
            logger.info(
                "登録済みの正規譜面データを維持: required=%d chart=%s",
                len(events), self.chart_key,
            )
            return False

        self._save_chart(self.chart_key, self.chart_meta, events)
        self._play_context["registered_key"] = self.chart_key
        self._play_context["registered_events"] = list(events)
        logger.info(
            "正規譜面データを%s: %dイベント chart=%s",
            "更新" if existing_events else "登録", len(events), self.chart_key,
        )
        self._publish(
            "registered", **self.chart_meta,
            layout=self.result_layout,
            message=f"正規譜面データを{'更新' if existing_events else '登録'}しました（{len(events)}イベント）",
        )
        return True

    @_synchronized
    def take_notification(self):
        notification = self._notification
        self._notification = None
        return notification

    @_synchronized
    def get_result_lane_layout(self):
        """現在のプレーの配置（W/B/?を含む部分配置も可）を保存用に返す。"""
        return self.result_layout

    @_synchronized
    def correct_result_chart(self, *, title, style, difficulty, level=None):
        """リザルト認識を正として、直前プレーの譜面との対応を補正する。"""
        context = self._play_context
        if context is None or not title or not style or not difficulty:
            return False

        corrected_meta = {
            "title": title,
            "style": style,
            "difficulty": difficulty,
            "level": level,
        }
        old_meta = context["chart_meta"]
        if all(old_meta.get(key) == corrected_meta.get(key)
               for key in ("title", "style", "difficulty")):
            return False

        old_key = context["chart_key"]
        corrected_key = self._chart_key(title, style, difficulty, context["side"])
        registered_key = context.get("registered_key")
        registered_events = context.get("registered_events")
        if registered_key and registered_events:
            self._reassign_chart(
                registered_key,
                corrected_key,
                corrected_meta,
                registered_events,
                old_meta=old_meta,
                old_events=context.get("existing_events"),
            )
            context["registered_key"] = corrected_key

        option = context.get("option")
        if option in ("REGULAR", "MIRROR"):
            self.result_layout = REGULAR_LAYOUT if option == "REGULAR" else MIRROR_LAYOUT
        elif option in ("RANDOM", "R-RANDOM"):
            self._reanalyze_corrected_chart(corrected_key, context.get("analyzed_events", []))

        context["chart_key"] = corrected_key
        context["chart_meta"] = corrected_meta
        logger.warning(
            "リザルト認識でレーン解析対象を補正: %s -> %s",
            old_key,
            corrected_key,
        )
        self._notification = f"リザルトの曲名を優先してレーン解析対象を補正しました: {title}"
        return True

    def _chart_key(self, title, style, difficulty, side):
        key = f"{title}\x1f{style}\x1f{difficulty}"
        # Keep existing charts at the default band. Other bands need their own
        # event sequences; returning to the default restores the original data.
        band = self.detectors[side].band
        if band != DEFAULT_BAND:
            key += f"\x1fband={band[0]}:{band[1]}"
        return key

    def _reanalyze_corrected_chart(self, chart_key, observed_events):
        normal_events = self._load_chart(chart_key)
        if not normal_events:
            self.result_layout = None
            return
        analyzer = RandomMappingAnalyzer(normal_events)
        partial_layout = None
        for observation in observed_events:
            analyzer.add_observation(observation)
            partial_layout = analyzer.get_partial_layout() or partial_layout
            if analyzer.layout or analyzer.failed:
                break
        self.result_layout = analyzer.layout or partial_layout

    def _reset_session(self, *, clear_result_layout=False):
        self._next_sample = None
        self.mode = None
        self.side = None
        self._observation_frame = 0
        self.option_name = ""
        self.chart_key = None
        self.chart_meta = None
        self.recorder = None
        self.analyzer = None
        self.record_mirror = False
        if clear_result_layout:
            self._play_context = None
            self.result_layout = None

    def _ensure_database(self):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS normal_charts (
                    chart_key TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    style TEXT NOT NULL,
                    difficulty TEXT NOT NULL,
                    level INTEGER,
                    note_events TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    data_version INTEGER NOT NULL DEFAULT 1
                )"""
            )
            columns = {
                row[1] for row in conn.execute("PRAGMA table_info(normal_charts)")
            }
            if "data_version" not in columns:
                conn.execute(
                    "ALTER TABLE normal_charts "
                    "ADD COLUMN data_version INTEGER NOT NULL DEFAULT 1"
                )

    def _load_chart(self, chart_key):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            row = conn.execute(
                "SELECT note_events FROM normal_charts "
                "WHERE chart_key=? AND data_version=?",
                (chart_key, CHART_DATA_VERSION),
            ).fetchone()
        return json.loads(row[0]) if row else None

    @_synchronized
    def has_registered_chart(self, title, style, difficulty):
        """Return whether any current-version REGULAR chart is registered."""
        if not title or not style or not difficulty or not self.db_path.exists():
            return False
        with closing(sqlite3.connect(self.db_path)) as conn:
            row = conn.execute(
                "SELECT 1 FROM normal_charts "
                "WHERE title=? AND style=? AND difficulty=? AND data_version=? LIMIT 1",
                (title, style, difficulty, CHART_DATA_VERSION),
            ).fetchone()
        return row is not None

    def _save_chart(self, chart_key, meta, events):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute(
                """INSERT INTO normal_charts
                   (chart_key,title,style,difficulty,level,note_events,created_at,data_version)
                   VALUES (?,?,?,?,?,?,?,?)
                   ON CONFLICT(chart_key) DO UPDATE SET
                       title=excluded.title,
                       style=excluded.style,
                       difficulty=excluded.difficulty,
                       level=excluded.level,
                       note_events=excluded.note_events,
                       created_at=excluded.created_at,
                       data_version=excluded.data_version""",
                (
                    chart_key, meta["title"], meta["style"], meta["difficulty"], meta["level"],
                    json.dumps(events, ensure_ascii=False), int(time.time()), CHART_DATA_VERSION,
                ),
            )
        logger.info("RANDOM配置認識用の正規譜面を登録: %s", chart_key)

    def _reassign_chart(self, old_key, new_key, meta, events, *, old_meta=None, old_events=None):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            destination_exists = old_key != new_key and conn.execute(
                "SELECT 1 FROM normal_charts WHERE chart_key=? AND data_version=?",
                (new_key, CHART_DATA_VERSION),
            ).fetchone() is not None
            if not destination_exists:
                conn.execute(
                    """INSERT INTO normal_charts
                       (chart_key,title,style,difficulty,level,note_events,created_at,data_version)
                       VALUES (?,?,?,?,?,?,?,?)
                       ON CONFLICT(chart_key) DO UPDATE SET
                           title=excluded.title,
                           style=excluded.style,
                           difficulty=excluded.difficulty,
                           level=excluded.level,
                           note_events=excluded.note_events,
                           created_at=excluded.created_at,
                           data_version=excluded.data_version""",
                    (
                        new_key, meta["title"], meta["style"], meta["difficulty"], meta["level"],
                        json.dumps(events, ensure_ascii=False), int(time.time()), CHART_DATA_VERSION,
                    ),
                )
            if old_key != new_key:
                if old_events and old_meta:
                    conn.execute(
                        """INSERT INTO normal_charts
                           (chart_key,title,style,difficulty,level,note_events,created_at,data_version)
                           VALUES (?,?,?,?,?,?,?,?)
                           ON CONFLICT(chart_key) DO UPDATE SET
                               title=excluded.title,
                               style=excluded.style,
                               difficulty=excluded.difficulty,
                               level=excluded.level,
                               note_events=excluded.note_events,
                               created_at=excluded.created_at,
                               data_version=excluded.data_version""",
                        (
                            old_key, old_meta["title"], old_meta["style"],
                            old_meta["difficulty"], old_meta.get("level"),
                            json.dumps(old_events, ensure_ascii=False), int(time.time()),
                            CHART_DATA_VERSION,
                        ),
                    )
                else:
                    conn.execute("DELETE FROM normal_charts WHERE chart_key=?", (old_key,))
        if destination_exists:
            logger.info("補正先の登録済み正規譜面を維持: %s -> %s", old_key, new_key)
        else:
            logger.info("RANDOM配置認識用の正規譜面を付け替え: %s -> %s", old_key, new_key)

    def _publish(self, phase, *, title=None, chart=None, style=None, difficulty=None,
                 level=None, layout="", message=""):
        payload = {
            "phase": phase,
            "option": self.option_name,
            "side": self.side,
            "title": title or "",
            "chart": chart or difficulty or "",
            "layout": layout,
            "message": message,
            "updated_at": int(time.time()),
        }
        self._last_state = payload
        self._notification = message
        if self.state_callback is not None:
            try:
                self.state_callback(payload.copy())
            except Exception:
                # Display delivery must not interrupt capture or chart analysis.
                logger.exception("RANDOM配置の配信に失敗しました")
