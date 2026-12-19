"""公式サイトのプレーデータCSVを自己ベストとして取り込む。"""

from __future__ import annotations

from contextlib import nullcontext
import copy
import csv
import datetime
import io
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .classes import clear_lamp, detect_mode, difficulty, play_style
from .funcs import calc_chart_lookup_key
from .result import OneResult, PlayOption


DIFFICULTIES = {
    "BEGINNER": difficulty.beginner,
    "NORMAL": difficulty.normal,
    "HYPER": difficulty.hyper,
    "ANOTHER": difficulty.another,
    "LEGGENDARIA": difficulty.leggendaria,
}

OFFICIAL_LAMPS = {
    "NO PLAY": clear_lamp.noplay,
    "FAILED": clear_lamp.failed,
    "ASSIST CLEAR": clear_lamp.assist,
    "EASY CLEAR": clear_lamp.easy,
    "CLEAR": clear_lamp.clear,
    "HARD CLEAR": clear_lamp.hard,
    "EX HARD CLEAR": clear_lamp.exh,
    "FULLCOMBO CLEAR": clear_lamp.fc,
}

# songinfoはゲーム画面OCRで扱える表記、公式CSVは装飾文字を含む正式表記を使う。
# 記号除去だけでは同一にならない文字を含む曲のみ明示的に対応させる。
OFFICIAL_TITLE_ALIASES = {
    "ÆTHER": "ATHER",
    "焱影": "火影",
    "BLO§OM": "BLOSSOM",
    "Ignis†Iræ": "Ignis†Irae",
    "POLꞰAMAИIA": "POLKAMANIA",
    "RINИE": "RINNE",
    "uən": "uen",
}


@dataclass(frozen=True)
class OfficialCsvBest:
    title: str
    difficulty: difficulty
    score: int
    bp: int | None
    lamp: clear_lamp
    registered_at: int | None = None
    play_count: int | None = None


@dataclass
class OfficialCsvParseResult:
    bests: list[OfficialCsvBest] = field(default_factory=list)
    row_count: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass
class OfficialCsvImportPlan:
    results: list[OneResult] = field(default_factory=list)
    delete_indexes: set[int] = field(default_factory=set)
    corrected_charts: set[tuple] = field(default_factory=set)
    corrections: list["OfficialCsvCorrection"] = field(default_factory=list)
    unknown_charts: list[str] = field(default_factory=list)
    storage: object = None
    delete_targets: dict = field(default_factory=dict)


@dataclass(frozen=True)
class OfficialCsvCorrection:
    title: str
    style: play_style
    difficulty: difficulty
    saved_score: int
    saved_bp: int | None
    saved_lamp: clear_lamp
    official_score: int
    official_bp: int | None
    official_lamp: clear_lamp
    delete_count: int


@dataclass
class OfficialCsvImportResult:
    imported: int = 0
    skipped: int = 0
    deleted: int = 0
    corrected_charts: int = 0
    unknown_charts: int = 0


def _parse_int(value: str) -> int | None:
    value = (value or "").strip()
    if not value or value == "---":
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _parse_timestamp(value: str) -> int | None:
    value = (value or "").strip()
    if not value or value == "---":
        return None
    try:
        return int(datetime.datetime.fromisoformat(value.replace("/", "-")).timestamp())
    except ValueError:
        return None


def read_official_csv_file(path: str | Path) -> str:
    """ドロップされた公式CSVをBOMの有無にかかわらず読み込む。"""
    return Path(path).read_text(encoding="utf-8-sig")


def parse_official_csv(text: str) -> OfficialCsvParseResult:
    """貼り付けられた公式CSVを譜面単位の自己ベストへ変換する。"""
    parsed = OfficialCsvParseResult()
    csv_text = (text or "").lstrip("\ufeff")
    first_line = csv_text.splitlines()[0] if csv_text else ""
    delimiter = "\t" if "\t" in first_line else ","
    reader = csv.DictReader(io.StringIO(csv_text), delimiter=delimiter)
    headers = [header.strip() for header in (reader.fieldnames or []) if header]
    if "タイトル" not in headers or not any(
        f"{name} スコア" in headers for name in DIFFICULTIES
    ):
        parsed.errors.append("公式CSVのヘッダーを確認できませんでした。")
        return parsed

    for row_number, row in enumerate(reader, start=2):
        title = (row.get("タイトル") or "").strip()
        if not title:
            continue
        parsed.row_count += 1
        for name, diff in DIFFICULTIES.items():
            score_text = (row.get(f"{name} スコア") or "").strip()
            score = _parse_int(score_text)
            lamp_text = (row.get(f"{name} クリアタイプ") or "").strip()
            play_count_text = (row.get(f"{name} プレー回数") or "").strip()
            play_count = _parse_int(play_count_text)
            if play_count is not None and play_count < 0:
                parsed.errors.append(f"{row_number}行目 {title} {name}: プレー回数が不正です。")
                continue
            if (
                (score == 0 or (score is None and score_text in ("", "---")))
                and not play_count
            ):
                continue
            lamp = OFFICIAL_LAMPS.get(lamp_text)
            if score is None or score < 0 or lamp is None:
                parsed.errors.append(f"{row_number}行目 {title} {name}: 値を解釈できません。")
                continue
            parsed.bests.append(
                OfficialCsvBest(
                    title=title,
                    difficulty=diff,
                    score=score,
                    bp=_parse_int(row.get(f"{name} ミスカウント")),
                    lamp=lamp,
                    registered_at=_parse_timestamp(row.get(f"{name} 最終プレー日時")),
                    play_count=play_count,
                )
            )
    return parsed


def result_exceeds_official(result: OneResult, official: OfficialCsvBest) -> bool:
    """保存済みログのいずれかのベスト値が公式値を超えるか返す。"""
    if result.score is not None and result.score > official.score:
        return True
    bp_counts_as_best = not result.judge or not result.dead
    if (
        bp_counts_as_best
        and official.bp is not None
        and result.bp is not None
        and result.bp < official.bp
    ):
        return True
    return bool(result.lamp and result.lamp.value > official.lamp.value)


class OfficialCsvImporter:
    """CSVの曲名解決、補正対象抽出、ResultDatabaseへの反映を担当する。"""

    def __init__(self, result_database):
        self.result_database = result_database
        self._official_title_lookup = None

    @staticmethod
    def _normalize_official_title(title: str) -> str:
        normalized = unicodedata.normalize("NFKD", title or "").casefold()
        return "".join(
            char
            for char in normalized
            if char.isalnum() and not unicodedata.combining(char)
        )

    def _build_official_title_lookup(self):
        lookup = {}
        songs = getattr(self.result_database.song_database, "songs", {})
        for song in songs.values():
            key = (
                self._normalize_official_title(song.title),
                song.play_style,
                song.difficulty,
            )
            if key in lookup:
                # 記号を除くと同名になる曲は誤登録を避けるため解決不能にする。
                lookup[key] = None
            else:
                lookup[key] = song
        self._official_title_lookup = lookup

    def _search_song(self, title: str, style: play_style, diff: difficulty):
        aliased_title = OFFICIAL_TITLE_ALIASES.get(title, title)
        song = self.result_database.song_database.search(
            title=aliased_title, play_style=style, difficulty=diff
        )
        if song is not None:
            return song
        if self._official_title_lookup is None:
            self._build_official_title_lookup()
        return self._official_title_lookup.get(
            (self._normalize_official_title(aliased_title), style, diff)
        )

    @staticmethod
    def _is_regular_best_result(result: OneResult) -> bool:
        option = result.option or PlayOption()
        return (
            result.detect_mode != detect_mode.play
            and result.playspeed in (None, 1.0)
            and not option.battle
            and not option.allscratch
            and not option.regularspeed
            and not option.special
        )

    def build_plan(
        self, bests: list[OfficialCsvBest], style: play_style
    ) -> OfficialCsvImportPlan:
        db = self.result_database
        with getattr(db, "_database_lock", nullcontext()):
            plan = OfficialCsvImportPlan(storage=getattr(db, "database", None))
            snapshot = list(db.results)
        saved_by_chart = {}
        for index, saved in enumerate(snapshot):
            if not self._is_regular_best_result(saved):
                continue
            key = calc_chart_lookup_key(
                saved.title, saved.play_style, saved.difficulty, battle=False
            )
            saved_by_chart.setdefault(key, []).append((index, copy.copy(saved)))

        for best in bests:
            song = self._search_song(best.title, style, best.difficulty)
            if song is None:
                plan.unknown_charts.append(
                    f"{best.title} ({style.name.upper()}{best.difficulty.name[0].upper()})"
                )
                continue

            result = OneResult(
                title=song.title,
                play_style=style,
                difficulty=best.difficulty,
                lamp=best.lamp,
                timestamp=0,
                playspeed=None,
                option=PlayOption(),
                detect_mode=detect_mode.select,
                score=best.score,
                bp=best.bp,
                pre_score=None,
                # 公式CSVは現在の自己ベストそのものなので、既存値との更新判定で
                # 欠損BPに阻まれないよう、初回データと同じ扱いで登録する。
                pre_lamp=clear_lamp.noplay,
                pre_bp=None,
                notes=song.notes,
                registered_at=best.registered_at,
                official_play_count=best.play_count,
            )
            plan.results.append(result)

            chart_key = (song.title, style, best.difficulty)
            lookup_key = calc_chart_lookup_key(
                song.title, style, best.difficulty, battle=False
            )
            chart_results = saved_by_chart.get(lookup_key, [])
            delete_count = 0
            for index, saved in chart_results:
                if result_exceeds_official(saved, best):
                    plan.delete_indexes.add(index)
                    if plan.storage is not None:
                        plan.delete_targets[getattr(saved, "id", None)] = self._expected(saved)
                    plan.corrected_charts.add(chart_key)
                    delete_count += 1
            if delete_count:
                saved_results = [saved for _, saved in chart_results]
                scores = [saved.score for saved in saved_results if saved.score is not None]
                bps = [
                    saved.bp
                    for saved in saved_results
                    if saved.bp is not None and (not saved.judge or not saved.dead)
                ]
                lamps = [saved.lamp for saved in saved_results if saved.lamp is not None]
                plan.corrections.append(
                    OfficialCsvCorrection(
                        title=song.title,
                        style=style,
                        difficulty=best.difficulty,
                        saved_score=max(scores) if scores else 0,
                        saved_bp=min(bps) if bps else None,
                        saved_lamp=max(lamps, key=lambda lamp: lamp.value)
                        if lamps
                        else clear_lamp.noplay,
                        official_score=best.score,
                        official_bp=best.bp,
                        official_lamp=best.lamp,
                        delete_count=delete_count,
                    )
                )
        return plan

    @staticmethod
    def _expected(row):
        # Only fields involved in best selection, correction or metadata changes.
        return (row.title, row.play_style, row.difficulty, row.detect_mode, row.timestamp,
                row.score, row.bp, row.lamp, row.dead, bool(row.judge),
                row.registered_at, row.official_play_count)

    @staticmethod
    def _key(row):
        return calc_chart_lookup_key(row.title, row.play_style, row.difficulty, battle=False)

    def apply(self, plan: OfficialCsvImportPlan, progress_callback=None) -> OfficialCsvImportResult:
        db = self.result_database
        storage = db.database
        official = {self._key(r): r for r in plan.results}
        if plan.storage is not None and plan.storage is not storage:
            raise RuntimeError("アカウントが変更されました。CSVを再確認してください")

        # Recompute after a concurrent score edit, without repeating user callbacks.
        # PLAY appends and image changes never require another pass.
        for attempt in range(3):
            with db._database_lock:
                if storage is not db.database:
                    raise RuntimeError("アカウントが変更されました")
                revision = db._best_revision
                snapshot = list(db.results)
            rows = []
            expected = {}
            targets = {}
            for live in snapshot:
                if not self._is_regular_best_result(live):
                    continue
                key = self._key(live)
                if key not in official:
                    continue
                row = copy.copy(live)
                if getattr(row, "id", None) is None:
                    raise RuntimeError("未保存のスコアがあります。保存後に再確認してください")
                expected[row.id] = self._expected(row)
                if plan.storage is not None and result_exceeds_official(row, official[key]):
                    targets[row.id] = expected[row.id]
                else:
                    rows.append(row)
            if targets != plan.delete_targets or len(targets) != len(plan.delete_indexes):
                raise RuntimeError("補正対象が変更されました。CSVを再確認してください")

            base = rows.copy()
            summary = self._prepare(plan, rows, None if attempt else progress_callback)
            changes = {new.id: new for old, new in zip(base, rows) if old is not new}
            with db._database_lock:
                if storage is not db.database:
                    raise RuntimeError("アカウントが変更されました")
                if revision != db._best_revision:
                    continue
                current = {r.id: self._expected(r) for r in db.results
                           if getattr(r, "id", None) in expected and self._is_regular_best_result(r)}
                if current != expected:
                    continue
                db.commit_csv(targets, changes, rows[len(base):])
                return summary
        raise RuntimeError("スコアが変更されました。CSVを再確認してください")

    def _prepare(self, plan, rows, progress_callback):
        imported = skipped = 0
        total = len(plan.results)
        current_bests = {}
        dated_select_bests = set()
        undated_select_bests = {}
        chart_result_indexes = {}
        official_play_counts = {}
        for saved_index, saved in enumerate(rows):
            if not self._is_regular_best_result(saved):
                continue
            key = calc_chart_lookup_key(
                saved.title, saved.play_style, saved.difficulty, battle=False
            )
            exact_key = (key, saved.score, saved.bp, saved.lamp)
            chart_result_indexes.setdefault(key, []).append(saved_index)
            saved_official_count = getattr(saved, "official_play_count", None)
            if saved_official_count is not None:
                official_play_counts[key] = max(
                    official_play_counts.get(key, 0), saved_official_count
                )
            if saved.detect_mode == detect_mode.select:
                if getattr(saved, "registered_at", None) is not None:
                    dated_select_bests.add(exact_key)
                else:
                    undated_select_bests.setdefault(exact_key, []).append(saved_index)
            score, bp, lamp = current_bests.get(key, (None, None, None))
            if isinstance(saved.score, int):
                score = saved.score if score is None else max(score, saved.score)
            if saved.bp is not None and (not saved.judge or not saved.dead):
                bp = saved.bp if bp is None else min(bp, saved.bp)
            if saved.lamp is not None and (
                lamp is None or saved.lamp.value > lamp.value
            ):
                lamp = saved.lamp
            current_bests[key] = (score, bp, lamp)

        for current, result in enumerate(plan.results, start=1):
            key = calc_chart_lookup_key(
                result.title,
                result.play_style,
                result.difficulty,
                battle=False,
            )
            current_score, current_bp, current_lamp = current_bests.get(
                key, (None, None, None)
            )
            is_update = current_score is None
            if current_score is not None and result.score > current_score:
                is_update = True
            if current_lamp is None or result.lamp.value > current_lamp.value:
                is_update = True
            if result.bp is not None and (current_bp is None or result.bp < current_bp):
                is_update = True
            exact_key = (key, result.score, result.bp, result.lamp)
            can_fill_registered_at = (
                not is_update
                and result.registered_at is not None
                and exact_key not in dated_select_bests
                and bool(undated_select_bests.get(exact_key))
            )
            play_count_changed = (
                result.official_play_count is not None
                and official_play_counts.get(key) != result.official_play_count
            )
            metadata_updated = False
            metadata_index = None
            if not is_update and can_fill_registered_at:
                metadata_index = max(
                    undated_select_bests[exact_key],
                    key=lambda index: rows[index].timestamp,
                )
                updated = copy.copy(rows[metadata_index])
                updated.registered_at = result.registered_at
                rows[metadata_index] = updated
                dated_select_bests.add(exact_key)
                metadata_updated = True

            if play_count_changed:
                # 公式回数は最新CSVの値を正とする。古い値が残っている場合は
                # 作業用コピーだけを差し替え、確定時に変更列を反映する。
                for saved_index in chart_result_indexes.get(key, []):
                    if getattr(
                        rows[saved_index],
                        "official_play_count",
                        None,
                    ) is None:
                        continue
                    updated = copy.copy(rows[saved_index])
                    updated.official_play_count = None
                    rows[saved_index] = updated
                official_play_counts[key] = result.official_play_count
                if not is_update and chart_result_indexes.get(key):
                    if metadata_index is None:
                        metadata_index = chart_result_indexes[key][-1]
                    updated = copy.copy(rows[metadata_index])
                    updated.official_play_count = result.official_play_count
                    # 自己ベストに変化がなくても、回数と一緒に最終プレー日時を反映する。
                    if result.registered_at is not None:
                        updated.registered_at = result.registered_at
                    rows[metadata_index] = updated
                    metadata_updated = True

            if not is_update and metadata_updated:
                imported += 1
            elif not is_update:
                skipped += 1
            else:
                # The local best already accounts for corrections and earlier CSV rows.
                result = copy.copy(result)
                rows.append(result)
                new_index = len(rows) - 1
                chart_result_indexes.setdefault(key, []).append(new_index)
                if result.registered_at is not None:
                    dated_select_bests.add(exact_key)
                else:
                    undated_select_bests.setdefault(exact_key, []).append(new_index)
                imported += 1
                new_score = (
                    result.score
                    if current_score is None
                    else max(current_score, result.score)
                )
                new_bp = current_bp
                if result.bp is not None:
                    new_bp = (
                        result.bp
                        if current_bp is None
                        else min(current_bp, result.bp)
                    )
                new_lamp = current_lamp
                if current_lamp is None or result.lamp.value > current_lamp.value:
                    new_lamp = result.lamp
                current_bests[key] = (new_score, new_bp, new_lamp)
            if progress_callback:
                progress_callback(current, total)
        return OfficialCsvImportResult(
            imported=imported,
            skipped=skipped,
            deleted=len(plan.delete_indexes),
            corrected_charts=len(plan.corrected_charts),
            unknown_charts=len(plan.unknown_charts),
        )
