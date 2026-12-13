# Telegraph Protocol — Specification

```
Title:    Telegraph Protocol: Morse-Era Messaging as a Protocol (Simulation)
Status:   Informational — simulation specification only
Category: Toy protocol / measurement exercise
```

> **This is not an IETF RFC.** It is written in an RFC-like style for
> readability. It has not been reviewed, adopted, or endorsed by the
> IETF or any standards body, it assigns no code points, and nothing
> here is a claim of interoperability with real telegraph equipment,
> real Morse practice, or any deployed system. It specifies the
> simulation in this repository (`CONTRACT.md` is the binding build
> contract; this document describes the modelled protocol).

## Abstract

The Telegraph Protocol models Morse-era messaging as a communications
protocol: variable-length codes assigned by letter frequency, operator
skill as a link parameter, line noise that flips, drops, and invents
signal elements, relay repeaters that re-key messages down a chain
without correcting them, and priority telegrams that jump the queue.
Four policies (Morse, Morse without priority, a fixed-length
Baudot-style code, and Morse with readback) are simulated across nine
scenarios so that the trade-offs — coding efficiency versus error
localisation, priority versus starvation, readback accuracy versus
throughput — are measured rather than assumed. Everything is a
simulation; no real line, key, or operator is involved.

## 1. Introduction

A historical telegraph link already contains most of the ingredients
of a modern one. The code is a source code tuned to symbol frequency.
The operator is part of the channel: their speed and accuracy bound
what the link can carry. A relay station is a regenerator that
decodes and retransmits, adding delay and its own errors. An urgent
telegram is a quality-of-service class. Line noise is a channel
impairment. This specification names those pieces, fixes the rules
the simulation follows, and states how results must be measured so
that a policy that loses is reported as losing.

The key words "must", "should", and "may" in this document describe
the simulation model and its measurement rules. They impose no
requirement on any real system.

### 1.1 Terminology

- **Element**: one dot or one dash — the smallest signal unit.
- **Unit**: the duration of one dot; all timing is counted in units.
- **Message / telegram**: a string of characters (A–Z, 0–9, space)
  with an arrival time and a priority class.
- **Hop**: one transmission over one line segment to the next station.
- **Repeater / relay**: an intermediate station that receives a
  message and re-keys it onward.
- **Operator**: the human (modelled) who keys and copies at a station;
  characterised by speed and base error rate.
- **Policy**: a complete sending discipline (code + queueing +
  recovery), the thing being compared.
- **Scenario**: a fixed set of channel and traffic conditions.

## 2. Code Table

Characters are drawn from A–Z, 0–9, and space. The Morse assignment
gives the shortest codes to the most frequent English letters (E is
one dot; T is one dash), which is the entire source-coding idea: the
code is cheap exactly when the text distribution matches the one the
code was tuned for.

| Char | Code | Char | Code | Char | Code | Char | Code |
|------|------|------|------|------|------|------|------|
| A | `.-`   | J | `.---` | S | `...`  | 1 | `.----` |
| B | `-...` | K | `-.-`  | T | `-`    | 2 | `..---` |
| C | `-.-.` | L | `.-..` | U | `..-`  | 3 | `...--` |
| D | `-..`  | M | `--`   | V | `...-` | 4 | `....-` |
| E | `.`    | N | `-.`   | W | `.--`  | 5 | `.....` |
| F | `..-.` | O | `---`  | X | `-..-` | 6 | `-....` |
| G | `--.`  | P | `.--.` | Y | `-.--` | 7 | `--...` |
| H | `....` | Q | `--.-` | Z | `--..` | 8 | `---..` |
| I | `..`   | R | `.-.`  | 0 | `-----`| 9 | `----.` |

Space is not keyed as elements; it is represented by the word gap
(Section 3). Digits all cost five elements, so digit-heavy text gets
no frequency advantage from this code — one of the honest limits in
Section 11.

The `fixed` policy instead uses a Baudot-style fixed-length code:
every character is exactly five elements, the same element unit
duration applies, and character boundaries are known from framing
rather than inferred from gaps. Every character costs the same,
whether it is E or Q.

## 3. Timing Rules

Timing follows the PARIS convention, in units:

| Signal              | Duration |
|---------------------|----------|
| Dot                 | 1 unit   |
| Dash                | 3 units  |
| Gap within a letter | 1 unit   |
| Gap between letters | 3 units  |
| Gap between words   | 7 units  |

Worked examples: `SOS` (`... --- ...`) takes 27 units end to end.
`PARIS` takes 43 units, or 50 units including the trailing word gap —
the conventional reference word for keying speed. A character's cost
is therefore not just its elements: gaps are part of the price, and
any honest units-per-character comparison must include them.

Transmission time for a message on one hop is its unit count divided
by the operator's speed (Section 6). Queueing delay at repeaters is
additional (Section 4).

## 4. Relay Procedure

A message crosses a chain of N repeaters. At each hop the receiving
operator copies what they hear and re-keys it onward
(store-and-forward). Two rules are load-bearing:

1. **Repeaters do not correct content.** A repeater re-keys what it
   heard, including its mistakes. There is no checksum, no
   dictionary, and no "that can't be right" step in the base
   policies. Errors therefore compound over hops: a character garbled
   at hop 1 is faithfully relayed, and may be garbled further, at
   every later hop. Long lines are expected to be worse lines, and
   the `long_line` scenario exists to measure by how much.
2. **Each repeater has a queue.** Messages wait their turn to be
   re-keyed. Queue discipline is part of the policy (Section 5):
   priority policies serve urgent telegrams before routine ones;
   FIFO policies serve strictly in arrival order. Priority reorders
   the queue; it does not interrupt a message already being keyed —
   a routine telegram mid-transmission finishes its hop.

A run has a tick cap. Messages still in flight or queued when the cap
is reached are counted as undelivered, never silently dropped from
the statistics.

## 5. Priority Classes

Two classes exist:

- **Urgent** (priority telegram): jumps ahead of routine messages in
  every repeater queue under priority policies.
- **Routine**: served in arrival order among routine messages, behind
  any waiting urgent messages.

Priority is not free capacity; it is a transfer of delay from urgent
to routine traffic. Measurement must therefore report urgent and
routine latency separately (Section 10), and a priority policy that
looks good only because routine messages starve past the tick cap
must show that in its undelivered count. The `morse_fifo` policy is
the ablation that isolates this effect: same code, no priority.

## 6. Operator Model

Operator skill is a link parameter with three named levels —
**novice**, **trained**, **expert** — each parameterised by:

- a **speed multiplier** (units keyed per tick), and
- a **base error rate** (probability that an element is mis-keyed or
  mis-copied, before line noise).

The trade-off is modelled honestly rather than as a free lunch:
keying faster tends to raise the error rate, and the expert's
advantage is being both fast and accurate, which is precisely what
training buys. Exact parameter values live in the simulation core
(`telegraph/core.py`) and the scenarios that select them
(`novice_operator`, `expert_operator`); this specification fixes the
shape of the model, not the numbers, and any published result must
state the parameters it ran with.

## 7. Noise Model

On each hop, each element may be corrupted by line noise, with
probability derived from the scenario's noise level combined with the
operator's base error rate. Three corruption kinds are modelled:

- **Flip**: a dot is copied as a dash, or a dash as a dot.
- **Drop**: an element is lost entirely.
- **Spurious**: an extra element appears that was never sent.

Corrupted elements decode to wrong characters and are counted as
errors; they are never silently fixed. The interesting asymmetry is
between codes. In variable-length Morse, letter boundaries are
inferred from gaps and element counts, so a dropped or spurious
element can shift a boundary and garble neighbouring characters too
(boundary slip). In the fixed-length code, framing pins every
character to its own five elements, so a single-element error damages
at most that character. Noise is therefore expected to hurt Morse
more per corrupted element, while clean skewed text is expected to
favour Morse on units per character. Both expectations are hypotheses
for the benchmark to test, not conclusions.

Scenarios span the noise range: `clear` (minimal noise),
`noisy_line` (moderate), and `storm_static` (heavy).

## 8. Policies

| Policy | Code | Queue | Recovery |
|--------|------|-------|----------|
| `morse` | Variable-length Morse | Priority | None |
| `morse_fifo` | Variable-length Morse | FIFO (ablation) | None |
| `fixed` | Fixed 5-element, Baudot-style | Priority* | Framing localises errors |
| `morse_readback` | Variable-length Morse | Priority | Readback of garbled material |

\* The fixed policy's queue discipline must be stated wherever its
results are reported. Priority is the principled default here because
it isolates the coding variable against `morse` (same queue, different
code), while `morse_fifo` isolates the queueing variable. If the
implementation chooses FIFO for `fixed`, that choice and its effect
on comparability must be declared with the numbers.

`morse_readback` adds acknowledgement: garbled words are read back /
repeated, spending extra units to buy fewer errors. A whole-message
repetition is an acceptable simplification if word-level readback is
not implemented cleanly, but whichever mechanism is used must be
stated with the results, and its cost must appear in throughput and
units per character. Readback is expected to trade throughput for
accuracy; a result showing it winning on both should be treated as a
bug until proven otherwise.

## 9. Scenarios

| Scenario | What it varies | What it probes |
|----------|---------------|----------------|
| `clear` | Baseline, minimal noise | Coding efficiency undisturbed |
| `noisy_line` | Moderate element noise | Error behaviour under ordinary impairment |
| `storm_static` | Heavy noise | Whether anything survives; boundary slip |
| `long_line` | Many repeaters | Error compounding over hops |
| `novice_operator` | Slow, error-prone operators | Human as the bottleneck |
| `expert_operator` | Fast, accurate operators | How much skill is worth |
| `priority_burst` | Many urgent telegrams at once | Priority gain and routine starvation |
| `uniform_text` | Uniform letter distribution | Morse's frequency advantage should vanish or reverse |
| `skewed_text` | ETAOIN-heavy text | Morse's advantage at its strongest |

Message text is drawn from the scenario's letter distribution, and
the identical seeded message stream is used across policies for a
given scenario and seed (the stream is generated first, then each
policy carries it), so policies are compared on the same traffic,
not on luckier draws.

## 10. Measurement Rules

- Every policy is run against every scenario, over at least five
  seeds (`bench/bench.py` enforces this and refuses to fabricate a
  results file when the simulation core is absent).
- Runs are deterministic per (policy, scenario, seed); the same
  triple must reproduce the same result.
- Reported metrics, per run: messages sent and delivered, exact
  message success rate, characters sent, character error rate,
  throughput in characters per tick, mean units per character, mean
  and p95 latency in ticks, urgent and routine mean latency
  separately, and the undelivered count.
- "Success" means exact delivery — a message with one wrong character
  is not a success, however readable. Character error rate is
  reported alongside it so near-misses are visible without inflating
  the success number.
- Losses are published with wins. If Morse loses on uniform text, or
  priority starves routine traffic, or readback's throughput cost
  outweighs its accuracy gain, that is a result, not an embarrassment
  to be averaged away. Seeds must not be cherry-picked; the seed set
  is fixed before looking at outcomes.

## 11. Mapping to Modern Links

| Telegraph concept | Modern analogue |
|-------------------|-----------------|
| Frequency-assigned variable-length code | Source coding; Morse is a hand-built ancestor in the lineage that leads to Huffman coding — optimal prefix codes for a known distribution. Morse is not a Huffman code and is not optimal; it is the same idea, tuned by hand. |
| Fixed 5-element code with framing | Fixed-length block codes / framed symbols: constant cost, errors localised to a block, no boundary slip. |
| Relay repeater re-keying | A regenerator / store-and-forward hop: unlike an analogue amplifier it re-creates the signal, but without error correction it also re-creates the errors. |
| Priority telegram | Strict-priority QoS / traffic classes: latency transferred, not created; starvation is the known failure mode. |
| Operator skill (speed vs error rate) | Link adaptation: choosing a faster, more fragile operating point versus a slower, robust one (the MCS trade-off in modern radios). |
| Readback of garbled words | ARQ / acknowledgement-and-retransmission: accuracy bought with extra transmissions. |
| Line noise flipping elements | Channel bit errors; the variable-vs-fixed contrast mirrors why framing and synchronisation matter in real protocols. |

The mapping is an analogy for intuition, not an equivalence. Modern
systems add error detection and correction, authentication, and
congestion control that this model deliberately omits — which is
exactly why the omissions are instructive.

## 12. Abuse and Security Considerations

The protocol as modelled has no security properties, and the
historical failure modes map cleanly onto modern ones:

- **Priority inflation.** If urgent marking is free and unchecked,
  every sender marks every telegram urgent, the priority class
  becomes the whole traffic, and routine traffic starves for nothing.
  Real QoS systems answer with admission control, policing, or
  pricing; this simulation has none, so `priority_burst` results
  should be read as "what happens without them".
- **Line tapping.** Telegrams are plaintext on a shared medium.
  Anyone with access to the line can read everything; there is no
  confidentiality. Codes that merely compress (Morse included) are
  not encryption.
- **Spoofed telegrams.** Nothing authenticates the sender. Anyone who
  can key the line can inject a telegram that repeaters will faithfully
  relay. There is no signature, no sequence number, no replay
  protection.
- **Operator bribery and the social layer.** Every repeater operator
  reads, and can alter, delay, or suppress, every message they relay.
  The trusted-insider problem is structural: more hops means more
  people who must be trusted, quite apart from noise. No mechanism in
  this specification addresses it, and results about "reliability"
  must not be read as covering it.
- **Denial of service.** Flooding the line with routine traffic,
  marking everything urgent, or simply cutting the wire all deny
  service, and the protocol has no defence beyond the tick cap
  counting what never arrived.

These are documented so that nobody mistakes a clean simulation
result for a deployable design.

## 13. Honest Limits

- This is a simulation with synthetic text distributions, a caricature
  operator model, and a tick-based abstraction of time. Numbers are
  comparable across policies inside the model; they do not predict
  real telegraph performance, historical or modern.
- Morse's advantage is conditional on the text distribution matching
  English letter frequency. Uniform or digit-heavy text erases or
  reverses it, and the benchmark is required to show that.
- The noise model corrupts elements independently; real static,
  fading, and interference are bursty and correlated, which would
  change the error picture.
- Operators do not learn, tire, use abbreviations, or exercise
  judgement about garbled text, all of which real operators did.
- There is no error correction in the base policies, by design, to
  make compounding visible. Conclusions do not transfer to systems
  that have it.
- As stated at the top: this is not an IETF RFC, not a standard, and
  not a specification of anything outside this repository's
  simulation.

## 14. References

- ITU Morse code table and PARIS timing convention (the code and
  timing assignments reproduced in Sections 2–3).
- Baudot code: the historical fixed-length 5-element telegraph code
  that the `fixed` policy is styled on.
- D. A. Huffman, "A Method for the Construction of Minimum-Redundancy
  Codes" (1952) — the optimal variable-length coding result in whose
  lineage Morse sits as a hand-tuned predecessor.
- `CONTRACT.md` in this repository — the binding build contract,
  policy/scenario list, and simulation API.
