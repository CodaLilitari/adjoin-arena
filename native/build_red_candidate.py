"""Rebuild the opt-in candidate v140 client on the measured transfer client.

Same pinned chain as native/build_red_custom.py, plus the shallow-wading
and C3 door-access overlays and the consolidated candidate patch at
native/candidate/candidate-v140.patch (the v125 patch plus the runjump
edge-cost change, the JK_BOT_DIAG diagnostic gate, the lift
cross-threshold binding, and the lone-carrier standoff hunt). The frozen
receipt is native/red-candidate-build.json; this builder verifies against
it when present and never overwrites checkout pins. See
docs/CANDIDATE_V140.md.
"""
import argparse
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import tarfile
import tempfile

from build_arena_pace import HOOKS, check, link_file, read, read_pinned_sources, run, sha
from build_red_policy import RED_ARCHIVE, RED_BASE, RED_OVERLAY

NATIVE=Path(__file__).resolve().parent
REPO=NATIVE.parent
TRANSFER_SHA="305606479cb89d790305aae378aad8130a40ff519e479e40ca0d78c014a23849"
WADING=REPO/"web_bots/shallow-wading.patch"
C3DOOR=REPO/"web_bots/candidate/c3-door-access.patch"
CANDIDATE=NATIVE/"candidate/candidate-v155.patch"
CANDIDATE_SHA = "b7974565ef4c594d503ec3c46e33b22803637909fdc4a1ecd090f8f92762dc19"


def build(args):
    out=args.output.resolve()
    release=args.red_export.resolve()
    check(not out.exists() and all(not (p/".git").exists() for p in (out,*out.parents)), "Use fresh external output")
    original=NATIVE/"red-transfer-build.json"
    check(sha(original)==TRANSFER_SHA,"Wrong transfer parent")
    check(sha(CANDIDATE)==CANDIDATE_SHA,"Wrong candidate patch")
    parent=read(original)
    for file,key in (("red-policy.patch","policy_patch_sha256"),("red_policy.inc","policy_source_sha256"),
                     ("red-transfer.patch","transfer_patch_sha256"),("red_transfer.inc","transfer_source_sha256"),
                     ("red_nav_recall.h","nav_recall_sha256"),("arena_pace.c","pace_source_sha256")):
        check(sha(NATIVE/file)==parent[key],"Wrong parent source "+file)
    overlay=release/"native/bot-tactics.patch"; archive=release/"native/bot-relink-linux-x86_64.tar.gz"
    check(sha(overlay)==RED_OVERLAY and sha(release/"native/bot-client.patch")==RED_BASE and sha(archive)==RED_ARCHIVE,
          "Wrong Red upstream inputs")
    check(sha(args.globals_header)==parent["generated_globals_sha256"],"Wrong generated globals")
    manifest=read(release/"native/BOT_BUILD.json")
    check(sha(release/"bin/bots-linux-x86_64/jk-bot-client")==parent["base_binary_sha256"],"Wrong upstream client")
    with tempfile.TemporaryDirectory(prefix="adjoin-candidate-") as tmp:
        work=Path(tmp); src=work/"src"; objdir=work/"objects"; inc=work/"generated"; inc.mkdir()
        read_pinned_sources(release,[p.resolve() for p in args.source],src,manifest)
        for patch in (overlay,NATIVE/"red-policy.patch",NATIVE/"red-transfer.patch",NATIVE/"red-custom.patch",
                      WADING,C3DOOR,CANDIDATE):
            run(["patch","--quiet","--batch","--fuzz=0","-p1","-i",patch],cwd=src)
        final_shas={name:sha(src/"src/AI"/name) for name in ("jkBot.c","jkBotCombat.inc","jkBotNavigation.inc","jkBotNavigate.inc","jkBotTactics.inc","jkBotTraps.inc","jkBotRunJump.inc","jkBotRouteHints.inc")}
        for name in ("red_policy.inc","red_tactics_v2.inc","red_transfer.inc","red_nav_recall.h","red_custom.h"):
            shutil.copyfile(NATIVE/name,src/"src/AI"/name)
        shutil.copyfile(args.globals_header,inc/"globals.h")
        with tarfile.open(archive) as tar: tar.extractall(objdir,filter="data")
        for name,expected in manifest["relink_inputs"].items():
            check(sha(objdir/name)==expected,"Invalid link input "+name)
        engine=objdir/"CMakeFiles/sith_engine.dir/src"; rebuilt={};deps={}
        for unit in ("AI/jkBot","Devices/sithControl","Gui/jkGUIMultiplayer"):
            source=src/"src"/(unit+".c"); obj=engine/(unit+".c.o"); dep=work/"deps.d"
            mapped="/tmp/adjoin-red-fj8jyjnc/source/src/Devices/sithControl.c" if unit=="Devices/sithControl" else "/src/"+unit+".c"
            run(["cc",*parent["flags"],f"-fmacro-prefix-map={source}={mapped}","-I"+str(src/"src"),"-I"+str(inc),
                 "-MMD","-MF",dep,"-c",source,"-o",obj])
            rebuilt[unit]=sha(obj)
            for name in shlex.split(dep.read_text().replace("\\\n"," ").split(":",1)[1]):
                path=Path(name)
                if path.is_relative_to(src): deps[path.relative_to(src).as_posix()]=sha(path)
        check(rebuilt["Devices/sithControl"]==parent["rebuilt_objects"]["Devices/sithControl"],"Stock control object changed")
        for unit,hooks in HOOKS.items():
            obj=engine/(unit+".c.o")
            refs={s.split()[-1] for s in subprocess.check_output(["nm","-u",obj],text=True).splitlines()}
            check(set(hooks)<=refs,"Missing clock hook")
            run(["objcopy",*[v for old,new in hooks.items() for v in ("--redefine-sym",old+"="+new)],obj])
        run(["cc","-std=c11","-O2","-Wall","-Wextra","-Werror","-fPIC","-c",NATIVE/"arena_pace.c","-o",objdir/"arena_pace.o"])
        link_file.libs=subprocess.check_output(["/sbin/ldconfig","-p"],text=True).splitlines()
        names=work/"libs";names.mkdir()
        binary=link_file([*read(objdir/"link.json"),"-lcrypto"],"bot",objdir,names)
        gns=objdir/"GameNetworkingSockets/lib/libGameNetworkingSockets.so"
        check(sha(gns)==parent["gns_sha256"],"GNS mismatch")
        result=dict(parent,transfer_receipt_sha256=TRANSFER_SHA,transfer_binary_sha256=parent["binary_sha256"],
                    custom_patch_sha256=sha(NATIVE/"red-custom.patch"),custom_source_sha256=sha(NATIVE/"red_custom.h"),
                    custom_builder_sha256=sha(Path(__file__)),binary_sha256=sha(binary),rebuilt_objects=rebuilt,
                    wading_patch_sha256=sha(WADING),c3door_patch_sha256=sha(C3DOOR),
                    candidate_patch_sha256=sha(CANDIDATE),
                    tactics_v2_source_sha256=sha(NATIVE/"red_tactics_v2.inc"),
                    candidate_final_shas=final_shas,
                    candidate_note="candidate v155: Momentum Force-Speed + Regular Jump Priority, Alcove Wall-Arrest & Uphill Ramp Vaults, High-Ground & Power-Alcove Control, and Dead-Host Phantom-Room Guard — eliminates Bot_RunJumpBuildStep raw-node-order starvation by ranking the top 24 dry candidates in O(1) with high-value respawn (+4.5 saving, 1.65*h+1.4 minDetour) and high-ground (+1.5 saving) priority before <=24 midpoint gap checks; widens RunJump_Runway to 0.62 grade and adds conservative uphill ramp launch velocity (+0.82*v*upSlope) for plain jumps; prioritizes instant Force-Speed + Regular Jump (force=0, straight sprint before diagonal) over charged Force Jump (force=1), stores dual-state sped=0/sped=1 plans with Bot_RunJumpPlan preferring instant force=0 when Speed is ready, and lowers instant RunJump edge cost to +0.35; adds alcove back-wall arrest and coast-guarded broad-ledge overshoot (overTol=1.15 sped, along<=length+1.15, walkable RunJump_LandedOk<=1.45); adds rolling Phase-0 entry for instant RunJumps, pre-runway Force-Speed upkeep & gun-mode Jump-only Speed mana reserve, elevated power-alcove & Concussion ammo Bot_ItemValue boosts, and upgraded Bot_HighGroundAnchorActive (45/75 HP, Stormtrooper Rifle at dz>=0.45, hDist>=1.05 at dz>=0.65); and adds client.js disconnectDeadNet + headless.py always-on host watch guard so WASM traps never leave phantom rooms (2026-12-01)",
                    dependencies=dict(sorted(deps.items())),toolchain={tool:subprocess.check_output([tool,"--version"],text=True).splitlines()[0]
                                                     for tool in ("cc","c++","ld","objcopy")})
        data=(json.dumps(result,indent=2)+"\n").encode()
        pin=NATIVE/"red-candidate-build.json"
        if pin.exists():check(pin.read_bytes()==data,"Candidate image differs from frozen build")
        out.mkdir(parents=True);shutil.copy2(binary,out/"jk-bot-client");shutil.copy2(gns,out/gns.name)
        (out/"red-candidate-build.json").write_bytes(data)
        print(result["binary_sha256"],out)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--red-export",required=True,type=Path)
    parser.add_argument("--globals-header",required=True,type=Path)
    parser.add_argument("--source",required=True,action="append",type=Path)
    parser.add_argument("--output",required=True,type=Path)
    build(parser.parse_args())
