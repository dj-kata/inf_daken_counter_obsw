"""Compare the production judge reader in fresh Python processes."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def measure(warm):
    from PIL import Image
    import imagehash

    from misc.test_result_hash_warmup import reader_method
    from src.classes import result_side
    from src.define import PosResultJudge
    from src.result_hash_warmup import start_result_hash_warmup

    zero = Image.frombytes("1", (23, 15), bytes.fromhex(
        "000000007c0000c60000c60001830001830001830001830001830001830001830000c60000c600007c00000000"
    ))
    image = Image.new("RGB", (1920, 1080))
    side = result_side._1p
    for item in ("pg", "gr", "gd", "bd", "pr"):
        for idx in range(4):
            image.paste(zero.convert("RGB"), PosResultJudge.get(side, item, idx))
    reader = SimpleNamespace(screen=SimpleNamespace(original=image))
    read = reader_method("read_judge_from_result")
    assert "scipy.fftpack" not in sys.modules, "not a cold process"
    if warm and not start_result_hash_warmup().wait(30):
        raise RuntimeError("result hash warmup timed out")
    fftpack_loaded = "scipy.fftpack" in sys.modules
    hashes = []
    real_phash = imagehash.phash

    def observed_hash(image):
        digest = real_phash(image)
        hashes.append(digest)
        return digest

    imagehash.phash = observed_hash
    try:
        start = perf_counter()
        judge = read(reader, side)
        elapsed = (perf_counter() - start) * 1000
    finally:
        imagehash.phash = real_phash
    assert len(hashes) == 20 and fftpack_loaded == warm
    print(json.dumps(dict(read_ms=round(elapsed, 3), fftpack_loaded=fftpack_loaded,
                          scores=[judge.pg, judge.gr, judge.score],
                          hashes=[str(digest) for digest in hashes])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--child", choices=("cold", "warm"))
    args = parser.parse_args()
    if args.child:
        measure(args.child == "warm")
        return
    if args.trials < 1:
        parser.error("--trials must be positive")
    expected = None
    with TemporaryDirectory(prefix="infdc-phash-") as temp:
        for index in range(args.trials):
            for mode in (("cold", "warm") if index % 2 == 0 else ("warm", "cold")):
                output = subprocess.check_output(
                    [sys.executable, __file__, "--child", mode], cwd=temp,
                    env={**os.environ, "PYTHONPATH": str(ROOT)}, text=True, timeout=60,
                )
                result = json.loads(output)
                parity = result["scores"], result["hashes"]
                if expected is None:
                    expected = parity
                assert parity == expected, "PG/GR/EX or one of the 20 hashes changed"
                print(f"{mode} {result['read_ms']:.3f} ms; FFTPACK loaded before read: "
                      f"{result['fftpack_loaded']}; PG/GR/EX={result['scores']}")
    print("All 20 digit hashes and PG/GR/EX agree across cold/warm runs.")


if __name__ == "__main__":
    main()
