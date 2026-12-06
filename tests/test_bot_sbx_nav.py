#!/usr/bin/env python3
"""Self-contained unit tests for v165 SBX navigation, 3D ceiling safety,
anti-jump-spam, physics-exact soft-landing Force Jump tap, and vanilla invariance.

When run via unittest or pytest inside the repository, extracts src/AI/jkBotSbx.h
and src/AI/jkBotSbx.inc directly from web_bots/candidate/unified-v165.patch and
native/candidate/bot-competitive-v165.patch, compiles with:
    gcc -std=c11 -O2 -Wall -Wextra -Werror -DJKBOTSBX_PURE
and verifies byte-for-byte WASM/Native parity and !Bot_SbxActive() vanilla guards.
Also supports `--source PATH` against any checked-out OpenJKDF2 source tree.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
WASM_PATCH = REPO / "web_bots/candidate/unified-v165.patch"
NATIVE_PATCH = REPO / "native/candidate/bot-competitive-v165.patch"

C_HARNESS = r"""
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

#define JKBOTSBX_PURE 1
#include "AI/jkBotSbx.h"

static int near_f(float a, float b, float eps) {
    return fabsf(a - b) <= eps;
}

typedef struct SimDropResult {
    int taps;
    int stage1Count;
    int stage2Count;
    int stage3Count;
    int relaunches;
    float touchdownVn;
    float touchdownDmg;
    float manaLeft;
    float firstTapFloor;
    float minReleaseFloor;
} SimDropResult;

/* Exact JK1 sithPhysics.c vertical free-fall (g=4.0, airDrag=0.5) +
   exact SBX force_jump.cog 2-frame airborne press/release state machine. */
static SimDropResult sim_drop(float startZ, float dt, float mana, float health, int fjRank) {
    SimDropResult r;
    memset(&r, 0, sizeof(r));
    r.firstTapFloor = -1.0f;
    r.minReleaseFloor = 999.0f;

    float z = startZ;
    float vz = 0.0f;
    float t = 0.0f;
    int phase = 0;         /* 0=idle, 1=airborne release due next frame */
    float cdUntil = 0.0f;
    int latchedOnGround = 0;

    for (int step = 0; step < 5000 && z > 0.0f; step++) {
        /* Input evaluation at start of tick (before physics step) */
        if (phase == 1) {
            /* Frame T+1 release while airborne */
            if (z < r.minReleaseFloor) r.minReleaseFloor = z;
            phase = 0;
            cdUntil = t + 0.05f;
        } else if (t >= cdUntil) {
            int act = jkBotSbx_PlanSoftLandingTap(
                0.0f, 0.0f, vz,
                0.0f, 0.0f, 1.0f,
                z, 8.0f, mana, health, fjRank, dt,
                0, 0);
            if (act != JKBSBX_SOFT_TAP_NONE) {
                float dv = 0.75f * (float)fjRank;
                vz += dv;
                mana -= 20.0f;
                r.taps++;
                if (act == JKBSBX_SOFT_TAP_PREBRAKE) r.stage1Count++;
                else if (act == JKBSBX_SOFT_TAP_TOUCHDOWN) r.stage2Count++;
                else if (act == JKBSBX_SOFT_TAP_EMERGENCY) r.stage3Count++;
                if (r.firstTapFloor < 0.0f) r.firstTapFloor = z;
                phase = 1;
            }
        }

        /* JK1 sithPhysics.c tick integration */
        vz = vz * (1.0f - 0.5f * dt) - 4.0f * dt;
        z += vz * dt;
        t += dt;

        if (z <= 0.0f) {
            if (phase == 1) {
                /* Hit ground before releasing -> force_jump.cog grounded relaunch! */
                r.relaunches++;
                latchedOnGround = 1;
            }
            r.touchdownVn = -vz;
            r.touchdownDmg = jkBotSbx_FallDamage(r.touchdownVn);
            r.manaLeft = mana;
            (void)latchedOnGround;
            break;
        }
    }
    return r;
}

static void test_sbx_fall_damage_exact_curve(void) {
    assert(jkBotSbx_FallDamage(0.0f) == 0.0f);
    assert(jkBotSbx_FallDamage(2.50f) == 0.0f);
    assert(jkBotSbx_FallDamage(2.649f) == 0.0f);
    assert(near_f(jkBotSbx_FallDamage(2.65f), 0.50625f, 1e-4f));
    assert(near_f(jkBotSbx_FallDamage(3.0f), 5.625f, 1e-4f));
    assert(near_f(jkBotSbx_FallDamage(3.83f), 39.80025f, 0.05f));
    assert(near_f(jkBotSbx_FallDamage(4.0f), 50.625f, 1e-4f));
    assert(jkBotSbx_FallDamage(4.6082f) >= 100.0f);
    printf("PASS test_sbx_fall_damage_exact_curve\n");
}

static void test_soft_landing_never_pogos_high_in_midair(void) {
    static const float vzs[] = { -1.80f, -2.50f, -3.50f, -4.50f };
    static const float dts[] = { 0.02f, 0.05f };
    static const float heights[] = { 1.50f, 2.50f, 3.50f };
    for (size_t i = 0; i < sizeof(vzs) / sizeof(vzs[0]); i++) {
        for (size_t j = 0; j < sizeof(dts) / sizeof(dts[0]); j++) {
            for (size_t k = 0; k < sizeof(heights) / sizeof(heights[0]); k++) {
                int act = jkBotSbx_PlanSoftLandingTap(
                    0.0f, 0.0f, vzs[i],
                    0.0f, 0.0f, 1.0f,
                    heights[k], 8.0f, 200.0f, 100.0f, 4, dts[j],
                    0, 0);
                assert(act == JKBSBX_SOFT_TAP_NONE);
            }
        }
        /* Legacy midair planner must NEVER emit any halt action when descending */
        int mAct = jkBotSbx_PlanMidairForceJump(
            0, 0, 1, 4, 200.0f, 1, vzs[i], 0.0f, 0, 0, 0);
        assert(mAct == JKBSBX_MIDAIR_NONE);
    }
    printf("PASS test_soft_landing_never_pogos_high_in_midair\n");
}

static void test_soft_landing_jhs_roof_4_57u_zero_damage_and_airborne_release(void) {
    static const float dts[] = { 0.01f, 0.02f, 1.0f / 30.0f, 0.05f };
    for (size_t i = 0; i < sizeof(dts) / sizeof(dts[0]); i++) {
        SimDropResult r = sim_drop(4.57f, dts[i], 20.0f, 100.0f, 4);
        assert(r.taps == 1);
        assert(r.relaunches == 0);
        assert(r.minReleaseFloor > 0.0f);
        assert(r.firstTapFloor <= 0.55f);
        assert(r.touchdownVn < 2.65f);
        assert(r.touchdownDmg == 0.0f);
        assert(near_f(r.manaLeft, 0.0f, 1e-4f));
    }
    printf("PASS test_soft_landing_jhs_roof_4_57u_zero_damage_and_airborne_release\n");
}

static void test_soft_landing_ultra_high_8_9u_shaft_two_stage(void) {
    static const float dts[] = { 0.01f, 0.02f, 1.0f / 30.0f, 0.05f };
    for (size_t i = 0; i < sizeof(dts) / sizeof(dts[0]); i++) {
        SimDropResult r = sim_drop(8.90f, dts[i], 40.0f, 100.0f, 4);
        assert(r.taps == 2);
        assert(r.stage1Count == 1);
        assert(r.stage2Count == 1);
        assert(r.relaunches == 0);
        assert(r.minReleaseFloor > 0.0f);
        assert(r.touchdownVn < 2.65f);
        assert(r.touchdownDmg == 0.0f);
        assert(near_f(r.manaLeft, 0.0f, 1e-4f));
    }
    printf("PASS test_soft_landing_ultra_high_8_9u_shaft_two_stage\n");
}

static void test_soft_landing_skips_water_and_falldeath_and_harmless_drops(void) {
    /* FALLDEATH sector: never waste mana */
    assert(jkBotSbx_PlanSoftLandingTap(
        0.0f, 0.0f, -4.5f, 0.0f, 0.0f, 1.0f,
        0.30f, 8.0f, 200.0f, 100.0f, 4, 0.02f, 1, 0) == JKBSBX_SOFT_TAP_NONE);
    /* Water surface: water absorbs fall */
    assert(jkBotSbx_PlanSoftLandingTap(
        0.0f, 0.0f, -4.5f, 0.0f, 0.0f, 1.0f,
        0.30f, 8.0f, 200.0f, 100.0f, 4, 0.02f, 0, 1) == JKBSBX_SOFT_TAP_NONE);
    /* Harmless drop (vz = -2.20 -> 0 HP) */
    assert(jkBotSbx_PlanSoftLandingTap(
        0.0f, 0.0f, -2.20f, 0.0f, 0.0f, 1.0f,
        0.25f, 8.0f, 200.0f, 100.0f, 4, 0.02f, 0, 0) == JKBSBX_SOFT_TAP_NONE);
    /* Insufficient mana (< 20) */
    assert(jkBotSbx_PlanSoftLandingTap(
        0.0f, 0.0f, -4.5f, 0.0f, 0.0f, 1.0f,
        0.30f, 8.0f, 19.5f, 100.0f, 4, 0.02f, 0, 0) == JKBSBX_SOFT_TAP_NONE);
    printf("PASS test_soft_landing_skips_water_and_falldeath_and_harmless_drops\n");
}

static void test_ceiling_governor_blocks_flat_and_sloped_arch_splatter(void) {
    /* Flat low ceiling h_ceil = 1.65u after +3.9Z launch + mflip (+2.0Z) */
    assert(jkBotSbx_CeilingSafeForImpulse(0.0f, 0.0f, 5.9f, 1.65f, 0.0f, 0.0f, -1.0f, 0.0f) == 0);
    assert(jkBotSbx_PlanMidairForceJumpEx(
        0, 0, 0, 1, 4, 120.0f,
        0.0f, 0.0f, 3.9f,
        1.2f, 1, 1, 1.2f,
        1.65f, 0.0f, 0.0f, -1.0f, 0) == JKBSBX_MIDAIR_NONE);

    /* 45-degree sloped arch at vel.xy = 4.0 u/s */
    const float invSqrt2 = 0.70710678f;
    assert(jkBotSbx_CeilingSafeForImpulse(
        4.0f, 0.0f, 3.2f, 1.65f, -invSqrt2, 0.0f, -invSqrt2, 0.0f) == 0);
    assert(jkBotSbx_PlanMidairForceJumpEx(
        0, 0, 0, 1, 4, 120.0f,
        4.0f, 0.0f, 1.2f,
        1.2f, 1, 1, 1.2f,
        1.65f, -invSqrt2, 0.0f, -invSqrt2, 0) == JKBSBX_MIDAIR_NONE);

    /* Open arena h_ceil >= 3.0u allows mflip when chasing high target */
    assert(jkBotSbx_CeilingSafeForImpulse(0.0f, 0.0f, 4.5f, 3.2f, 0.0f, 0.0f, -1.0f, 0.0f) == 1);
    assert(jkBotSbx_PlanMidairForceJumpEx(
        0, 0, 0, 1, 4, 120.0f,
        0.0f, 0.0f, 2.5f,
        1.0f, 1, 0, 0.0f,
        3.2f, 0.0f, 0.0f, -1.0f, 0) == JKBSBX_MIDAIR_FORCE_FLIP_FWD);

    /* m5 antigrav upward thrust blocks both midair mflip and ground Force Jump */
    assert(jkBotSbx_PlanMidairForceJumpEx(
        0, 0, 1, 1, 4, 120.0f,
        0.0f, 0.0f, 2.5f,
        1.2f, 1, 1, 1.2f,
        6.0f, 0.0f, 0.0f, -1.0f, 0) == JKBSBX_MIDAIR_NONE);
    float holdOut = 0.0f;
    assert(jkBotSbx_PlanGroundForceJumpEx(
        1, 0, 0, 1, 1, 4, 120.0f, 100.0f,
        1, 1.8f, 1.0f, 0, JKBSBX_RMODE_NONE, 0.0f,
        0, 6.0f, 0.0f, 0.0f, 0.0f, 0.0f, -1.0f,
        0.25f, 1, &holdOut) == 0);

    printf("PASS test_ceiling_governor_blocks_flat_and_sloped_arch_splatter\n");
}

static void test_anti_spam_no_flat_combat_fj_and_no_stair_lift_fj(void) {
    float holdOut = 0.0f;
    /* Flat saber approach: targetDz = 0, dist = 1.8u, mana = 200 -> 0 (NO SPAM) */
    assert(jkBotSbx_PlanGroundForceJumpEx(
        1, 0, 0, 0, 1, 4, 200.0f, 100.0f,
        1, 1.8f, 0.0f, 0, JKBSBX_RMODE_NONE, 0.0f,
        0, 6.0f, 0.0f, 0.0f, 0.0f, 0.0f, -1.0f,
        0.25f, 1, &holdOut) == 0);
    /* Mild bump targetDz = 0.40 (< 0.65) -> 0 */
    assert(jkBotSbx_PlanGroundForceJumpEx(
        1, 0, 0, 0, 1, 4, 200.0f, 100.0f,
        1, 1.8f, 0.40f, 0, JKBSBX_RMODE_NONE, 0.0f,
        0, 6.0f, 0.0f, 0.0f, 0.0f, 0.0f, -1.0f,
        0.25f, 1, &holdOut) == 0);
    /* Genuine high-ground enemy targetDz = 0.80, open ceiling -> 1 */
    assert(jkBotSbx_PlanGroundForceJumpEx(
        1, 0, 0, 0, 1, 4, 80.0f, 100.0f,
        1, 1.8f, 0.80f, 0, JKBSBX_RMODE_NONE, 0.0f,
        0, 6.0f, 0.0f, 0.0f, 0.0f, 0.0f, -1.0f,
        0.25f, 1, &holdOut) == 1);
    /* Low HP (< 65) requires >= 45 mana */
    assert(jkBotSbx_PlanGroundForceJumpEx(
        1, 0, 0, 0, 1, 4, 42.0f, 50.0f,
        1, 1.8f, 0.80f, 0, JKBSBX_RMODE_NONE, 0.0f,
        0, 6.0f, 0.0f, 0.0f, 0.0f, 0.0f, -1.0f,
        0.25f, 1, &holdOut) == 0);

    /* routeElevated = 1 MUST NOT fire on WALK, LIFT, SWIM, WATER_EXIT */
    static const int blockedModes[] = {
        JKBSBX_RMODE_WALK, JKBSBX_RMODE_LIFT, JKBSBX_RMODE_SWIM, JKBSBX_RMODE_WATER_EXIT
    };
    for (size_t i = 0; i < sizeof(blockedModes) / sizeof(blockedModes[0]); i++) {
        assert(jkBotSbx_PlanGroundForceJumpEx(
            1, 0, 0, 0, 1, 4, 200.0f, 100.0f,
            0, 0.0f, 0.0f, 1, blockedModes[i], 1.2f,
            0, 6.0f, 0.0f, 0.0f, 0.0f, 0.0f, -1.0f,
            0.25f, 1, &holdOut) == 0);
    }
    /* routeElevated = 1 on JUMP mode with clear ceiling -> allowed */
    assert(jkBotSbx_PlanGroundForceJumpEx(
        1, 0, 0, 0, 1, 4, 200.0f, 100.0f,
        0, 0.0f, 0.0f, 1, JKBSBX_RMODE_JUMP, 1.2f,
        0, 6.0f, 0.0f, 0.0f, 0.0f, 0.0f, -1.0f,
        0.25f, 1, &holdOut) == 1);

    /* Evasion: no flat-ground neutral front-flip spam; low ceiling & route jumps blocked */
    jkBotSbxEvadePlan ev;
    jkBotSbx_PlanEvasionEx(
        1, 0, 0, 0, 1, 1.2f, 0.0f, 100.0f, 120.0f,
        0, 0, 0, 1, 1, 1, 1, 0, 1, 0, 0,
        6.0f, JKBSBX_RMODE_NONE, &ev);
    assert(ev.move == JKBSBX_EVADE_NONE);
    /* Low ceiling < 1.35u blocks Front Flip even on water/climb */
    jkBotSbx_PlanEvasionEx(
        1, 1, 0, 0, 1, 1.2f, 0.0f, 100.0f, 120.0f,
        0, 0, 0, 1, 1, 1, 1, 1, 1, 0, 0,
        1.15f, JKBSBX_RMODE_NONE, &ev);
    assert(ev.move == JKBSBX_EVADE_NONE);
    /* Active route jump/runjump must never be hijacked by climb Front Flip */
    jkBotSbx_PlanEvasionEx(
        1, 0, 0, 0, 1, 1.2f, 0.0f, 100.0f, 120.0f,
        0, 0, 0, 1, 1, 1, 1, 1, 1, 0, 0,
        6.0f, JKBSBX_RMODE_JUMP, &ev);
    assert(ev.move == JKBSBX_EVADE_NONE);
    jkBotSbx_PlanEvasionEx(
        1, 0, 0, 0, 1, 1.2f, 0.0f, 100.0f, 120.0f,
        0, 0, 0, 1, 1, 1, 1, 1, 1, 0, 0,
        6.0f, JKBSBX_RMODE_RUNJUMP, &ev);
    assert(ev.move == JKBSBX_EVADE_NONE);

    printf("PASS test_anti_spam_no_flat_combat_fj_and_no_stair_lift_fj\n");
}

int main(void) {
    test_sbx_fall_damage_exact_curve();
    test_soft_landing_never_pogos_high_in_midair();
    test_soft_landing_jhs_roof_4_57u_zero_damage_and_airborne_release();
    test_soft_landing_ultra_high_8_9u_shaft_two_stage();
    test_soft_landing_skips_water_and_falldeath_and_harmless_drops();
    test_ceiling_governor_blocks_flat_and_sloped_arch_splatter();
    test_anti_spam_no_flat_combat_fj_and_no_stair_lift_fj();
    printf("ALL PURE SBX NAV TESTS PASSED\n");
    return 0;
}
"""

VANILLA_GUARD_C_TEMPLATE = r"""
#include <assert.h>
#include <math.h>
#include <stdio.h>

typedef float flex_t;
#define BOT_MAX_DROP 1.70f
#define JKBOT_SBX_ACTIVE 1

static int g_sbxActive = 0;
static int Bot_SbxActive(void) { return g_sbxActive; }

__EXTRACTED_MAX_DROP__

int main(void) {
    g_sbxActive = 0;
    assert(fabsf(Bot_MaxDropLimit() - 1.70f) < 1e-6f);
    g_sbxActive = 1;
    assert(fabsf(Bot_MaxDropLimit() - 4.85f) < 1e-6f);
    printf("PASS test_vanilla_invariance_guard_compiled\n");
    return 0;
}
"""


def extract_fn(text: str, prefix: str) -> str:
    start = 0
    while True:
        idx = text.find(prefix, start)
        assert idx >= 0, f"Missing definition for {prefix!r}"
        semi = text.find(";", idx)
        brace = text.find("{", idx)
        if semi >= 0 and (brace < 0 or semi < brace):
            start = semi + 1
            continue
        assert brace >= 0
        depth = 0
        i = brace
        while i < len(text):
            c = text[i]
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return text[idx : i + 1]
            i += 1
        raise ValueError(f"Unclosed brace in {prefix!r}")


def extract_added_file_from_patch(patch_path: Path, rel_path: str) -> str:
    """Reconstruct a newly added file (`--- /dev/null` or epoch 1969-12-31) from a unified diff."""
    lines = patch_path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    target_hdr = f"+++ b/{rel_path}"
    out: list[str] = []
    in_file = False
    in_hunk = False
    for line in lines:
        if line.startswith("+++ "):
            in_file = line.startswith(target_hdr) and (
                len(line) == len(target_hdr) + 1 or line[len(target_hdr)] in ("\t", "\n", " ")
            )
            in_hunk = False
            continue
        if not in_file:
            continue
        if line.startswith("diff ") or line.startswith("--- "):
            break
        if line.startswith("@@ "):
            in_hunk = True
            continue
        if in_hunk:
            if line.startswith("+"):
                out.append(line[1:])
            elif line.startswith(" "):
                out.append(line[1:])
    assert out, f"Failed to extract {rel_path} from {patch_path}"
    return "".join(out)


def run_pure_c_tests(sbx_h_text: str, label: str) -> str:
    with tempfile.TemporaryDirectory(prefix="sbx-nav-v165-pure-") as tmp:
        work = Path(tmp)
        ai_dir = work / "src/AI"
        ai_dir.mkdir(parents=True)
        (ai_dir / "jkBotSbx.h").write_text(sbx_h_text, encoding="utf-8")
        c_file = work / "test_sbx_nav.c"
        exe = work / "test_sbx_nav"
        c_file.write_text(C_HARNESS, encoding="utf-8")
        subprocess.run(
            [
                "gcc",
                "-std=c11",
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-DJKBOTSBX_PURE",
                f"-I{work / 'src'}",
                str(c_file),
                "-lm",
                "-o",
                str(exe),
            ],
            check=True,
        )
        out = subprocess.check_output([str(exe)], text=True)
        assert "ALL PURE SBX NAV TESTS PASSED" in out, f"{label}: {out}"
        return out


def run_for_tree(tree: Path) -> None:
    src_dir = tree / "src"
    ai_dir = src_dir / "AI"
    assert (ai_dir / "jkBotSbx.h").is_file(), f"Missing jkBotSbx.h in {tree}"
    out = run_pure_c_tests((ai_dir / "jkBotSbx.h").read_text(encoding="utf-8"), tree.name)
    print(f"[{tree.name}] pure tests:\n{out.strip()}")

    jkbot_c = (ai_dir / "jkBot.c").read_text(encoding="utf-8")
    combat_inc = (ai_dir / "jkBotCombat.inc").read_text(encoding="utf-8")
    navigate_inc = (ai_dir / "jkBotNavigate.inc").read_text(encoding="utf-8")
    navigation_inc = (ai_dir / "jkBotNavigation.inc").read_text(encoding="utf-8")
    force_inc = (ai_dir / "jkBotForce.inc").read_text(encoding="utf-8")
    sbx_inc = (ai_dir / "jkBotSbx.inc").read_text(encoding="utf-8")

    max_drop_fn = extract_fn(jkbot_c, "static inline flex_t Bot_MaxDropLimit(void)")
    with tempfile.TemporaryDirectory(prefix="sbx-nav-v165-vg-") as tmp:
        work = Path(tmp)
        vg_c = work / "test_vanilla_guard.c"
        vg_exe = work / "test_vanilla_guard"
        vg_c.write_text(VANILLA_GUARD_C_TEMPLATE.replace("__EXTRACTED_MAX_DROP__", max_drop_fn), encoding="utf-8")
        subprocess.run(
            ["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", str(vg_c), "-lm", "-o", str(vg_exe)],
            check=True,
        )
        out2 = subprocess.check_output([str(vg_exe)], text=True)
        print(f"[{tree.name}] {out2.strip()}")

    drop_lethal_fn = extract_fn(jkbot_c, "static int Bot_DropIsLethal(")
    assert "2.15f" in drop_lethal_fn and "Bot_Sbx" not in drop_lethal_fn
    clamp_fn = extract_fn(combat_inc, "static int Bot_ClampCombatMoveAgainstCliff(")
    assert "if (Bot_SbxActive())" in clamp_fn and "Bot_SbxClampCombatMove" in clamp_fn
    for fn_sig in (
        "static int Bot_GroundCorridor(",
        "static int Bot_RunSafeDrop(",
        "static inline int Bot_DropSafeForHealth(",
        "static int Bot_UnplannedCliffOrWaterDropEx(",
        "static int Bot_NearLethalDropDir(",
        "static int Bot_NearLethalDrop(",
        "static int Bot_BridgeRailClear(",
    ):
        assert "Bot_SbxActive()" in extract_fn(jkbot_c, fn_sig), f"{fn_sig} missing Bot_SbxActive() guard"
    guard_fn = extract_fn(navigate_inc, "static void Bot_GuardGround(")
    assert "Bot_SbxActive()" in guard_fn and "Bot_SbxGuardShouldBrake" in guard_fn
    assert "Bot_SbxActive()" in extract_fn(force_inc, "static flex_t Bot_ForceCost(")
    assert "Bot_SbxActive()" in extract_fn(force_inc, "static int Bot_RequestForce(")
    assert "Bot_MaxDropLimit()" in navigation_inc and "if (Bot_SbxActive())" in navigation_inc
    for sbx_sig in (
        "static int Bot_SbxSoftLandingTick(",
        "static int Bot_SbxLedgeRecovery(",
        "static void Bot_SbxPostMoveTick(",
        "static int Bot_SbxNeedsLandingManaReserve(",
        "static int Bot_SbxForceCombat(",
    ):
        assert "!Bot_SbxActive()" in extract_fn(sbx_inc, sbx_sig)[:300]
    print(f"[{tree.name}] PASS test_vanilla_invariance_guard (source + compiled)")


class SbxNavV165Tests(unittest.TestCase):
    def test_pure_c_physics_soft_landing_ceiling_and_anti_spam_both_patches(self) -> None:
        w_h = extract_added_file_from_patch(WASM_PATCH, "src/AI/jkBotSbx.h")
        n_h = extract_added_file_from_patch(NATIVE_PATCH, "src/AI/jkBotSbx.h")
        self.assertEqual(w_h, n_h, "jkBotSbx.h must be byte-for-byte identical between WASM and Native patches")
        run_pure_c_tests(w_h, "unified-v165.patch")

    def test_sbx_runtime_parity_and_vanilla_entry_guards(self) -> None:
        w_inc = extract_added_file_from_patch(WASM_PATCH, "src/AI/jkBotSbx.inc")
        n_inc = extract_added_file_from_patch(NATIVE_PATCH, "src/AI/jkBotSbx.inc")
        self.assertEqual(w_inc, n_inc, "jkBotSbx.inc must be byte-for-byte identical between WASM and Native patches")
        for sbx_sig in (
            "static int Bot_SbxSoftLandingTick(",
            "static int Bot_SbxLedgeRecovery(",
            "static void Bot_SbxPostMoveTick(",
            "static int Bot_SbxNeedsLandingManaReserve(",
            "static int Bot_SbxForceCombat(",
        ):
            self.assertIn("!Bot_SbxActive()", extract_fn(w_inc, sbx_sig)[:300])

    def test_compiled_vanilla_max_drop_invariance_from_patch(self) -> None:
        patch_text = WASM_PATCH.read_text(encoding="utf-8", errors="replace")
        self.assertIn("+static inline flex_t Bot_MaxDropLimit(void)", patch_text)
        idx = patch_text.index("+static inline flex_t Bot_MaxDropLimit(void)")
        chunk = []
        for ln in patch_text[idx:].splitlines():
            if not ln.startswith("+"):
                break
            chunk.append(ln[1:])
            if ln.strip() == "+}":
                break
        max_drop_fn = "\n".join(chunk)
        with tempfile.TemporaryDirectory(prefix="sbx-nav-v165-vg-") as tmp:
            work = Path(tmp)
            vg_c = work / "test_vanilla_guard.c"
            vg_exe = work / "test_vanilla_guard"
            vg_c.write_text(VANILLA_GUARD_C_TEMPLATE.replace("__EXTRACTED_MAX_DROP__", max_drop_fn), encoding="utf-8")
            subprocess.run(
                ["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", str(vg_c), "-lm", "-o", str(vg_exe)],
                check=True,
            )
            out = subprocess.check_output([str(vg_exe)], text=True)
            self.assertIn("PASS test_vanilla_invariance_guard_compiled", out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, action="append", help="Optional OpenJKDF2 source tree(s) to test directly")
    args = ap.parse_args()
    if args.source:
        for tree in args.source:
            run_for_tree(tree.resolve())
        return 0
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SbxNavV165Tests)
    res = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if res.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
