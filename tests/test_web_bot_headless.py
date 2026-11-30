"""PR4 headless launcher and hosted seat. Wren (AI collaborator, via Grok Bot)."""
import tempfile
import unittest
from pathlib import Path

from web_bots import headless as H
from web_bots.join_room import ZONE_RELAY

LOCAL = "ws://127.0.0.1:18080/relay"


class Seats(unittest.TestCase):
    def test_parse_seats_limits(self):
        self.assertEqual(H.parse_seats("red,biddy"), ["red", "biddy"])
        self.assertEqual(H.parse_seats("", host_seat="lily"), [])
        for bad, kw in (("", {}), ("red,red", {}), ("nobody", {}), ("lily,red", {"host_seat": "lily"}),
                        (",".join(["red"] * 1), {"host_seat": "lily", "max_players": 1})):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                H.parse_seats(bad, **kw)
        with self.assertRaises(ValueError):
            H.parse_seats(",".join(list(H.ROOM_PLAYERS)[1:8]), host_seat="lily", max_players=6)

    def test_find_hosted_requires_one_exact_room(self):
        games = [dict(id=3, name="Canyon_A", max=12), dict(id=4, name="Canyon_B", max=12)]
        self.assertEqual(H.find_hosted(games, "Canyon_A", 12), 3)
        self.assertIsNone(H.find_hosted(games, "Canyon_A", 4))
        self.assertIsNone(H.find_hosted(games + [dict(id=5, name="Canyon_A", max=12)], "Canyon_A", 12))


class Validation(unittest.TestCase):
    def test_separate_chat_taunts_and_host_rules(self):
        args = self.parse("host", "--relay", LOCAL, "--private-duels", "--companion-chat",
                          "--no-taunts", *self.common())
        self.assertTrue(args.private_duels and args.companion_chat and args.no_taunts)
        join = self.parse("join", "--relay", LOCAL, "--room-id", "23", *self.common())
        self.assertFalse(join.companion_chat or join.no_taunts)
        self.assertFalse(hasattr(join, "private_duels"))
        self.assertFalse(hasattr(join, "hit_rules"))
        self.assertEqual(args.hit_rules, "classic")
        hwys = self.parse("host", "--relay", LOCAL, "--hit-rules", "hit-what-you-see", *self.common())
        self.assertEqual(hwys.hit_rules, "hit-what-you-see")
        self.assertFalse(args.nf_saber_entry or join.nf_saber_entry)
        for options in (("host",), ("join", "--room-id", "23")):
            opted = self.parse(*options, "--relay", LOCAL, "--nf-saber-entry", *self.common())
            self.assertTrue(opted.nf_saber_entry)

    def parse(self, *argv):
        parser = H.build_parser()
        args = parser.parse_args(list(argv))
        H.validate(args, parser)
        return args

    def common(self):
        return ["--seats", "red,lilivane", "--data", "/tmp", "--runtime", "/tmp"]

    def test_public_host_needs_confirmation(self):
        with self.assertRaises(SystemExit):
            self.parse("host", "--relay", ZONE_RELAY, *self.common())
        args = self.parse("host", "--relay", ZONE_RELAY, "--public-room", *self.common())
        self.assertEqual(args.max_players, 12)
        self.assertEqual(args.map, "m10.jkl")
        self.assertEqual(args.mode, "ff-guns")

    def test_host_isolated_empty_seats_and_perf_flags(self):
        args = self.parse("host", "--relay", LOCAL, "--host-seat", "lily", "--seats", "",
                          "--data", "/tmp", "--runtime", "/tmp", "--fps-cap", "20", "--raster-threads", "1")
        self.assertEqual(args.seat_list, [])
        self.assertEqual(args.fps_cap, 20.0)
        self.assertEqual(args.raster_threads, 1)
        self.assertTrue(args.exit_on_drop)

    def test_host_selects_stock_ctf_and_custom_episodes(self):
        for flags, expected in ((["--episode", "JK1CTF"], ("JK1CTF", "c1.jkl")),
                                (["--episode-gob", "/maps/JHS.gob", "--map", "jhs.jkl"], ("JHS", "jhs.jkl"))):
            args = self.parse("host", "--relay", LOCAL, *self.common(), *flags)
            self.assertEqual((args.episode, args.map), expected)
        with self.assertRaises(SystemExit):
            self.parse("host", "--relay", LOCAL, *self.common(), "--episode", "../oops")

    def test_local_host_and_bad_values(self):
        self.assertEqual(self.parse("host", "--relay", LOCAL, *self.common()).seat_list, ["red", "lilivane"])
        for extra in (["--max-players", "1"], ["--max-players", "17"], ["--map", "../x.jkl"],
                      ["--room-name", "has space"], ["--adaptive-lily", "--host-seat", "red", "--seats", "biddy"]):
            with self.subTest(extra=extra), self.assertRaises(SystemExit):
                self.parse("host", "--relay", LOCAL, *self.common(), *extra)
        with self.assertRaises(SystemExit):
            self.parse("join", "--relay", "ws://localhost:1/relay", "--room-id", "4", *self.common())


class BrowserBridge(unittest.TestCase):
    def test_client_forwards_every_plain_command(self):
        """CP_TACTICS (21) was silently dropped in the page; the coach saw only 'unconfirmed'."""
        import re
        from bots.companion import KINDS, LILY_COMMANDS
        text = (Path(H.__file__).parent / "client.js").read_text()
        plain = re.search(r"const allowed = \[([0-9,]+)\]\.includes\(data\[5\]\)", text)
        lily = re.search(r"adaptiveLily && \[([0-9,]+)\]\.includes\(data\[5\]\)\);", text)
        self.assertEqual({int(x) for x in plain.group(1).split(",")},
                         set(KINDS.values()) - set(LILY_COMMANDS.values()))
        self.assertEqual({int(x) for x in lily.group(1).split(",")}, set(LILY_COMMANDS.values()))


class HostedSeat(unittest.TestCase):
    def test_hosted_boot_environment(self):
        from web_bots.serve import Host
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup)
        root = Path(d.name)
        data = root / "JK"
        for name in ("resource/Res1hi.gob", "resource/Res2.gob", "resource/jk_.cd", "episode/JK1MP.gob"):
            (data / name).parent.mkdir(parents=True, exist_ok=True); (data / name).write_bytes(b"x")
        engine = root / "engine"; engine.mkdir()
        for name in ("openjkdf2.js", "openjkdf2.wasm"):
            (engine / name).write_bytes(b"x")
        hosted = H.HostedRoom(LOCAL, "lily", 12, "m10.jkl", "Canyon_T")
        host = Host(data, engine, root / "run", "Canyon_T", None, False, "ff-guns", hosted=hosted)
        self.addCleanup(host.close)
        self.assertEqual(tuple(host.seats), ("lily",))
        self.assertEqual(host.outside_relay, LOCAL)
        import asyncio
        from types import SimpleNamespace
        page = asyncio.run(host.page(SimpleNamespace(match_info={"ident": "lily"})))
        self.assertIn(" ws://127.0.0.1:18080/feed/ http://127.0.0.1:18080/feed/;",
                      page.headers["Content-Security-Policy"])
        # The page's CSP must allow the spectator feed beside the relay, or the
        # host's keyframes never leave the page (the black-screen bug).
        self.assertEqual(host.outside_feed, "ws://127.0.0.1:18080/feed/")
        with self.assertRaises(ValueError):
            Host(data, engine, root / "run2", "Canyon_T", None, False, external=object(), hosted=hosted)
        # Joiner zero-render is strictly suppressed on the host seat and active on non-host seats.
        arena = Host(data, engine, root / "run3", "Canyon_T", None, False, joiner_no_render=True)
        self.addCleanup(arena.close)
        from aiohttp.test_utils import TestClient, TestServer
        async def check_no_render():
            cli = TestClient(TestServer(arena.app(), host="127.0.0.1"))
            await cli.start_server()
            arena.set_port(cli.server.port)
            try:
                for ident, want_no_render, want_saber in (("lily", False, "red"), ("jan", True, "green"), ("yun", True, "yellow")):
                    res = await cli.post(f"/engine/{ident}/boot", json={"instance": "c" * 32},
                                         headers={"Authorization": "Bearer " + arena.tokens[ident]})
                    env = (await res.json())["env"]
                    self.assertEqual("JK_BOT_WEB_NO_RENDER" in env, want_no_render)
                    self.assertEqual(env["JK_BOT_WEB_SABER_COLOR"], want_saber)
            finally:
                await cli.close()
        asyncio.run(check_no_render())

        # --tactics-model CLI flag parses on both host & join and validates <= 64 KB regular files.
        from web_bots.headless import build_parser, validate
        wfile = root / "v3.txt"
        wfile.write_bytes(b"RED_TACTICS_V3 24 32 8\n1\n")
        p = build_parser()
        for argv in (
            ["host", "--relay", LOCAL, "--seats", "red", "--data", str(data), "--runtime", str(root / "r1"),
             "--tactics-model", str(wfile)],
            ["join", "--relay", LOCAL, "--room-id", "1", "--seats", "red", "--data", str(data),
             "--runtime", str(root / "r2"), "--tactics-model", str(wfile)],
        ):
            parsed = p.parse_args(argv)
            validate(parsed, p)
            self.assertEqual(parsed.tactics_model, wfile)
        oversized = root / "oversized.txt"
        oversized.write_bytes(b"x" * 65537)
        for bad in (root / "missing.txt", oversized):
            with self.assertRaises(SystemExit):
                validate(p.parse_args(["host", "--relay", LOCAL, "--seats", "red", "--data", str(data),
                                       "--runtime", str(root / "r3"), "--tactics-model", str(bad)]), p)


if __name__ == "__main__":
    unittest.main()
