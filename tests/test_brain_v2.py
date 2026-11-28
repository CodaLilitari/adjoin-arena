"""Unit tests for bots.brain_v2 (RED_TACTICS_V2 GPU/CPU training, surgery, log extraction)."""
import json
from pathlib import Path
import random
import tempfile
import unittest

from bots.brain_v2 import (
    FEATURES,
    HEAD_NAMES,
    HID_DIM,
    IN_DIM,
    NUM_HEADS,
    TacticsV2Model,
    apply_surgery,
    extract_rows_from_logs,
    inspect_model,
    main as cli_main,
    train_tactics_v2,
)

try:
    import torch
    HAS_TORCH = True
except ImportError:
    HAS_TORCH = False


class BrainV2Tests(unittest.TestCase):
    def _sample_model(self) -> TacticsV2Model:
        rng = random.Random(7)
        return TacticsV2Model(
            center=[50] * IN_DIM,
            scale=[100] * IN_DIM,
            b1=[rng.randint(-1000, 1000) for _ in range(HID_DIM)],
            w1=[[rng.randint(-500, 500) for _ in range(IN_DIM)] for _ in range(HID_DIM)],
            b2=[0, 100, -100, 50],
            w2=[[rng.randint(-500, 500) for _ in range(HID_DIM)] for _ in range(NUM_HEADS)],
        )

    def test_encode_decode_inspect_and_surgery(self):
        model = self._sample_model()
        raw = model.encode()
        self.assertEqual(TacticsV2Model.decode(raw), model)
        info = inspect_model(model)
        self.assertEqual(info["sha256"], model.sha256())
        self.assertEqual(set(info["heads"].keys()), set(HEAD_NAMES))

        # Surgery: ablate health + shift head 1 bias
        edited = apply_surgery(model, head=1, bias_delta=50000, ablate_features=("health",))
        self.assertEqual(edited.b2[1], model.b2[1] + 50000)
        for k in range(HID_DIM):
            self.assertEqual(edited.w1[k][FEATURES.index("health")], 0)
        # Changing health input must no longer alter any output logit!
        x_a = [10] + [100] * (IN_DIM - 1)
        x_b = [190] + [100] * (IN_DIM - 1)
        self.assertEqual(edited.forward_logits(x_a), edited.forward_logits(x_b))

    def test_log_extraction_v2_and_legacy_duel(self):
        log_text = "\n".join([
            "BOT_RED_STATE name=Bot_A t=1.0000 life=1 game_ms=1000 mono_ns=1 hp=100 shields=50 weapons=0x404 weapon=2 energy=100 power=0 rails=0 thermal=0 seqcharges=0 kills=0 deaths=0 target=1 dead=0",
            "BOT_TACTICS_V2 name=Bot_A t=1.5000 seq=1 life=1 f=100,50,120,400,0,50,800,10,10,0,1,1,0,0,1,3 logits=1024,1024,-1024,1024 act=1,1,0,1 teacher=1,1,0,1 model=teacher game_ms=1500",
            "BOT_RED_STATE name=Bot_A t=2.0000 life=1 game_ms=2000 mono_ns=2 hp=80 shields=50 weapons=0x404 weapon=2 energy=100 power=0 rails=0 thermal=0 seqcharges=0 kills=1 deaths=0 target=1 dead=0",
            "BOT_DUEL name=Bot_A t=8.0000 seq=2 life=1 target=1 item=5 f=80,50,600,300,2,50,0,0,2 teacher=1 selected=1 applied=1 owner=supply model=teacher forward=1.0 slide=0.0 fire1=0 fire2=0 pid=1 mono_ns=3 game_ms=8000",
            "BOT_RED_STATE name=Bot_A t=8.5000 life=1 game_ms=8500 mono_ns=4 hp=80 shields=50 weapons=0x424 weapon=5 energy=100 power=0 rails=0 thermal=0 seqcharges=0 kills=1 deaths=0 target=1 dead=0",
        ])
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "seat.log"
            p.write_text(log_text, encoding="utf-8")
            rows = extract_rows_from_logs([p])
            self.assertEqual(len(rows), 2)
            # First row: kill (+3.0) and damage taken 20 (-0.4) => +2.6
            self.assertEqual(rows[0]["mask"], [1, 1, 1, 1])
            self.assertAlmostEqual(rows[0]["reward"], 2.6, places=4)
            # Second row: legacy BOT_DUEL embedded into head 0 with acquired_weapon (+1.0)
            self.assertEqual(rows[1]["mask"], [1, 0, 0, 0])
            self.assertAlmostEqual(rows[1]["reward"], 1.0, places=4)

    @unittest.skipUnless(HAS_TORCH, "PyTorch required for GPU/CPU MLP training test")
    def test_train_quantize_and_cli_roundtrip(self):
        rng = random.Random(42)
        rows = []
        for _ in range(240):
            hp = rng.randint(10, 100)
            dist = rng.randint(100, 3000)
            mana = rng.randint(0, 200)
            carry = rng.randint(0, 1)
            x = [hp, 50, mana, dist, 0, 0, rng.randint(100, 2000), 2, 2, 50, 0, 1, carry, 0, 1, 4]
            # Separable synthetic tactical signals across all 4 heads
            y0 = 1 if hp < 50 else 0
            y1 = 1 if dist < 1200 else 0
            y2 = 1 if mana > 100 else 0
            y3 = 1 if carry == 1 else 0
            rows.append({"x": x, "act": [y0, y1, y2, y3], "teacher": [y0, y1, y2, y3], "mask": [1, 1, 1, 1], "reward": 2.0})

        model, metrics = train_tactics_v2(rows, epochs=120, lr=2e-2, seed=123)
        for hname in HEAD_NAMES:
            self.assertGreaterEqual(metrics["heads"][hname]["vs_action"], 0.90)
            self.assertGreaterEqual(metrics["quant_sign_agreement"][hname], 0.95)

        with tempfile.TemporaryDirectory() as tmp:
            w1 = Path(tmp) / "v2.weights"
            w2 = Path(tmp) / "v2_surg.weights"
            sha = model.save(w1)
            loaded = TacticsV2Model.load(w1, expected_sha256=sha)
            self.assertEqual(loaded, model)
            self.assertEqual(cli_main(["inspect", str(w1)]), 0)
            self.assertEqual(cli_main(["surgery", str(w1), "--out", str(w2), "--head", "0", "--bias-delta", "128"]), 0)
            self.assertTrue(w2.is_file())

    def test_shipped_gen2_weights_decode_and_match_sha(self):
        weights_path = Path(__file__).resolve().parents[1] / "bots/models/red_tactics_v2_gen2.weights"
        expected = "9558fbf0b7d78f48dc4b59060206e3369bd83e47cfdc64fb0d55dc3e6669d986"
        model = TacticsV2Model.load(weights_path, expected_sha256=expected)
        info = inspect_model(model)
        self.assertEqual(info["sha256"], expected)
        self.assertEqual(info["active_hidden_units"], HID_DIM)


if __name__ == "__main__":
    unittest.main()
