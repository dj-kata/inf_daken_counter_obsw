#!/usr/bin/env python3
"""SP☆9/☆10ノマゲ以下クリア難易度表をsonginfo.infdcへ埋め込む。"""

import argparse
import csv
import io
import re
import shutil
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

try:
    from .update_katate_difficulty import (
        build_fuzzy_index,
        download_text_with_curl,
        download_text_with_urllib,
        find_chart_id,
        load_song_database_without_autosave,
        normalize_for_fuzzy_match,
    )
except ImportError:
    from update_katate_difficulty import (
        build_fuzzy_index,
        download_text_with_curl,
        download_text_with_urllib,
        find_chart_id,
        load_song_database_without_autosave,
        normalize_for_fuzzy_match,
    )

from src.classes import difficulty, play_style


SPREADSHEET_ID = "11ugU51yM8iu-8-62JO0exOwozz4HKIf8g4BIAuHEq0g"
SHEET_GIDS = {9: "0", 10: "833526042"}
CSV_URLS = {
    level: (
        f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}/export"
        f"?format=csv&gid={gid}"
    )
    for level, gid in SHEET_GIDS.items()
}
DEFAULT_TIMEOUT_SECONDS = 8
RANKS = {"A+", "A", "B+", "B", "C", "D", "E", "F", "F-", "超個人差"}
SUFFIX_DIFFICULTY = {
    "H": difficulty.hyper,
    "A": difficulty.another,
    "L": difficulty.leggendaria,
}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="SP☆9/☆10ノマゲ以下クリア難易度をsonginfo.infdcへ登録する"
    )
    for level in (9, 10):
        parser.add_argument(f"--level{level}-url", default=CSV_URLS[level])
        parser.add_argument(f"--level{level}-csv", type=Path)
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--clear-missing", action="store_true")
    parser.add_argument("--show-unmatched", action="store_true")
    return parser.parse_args(argv)


def csv_rows_from_text(text, level):
    if text.lstrip().startswith("<"):
        raise ValueError("downloaded content looks like HTML, not CSV")
    rows = list(csv.reader(io.StringIO(text)))
    marker = f"☆{level}ノマゲ"
    if not rows or not any(marker in cell for row in rows[:5] for cell in row):
        raise ValueError(f"downloaded CSV does not look like the SP☆{level} sheet")
    return rows


def read_csv_rows(level, input_csv=None, url=None, timeout=DEFAULT_TIMEOUT_SECONDS):
    if input_csv:
        print(f"reading SP☆{level} CSV: {input_csv}")
        with input_csv.open(encoding="utf-8-sig", newline="") as f:
            return csv_rows_from_text(f.read(), level)

    url = url or CSV_URLS[level]
    errors = []
    try:
        print(f"downloading SP☆{level} CSV: {url}")
        return csv_rows_from_text(download_text_with_urllib(url, timeout), level)
    except Exception as e:
        errors.append(f"urllib: {type(e).__name__}: {e}")
        print(f"SP☆{level} download failed with urllib: {type(e).__name__}: {e}")

    curl_path = shutil.which("curl")
    if curl_path:
        try:
            print(f"downloading SP☆{level} CSV with curl: {url}")
            return csv_rows_from_text(
                download_text_with_curl(curl_path, url, timeout), level
            )
        except Exception as e:
            errors.append(f"curl: {type(e).__name__}: {e}")

    raise RuntimeError(f"SP☆{level} CSV download failed: " + "; ".join(errors))


def parse_chart_title(text):
    title = text.strip().replace("\u3000", " ")
    title = re.sub(r"\s*※\s*$", "", title).strip()
    suffix = re.search(r"\s*\[([HAL])\]\s*$", title)
    if suffix:
        return title[: suffix.start()].strip(), SUFFIX_DIFFICULTY[suffix.group(1)]
    # 無印はANOTHER固定ではない。表の対象レベルとsongdbから譜面種別を推定する。
    return title, None


def parse_difficulty_rows(rows, level):
    """CSVから{(title, SP, difficulty): rank}を作る。"""
    header_index = None
    columns = {}
    for index, row in enumerate(rows):
        found = {col: cell.strip() for col, cell in enumerate(row) if cell.strip() in RANKS}
        if len(found) >= 8:
            header_index = index
            columns = found
            break
    if header_index is None:
        raise ValueError(f"SP☆{level} difficulty rank header was not found")

    parsed = {}
    conflicts = []
    for row in rows[header_index + 1 :]:
        for col, rank in columns.items():
            if col >= len(row) or not row[col].strip():
                continue
            title, diff = parse_chart_title(row[col])
            if not title:
                continue
            key = (title, play_style.sp, diff)
            old = parsed.get(key)
            if old is not None and old != rank:
                conflicts.append((key, old, rank))
                continue
            parsed[key] = rank
    return parsed, conflicts


def update_song_database(sdb, tables, clear_missing=False):
    fuzzy_index = build_fuzzy_index(sdb)
    level_index = {}
    for chart_id, song in sdb.songs.items():
        if song.play_style != play_style.sp or song.level not in tables:
            continue
        key = (normalize_for_fuzzy_match(song.title), song.level)
        level_index.setdefault(key, []).append(chart_id)
    updated = []
    unmatched = []
    matched = {9: set(), 10: set()}
    for level, table in tables.items():
        attr = f"sp{level}_clear"
        for (title, _style, diff), rank in sorted(
            table.items(),
            key=lambda item: (item[0][0], item[0][2].value if item[0][2] else -1),
        ):
            if diff is None:
                candidates = level_index.get((normalize_for_fuzzy_match(title), level), [])
                chart_id = candidates[0] if len(candidates) == 1 else None
            else:
                chart_id = find_chart_id(sdb, fuzzy_index, title, diff)
            if chart_id is None:
                unmatched.append((level, title, diff, rank))
                continue
            song = sdb.songs[chart_id]
            if song.play_style != play_style.sp or song.level != level:
                unmatched.append((level, title, diff, rank))
                continue
            matched[level].add(chart_id)
            old = getattr(song, attr, None)
            if old != rank:
                setattr(song, attr, rank)
                updated.append((song, attr, old, rank))

    cleared = []
    if clear_missing:
        for chart_id, song in sdb.songs.items():
            if song.play_style != play_style.sp or song.level not in tables:
                continue
            attr = f"sp{song.level}_clear"
            old = getattr(song, attr, None)
            if chart_id not in matched[song.level] and old is not None:
                setattr(song, attr, None)
                cleared.append((song, attr, old, None))
    return updated, cleared, unmatched


def print_changes(label, changes, limit=40):
    print(f"{label}: {len(changes)}")
    for song, attr, old, new in changes[:limit]:
        print(f"  {song.title} ({song.difficulty.name}) {attr}: {old} -> {new}")
    if len(changes) > limit:
        print(f"  ... and {len(changes) - limit} more")


def main(argv=None):
    args = parse_args(argv)
    tables = {}
    all_conflicts = []
    for level in (9, 10):
        rows = read_csv_rows(
            level,
            getattr(args, f"level{level}_csv"),
            getattr(args, f"level{level}_url"),
            args.timeout,
        )
        tables[level], conflicts = parse_difficulty_rows(rows, level)
        all_conflicts.extend((level, *conflict) for conflict in conflicts)
        print(f"SP☆{level} parsed charts: {len(tables[level])}")

    sdb = load_song_database_without_autosave()
    updated, cleared, unmatched = update_song_database(
        sdb, tables, clear_missing=args.clear_missing
    )
    print(f"conflicts: {len(all_conflicts)}")
    print_changes("updated", updated)
    print_changes("cleared", cleared)
    print(f"unmatched: {len(unmatched)}")
    if args.show_unmatched:
        for level, title, diff, rank in unmatched:
            diff_name = diff.name if diff is not None else "level-inferred"
            print(f"  ☆{level} {title} ({diff_name}) {rank}")

    if args.dry_run:
        print("dry-run: songinfo.infdc was not saved")
        return 0
    sdb.save()
    print("saved songinfo.infdc")
    return 0


if __name__ == "__main__":
    sys.exit(main())
