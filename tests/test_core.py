import functools
import json
import random
import string
import unittest

from telegraph import (
    MORSE,
    POLICIES,
    SCENARIOS,
    encode_text,
    generate_stream,
    simulate,
    units_for_text,
)
from telegraph.core import _fixed_decode, _fixed_encode, _morse_decode, _morse_transmit

REQUIRED_KEYS = {
    "messages_sent",
    "messages_delivered",
    "message_success_rate",
    "chars_sent",
    "char_error_rate",
    "throughput_chars_per_tick",
    "mean_units_per_char",
    "mean_latency_ticks",
    "p95_latency_ticks",
    "urgent_mean_latency",
    "routine_mean_latency",
    "undelivered",
}


@functools.lru_cache(maxsize=None)
def avg(policy, scenario):
    """Mean metrics over 3 seeds; comparative claims are averaged,
    never hung on a single seed."""
    runs = [simulate(policy, scenario, seed=s) for s in (1, 2, 3)]
    return {k: sum(r[k] for r in runs) / len(runs) for k in runs[0]
            if isinstance(runs[0][k], (int, float))}


class MorseTableTest(unittest.TestCase):
    def test_table_covers_letters_digits_space(self):
        self.assertEqual(
            set(MORSE), set(string.ascii_uppercase + string.digits + " ")
        )
        codes = [c for ch, c in MORSE.items() if ch != " "]
        self.assertEqual(len(codes), len(set(codes)))  # no collisions
        self.assertTrue(all(set(c) <= {".", "-"} for c in codes))

    def test_spot_codes(self):
        self.assertEqual(MORSE["E"], ".")
        self.assertEqual(MORSE["T"], "-")
        self.assertEqual(MORSE["L"], ".-..")
        self.assertEqual(MORSE["P"], ".--.")
        self.assertEqual(MORSE["S"], "...")
        self.assertEqual(MORSE["0"], "-----")

    def test_paris_timing(self):
        # PARIS is 43 units of letters/gaps; +7 word gap = the
        # standard 50-unit word.  No trailing gap is keyed.
        self.assertEqual(units_for_text("PARIS"), 43)
        self.assertEqual(units_for_text("E"), 1)
        self.assertEqual(units_for_text("T"), 3)
        self.assertEqual(units_for_text("E T"), 1 + 7 + 3)
        self.assertEqual(units_for_text("EE"), 1 + 3 + 1)  # letter gap

    def test_encode_segments(self):
        self.assertEqual(
            encode_text("SOS"),
            [(True, 1), (False, 1), (True, 1), (False, 1), (True, 1),
             (False, 3),
             (True, 3), (False, 1), (True, 3), (False, 1), (True, 3),
             (False, 3),
             (True, 1), (False, 1), (True, 1), (False, 1), (True, 1)],
        )

    def test_encode_normalises_and_rejects(self):
        self.assertEqual(encode_text("  sos   sos "), encode_text("SOS SOS"))
        self.assertEqual(encode_text(""), [])
        self.assertEqual(units_for_text("   "), 0)
        with self.assertRaises(ValueError):
            encode_text("HELLO!")

    def test_noiseless_roundtrip(self):
        rng = random.Random(0)
        text = "THE QUICK BROWN FOX 0123456789"
        received, _units = _morse_transmit(text, rng, 0.0, 0.0)
        self.assertEqual(received, text)

    def test_boundary_slip_mechanism(self):
        # Spurious dot in the letter gap between E and E merges both
        # letters (plus the spurious element) into a single S: one
        # corruption garbles both neighbours.
        self.assertEqual(
            _morse_decode([(True, 1), (False, 1), (True, 1),
                           (False, 1), (True, 1)]),
            "S",
        )
        # Dropped middle dot of S merges its gaps into a letter gap,
        # splitting one letter into two: EE.
        self.assertEqual(
            _morse_decode([(True, 1), (False, 3), (True, 1)]), "EE"
        )
        # Unassigned pattern decodes as unknown, never silently fixed.
        self.assertEqual(_morse_decode([(True, 1)] * 1 + [(False, 1), (True, 1)] * 5), "?")


class FixedCodeTest(unittest.TestCase):
    def test_roundtrip_with_digits_and_shifts(self):
        text = "ABC 123 XYZ 9 HELLO"
        self.assertEqual(_fixed_decode(_fixed_encode(text)), text)

    def test_every_character_same_frame_cost(self):
        # 7 units/char framed, including E and space (no shifts here).
        self.assertEqual(len(_fixed_encode("EEEE")), 4)
        self.assertEqual(len(_fixed_encode("E E")), 3)


class SimulateApiTest(unittest.TestCase):
    def test_policies_and_scenarios_present(self):
        self.assertEqual(
            set(POLICIES), {"morse", "morse_fifo", "fixed", "morse_readback"}
        )
        self.assertEqual(
            set(SCENARIOS),
            {"clear", "noisy_line", "storm_static", "long_line",
             "novice_operator", "expert_operator", "priority_burst",
             "uniform_text", "skewed_text"},
        )

    def test_required_keys_json_and_ranges(self):
        for policy in POLICIES:
            result = simulate(policy, "clear", seed=42)
            self.assertTrue(REQUIRED_KEYS <= set(result), policy)
            json.dumps(result)  # must be JSON-serialisable
            self.assertEqual(
                result["messages_delivered"] + result["undelivered"],
                result["messages_sent"],
            )
            self.assertTrue(0.0 <= result["message_success_rate"] <= 1.0)
            self.assertTrue(0.0 <= result["char_error_rate"] <= 1.0)
            self.assertGreater(result["throughput_chars_per_tick"], 0)
            self.assertGreaterEqual(
                result["p95_latency_ticks"], result["mean_latency_ticks"] * 0.5
            )

    def test_deterministic_per_policy_scenario_seed(self):
        a = simulate("morse", "noisy_line", seed=7)
        b = simulate("morse", "noisy_line", seed=7)
        self.assertEqual(a, b)
        c = simulate("morse", "noisy_line", seed=8)
        self.assertNotEqual(a["chars_sent"], c["chars_sent"])

    def test_identical_stream_across_policies(self):
        stream = generate_stream("priority_burst", seed=3)
        self.assertEqual(stream, generate_stream("priority_burst", seed=3))
        results = [simulate(p, "priority_burst", seed=3) for p in POLICIES]
        self.assertEqual(len({r["messages_sent"] for r in results}), 1)
        self.assertEqual(len({r["chars_sent"] for r in results}), 1)
        self.assertEqual(
            results[0]["chars_sent"], sum(len(m["text"]) for m in stream)
        )

    def test_unknown_policy_scenario_and_bad_ticks(self):
        with self.assertRaises(ValueError):
            simulate("smoke_signals", "clear")
        with self.assertRaises(ValueError):
            simulate("morse", "carrier_pigeon")
        with self.assertRaises(ValueError):
            simulate("morse", "clear", ticks=0)

    def test_tick_cap_counts_undelivered(self):
        capped = simulate("morse", "clear", seed=42, ticks=10)
        self.assertGreater(capped["undelivered"], 0)
        self.assertLess(capped["messages_delivered"], capped["messages_sent"])
        full = simulate("morse", "clear", seed=42)
        self.assertEqual(full["undelivered"], 0)
        self.assertEqual(full["messages_delivered"], full["messages_sent"])


class HonestExpectationsTest(unittest.TestCase):
    """Contract expectations, tested on 3-seed averages -- including
    the losses (ordinary English Morse costs more units/char than the
    framed fixed code; only strong skew reverses that)."""

    def test_morse_units_advantage_only_under_skew(self):
        skewed_morse = avg("morse", "skewed_text")["mean_units_per_char"]
        skewed_fixed = avg("fixed", "skewed_text")["mean_units_per_char"]
        self.assertLess(skewed_morse, skewed_fixed)

        uniform_morse = avg("morse", "uniform_text")["mean_units_per_char"]
        uniform_fixed = avg("fixed", "uniform_text")["mean_units_per_char"]
        self.assertGreater(uniform_morse, uniform_fixed)

        # Ordinary English frequency is not skew enough at PARIS
        # timing to beat a 7-unit framed character.
        clear_morse = avg("morse", "clear")["mean_units_per_char"]
        clear_fixed = avg("fixed", "clear")["mean_units_per_char"]
        self.assertGreater(clear_morse, clear_fixed)
        self.assertAlmostEqual(clear_fixed, 7.0, delta=0.1)

    def test_noise_hurts_and_fixed_framing_localises(self):
        clear = avg("morse", "clear")["char_error_rate"]
        noisy = avg("morse", "noisy_line")["char_error_rate"]
        storm = avg("morse", "storm_static")["char_error_rate"]
        self.assertLess(clear, noisy)
        self.assertLess(noisy, storm)
        # Same noise, fixed framing: errors stay in their character.
        self.assertLess(
            avg("fixed", "noisy_line")["char_error_rate"], noisy
        )
        self.assertLess(
            avg("fixed", "storm_static")["char_error_rate"], storm
        )

    def test_repeaters_compound_errors(self):
        clear = avg("morse", "clear")
        long_line = avg("morse", "long_line")
        self.assertGreater(
            long_line["char_error_rate"], clear["char_error_rate"]
        )
        self.assertLess(
            long_line["message_success_rate"], clear["message_success_rate"]
        )
        self.assertGreater(
            long_line["mean_latency_ticks"], clear["mean_latency_ticks"]
        )

    def test_priority_helps_urgent_taxes_routine(self):
        priority = avg("morse", "priority_burst")
        fifo = avg("morse_fifo", "priority_burst")
        self.assertLess(
            priority["urgent_mean_latency"], priority["routine_mean_latency"]
        )
        self.assertLess(
            priority["urgent_mean_latency"], fifo["urgent_mean_latency"]
        )
        self.assertGreater(
            priority["routine_mean_latency"], fifo["routine_mean_latency"]
        )

    def test_readback_buys_accuracy_with_units_and_latency(self):
        morse = avg("morse", "noisy_line")
        readback = avg("morse_readback", "noisy_line")
        self.assertLess(
            readback["char_error_rate"], morse["char_error_rate"]
        )
        self.assertGreater(
            readback["message_success_rate"], morse["message_success_rate"]
        )
        self.assertGreater(
            readback["mean_units_per_char"], 1.5 * morse["mean_units_per_char"]
        )
        self.assertGreater(
            readback["mean_latency_ticks"], morse["mean_latency_ticks"]
        )
        self.assertLess(
            readback["throughput_chars_per_tick"],
            morse["throughput_chars_per_tick"],
        )

    def test_operator_skill_speed_and_accuracy(self):
        novice = avg("morse", "novice_operator")
        expert = avg("morse", "expert_operator")
        self.assertLess(
            expert["mean_latency_ticks"], novice["mean_latency_ticks"]
        )
        self.assertLess(
            expert["char_error_rate"], novice["char_error_rate"]
        )


if __name__ == "__main__":
    unittest.main()
