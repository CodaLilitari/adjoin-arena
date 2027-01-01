#!/usr/bin/env python3
"""Compile isolated controller tests using an existing, trusted Ninja build.

All objects and the test client are written under a temporary directory. The
fixture exits in a constructor before game startup. It uses no game data.
"""
import argparse
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tarfile
import tempfile

from verify import ACTIVE, BASELINE, KIT, ROOT, ENGINE, check_package, digest, read, require


def run(*args, **kwargs):
    return subprocess.run(args, check=True, timeout=120, **kwargs)


def compile_fixture(engine, build, kit, receipt):
    obj = receipt["controller_object"]
    command = run("ninja", "-C", build, "-t", "commands", obj, capture_output=True, text=True)
    args = shlex.split(command.stdout.splitlines()[-1])
    require("-MD" in args and args[-2] == "-c" and Path(args[-1]).resolve() == engine / "src/AI/jkBot.c",
            "Ninja controller target and engine path")
    for name, sha in receipt["controller_sources"].items():
        require(digest(engine / "src/AI" / name) == sha, name)
    require(digest(engine / "src/Dss/sithMulti.c") == receipt["join_source_sha256"], "join sync source")
    # Use the feature defines, compiler and headers from the production build.
    # Remove its dependency file and output options before adding our own.
    args = args[:args.index("-MD")]
    require("-o" not in args and "-MF" not in args, "no build-directory outputs")
    run(*args, "-O0", "-iquote", engine / "src/AI", "-o", kit / obj,
        "-c", Path(__file__).resolve().with_name("controller.c"), cwd=build)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, required=True, help="tree after native/build_jkzone.py")
    parser.add_argument("--build", type=Path, required=True, help="the matching Ninja directory ($WORK/build)")
    parser.add_argument("--noble", type=Path, help="optional Ubuntu 24.04 library directory")
    args = parser.parse_args()
    info = read(ACTIVE)
    check_package(info, read(BASELINE))
    with tempfile.TemporaryDirectory(prefix="arena-linked-") as temp:
        kit = Path(temp)
        with tarfile.open(ROOT / KIT) as tar:
            tar.extractall(kit, filter="data")
        relink = [sys.executable, "-B", "relink.py", "--original-objects"]
        if args.noble:
            relink += ["--noble", args.noble.resolve()]
        binary = kit / Path(ENGINE).name
        run(*relink, cwd=kit)
        require(digest(binary) == info["client_sha256"], "unmodified kit relink")
        print("Relink matched the packaged client.", flush=True)
        compile_fixture(args.engine.resolve(), args.build.resolve(), kit, info)
        binary.unlink()
        run(*relink, cwd=kit)
        env = dict(os.environ, HOME=temp, LD_LIBRARY_PATH=str((ROOT / ENGINE).parent))
        result = run(binary, cwd=kit, env=env, capture_output=True, text=True)
        print(result.stderr, end="")
        require("checked 1588 route entries" in result.stderr and "PASS " in result.stderr, "fixture output")


if __name__ == "__main__":
    main()
