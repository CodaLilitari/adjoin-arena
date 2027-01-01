#!/usr/bin/env python3
"""Verify the v183 client, relink kit, build script inputs and engine patch. No game is launched."""
from pathlib import Path, PurePosixPath
import argparse
import os
import tempfile
import hashlib
import json
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[2]
ACTIVE = "native/jkzone-openjedaii-v183-build.json"
BASELINE = "native/jkzone-openjedaii-v182-build.json"
KIT = "native/jkzone-relink-linux-x86_64.tar.gz"
ENGINE = "bin/bots-linux-x86_64/jk-bot-jkzone"
SUPERSEDED = "qa/superseded.json"
NO_MEDIA = {".gob", ".goo", ".jkl", ".3do", ".key", ".mat", ".wav", ".cog", ".iso", ".sft", ".bm", ".cmp", ".pup", ".snd"}


def require(ok, detail):
    if not ok:
        raise SystemExit(f"Verification failed for {detail}")


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def local_name(name):
    p = PurePosixPath(name)
    return (bool(name) and not p.is_absolute() and ".." not in p.parts and "\\" not in name
            and p.as_posix() == name and p.suffix.lower() not in NO_MEDIA)


def check_package(new, old):
    require(new["candidate"] == "v183-openjedaii" and not new["game_assets_included"], "candidate")
    require(new["baseline_receipt"] == BASELINE and new["baseline_client_sha256"] == old["client_sha256"], "baseline")
    changed = sorted(k for k, v in new["controller_sources"].items() if old["controller_sources"].get(k) != v)
    require(new["controller_sources"].keys() == old["controller_sources"].keys() | {"jkBotC3.inc", "jkBotCustomMaps.inc"}, "controller source file list")
    require(changed == sorted(new["changed_controller_sources"]), "changed controller sources")
    packaged = read("release-manifest.json")["files"]
    for name, item in new["files"].items():
        path = ROOT / name
        require(local_name(name) and path.is_file() and not path.is_symlink()
                and path.resolve().is_relative_to(ROOT), name)
        require(path.stat().st_size == item["bytes"] and digest(path) == item["sha256"], name)
        require(packaged[name]["sha256"] == item["sha256"], "manifest entry for " + name)
    require({ENGINE, KIT, new["patch"], new["build_script"], new["qa"]} <= new["files"].keys(), "file list")
    require(new["client_sha256"] == new["files"][ENGINE]["sha256"], "client")
    require(new["patch_sha256"] == new["files"][new["patch"]]["sha256"], "patch")
    require(new["kit_sha256"] == new["files"][KIT]["sha256"], "relink kit")
    require({"qa/arena-v183/controller.c", "qa/arena-v183/check_controller.py"} <= new["files"].keys(), "test inputs")
    script = (ROOT / new["build_script"]).read_text(encoding="utf8")
    require(all(f'"{new[key]}"' in script for key in ("base_commit", "patched_tree", "patch", "controller_object", "join_object")), "build script inputs")
    for name in ("libdatachannel.so", "libGameNetworkingSockets.so"):
        name = "bin/bots-linux-x86_64/" + name
        require(new["files"][name] == old["files"][name], "unchanged " + name)
    with tarfile.open(ROOT / KIT) as bundle:
        items = bundle.getmembers()
        require(len(items) == len({t.name for t in items}) == new["kit_members"]
                and all(t.isfile() and local_name(t.name) for t in items), "relink members")
        controller = hashlib.sha256(bundle.extractfile(new["controller_object"]).read()).hexdigest()
        join = hashlib.sha256(bundle.extractfile(new["join_object"]).read()).hexdigest()
        command = json.loads(bundle.extractfile("link.json").read())
        names = {t.name for t in items}
    require(join == new["join_object_sha256"], "join synchronization object")
    for name in ("controller_object", "join_object"):
        require(command.count(new[name]) == 1, "link input " + name)
    require(controller == new["controller_object_sha256"], "controller object")
    require({w for w in command if w.endswith((".o", ".a", ".so"))} <= names, "objects named in the link step")
    print(f"Checked {len(new['files'])} files, {len(items)} kit members, and {len(changed)} changed controller sources.")


def check_engine(engine, new):
    """Apply the patch in scratch space. No checkout, index or refs are modified."""
    with tempfile.TemporaryDirectory(prefix="arena-engine-") as scratch:
        work = Path(scratch)
        env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")

        def git(*args):
            return subprocess.run(["git", "--no-replace-objects", "-C", str(engine), *args],
                                  check=True, env=env, stdout=subprocess.PIPE, timeout=120).stdout

        head = git("rev-parse", "HEAD").decode().strip()
        require(head == new["base_commit"], "engine checkout")
        objects = git("rev-parse", "--path-format=absolute", "--git-path", "objects").decode().strip()
        (work / "objects").mkdir()
        env.update(GIT_INDEX_FILE=str(work / "index"), GIT_OBJECT_DIRECTORY=str(work / "objects"),
                   GIT_ALTERNATE_OBJECT_DIRECTORIES=objects)
        git("read-tree", head)
        git("apply", "--cached", "--whitespace=nowarn", str(ROOT / new["patch"]))
        tree = git("write-tree").decode().strip()
        require(tree == new["patched_tree"], "patched engine tree")
        inputs = {"src/AI/" + k: v for k, v in new["controller_sources"].items()}
        inputs["src/Dss/sithMulti.c"] = new["join_source_sha256"]
        for name, expected in inputs.items():
            require(local_name(name) and hashlib.sha256(git("show", ":" + name)).hexdigest() == expected, name)
    print(f"Verified the patched tree and {len(inputs)} source hashes at {head[:8]}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, help="also check the patch against the base commit of an OpenJedaii checkout")
    opts = parser.parse_args()
    new, old = read(ACTIVE), read(BASELINE)
    check_package(new, old)
    if opts.engine is not None:
        check_engine(opts.engine.resolve(), new)
    print("\nv183 package consistent. No game launched.")


if __name__ == "__main__":
    main()
