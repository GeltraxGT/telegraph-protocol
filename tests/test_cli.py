"""Slice B tests: bin/telegraph CLI + bench/bench.py.

These pass whether or not the Slice A core (telegraph.core) is
present: core-dependent paths are exercised against a fake core in a
temp dir (via TELEGRAPH_ROOT), and the core-absent refusal path is
checked directly when the real core is missing.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "bin" / "telegraph"
BENCH = ROOT / "bench" / "bench.py"


def core_present():
    return (ROOT / "telegraph" / "core.py").is_file()


def run_cli(args, root=None):
    env = dict(os.environ)
    if root is not None:
        env["TELEGRAPH_ROOT"] = str(root)
    else:
        env.pop("TELEGRAPH_ROOT", None)
    return subprocess.run(
        [sys.executable, str(CLI)] + args,
        capture_output=True, text=True, env=env, timeout=120,
    )


def load_bench_module():
    spec = importlib.util.spec_from_file_location("bench_under_test", BENCH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FAKE_CORE = '''
POLICIES = ["morse", "fixed"]
SCENARIOS = {"clear": {}, "noisy_line": {}}

def simulate(policy, scenario, seed=42, ticks=1000):
    base = 1.0 if policy == "morse" else 2.0
    return {
        "messages_sent": 10,
        "messages_delivered": 9,
        "message_success_rate": 0.9,
        "chars_sent": 100,
        "char_error_rate": 0.01 * base,
        "throughput_chars_per_tick": 0.5,
        "mean_units_per_char": 4.0 * base,
        "mean_latency_ticks": 12.0,
        "p95_latency_ticks": 20.0,
        "urgent_mean_latency": 5.0,
        "routine_mean_latency": 15.0,
        "undelivered": seed % 3,
    }
'''


def make_fake_root(tmp):
    root = Path(tmp)
    (root / "telegraph").mkdir()
    (root / "telegraph" / "__init__.py").write_text("")
    (root / "telegraph" / "core.py").write_text(FAKE_CORE)
    (root / "bench").mkdir()
    shutil.copy(BENCH, root / "bench" / "bench.py")
    return root


class DemoTest(unittest.TestCase):
    def test_demo_self_contained_exit_0(self):
        proc = run_cli(["demo"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("SOS", proc.stdout)
        self.assertIn("... --- ...", proc.stdout)
        self.assertIn("27 units", proc.stdout)
        self.assertIn("PARIS", proc.stdout)
        self.assertIn("50 units", proc.stdout)
        self.assertIn("simulation only", proc.stdout.lower())

    def test_cli_is_executable(self):
        self.assertTrue(os.access(CLI, os.X_OK), "bin/telegraph not executable")


class UsageTest(unittest.TestCase):
    def test_no_args_exit_2(self):
        self.assertEqual(run_cli([]).returncode, 2)

    def test_unknown_command_exit_2(self):
        self.assertEqual(run_cli(["frobnicate"]).returncode, 2)

    def test_unknown_flag_exit_2(self):
        self.assertEqual(run_cli(["sim", "--nope"]).returncode, 2)

    def test_help_exit_0(self):
        proc = run_cli(["--help"])
        self.assertEqual(proc.returncode, 0)
        self.assertIn("demo", proc.stdout)


class CoreAbsentTest(unittest.TestCase):
    """Refusal path: exit 2, nothing fabricated. Skipped once the
    real core lands (fake-core tests below cover the success path)."""

    def setUp(self):
        if core_present():
            self.skipTest("real core present; refusal path not applicable")

    def test_sim_refuses_without_core(self):
        proc = run_cli(["sim", "--policy", "morse", "--scenario", "clear"])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("core absent", proc.stderr)

    def test_bench_refuses_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "results.json"
            proc = run_cli(["bench", "--output", str(out)])
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertFalse(out.exists(), "bench fabricated a results file")

    def test_bench_py_refuses_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "results.json"
            proc = subprocess.run(
                [sys.executable, str(BENCH), "--output", str(out)],
                capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertFalse(out.exists())


class FakeCoreTest(unittest.TestCase):
    def test_sim_success_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_fake_root(tmp)
            proc = run_cli(
                ["sim", "--policy", "morse", "--scenario", "clear",
                 "--seed", "7"],
                root=root,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["policy"], "morse")
            self.assertEqual(payload["scenario"], "clear")
            self.assertEqual(payload["seed"], 7)
            self.assertEqual(payload["result"]["messages_sent"], 10)
            self.assertIn("message_success_rate", payload["result"])

    def test_sim_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_fake_root(tmp)
            proc = run_cli(["sim"], root=root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["policy"], "morse")
            self.assertEqual(payload["scenario"], "clear")

    def test_sim_unknown_policy_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_fake_root(tmp)
            proc = run_cli(["sim", "--policy", "smoke_signals"], root=root)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("unknown policy", proc.stderr)

    def test_sim_unknown_scenario_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_fake_root(tmp)
            proc = run_cli(["sim", "--scenario", "hurricane"], root=root)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("unknown scenario", proc.stderr)

    def test_bench_full_grid_five_seeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_fake_root(tmp)
            out = Path(tmp) / "results.json"
            proc = run_cli(["bench", "--output", str(out)], root=root)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(out.read_text())
            self.assertEqual(len(payload["seeds"]), 5)
            self.assertEqual(payload["policies"], ["morse", "fixed"])
            self.assertEqual(payload["scenarios"], ["clear", "noisy_line"])
            # 2 policies x 2 scenarios, 5 runs each.
            self.assertEqual(len(payload["results"]), 4)
            for entry in payload["results"]:
                self.assertEqual(len(entry["runs"]), 5)
                self.assertIn("message_success_rate", entry["summary"])
            morse = next(
                e for e in payload["results"]
                if e["policy"] == "morse" and e["scenario"] == "clear"
            )
            self.assertAlmostEqual(
                morse["summary"]["mean_units_per_char"], 4.0)

    def test_bench_under_seeded_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_fake_root(tmp)
            out = Path(tmp) / "results.json"
            proc = run_cli(
                ["bench", "--seeds", "3", "--output", str(out)], root=root)
            self.assertEqual(proc.returncode, 2)
            self.assertFalse(out.exists())


class BenchModuleTest(unittest.TestCase):
    def test_run_bench_requires_five_seeds(self):
        bench = load_bench_module()
        with self.assertRaises(ValueError):
            bench.run_bench(lambda p, s, seed=0: {}, ["morse"],
                            ["clear"], [1, 2, 3])

    def test_summarise_means_numeric_only(self):
        bench = load_bench_module()
        summary = bench.summarise(
            [{"a": 1.0, "b": "x", "c": True}, {"a": 3.0, "b": "y"}])
        self.assertEqual(summary, {"a": 2.0})

    def test_spec_present_and_not_ietf(self):
        spec = (ROOT / "SPEC.md").read_text()
        self.assertIn("not an IETF RFC", spec)
        for token in ("priority inflation", "operator bribery",
                      "huffman", "uniform_text", "morse_readback"):
            self.assertIn(token, spec.lower())


if __name__ == "__main__":
    unittest.main()
