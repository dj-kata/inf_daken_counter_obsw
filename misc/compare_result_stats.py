"""Compare the checked-out statistics writer with the pinned pre-E3b writer."""
from __future__ import annotations

import argparse
import ast
from contextlib import ExitStack, chdir, contextmanager
from dataclasses import dataclass
from itertools import product
from importlib.metadata import distribution
import json
import logging
from math import ceil
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from types import ModuleType
from unittest.mock import patch


BASELINE = "3315dd21590a0289d879b4abc44fef5ab3277814"
CORE_URL = ("https://github.com/dj-kata/stream_helper_core/archive/"
            "1d0a67dbd5f4d76e40e65eca39fc66528a8fefa6.tar.gz")
WRITER = "src/result_stats_writer.py"
HELPERS = ("load_font", "truncate_text", "draw_rounded_rectangle", "draw_text_with_glow")


def read_at(app, revision, path):
    return subprocess.check_output(
        ["git", "-C", str(app), "show", f"{revision}:{path}"], text=True, encoding="utf-8"
    )


def writer_at(app, revision, name):
    module = ModuleType(name)
    exec(compile(read_at(app, revision, WRITER), f"{revision}:{WRITER}:{name}", "exec"), vars(module))
    return module.ResultStatsWriter


def construct(cls, font_mode, font_path):
    if font_mode == "system":
        return cls()

    from os import path
    from PIL import ImageFont

    # Override only the font environment, never the writer or its helpers.
    exists, truetype = path.exists, ImageFont.truetype

    def is_windows_font(filename):
        return isinstance(filename, str) and filename.startswith("C:/Windows/Fonts/")

    def font_exists(filename):
        return font_path is not None if is_windows_font(filename) else exists(filename)

    def load(filename, *args, **kwargs):
        return truetype(str(font_path) if is_windows_font(filename) else filename, *args, **kwargs)

    with patch.object(path, "exists", font_exists), patch.object(ImageFont, "truetype", load):
        writer = cls()
    if font_path and any(getattr(font, "path", None) != str(font_path)
                         for name, font in vars(writer).items() if name.endswith("_font")):
        raise SystemExit(f"Explicit font did not load: {font_path}")
    return writer


def fonts(writer):
    return {
        name: (
            font.getname() if hasattr(font, "getname") else type(font).__name__,
            getattr(font, "path", None) if isinstance(getattr(font, "path", None), str) else "Pillow default",
            getattr(font, "size", None),
        )
        for name, font in vars(writer).items() if name.endswith("_font")
    }


def check_image(before, after, label):
    if (before.mode, before.size) != (after.mode, after.size):
        raise SystemExit(f"IMAGE FORMAT MISMATCH: {label} ({before.mode}/{before.size} vs {after.mode}/{after.size})")
    if before.tobytes() != after.tobytes():
        raise SystemExit(f"PIXEL MISMATCH: {label} ({before.mode}/{before.size})")


def summary(samples):
    return [median(samples), sorted(samples)[ceil(len(samples) * .95) - 1]]


def timed(draw, output, pairs, repeats):
    samples = [[], []]
    slower = 0
    for trial in range(pairs):
        group = [[], []]
        for repeat in range(repeats):
            order = (0, 1) if (trial + repeat) % 2 == 0 else (1, 0)
            for side in order:
                started = perf_counter_ns()
                image = draw[side]()
                if output:
                    image.save(output[side], format="PNG")
                group[side].append((perf_counter_ns() - started) / 1e6)
        slower += median(group[1]) > median(group[0])
        for pooled, batch in zip(samples, group):
            pooled.extend(batch)
    return summary(samples[0]), summary(samples[1]), slower, len(samples[0])


@contextmanager
def comparison_workspace():
    # App imports can open log files relative to this directory. Close them
    # before removing it, including when a comparison exits on a mismatch.
    with TemporaryDirectory(prefix="result-draw-") as temp, chdir(temp), ExitStack() as stack:
        stack.callback(logging.shutdown)
        yield temp


def main():
    import PIL
    from PIL import Image

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save-images", type=Path, help="Save representative SP/DP pairs in a new directory")
    parser.add_argument("--font", type=Path, help="Use same explicit TTF/TTC for the primary font mode instead of Windows lookup")
    parser.add_argument("--pairs", type=int, default=10)
    parser.add_argument("--repeats", type=int, default=6)
    args = parser.parse_args()
    if args.pairs < 2 or args.repeats < 1:
        parser.error("use at least 2 pairs and 1 repeat")
    app = Path(__file__).resolve().parents[1]
    font_path = args.font.resolve() if args.font else None
    if font_path and not font_path.is_file():
        parser.error(f"font file does not exist: {font_path}")
    save_images = args.save_images.resolve() if args.save_images else None
    try:
        revision = subprocess.check_output(
            ["git", "-C", str(app), "rev-parse", "--verify", f"{BASELINE}^{{commit}}"],
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
    except subprocess.CalledProcessError:
        parser.error(f"baseline {BASELINE} missing; run git fetch origin {BASELINE} and retry "
                     "(no checkout needed)")
    checkout = subprocess.check_output(["git", "-C", str(app), "rev-parse", "HEAD"], text=True).strip()
    sys.path.insert(0, str(app))
    print(f"OS={platform.platform()} Python={platform.python_version()} Pillow={PIL.__version__}")
    print(f"baseline={revision}:{WRITER} candidate_HEAD={checkout}")
    print(f"pairs={args.pairs} repeats_per_side={args.repeats}; PNG save includes file close but not fsync")
    print("median/p95 pool individual samples across groups; p95 uses nearest rank")

    with comparison_workspace() as temp:
        baseline = writer_at(app, revision, "_old_result_stats")
        from src import result_stats_writer
        from stream_helper_core import image_draw

        candidate = result_stats_writer.ResultStatsWriter
        writer_path = Path(result_stats_writer.__file__).resolve()
        helper_path = Path(image_draw.__file__).resolve()
        site_packages = Path(sysconfig.get_path("purelib")).resolve()
        dist = distribution("stream-helper-core")
        origin = json.loads(dist.read_text("direct_url.json") or "{}")
        if (writer_path != app / WRITER or not helper_path.is_relative_to(site_packages)
                or helper_path != Path(dist.locate_file("stream_helper_core/image_draw.py")).resolve()
                or origin.get("url") != CORE_URL):
            raise SystemExit(f"UNEXPECTED IMPORT: writer={writer_path}; core={helper_path}; origin={origin}")
        print(f"candidate={writer_path} core={helper_path} version={dist.version} origin={origin}")
        for name in HELPERS:
            old = getattr(baseline, "_" + name)
            new = getattr(image_draw, name)
            if old is new or getattr(candidate, "_" + name) is not new:
                raise SystemExit(f"WRONG HELPER: {name}; expected original baseline and installed core candidate")

        # Read just the pinned fixture declarations: the preview module also
        # imports the OCR stack and external result packages, neither is needed.
        from src.classes import average_release, clear_lamp, difficulty, play_style

        scope = dict(dataclass=dataclass, average_release=average_release,
                     clear_lamp=clear_lamp, difficulty=difficulty, play_style=play_style)
        for filename, names in (
            ("src/result.py", {"BpiArenaAverage"}),
            ("misc/preview_result_stats.py", {"PreviewSongInfo", "build_sample"}),
        ):
            tree = ast.parse(read_at(app, revision, filename), filename=filename)
            declarations = [node for node in tree.body if getattr(node, "name", None) in names]
            if {node.name for node in declarations} != names:
                raise SystemExit(f"sample declarations missing: {filename}: {names}")
            exec(compile(ast.Module(body=declarations, type_ignores=[]), filename, "exec"), scope)
        samples = {style: scope["build_sample"](style) for style in ("sp", "dp")}
        base_image = Image.new("RGB", (1920, 1080), (38, 57, 73))
        primary = "explicit" if font_path else "system"
        output = tuple(Path(temp) / f"{side}.png" for side in ("old", "new"))
        initialized = {}
        for mode in (primary, "default"):
            writers = []
            init_ms = []
            for cls in (baseline, candidate):
                started = perf_counter_ns()
                # When forcing default regardless of Windows fonts, omit the override path.
                writer = construct(cls, mode, font_path if mode == primary else None)
                init_ms.append((perf_counter_ns() - started) / 1e6)
                writers.append(writer)
            initialized[mode] = writers
            selected = [fonts(writer) for writer in writers]
            if selected[0] != selected[1]:
                raise SystemExit(f"FONT MISMATCH: {mode} {selected}")
            print(f"font_mode={mode} loaded={selected[0]} init_ms={init_ms[0]:.3f}/{init_ms[1]:.3f}")
            if mode == primary and any(details[1] == "Pillow default" for details in selected[0].values()):
                print("Primary mode fell back to Pillow default for at least one font; "
                      "system font parity is unverified for those fonts.")

        checks = 0
        for mode, style, title, position in product(
            initialized, samples, ("normal", "long", "empty"), ("top", (600, 405))
        ):
            keys = samples[style] | {"position": position}
            if title == "long":
                keys["title"] = "A very long 日英混在タイトル / " * 10
            elif title == "empty":
                keys["title"] = ""
            images = tuple(writer.write_statistics(base_image, **keys) for writer in initialized[mode])
            label = f"{mode}/{style}/{title}/{position}"
            check_image(*images, label)
            for image, path in zip(images, output):
                image.save(path, format="PNG")
            with Image.open(output[0]) as before, Image.open(output[1]) as after:
                check_image(before, after, label + "/decoded PNG")
            checks += 1
        print(f"{checks} input cases match (size, mode, all raw and decoded PNG pixels)")

        if save_images:
            save_images.mkdir(parents=True, exist_ok=False)
            for style, keys in samples.items():
                for side, writer in zip(("old", "new"), initialized[primary]):
                    writer.write_statistics(base_image, **keys).save(
                        save_images / f"{style}-{side}.png", format="PNG"
                    )
            print(f"Comparison PNGs: {save_images}")

        # Preset primary fonts; constructors and warmup are excluded from steady-state timings.
        for style, save in product(samples, (False, True)):
            drawers = [
                lambda writer=writer: writer.write_statistics(base_image, **samples[style])
                for writer in initialized[primary]
            ]
            for side, draw in enumerate(drawers):
                for _ in range(3):
                    image = draw()
                    if save:
                        image.save(output[side], format="PNG")
            old, new, slower, count = timed(drawers, output if save else None, args.pairs, args.repeats)
            print(
                f"{style.upper():2} {'draw+PNG' if save else 'draw':8} "
                f"median/p95 ms {old[0]:.3f}/{old[1]:.3f} -> {new[0]:.3f}/{new[1]:.3f}; "
                f"n={count} per side; candidate median higher in {slower}/{args.pairs} groups"
            )


if __name__ == "__main__":
    main()
