#!/usr/bin/env python3
"""SP☆11ノマゲ・ハード難易度表をsonginfo.infdcへ埋め込む。"""

import argparse
import re
import shutil
import sys
from html.parser import HTMLParser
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
    )
except ImportError:
    from update_katate_difficulty import (
        build_fuzzy_index,
        download_text_with_curl,
        download_text_with_urllib,
        find_chart_id,
        load_song_database_without_autosave,
    )

from src.classes import difficulty, play_style


TABLE_URLS = {
    "hard": "https://w.atwiki.jp/bemani2sp11/pages/21.html",
    "clear": "https://w.atwiki.jp/bemani2sp11/pages/22.html",
}
DEFAULT_TIMEOUT_SECONDS = 15
RANK_PATTERN = re.compile(
    r"^(未定|地力(?:S\+|S|A|B|C|D|E|F)|個人差(?:S\+|S|A|B|C|D|E|F)|超個人差)"
)
SUFFIX_DIFFICULTY = {
    "H": difficulty.hyper,
    "A": difficulty.another,
    "L": difficulty.leggendaria,
}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="SP☆11ノマゲ・ハード難易度をsonginfo.infdcへ登録する"
    )
    for gauge in ("clear", "hard"):
        parser.add_argument(f"--{gauge}-url", default=TABLE_URLS[gauge])
        parser.add_argument(f"--{gauge}-html", type=Path)
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--clear-missing", action="store_true")
    parser.add_argument("--show-unmatched", action="store_true")
    return parser.parse_args(argv)


def html_from_text(text):
    lowered = text.lower()
    if "just a moment" in lowered or "challenge-platform" in lowered:
        raise ValueError("download was blocked by the site's browser verification")
    if "難易度表" not in text:
        raise ValueError("downloaded HTML does not look like the SP☆11 difficulty table")
    return text


def read_html(input_html=None, url=None, timeout=DEFAULT_TIMEOUT_SECONDS):
    if input_html:
        print(f"reading SP☆11 HTML: {input_html}")
        return html_from_text(input_html.read_text(encoding="utf-8-sig"))

    errors = []
    try:
        print(f"downloading SP☆11 HTML: {url}")
        return html_from_text(download_text_with_urllib(url, timeout))
    except Exception as e:
        errors.append(f"urllib: {type(e).__name__}: {e}")
        print(f"SP☆11 download failed with urllib: {type(e).__name__}: {e}")

    curl_path = shutil.which("curl")
    if curl_path:
        try:
            print(f"downloading SP☆11 HTML with curl: {url}")
            return html_from_text(download_text_with_curl(curl_path, url, timeout))
        except Exception as e:
            errors.append(f"curl: {type(e).__name__}: {e}")

    raise RuntimeError("SP☆11 HTML download failed: " + "; ".join(errors))


def parse_chart_title(text):
    title = text.strip().replace("\u3000", " ")
    suffix = re.search(r"\(([HAL])\)$", title)
    if suffix:
        return title[: suffix.start()].strip(), SUFFIX_DIFFICULTY[suffix.group(1)]
    return title, difficulty.another


class _DifficultyTableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.current_rank = None
        self.heading_tag = None
        self.heading_parts = []
        self.table_depth = 0
        self.in_row = False
        self.cell_tag = None
        self.cell_parts = []
        self.row_cells = []
        self.rows = []

    def handle_starttag(self, tag, _attrs):
        if re.fullmatch(r"h[1-6]", tag):
            self.heading_tag = tag
            self.heading_parts = []
        elif tag == "table":
            self.table_depth += 1
        elif tag == "tr" and self.table_depth:
            self.in_row = True
            self.row_cells = []
        elif tag in ("th", "td") and self.in_row:
            self.cell_tag = tag
            self.cell_parts = []

    def handle_data(self, data):
        if self.heading_tag:
            self.heading_parts.append(data)
        if self.cell_tag:
            self.cell_parts.append(data)

    def handle_endtag(self, tag):
        if tag == self.heading_tag:
            heading = " ".join("".join(self.heading_parts).split())
            match = RANK_PATTERN.match(heading)
            self.current_rank = match.group(1) if match else None
            self.heading_tag = None
        elif tag == self.cell_tag:
            self.row_cells.append(" ".join("".join(self.cell_parts).split()))
            self.cell_tag = None
        elif tag == "tr" and self.in_row:
            if self.current_rank and len(self.row_cells) >= 2:
                self.rows.append((self.current_rank, self.row_cells))
            self.in_row = False
        elif tag == "table" and self.table_depth:
            self.table_depth -= 1


def parse_difficulty_html(text):
    """Wiki HTMLから{(title, SP, difficulty): rank}を作る。"""
    parser = _DifficultyTableParser()
    parser.feed(text)
    parsed = {}
    conflicts = []
    for rank, cells in parser.rows:
        title_text = cells[1]
        if not title_text or title_text == "曲名":
            continue
        title, chart_difficulty = parse_chart_title(title_text)
        key = (title, play_style.sp, chart_difficulty)
        old = parsed.get(key)
        if old is not None and old != rank:
            conflicts.append((key, old, rank))
            continue
        parsed[key] = rank
    if not parsed:
        raise ValueError("SP☆11 difficulty rows were not found in HTML")
    return parsed, conflicts


def update_song_database(sdb, tables, clear_missing=False):
    fuzzy_index = build_fuzzy_index(sdb)
    updated = []
    unmatched = []
    matched = {"clear": set(), "hard": set()}
    for gauge, table in tables.items():
        attr = f"sp11_{gauge}"
        for (title, _style, chart_difficulty), rank in sorted(
            table.items(), key=lambda item: (item[0][0], item[0][2].value)
        ):
            chart_id = find_chart_id(sdb, fuzzy_index, title, chart_difficulty)
            if chart_id is None:
                unmatched.append((gauge, title, chart_difficulty, rank))
                continue
            song = sdb.songs[chart_id]
            if song.play_style != play_style.sp or song.level != 11:
                unmatched.append((gauge, title, chart_difficulty, rank))
                continue
            matched[gauge].add(chart_id)
            old = getattr(song, attr, None)
            if old != rank:
                setattr(song, attr, rank)
                updated.append((song, attr, old, rank))

    cleared = []
    if clear_missing:
        for chart_id, song in sdb.songs.items():
            if song.play_style != play_style.sp or song.level != 11:
                continue
            for gauge in tables:
                attr = f"sp11_{gauge}"
                old = getattr(song, attr, None)
                if chart_id not in matched[gauge] and old is not None:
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
    conflicts = []
    for gauge in ("clear", "hard"):
        text = read_html(
            getattr(args, f"{gauge}_html"),
            getattr(args, f"{gauge}_url"),
            args.timeout,
        )
        tables[gauge], gauge_conflicts = parse_difficulty_html(text)
        conflicts.extend((gauge, *conflict) for conflict in gauge_conflicts)
        print(f"SP☆11 {gauge} parsed charts: {len(tables[gauge])}")

    sdb = load_song_database_without_autosave()
    updated, cleared, unmatched = update_song_database(
        sdb, tables, clear_missing=args.clear_missing
    )
    print(f"conflicts: {len(conflicts)}")
    print_changes("updated", updated)
    print_changes("cleared", cleared)
    print(f"unmatched: {len(unmatched)}")
    if args.show_unmatched:
        for gauge, title, chart_difficulty, rank in unmatched:
            print(f"  {gauge} {title} ({chart_difficulty.name}) {rank}")

    if args.dry_run:
        print("dry-run: songinfo.infdc was not saved")
        return 0
    sdb.save()
    print("saved songinfo.infdc")
    return 0


if __name__ == "__main__":
    sys.exit(main())
