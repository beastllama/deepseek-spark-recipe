#!/usr/bin/env python3
"""Compare original and edge placement with the actual native allocator, CPU only."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

RECIPE = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
LANES = Path("zig/src/families/dsv41/lanes.zig")
ORIGINAL = "9d5740dbb24af9ece40c41809b9d3b621fb75fd5eba7867feca475280d4b498f"
EDGE = "5c366a189e00ce11ef39837103749d9ee6dc1b2c600664598387f111fce05c91"
PATCH = RECIPE / "patches/kv-backed-restore-edge.patch"


def check(work, zig, candidate):
    path = work / LANES
    if candidate:
        subprocess.run(["git", "apply", "--whitespace=error", PATCH], cwd=work, check=True)
    expected = EDGE if candidate else ORIGINAL
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise RuntimeError("Unexpected allocator source")
    source = path.read_text()
    marker = "        self.used[slot] = true;"
    finish = source.index(marker, source.index("    fn fillOpen(")) + len(marker)
    next_fn = source.index("    fn firstFn(", finish)
    source = source[:finish] + "\n    }\n\n" + source[next_fn:]
    source += f"\nconst fixture_candidate = {str(candidate).lower()};\n"
    source += (HERE / "placement.zig").read_text()
    path.write_text(source)

    (work / "kernel_options.zig").write_text("pub const with_kernels = false;\n")
    env = {key: value for key, value in os.environ.items() if not key.startswith("TF_")}
    env["ZIG_LOCAL_CACHE_DIR"] = str(work / "cache")
    env["ZIG_GLOBAL_CACHE_DIR"] = str(work / "global")
    output = work / "placement-test"
    subprocess.run(
        [zig, "test", "-j1", "-lc", "--test-no-exec",
         "--test-filter", "fixture placement path",
         "--test-runner", HERE / "test-runner.zig", f"-femit-bin={output}",
         "--dep", "cuda", "--dep", "lanes", "--dep", "core", "--dep", "fabric",
         "-Mroot=zig/src/families/dsv41/dsv41.zig",
         "--dep", "kernel_options", "--dep", "stagger", "-Mcuda=zig/src/cuda/root.zig",
         "-Mlanes=zig/src/core/lanes/lanes.zig",
         "--dep", "tokenizer", "-Mcore=zig/src/core/root.zig",
         "-Mfabric=zig/src/fabric/fabric.zig",
         "-Mkernel_options=kernel_options.zig",
         "-Mstagger=zig/src/core/stagger.zig",
         "-Mtokenizer=zig/src/core/tokenizer/tokenizer.zig"],
        cwd=work, env=env, check=True, timeout=240,
    )
    run = subprocess.run([output], cwd=work, env=env, text=True,
                         capture_output=True, timeout=60)
    print("Edge restore" if candidate else "Original", flush=True)
    print(run.stdout + run.stderr, end="", flush=True)
    if run.returncode or "PASS lanes.test.fixture placement path" not in run.stderr:
        raise RuntimeError("Placement fixture failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Unpatched bounded-short TensorFold checkout")
    parser.add_argument("--zig", default="zig", help="Zig 0.17.0 binary")
    args = parser.parse_args()
    zig = shutil.which(args.zig)
    if not zig:
        parser.error("Zig 0.17.0 was not found")
    zig = Path(zig).resolve()
    if subprocess.check_output([zig, "version"], text=True).strip() != "0.17.0":
        parser.error("This fixture requires Zig 0.17.0")
    subprocess.run(
        ["python3", RECIPE / "scripts/verify-source.py", args.source,
         "--manifest", RECIPE / "data/source-manifest-bounded-short.json"],
        check=True, timeout=60,
    )
    for candidate in (False, True):
        with tempfile.TemporaryDirectory(prefix="kv-restore-edge-") as tmp:
            work = Path(tmp)
            shutil.copytree(args.source / "zig/src", work / "zig/src")
            check(work, zig, candidate)


if __name__ == "__main__":
    main()
