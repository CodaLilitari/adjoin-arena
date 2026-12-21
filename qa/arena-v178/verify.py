#!/usr/bin/env python3
"""Verify the packaged v178 JKZone client. Optional read-only v177 source check."""
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[2]
ENGINE = "bin/bots-linux-x86_64/jk-bot-jkzone"
LAUNCHER = "bots/jkzone.py"
ACTIVE = "native/jkzone-mots-fixes-v178-build.json"
KIT = "native/jkzone-relink-linux-x86_64.tar.gz"
OBJECT = "CMakeFiles/sith_engine.dir/src/AI/jkBot.c.o"
EVIDENCE = "qa/arena-v178/native-proof"
EXPECTED = "36852654ac91e6b487b767e80d0adf7ef74abacd0be33c8c9aaad1e0efd377e8"
NO_MEDIA = {".gob", ".goo", ".jkl", ".3do", ".key", ".mat", ".wav", ".cog", ".iso", ".sft", ".bm", ".cmp", ".pup", ".snd"}

def require(ok, detail):
    if not ok:
        raise SystemExit(f"Verification failed for {detail}")

def local_name(name):
    p = PurePosixPath(name)
    return bool(name) and not p.is_absolute() and ".." not in p.parts and ":" not in name and "\\" not in name and p.as_posix()==name and p.suffix.lower() not in NO_MEDIA

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def manifest(receipt):
    files = json.loads((ROOT / "release-manifest.json").read_text(encoding="utf8"))["files"]
    entries = {}
    for name in [ACTIVE, *receipt["files"]]:
        require(local_name(name) and name in files, name)
        f = ROOT / name
        require(f.is_file() and f.resolve().is_relative_to(ROOT) and not f.is_symlink(), name)
        entries[name] = digest(f)
        require(entries[name] == files[name]["sha256"], name)
    return entries


def check_tree(source, old, new):
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp)/"src/AI"
        dest.mkdir(parents=True)
        for name, h in old["controller_sources"].items():
            require(local_name(name) and "/" not in name, name)
            f = source/"src/AI"/name
            require(f.is_file() and digest(f)==h, f"v177 {name}")
            shutil.copyfile(f,dest/name)
        subprocess.run(["patch","--batch","--forward","--fuzz=0","-p1","-i",str(ROOT/new["patches"][-1])],cwd=tmp,check=True,timeout=30)
        require({f.name:digest(f) for f in dest.iterdir()}==new["controller_sources"], "patched controller")
        print("Controller replay matched all v178 source hashes.")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v177-tree", type=Path, help="verify historical src/AI and apply the delta in a temporary copy")
    opts = parser.parse_args()
    read = lambda name: json.loads((ROOT/name).read_text(encoding="utf8"))
    new = read(ACTIVE)
    hashes = manifest(new)
    previous = read(new["baseline_receipt"])
    require(previous["repository"]==new["repository"] and previous["base_commit"]==new["base_commit"],"origin")
    require(new["patches"]==previous["patches"]+["native/candidate/jkzone-v177-to-v178.patch"],"patch order")
    require(new["candidate"] == "v178-jkzone-mots-fixes" and not new["game_assets_included"], "candidate")
    require(new["qa"] in hashes and new["baseline_receipt"] in hashes, "QA and baseline")
    require(new["controller_sources"].keys() == previous["controller_sources"].keys(), "source inventory")
    require(new["client_sha256"] == new["independent_relink_sha256"] == EXPECTED, "client hash")
    for name, data in new["files"].items():
        require(hashes[name]==data["sha256"] and (ROOT/name).stat().st_size==data["bytes"],name)
    for name in previous["patches"]+[ENGINE.rsplit("/",1)[0]+"/"+x for x in ["libdatachannel.so","libGameNetworkingSockets.so"]]:
        require(hashes[name]==previous["files"][name]["sha256"], name)
    require(new["baseline_client_sha256"]==previous["files"][ENGINE]["sha256"],"v177 client")
    require(hashes[ENGINE]==EXPECTED and hashes[LAUNCHER]==new["launcher_sha256"],"active files")
    require({name for name,h in previous["controller_sources"].items() if new["controller_sources"].get(name)!=h}==set(new["changed_sources"]),"source set")
    with tarfile.open(ROOT/KIT) as bundle:
        items = bundle.getmembers()
        require(len(items)==len(set(t.name for t in items))==new["kit_members"],"relink members")
        require(all(t.isfile() and local_name(t.name) for t in items),"relink contents")
        obj = bundle.extractfile(OBJECT)
        require(obj and hashlib.sha256(obj.read()).hexdigest()==new["controller_object_sha256"],"controller object")
    native = read(EVIDENCE+"/runs.json")
    harness = native["harness_sha256"]
    require(harness["final/relink.tar.gz"]==hashes[KIT] and harness["final/delta.patch"]==hashes[new["patches"][-1]],"QA build inputs")
    for f in new["changed_sources"]:
        require(harness["final/src/AI/"+f]==new["controller_sources"][f], f)
    for case in native["runs"]:
        bound = case["bound_files"]
        require(bound["jk-bot-jkzone"]==hashes[ENGINE] and bound["jkzone.py"]==new["practice_launcher_sha256"],case["id"])
    print(f"Checked {len(hashes)} files and {len(items)} kit members.",flush=True)
    for group in ("jet","native-proof"):
        subprocess.run([sys.executable,"-B",str(ROOT/"qa/arena-v178"/group/"verify.py")],check=True,timeout=30)
    if opts.v177_tree is not None:
        check_tree(opts.v177_tree.resolve(),previous,new)
    print("v178 package consistent. No game launched.")

if __name__=="__main__":
    main()
