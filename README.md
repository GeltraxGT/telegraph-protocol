# Telegraph Protocol

Morse-era messaging treated as a protocol: variable-length codes
assigned by letter frequency, operator skill as a link parameter,
line noise, relay repeaters that re-key what they heard, and priority
telegrams jumping the queue.

**Live demo:** https://geltraxgt.github.io/telegraph-protocol/
**Spec:** [SPEC.md](SPEC.md) (RFC-style, explicitly not an IETF RFC)

![Demo](docs/screenshots/demo.png)
![Keying SOS](docs/screenshots/key.gif)

Simulation only — no real line, no real telegrams, no measured
operators. Python standard library only.

## The idea

Morse is frequency coding before Huffman: E is one dot, Q is a
mouthful. That only pays if the text actually is frequency-skewed,
and the variable-length framing that makes it cheap also makes it
fragile — a flipped or dropped element can slip a letter boundary
and garble the neighbours. A fixed-length frame (here: 1 start +
5 data + 1 stop = 7 units for every character, Baudot-style) pays
the same for E as for Q, but an error stays inside its frame.

Repeaters re-key exactly what they heard; they never correct
content, so errors compound over hops. Priority telegrams jump
every waiting routine telegram at every repeater, but never
interrupt the one already on the line.

Policies: `morse` (variable-length + priority), `morse_fifo`
(priority ablation), `fixed` (fixed-length frame, same priority
discipline, so the comparison isolates the code), `morse_readback`
(receiver keys the text back, sender re-keys differing words —
ARQ in period dress).

## Benchmark (real run, `bench/results.json`, 4 policies × 9 scenarios × 5 seeds)

Exact-message success / character error rate / units per character:

| scenario | morse | morse_fifo | fixed | morse_readback |
|---|---|---|---|---|
| clear | 0.775 / 0.011 / 8.29 | 0.775 / 0.011 / 8.29 | 0.700 / 0.014 / **7.00** | **0.979 / 0.001** / 17.27 |
| noisy_line | 0.129 / 0.092 / 8.29 | 0.133 / 0.090 / 8.28 | **0.221 / 0.053** / 7.00 | **0.454 / 0.039** / 19.94 |
| storm_static | 0.000 / 0.295 / 8.16 | 0.000 / 0.297 / 8.16 | 0.017 / **0.153** / 6.99 | 0.004 / 0.262 / 23.17 |
| long_line | 0.392 / 0.041 / 8.26 | 0.392 / 0.040 / 8.26 | 0.254 / 0.039 / **7.00** | **0.942 / 0.002** / 17.08 |
| novice_operator | 0.338 / 0.040 / 8.28 | 0.329 / 0.039 / 8.28 | 0.163 / 0.065 / **7.00** | **0.825 / 0.007** / 18.13 |
| expert_operator | 0.812 / 0.010 / 8.29 | 0.812 / 0.010 / 8.29 | **0.821 / 0.007 / 7.00** | **0.992 / 0.000** / 16.97 |
| priority_burst | 0.742 / 0.011 / 8.27 | 0.750 / 0.012 / 8.27 | 0.708 / 0.011 / **7.00** | **0.983 / 0.001** / 17.21 |
| uniform_text | 0.671 / 0.016 / 10.10 | 0.679 / 0.016 / 10.10 | **0.708 / 0.012 / 7.00** | **0.983 / 0.001** / 21.10 |
| skewed_text | **0.842 / 0.007 / 6.30** | 0.842 / 0.007 / 6.30 | 0.742 / 0.011 / 7.00 | **0.992 / 0.000** / 12.88 |

Priority, priced (priority_burst mean latency, ticks): urgent
1,291 with priority vs 3,691 FIFO; routine 5,364 vs 3,588. The
urgent telegram's gain is the routine telegram's bill.

## Honest reading

- **Morse's frequency advantage is narrower than the legend.**
  On ordinary English in this model it costs 8.29 units/char
  against the fixed frame's 7.00 — it *loses*. Only strongly
  skewed text (6.30) makes it cheaper, and uniform text
  (10.10) reverses it outright. Letter gaps are not free, and
  digits are five elements each.
- **Noise punishes variable length.** Noisy line: Morse character
  error 9.2% vs fixed 5.3%; storm static 29.5% vs 15.3%, and
  exact-message success collapses to zero for Morse. Boundary
  slip garbles neighbours; framing localises the damage.
- **Repeaters compound errors.** Ten hops: success 0.392 vs
  0.775 on the clear 3-hop line. Regeneration without correction
  is just re-keying the garble faithfully.
- **Readback works and costs like it.** Clear-line success
  0.775 → 0.979, long-line 0.392 → 0.942, at roughly double the
  units per character and several times the latency. In storm
  static it barely helps (0.004 success) — the readback itself
  drowns in the same noise.
- **Operator skill is a link parameter.** Novice success 0.338
  vs expert 0.812 on Morse; in this model the expert is both
  faster and more accurate, which is a modelling choice, not a
  law of nature.
- Nothing was undelivered in any run — the tick cap never bit.
  That says more about the chosen load than about telegraphy.

## Run it

```sh
./bin/telegraph demo                 # Morse timing, no core needed
./bin/telegraph sim --policy morse --scenario noisy_line
./bin/telegraph bench                # full grid -> bench/results.json
python3 -m unittest discover -s tests -v
```

## Honest limits

Toy tick simulation with invented constants: noise rates, operator
speeds/errors, arrival process, and the skewed-text distribution
(synthetic sharpening, weight ∝ English frequency³) are chosen,
not measured. The fixed code is Baudot-*style* — sequential
assignment with FIGS/LTRS shifts, not the historical ITA2 table.
No real line, key, sounder, or operator was measured; historical
practice (abbreviations, Phillips Code, skilled copyists reading
through static) is exactly the adaptation layer this model lacks.
The demo mirrors the rules in the browser; benchmark numbers come
from the Python core.

## Layout

- `telegraph/core.py` — simulation core (`simulate(policy, scenario, seed)`)
- `SPEC.md` — protocol specification, abuse, measurement rules
- `bench/bench.py` — benchmark grid; refuses to fabricate without the core
- `bin/telegraph` — CLI (`demo|bench|sim`, exit 0/2/1)
- `web/` — in-browser demo (zero external resources)
- `CONTRACT.md` — the binding build contract for the three slices

MIT licence. Part of the GeltraxGT crazy-concepts series: spec,
working implementation, honest benchmark, losses included.
