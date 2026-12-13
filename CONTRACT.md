# Telegraph Protocol — binding contract

Morse-era messaging as a protocol: variable-length codes assigned by
letter frequency, operator skill as a link parameter, line noise,
relay repeaters re-keying down a chain, priority telegrams jumping
the queue. Simulation only; labelled everywhere. Python stdlib only.
No credentials, no backdating. GeltraxGT only.

## Model (Slice A owns `telegraph/core.py`, `telegraph/__init__.py`, `tests/test_core.py`)
- Morse table A-Z, 0-9, space. Timing units (PARIS standard): dot=1,
  dash=3, intra-letter gap=1, letter gap=3, word gap=7.
  Provide `MORSE` dict, `encode_text(text) -> list of (on/off, units)`
  or element list, and `units_for_text(text) -> int`.
- Messages arrive over time with priority flag (urgent telegram vs
  routine). Message text drawn from a letter distribution per
  scenario (English-frequency-skewed vs uniform) — identical seeded
  stream across policies for a scenario+seed (generate stream first).
- Relay chain of N repeaters (hops). Each hop re-keys the message:
  transmission time = units / operator speed; each element can be
  corrupted by line noise (dot<->dash flip, dropped element, spurious
  element) with probability from scenario noise + operator skill.
  Corrupted elements decode to wrong characters — counted, never
  silently fixed. Repeaters do not correct content (they re-key what
  they heard), so errors compound over hops; state this.
- Operator skill: novice / trained / expert — speed multiplier and
  base error rate trade off (faster keying, more errors, or expert
  both fast and accurate — parameterise honestly, sweep if practical).
- Priority telegrams preempt routine in repeater queues; routine
  delay/starvation measured.
- Policies (`POLICIES`):
  - `morse`: variable-length Morse + priority queue.
  - `morse_fifo`: ablation, no priority.
  - `fixed`: fixed-length 5-element code (Baudot-style), same element
    unit duration, every character same cost, FIFO or priority —
    state which; framing makes single-element errors cheaper to
    localise (no letter-boundary slip) — model honestly.
  - `morse_readback`: Morse + readback/acknowledgement repeat of
    garbled words (extra units, fewer errors) if implementable
    cleanly; else repetition of whole message. State mechanism.
- Scenarios (`SCENARIOS`): `clear`, `noisy_line`, `storm_static`
  (heavy noise), `long_line` (many repeaters), `novice_operator`,
  `expert_operator`, `priority_burst`, `uniform_text` (frequency
  advantage should vanish), `skewed_text` (ETAOIN-heavy).
- API: `simulate(policy, scenario, seed=42, ticks=...) -> dict`:
  messages_sent, messages_delivered, message_success_rate (exact),
  chars_sent, char_error_rate, throughput_chars_per_tick,
  mean_units_per_char, mean_latency_ticks, p95_latency_ticks,
  urgent_mean_latency, routine_mean_latency, undelivered.
  JSON-serialisable. Deterministic per (policy, scenario, seed).
  Must terminate: tick cap, undelivered counted.
- Honest expectations to test, not assume: Morse beats fixed-length
  on units/char only under skewed frequency; uniform text erases or
  reverses it; noise hurts variable-length worse (boundary slip
  garbles neighbours) while fixed framing localises errors; repeaters
  compound errors; priority helps urgent, taxes routine; readback
  buys accuracy with throughput.

## Slice B: `SPEC.md`, `bench/bench.py`, `bin/telegraph`, `tests/test_cli.py`
RFC-style SPEC (explicitly not IETF): code table, timing rules,
relay procedure, priority classes, operator model, noise model,
mapping to modern links (variable-length coding=Huffman lineage,
repeaters=regenerators, priority=QoS, operator skill=link adaptation),
abuse (priority inflation, line tapping/spoofed telegrams, operator
bribery — social layer), measurement rules, honest limits.
Bench: all policies x scenarios, >=5 seeds, writes
`bench/results.json`; refuses (exit 2, no fabricated file) if core
absent. Do NOT commit results.json in slice B; integration generates
it against merged core. CLI `bin/telegraph demo|bench|sim
[--policy P] [--scenario S]`, exit 0/2/1, executable bit set.

## Slice C: `web/` demo + root `index.html` redirect
Telegraph key (press/hold or auto-send), signal waveform strip,
decoded text appearing, noise slider visibly garbling, operator
skill selector, priority telegram jumping queue, morse vs fixed
comparison readout; counters in words (delivered, errors, units/char),
status not colour alone, loading state, keyboard + reduced-motion,
zero external resources, labelled in-browser simulation mirroring
core rules.

## Integration
Real benchmark vs merged core, screenshots/GIF (headless Chromium,
unique port; ffmpeg), full README with honest losses, exec-bit fix
if API push drops it, fresh-clone tests, CI green on final main,
Pages 200 by curl.
