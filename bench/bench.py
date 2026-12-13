#!/usr/bin/env python3
"""Benchmark: every policy x every scenario x >= 5 seeds.

Writes bench/results.json (or --output PATH). If the simulation core
(telegraph.core with simulate/POLICIES/SCENARIOS) is absent or
incomplete, refuses with exit 2 and writes nothing -- no fabricated
results file. Exit 1 means a simulation run failed; nothing is
written then either (results are written atomically, only after
every run has succeeded).

Simulation only; see SPEC.md / CONTRACT.md. Python stdlib only.
"""

import argparse
import json
import os
import statistics
import sys
import tempfile
from pathlib import Path

DEFAULT_SEEDS = [11, 22, 33, 44, 55]
MIN_SEEDS = 5


def repo_root():
    override = os.environ.get("TELEGRAPH_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    return Path(__file__).resolve().parent.parent


def _names(value):
    """POLICIES/SCENARIOS may be a dict, list, or tuple of names."""
    if isinstance(value, dict):
        return list(value.keys())
    if isinstance(value, (list, tuple)):
        return list(value)
    return None


def load_core(root=None):
    """Return (simulate, policies, scenarios) or raise CoreAbsent."""
    root = Path(root) if root is not None else repo_root()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    try:
        from telegraph.core import POLICIES, SCENARIOS, simulate
    except Exception as exc:  # ImportError, or core raising on import
        raise CoreAbsent(
            "simulation core absent: cannot import telegraph.core "
            "(simulate/POLICIES/SCENARIOS) from %s (%s: %s). "
            "Refusing to fabricate benchmark results."
            % (root, type(exc).__name__, exc)
        ) from exc
    policies = _names(POLICIES)
    scenarios = _names(SCENARIOS)
    if not callable(simulate) or not policies or not scenarios:
        raise CoreAbsent(
            "simulation core incomplete: telegraph.core must provide a "
            "callable simulate and non-empty POLICIES/SCENARIOS. "
            "Refusing to fabricate benchmark results."
        )
    return simulate, policies, scenarios


class CoreAbsent(Exception):
    """Core missing/incomplete -> exit 2, write nothing."""


def summarise(runs):
    """Mean of every numeric metric across runs (bools excluded)."""
    keys = []
    for run in runs:
        for key in run:
            if key not in keys:
                keys.append(key)
    summary = {}
    for key in keys:
        values = [
            run[key]
            for run in runs
            if isinstance(run.get(key), (int, float))
            and not isinstance(run.get(key), bool)
        ]
        if values:
            summary[key] = statistics.fmean(values)
    return summary


def run_bench(simulate, policies, scenarios, seeds):
    """Run the full grid. Raises on any simulation failure."""
    if len(seeds) < MIN_SEEDS:
        raise ValueError(
            "benchmark requires at least %d seeds, got %d"
            % (MIN_SEEDS, len(seeds))
        )
    results = []
    for policy in policies:
        for scenario in scenarios:
            runs = []
            for seed in seeds:
                result = simulate(policy, scenario, seed=seed)
                if not isinstance(result, dict):
                    raise TypeError(
                        "simulate(%r, %r, seed=%r) returned %s, expected dict"
                        % (policy, scenario, seed, type(result).__name__)
                    )
                runs.append(result)
            results.append(
                {
                    "policy": policy,
                    "scenario": scenario,
                    "seeds": list(seeds),
                    "runs": runs,
                    "summary": summarise(runs),
                }
            )
    return {
        "note": (
            "Telegraph Protocol benchmark — simulation only, not a "
            "measurement of any real line or operator. See SPEC.md."
        ),
        "seeds": list(seeds),
        "policies": list(policies),
        "scenarios": list(scenarios),
        "results": results,
    }


def write_atomic(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def print_table(payload):
    print(
        "%-16s %-18s %8s %9s %9s %10s"
        % ("policy", "scenario", "success", "char_err", "units/ch", "undeliv.")
    )
    for entry in payload["results"]:
        s = entry["summary"]

        def fmt(key, spec="%.3f"):
            return spec % s[key] if key in s else "-"

        print(
            "%-16s %-18s %8s %9s %9s %10s"
            % (
                entry["policy"],
                entry["scenario"],
                fmt("message_success_rate"),
                fmt("char_error_rate"),
                fmt("mean_units_per_char", "%.2f"),
                fmt("undelivered", "%.1f"),
            )
        )


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="bench.py",
        description="Run all policies x scenarios x >=5 seeds "
        "(simulation only). Refuses (exit 2) if the core is absent.",
    )
    parser.add_argument(
        "--seeds",
        type=int,
        default=len(DEFAULT_SEEDS),
        help="number of seeds (minimum %d, default %d)"
        % (MIN_SEEDS, len(DEFAULT_SEEDS)),
    )
    parser.add_argument(
        "--output",
        default=None,
        help="results path (default: bench/results.json in the repo)",
    )
    args = parser.parse_args(argv)

    if args.seeds < MIN_SEEDS:
        print(
            "error: --seeds must be at least %d (got %d); refusing to "
            "run an under-seeded benchmark" % (MIN_SEEDS, args.seeds),
            file=sys.stderr,
        )
        return 2
    seeds = (DEFAULT_SEEDS + list(range(101, 101 + args.seeds)))[: args.seeds]

    try:
        simulate, policies, scenarios = load_core()
    except CoreAbsent as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2

    output = (
        Path(args.output)
        if args.output
        else repo_root() / "bench" / "results.json"
    )
    try:
        payload = run_bench(simulate, policies, scenarios, seeds)
        write_atomic(output, payload)
    except Exception as exc:
        print(
            "error: benchmark failed (%s: %s); no results written"
            % (type(exc).__name__, exc),
            file=sys.stderr,
        )
        return 1

    print_table(payload)
    print(
        "wrote %s (%d policies x %d scenarios x %d seeds; simulation only)"
        % (output, len(policies), len(scenarios), len(seeds))
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
