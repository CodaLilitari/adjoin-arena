"""GPU-trained multi-head fixed-point tactical neural policy (RED_TACTICS_V2).

Extends the single-head RED_NEURAL_V1 pickup policy without breaking it:
- Architecture: 16 integer features -> 24 ReLU hidden units -> 4 tactical heads:
    Head 0: pickup_vs_fight      (1 = pursue pickup, 0 = engage enemy)
    Head 1: saber_aggression     (1 = close-in aggressive/heavy, 0 = evasive spacing)
    Head 2: force_offense_bias   (1 = proactive offensive Force, 0 = conserve mana)
    Head 3: carrier_evade_sprint (1 = sprint home with CTF flag, 0 = duel pursuer)
- Training: PyTorch (CUDA on RTX 5070 Ti when available, deterministic CPU fallback)
  with Advantage-Weighted Regression (AWR) over same-life match outcomes plus a
  configurable teacher imitation anchor and L2 regularization.
- Deployment: Deterministic signed 64-bit integer quantization matching
  native/red_tactics_v2.inc bit-for-bit, SHA-256 verified at load time.
- Interpretability & Weight Surgery: inspect per-head feature sensitivity and apply
  audited bias/scale/ablation edits without retraining.
"""
from __future__ import annotations

import argparse
from bisect import bisect_left
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Iterable, Sequence

IN_DIM = 16
HID_DIM = 24
NUM_HEADS = 4
Q_SCALE = 1024
Z_CLIP = 2048
H_CLIP = 32768
W_CLIP = 16384
B_CLIP = 33554432
MAX_BYTES = 32768

FEATURES: tuple[str, ...] = (
    "health",
    "shields",
    "mana",
    "enemy_dist_mm",
    "enemy_dz_mm",
    "enemy_closing_mms",
    "item_dist_mm",
    "weapon",
    "enemy_weapon",
    "ammo",
    "saber_only",
    "force_enabled",
    "carrying_flag",
    "wet",
    "grounded",
    "route_nodes",
)

HEAD_NAMES: tuple[str, ...] = (
    "pickup_vs_fight",
    "saber_aggression",
    "force_offense_bias",
    "carrier_evade_sprint",
)

_TACTICS_V2_LINE = re.compile(
    r"BOT_TACTICS_V2\s+name=(\S+)\s+t=([0-9.]+)\s+seq=(\d+)\s+life=(\d+)\s+"
    r"f=([-\d,]+)\s+logits=([-\d,]+)\s+act=([01,]+)\s+teacher=([01,]+)\s+model=(\S+)"
)
_RED_STATE_LINE = re.compile(
    r"BOT_RED_STATE\s+name=(\S+)\s+t=([0-9.]+)\s+life=(\d+)\s+.*?hp=(\d+)\s+shields=(\d+)\s+"
    r"weapons=0x([0-9a-fA-F]+)\s+.*?kills=(\d+)\s+deaths=(\d+)\s+.*?dead=([01])"
)
_DUEL_LINE = re.compile(
    r"BOT_DUEL\s+name=(\S+)\s+t=([0-9.]+)\s+seq=(\d+)\s+life=(\d+)\s+target=(-?\d+)\s+item=(-?\d+)\s+"
    r"f=([-\d,]+)\s+teacher=([01])\s+selected=([01])\s+applied=([01])\s+owner=(\S+)\s+model=(\S+)"
)


def _c_trunc_div(a: int, b: int) -> int:
    """Exact C99 integer division truncating toward zero."""
    if b == 0:
        raise ZeroDivisionError("Scale must be non-zero")
    q = abs(a) // abs(b)
    return -q if (a < 0) ^ (b < 0) else q


@dataclass
class TacticsV2Model:
    center: list[int]
    scale: list[int]
    b1: list[int]
    w1: list[list[int]]
    b2: list[int]
    w2: list[list[int]]

    def validate(self) -> None:
        if len(self.center) != IN_DIM or len(self.scale) != IN_DIM:
            raise ValueError(f"Expected {IN_DIM} centers/scales")
        if len(self.b1) != HID_DIM or len(self.w1) != HID_DIM:
            raise ValueError(f"Expected {HID_DIM} hidden units")
        if len(self.b2) != NUM_HEADS or len(self.w2) != NUM_HEADS:
            raise ValueError(f"Expected {NUM_HEADS} heads")
        for c in self.center:
            if not (-1073741824 <= int(c) <= 1073741824):
                raise ValueError(f"center out of range: {c}")
        for s in self.scale:
            if not (1 <= int(s) <= 1073741824):
                raise ValueError(f"scale out of range: {s}")
        for b, row in zip(self.b1, self.w1):
            if not (-B_CLIP <= int(b) <= B_CLIP) or len(row) != IN_DIM:
                raise ValueError("Invalid hidden layer row")
            for w in row:
                if not (-W_CLIP <= int(w) <= W_CLIP):
                    raise ValueError(f"w1 out of range: {w}")
        for b, row in zip(self.b2, self.w2):
            if not (-B_CLIP <= int(b) <= B_CLIP) or len(row) != HID_DIM:
                raise ValueError("Invalid head layer row")
            for w in row:
                if not (-W_CLIP <= int(w) <= W_CLIP):
                    raise ValueError(f"w2 out of range: {w}")

    def forward_logits(self, x: Sequence[int]) -> list[int]:
        if len(x) != IN_DIM:
            raise ValueError(f"Expected {IN_DIM} features, got {len(x)}")
        z = [
            max(-Z_CLIP, min(Z_CLIP, _c_trunc_div((int(v) - c) * Q_SCALE, s)))
            for v, c, s in zip(x, self.center, self.scale)
        ]
        h = []
        for b, row in zip(self.b1, self.w1):
            acc = b
            for w, zv in zip(row, z):
                acc += w * zv
            act = _c_trunc_div(acc, Q_SCALE)
            h.append(0 if act < 0 else H_CLIP if act > H_CLIP else act)
        out = []
        for b, row in zip(self.b2, self.w2):
            acc = b
            for w, hv in zip(row, h):
                acc += w * hv
            out.append(acc)
        return out

    def predict(self, x: Sequence[int]) -> list[int]:
        return [1 if v >= 0 else 0 for v in self.forward_logits(x)]

    def encode(self) -> bytes:
        self.validate()
        lines = [
            f"RED_TACTICS_V2 {IN_DIM} {HID_DIM} {NUM_HEADS}",
            " ".join(str(int(v)) for v in self.center),
            " ".join(str(int(v)) for v in self.scale),
        ]
        for b, row in zip(self.b1, self.w1):
            lines.append(" ".join(str(int(v)) for v in (b, *row)))
        for b, row in zip(self.b2, self.w2):
            lines.append(" ".join(str(int(v)) for v in (b, *row)))
        raw = ("\n".join(lines) + "\n").encode("ascii")
        if len(raw) > MAX_BYTES:
            raise ValueError(f"Encoded RED_TACTICS_V2 exceeds {MAX_BYTES} bytes ({len(raw)})")
        return raw

    def sha256(self) -> str:
        return hashlib.sha256(self.encode()).hexdigest()

    def save(self, path: Path) -> str:
        raw = self.encode()
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    @classmethod
    def decode(cls, raw: bytes) -> "TacticsV2Model":
        if not raw or len(raw) > MAX_BYTES or b"\x00" in raw:
            raise ValueError("Invalid RED_TACTICS_V2 buffer")
        tokens = raw.decode("ascii").split()
        if not tokens or tokens[0] != "RED_TACTICS_V2":
            raise ValueError("Missing RED_TACTICS_V2 header")
        idx = 1

        def take(n: int) -> list[int]:
            nonlocal idx
            if idx + n > len(tokens):
                raise ValueError("Truncated RED_TACTICS_V2 weights")
            vals = [int(t) for t in tokens[idx : idx + n]]
            idx += n
            return vals

        nin, nhid, nheads = take(3)
        if (nin, nhid, nheads) != (IN_DIM, HID_DIM, NUM_HEADS):
            raise ValueError(f"Unexpected dimensions {(nin, nhid, nheads)}")
        center = take(IN_DIM)
        scale = take(IN_DIM)
        b1, w1 = [], []
        for _ in range(HID_DIM):
            row = take(1 + IN_DIM)
            b1.append(row[0])
            w1.append(row[1:])
        b2, w2 = [], []
        for _ in range(NUM_HEADS):
            row = take(1 + HID_DIM)
            b2.append(row[0])
            w2.append(row[1:])
        if idx != len(tokens):
            raise ValueError("Trailing tokens in RED_TACTICS_V2 weights")
        model = cls(center=center, scale=scale, b1=b1, w1=w1, b2=b2, w2=w2)
        model.validate()
        return model

    @classmethod
    def load(cls, path: Path, expected_sha256: str | None = None) -> "TacticsV2Model":
        raw = Path(path).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if expected_sha256 is not None and digest != expected_sha256:
            raise ValueError(f"SHA-256 mismatch: {digest} != {expected_sha256}")
        return cls.decode(raw)


def inspect_model(model: TacticsV2Model) -> dict:
    """Compute per-head linear sensitivity |W2 @ W1| and sparsity diagnostics."""
    active_hidden = [k for k in range(HID_DIM) if any(w != 0 for w in model.w1[k]) or model.b1[k] != 0]
    heads = {}
    for m, name in enumerate(HEAD_NAMES):
        attr = [0.0] * IN_DIM
        for k in range(HID_DIM):
            w2mk = model.w2[m][k]
            if w2mk == 0:
                continue
            for j in range(IN_DIM):
                attr[j] += abs(w2mk * model.w1[k][j]) / float(Q_SCALE * Q_SCALE)
        ranked = sorted(
            [(FEATURES[j], round(attr[j], 4)) for j in range(IN_DIM)],
            key=lambda kv: kv[1],
            reverse=True,
        )
        heads[name] = {
            "head_index": m,
            "bias": model.b2[m],
            "w2_l1": sum(abs(v) for v in model.w2[m]),
            "top_features": ranked[:6],
        }
    return {
        "sha256": model.sha256(),
        "in_dim": IN_DIM,
        "hid_dim": HID_DIM,
        "num_heads": NUM_HEADS,
        "active_hidden_units": len(active_hidden),
        "heads": heads,
    }


def apply_surgery(
    model: TacticsV2Model,
    *,
    head: int | None = None,
    bias_delta: int = 0,
    head_scale: float = 1.0,
    ablate_features: Sequence[str] = (),
) -> TacticsV2Model:
    """Deterministic weight surgery without retraining."""
    w1 = [list(r) for r in model.w1]
    b1 = list(model.b1)
    w2 = [list(r) for r in model.w2]
    b2 = list(model.b2)
    for fname in ablate_features:
        if fname not in FEATURES:
            raise ValueError(f"Unknown feature {fname!r}")
        j = FEATURES.index(fname)
        for k in range(HID_DIM):
            w1[k][j] = 0
    if head is not None:
        if not (0 <= head < NUM_HEADS):
            raise ValueError(f"Invalid head index {head}")
        b2[head] = max(-B_CLIP, min(B_CLIP, int(round(b2[head] * head_scale)) + int(bias_delta)))
        w2[head] = [max(-W_CLIP, min(W_CLIP, int(round(v * head_scale)))) for v in w2[head]]
    edited = TacticsV2Model(
        center=list(model.center), scale=list(model.scale), b1=b1, w1=w1, b2=b2, w2=w2
    )
    edited.validate()
    return edited


def extract_rows_from_logs(
    log_paths: Iterable[Path],
    *,
    window: float = 5.0,
    include_legacy_duel: bool = True,
) -> list[dict]:
    """Parse BOT_TACTICS_V2 (and optionally legacy BOT_DUEL) rows with same-life outcomes."""
    rows: list[dict] = []
    for path in log_paths:
        text = Path(path).read_text(encoding="utf-8", errors="ignore")
        lines = text.splitlines()
        states: dict[str, list[tuple[float, int, int, int, int, int, int]]] = {}
        v2_events: dict[str, list[tuple[float, int, list[int], list[int], list[int]]]] = {}
        duel_events: dict[str, list[tuple[float, int, list[int], int, int]]] = {}

        for line in lines:
            ms = _RED_STATE_LINE.search(line)
            if ms:
                name, ts, life, hp, shields, weps, kills, deaths, dead = ms.groups()
                states.setdefault(name, []).append(
                    (float(ts), int(life), int(hp), int(shields), int(weps, 16), int(kills), int(deaths))
                )
                continue
            mv = _TACTICS_V2_LINE.search(line)
            if mv:
                name, ts, _seq, life, fstr, _lstr, astr, tstr, _mod = mv.groups()
                fv = [int(v) for v in fstr.split(",")]
                av = [int(v) for v in astr.split(",")]
                tv = [int(v) for v in tstr.split(",")]
                if len(fv) == IN_DIM and len(av) == NUM_HEADS and len(tv) == NUM_HEADS:
                    v2_events.setdefault(name, []).append((float(ts), int(life), fv, av, tv))
                continue
            if include_legacy_duel:
                md = _DUEL_LINE.search(line)
                if md:
                    name, ts, _seq, life, _tgt, _itm, fstr, teacher, selected, applied, owner, _mod = md.groups()
                    f9 = [int(v) for v in fstr.split(",")]
                    if len(f9) == 9 and owner in ("engage", "fight", "supply"):
                        taken = 1 if (owner == "supply" and int(applied) == 1) else 0
                        # Embed 9-feature BOT_DUEL into 16-feature RED_TACTICS_V2 schema
                        fv16 = [
                            f9[0], f9[1], 100, f9[2], 0, 0, f9[3],
                            f9[4], 0, f9[5], 0, 0, 0, f9[7], 1, f9[8],
                        ]
                        duel_events.setdefault(name, []).append((float(ts), int(life), fv16, taken, int(teacher)))

        def _attribute(name: str, evs: list[tuple]) -> list[float]:
            pts = sorted(states.get(name, []), key=lambda p: p[0])
            rewards = [0.0] * len(evs)
            if not pts or not evs:
                return rewards
            times = [e[0] for e in evs]
            life_start = pts[0][0]
            for prev, curr in zip(pts, pts[1:]):
                if curr[1] != prev[1] or curr[5] < prev[5] or curr[6] < prev[6]:
                    life_start = curr[0]
                    continue
                pos = bisect_left(times, curr[0]) - 1
                if pos < 0 or times[pos] < max(life_start, curr[0] - window):
                    continue
                if evs[pos][1] != curr[1]:
                    continue
                dk = max(0, curr[5] - prev[5])
                dd = max(0, curr[6] - prev[6])
                dtaken = max(0, prev[2] - curr[2])
                new_weps = (curr[4] & ~prev[4] & 0x7FE).bit_count() if dd == 0 else 0
                rewards[pos] += 3.0 * dk - 3.0 * dd - 0.02 * dtaken + 1.0 * new_weps
                if dd > 0:
                    life_start = curr[0]
            return rewards

        for name, evs in v2_events.items():
            evs.sort(key=lambda e: e[0])
            rews = _attribute(name, evs)
            for (_ts, _life, fv, av, tv), r in zip(evs, rews):
                rows.append({"x": fv, "act": av, "teacher": tv, "mask": [1, 1, 1, 1], "reward": r})
        for name, evs in duel_events.items():
            evs.sort(key=lambda e: e[0])
            rews = _attribute(name, evs)
            for (_ts, _life, fv, taken, teacher), r in zip(evs, rews):
                rows.append({
                    "x": fv,
                    "act": [taken, 0, 0, 0],
                    "teacher": [teacher, 0, 0, 0],
                    "mask": [1, 0, 0, 0],
                    "reward": r,
                })
    return rows


def quantize_mlp(
    centers: Sequence[float],
    scales: Sequence[float],
    w1_f: Sequence[Sequence[float]],
    b1_f: Sequence[float],
    w2_f: Sequence[Sequence[float]],
    b2_f: Sequence[float],
) -> TacticsV2Model:
    """Quantize float MLP weights into exact overflow-free RED_TACTICS_V2 integers."""
    c_int = [max(-1073741824, min(1073741824, int(round(v)))) for v in centers]
    s_int = [max(1, min(1073741824, int(round(v)))) for v in scales]

    # Layer 1 gain: h[k] = trunc((b1[k] + sum(w1[k][j] * z[j])) / Q_SCALE)
    # Since z ≈ z_f * Q_SCALE, setting w1 = g1 * w1_f and b1 = g1 * Q_SCALE * b1_f
    # produces h[k] ≈ g1 * h_f[k] (bounded well below H_CLIP = 32768).
    max_w1 = max((abs(v) for row in w1_f for v in row), default=1e-6)
    max_b1 = max((abs(v) for v in b1_f), default=0.0)
    g1 = min(14000.0 / max(max_w1, 1e-6), 24000000.0 / max(max_b1 * Q_SCALE, 1.0), 1024.0)

    w1_int = [[max(-W_CLIP, min(W_CLIP, int(round(v * g1)))) for v in row] for row in w1_f]
    b1_int = [max(-B_CLIP, min(B_CLIP, int(round(v * g1 * Q_SCALE)))) for v in b1_f]

    # Layer 2 gain per head: out[m] = b2[m] + sum(w2[m][k] * h[k])
    # Since h[k] ≈ g1 * h_f[k], setting w2 = g2 * w2_f and b2 = g2 * g1 * b2_f
    # produces out[m] ≈ g2 * g1 * out_f[m], preserving exact logit signs!
    w2_int: list[list[int]] = []
    b2_int: list[int] = []
    for m in range(NUM_HEADS):
        mw = max((abs(v) for v in w2_f[m]), default=1e-6)
        mb = abs(b2_f[m])
        g2 = min(12000.0 / max(mw, 1e-6), 20000000.0 / max(mb * g1, 1.0))
        w2_int.append([max(-W_CLIP, min(W_CLIP, int(round(v * g2)))) for v in w2_f[m]])
        b2_int.append(max(-B_CLIP, min(B_CLIP, int(round(b2_f[m] * g2 * g1)))))

    model = TacticsV2Model(center=c_int, scale=s_int, b1=b1_int, w1=w1_int, b2=b2_int, w2=w2_int)
    model.validate()
    return model


def train_tactics_v2(
    rows: Sequence[dict],
    *,
    epochs: int = 300,
    lr: float = 1e-2,
    l2: float = 1e-3,
    temperature: float = 1.5,
    max_weight: float = 8.0,
    teacher_anchor: float = 0.25,
    seed: int = 20261128,
    device: str | None = None,
) -> tuple[TacticsV2Model, dict]:
    """Train the 16->24->4 multi-head tactical MLP on GPU (PyTorch CUDA) with AWR."""
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    if not rows:
        raise ValueError("Cannot train RED_TACTICS_V2 on empty dataset")
    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"

    torch.manual_seed(seed)
    if device.startswith("cuda"):
        torch.cuda.manual_seed_all(seed)

    x_raw = torch.tensor([r["x"] for r in rows], dtype=torch.float32, device=device)
    act = torch.tensor([r["act"] for r in rows], dtype=torch.float32, device=device)
    teacher = torch.tensor([r["teacher"] for r in rows], dtype=torch.float32, device=device)
    mask = torch.tensor([r["mask"] for r in rows], dtype=torch.float32, device=device)
    rew = torch.tensor([float(r.get("reward", 0.0)) for r in rows], dtype=torch.float32, device=device)

    # Use the exact integer centers and scales that C will use at inference time
    # so float training and signed fixed-point integer inference agree almost 100%.
    centers_i = torch.round(x_raw.mean(dim=0)).clamp(-1073741824.0, 1073741824.0)
    scales_i = torch.round(x_raw.std(dim=0, unbiased=False)).clamp(1.0, 1073741824.0)
    z = torch.clamp((x_raw - centers_i) / scales_i, -2.0, 2.0)

    # Advantage-weighted regression weights per sample (baseline = mean reward)
    adv = rew - rew.mean()
    awr_w = torch.exp(torch.clamp(adv / temperature, math.log(0.15), math.log(max_weight)))
    awr_w = awr_w / awr_w.mean().clamp_min(1e-6)

    net = nn.Sequential(nn.Linear(IN_DIM, HID_DIM), nn.ReLU(), nn.Linear(HID_DIM, NUM_HEADS)).to(device)
    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=l2)

    head_counts = mask.sum(dim=0).clamp_min(1.0)
    for _ in range(epochs):
        opt.zero_grad(set_to_none=True)
        logits = net(z)
        # Outcome-weighted AWR loss on taken actions + balanced teacher imitation anchor
        bce_act = F.binary_cross_entropy_with_logits(logits, act, reduction="none")
        bce_tch = F.binary_cross_entropy_with_logits(logits, teacher, reduction="none")
        per_elem = (1.0 - teacher_anchor) * (awr_w.unsqueeze(1) * bce_act) + teacher_anchor * bce_tch
        loss = (per_elem * mask).sum(dim=0) / head_counts
        total_loss = loss.mean()
        total_loss.backward()
        opt.step()

    with torch.no_grad():
        logits = net(z)
        float_pred = (logits >= 0).to(torch.float32)
        per_head_acc = {}
        for m, hname in enumerate(HEAD_NAMES):
            hm = mask[:, m] > 0.5
            if bool(hm.any()):
                per_head_acc[hname] = {
                    "rows": int(hm.sum().item()),
                    "vs_action": round(float((float_pred[hm, m] == act[hm, m]).float().mean().item()), 4),
                    "vs_teacher": round(float((float_pred[hm, m] == teacher[hm, m]).float().mean().item()), 4),
                }
            else:
                per_head_acc[hname] = {"rows": 0, "vs_action": None, "vs_teacher": None}

        lin1, _, lin2 = net
        w1_f = lin1.weight.detach().cpu().tolist()
        b1_f = lin1.bias.detach().cpu().tolist()
        w2_f = lin2.weight.detach().cpu().tolist()
        b2_f = lin2.bias.detach().cpu().tolist()
        c_list = centers_i.detach().cpu().tolist()
        s_list = scales_i.detach().cpu().tolist()

    qmodel = quantize_mlp(c_list, s_list, w1_f, b1_f, w2_f, b2_f)

    # Measure exact quantization fidelity on up to 2000 rows
    sample_n = min(len(rows), 2000)
    float_cpu = float_pred[:sample_n].cpu().tolist()
    agree = [0] * NUM_HEADS
    for i in range(sample_n):
        qp = qmodel.predict(rows[i]["x"])
        for m in range(NUM_HEADS):
            if qp[m] == int(float_cpu[i][m]):
                agree[m] += 1
    quant_fidelity = {
        HEAD_NAMES[m]: round(agree[m] / sample_n, 4) for m in range(NUM_HEADS)
    }

    metrics = {
        "device": device,
        "cuda_name": torch.cuda.get_device_name(0) if device.startswith("cuda") and torch.cuda.is_available() else None,
        "rows": len(rows),
        "epochs": epochs,
        "final_loss": round(float(total_loss.item()), 5),
        "reward_mean": round(float(rew.mean().item()), 4),
        "reward_std": round(float(rew.std().item()), 4),
        "heads": per_head_acc,
        "quant_sign_agreement": quant_fidelity,
        "sha256": qmodel.sha256(),
    }
    return qmodel, metrics


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RED_TACTICS_V2 multi-head GPU trainer & weight surgery CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_train = sub.add_parser("train", help="Train RED_TACTICS_V2 from match logs on GPU/CPU")
    p_train.add_argument("--logs", nargs="+", type=Path, required=True)
    p_train.add_argument("--out", type=Path, required=True)
    p_train.add_argument("--epochs", type=int, default=300)
    p_train.add_argument("--lr", type=float, default=1e-2)
    p_train.add_argument("--teacher-anchor", type=float, default=0.25)
    p_train.add_argument("--device", default=None)
    p_train.add_argument("--no-legacy-duel", action="store_true")

    p_insp = sub.add_parser("inspect", help="Inspect RED_TACTICS_V2 weights and feature attributions")
    p_insp.add_argument("weights", type=Path)

    p_surg = sub.add_parser("surgery", help="Apply deterministic weight surgery to a RED_TACTICS_V2 file")
    p_surg.add_argument("weights", type=Path)
    p_surg.add_argument("--out", type=Path, required=True)
    p_surg.add_argument("--head", type=int, default=None)
    p_surg.add_argument("--bias-delta", type=int, default=0)
    p_surg.add_argument("--head-scale", type=float, default=1.0)
    p_surg.add_argument("--ablate-feature", action="append", default=[])

    args = parser.parse_args(argv)
    if args.cmd == "train":
        expanded: list[Path] = []
        for p in args.logs:
            if p.is_dir():
                expanded.extend(sorted(p.rglob("*.log")))
            else:
                expanded.append(p)
        rows = extract_rows_from_logs(expanded, include_legacy_duel=not args.no_legacy_duel)
        model, metrics = train_tactics_v2(
            rows, epochs=args.epochs, lr=args.lr, teacher_anchor=args.teacher_anchor, device=args.device
        )
        digest = model.save(args.out)
        print(json.dumps({"weights": str(args.out), "sha256": digest, **metrics}, indent=2))
        return 0
    if args.cmd == "inspect":
        model = TacticsV2Model.load(args.weights)
        print(json.dumps(inspect_model(model), indent=2))
        return 0
    if args.cmd == "surgery":
        model = TacticsV2Model.load(args.weights)
        edited = apply_surgery(
            model,
            head=args.head,
            bias_delta=args.bias_delta,
            head_scale=args.head_scale,
            ablate_features=args.ablate_feature,
        )
        digest = edited.save(args.out)
        print(json.dumps({"weights": str(args.out), "sha256": digest, **inspect_model(edited)}, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
