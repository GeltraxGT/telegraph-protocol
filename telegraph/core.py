"""Telegraph Protocol -- simulation core (Slice A).

Simulation only.  Morse-era messaging modelled as a protocol:
variable-length codes assigned by letter frequency, operator skill as a
link parameter, line noise, relay repeaters re-keying down a chain, and
priority telegrams jumping repeater queues.

Model summary (see CONTRACT.md; the RFC-style SPEC lands in Slice B):

* Timing (PARIS standard): dot=1, dash=3, intra-letter gap=1,
  letter gap=3, word gap=7 units.  One tick is one timing unit at
  operator speed 1.0; transmission time is ``units / speed``.
* Traffic: messages arrive over time (exponential inter-arrivals) with
  an urgent/routine priority flag.  Message text is drawn from a
  letter distribution per scenario (English-frequency-skewed, uniform,
  or strongly ETAOIN-sharpened).  The message stream is generated
  first, from ``(scenario, seed)`` only, so every policy faces the
  identical seeded stream for a given scenario and seed.
* Relay chain: ``hops`` repeaters, each a single server with its own
  queue.  A repeater re-keys exactly what it heard; it never corrects
  content.  Errors therefore compound over hops -- a garble introduced
  at hop 1 is faithfully re-transmitted by every later hop and can be
  garbled further.
* Noise: ``noise`` is a per-unit-time line-noise probability, so a
  segment of ``u`` units is corrupted with probability
  ``1 - (1 - noise) ** u`` (a dash is exposed three times as long as a
  dot).  Operator keying error adds a per-element probability on
  keyed (on) elements.  Corruption types: dot<->dash flip (70% of
  on-element corruptions; timing distortion is the common case),
  dropped element (30%), and spurious element inserted into a gap.
  Corrupted elements decode to wrong characters; they are counted,
  never silently fixed.
* Boundary slip (Morse): corruption acts on the on/off timing stream.
  A dropped dot merges its surrounding intra-letter gaps into a
  letter gap and splits one letter into two; a spurious element in a
  letter gap merges two letters into one longer code; a spurious
  element in a word gap inserts a spurious letter.  One corruption
  can therefore garble neighbouring characters.
* Fixed code: Baudot-style 5-element code.  Each character is one
  frame of 7 units (1 start + 5 data + 1 stop, async framing), every
  character the same cost, element unit duration identical to a Morse
  dot.  Five bits give 32 codes, fewer than A-Z + 0-9 + space, so --
  as in real Baudot/ITA2 -- digits live behind a FIGS shift code and
  letters behind LTRS; the receiver also applies unshift-on-space
  (a space frame resets to letters), which bounds shift garbling to
  one word.  The code assignment here is sequential (Baudot-style),
  not the historical ITA2 table.  Slot errors are modelled as bit
  flips: the receiver resynchronises on every frame, so a dropped or
  spurious element garbles at most the character whose frame it lands
  in -- fixed framing localises errors, at the price of 7 units for
  every character including 'E'.  The fixed policy uses the priority
  queue, so ``morse`` vs ``fixed`` isolates the code, and
  ``morse_fifo`` is the no-priority ablation.
* Operator skill: novice / trained / expert.  Skill is modelled as
  dominating, not trading off: an expert is both faster and more
  accurate than a novice (that is what skill means), so the honest
  comparison is how much backlog and error a novice link accumulates
  under the same offered load.  Speed and base error rate are
  parameterised in ``OPERATORS`` for sweeps.
* Priority: urgent telegrams jump ahead of waiting routine telegrams
  in every repeater queue (non-preemptive: a transmission already
  being keyed finishes).  Routine delay/starvation is measured via
  per-class mean latency.
* Readback (``morse_readback``): one readback round per hop.  The
  receiving operator keys the received text back; the sender compares
  the readback it hears, word by word, against what it sent, and
  re-keys only the words that differ (whole message if the word
  counts differ, i.e. boundary slip changed the word structure).
  The receiver substitutes the re-keyed words.  Readback and re-key
  transmissions are themselves noisy and occupy the repeater, so
  readback buys accuracy with roughly double the units and service
  time; it can occasionally make a word worse (a readback garble
  triggers a needless re-key that then garbles).  That is modelled,
  not assumed away.

Honest expectations, to be tested rather than assumed: Morse beats
the fixed code on units/char only under strongly skewed letter
frequency (ordinary English, at PARIS timing, costs more units/char
than a 7-unit framed Baudot character); uniform text reverses it
further; noise hurts the variable-length code worse per corruption
because of boundary slip, while fixed framing localises errors;
repeaters compound errors; priority helps urgent telegrams and taxes
routine ones; readback buys accuracy with throughput.

Metrics from :func:`simulate` are JSON-serialisable and deterministic
per ``(policy, scenario, seed)``.  Definitions:

* ``messages_sent`` -- messages in the generated stream (offered load).
* ``messages_delivered`` -- messages whose final hop completed by the
  tick cap.  ``undelivered = messages_sent - messages_delivered``
  (includes messages still queued, in service, or not yet arrived at
  the cap).
* ``message_success_rate`` -- delivered messages whose received text
  exactly equals the original, divided by ``messages_sent``.
* ``chars_sent`` -- total characters (including spaces) in the stream.
* ``char_error_rate`` -- Levenshtein edit distance between original
  and received text, summed over delivered messages, divided by the
  original characters of delivered messages, capped at 1.0.  1.0 if
  nothing was delivered.  Undelivered messages are reported via
  ``undelivered``, not folded into this rate.
* ``throughput_chars_per_tick`` -- original characters of delivered
  messages divided by elapsed simulation ticks (last delivery time,
  or the tick cap if anything was undelivered).
* ``mean_units_per_char`` -- units keyed per original character per
  hop: total units keyed on all hops (including readback/re-key
  units) divided by ``chars_sent * hops``.  With a tight tick cap
  this understates the encoding cost because later hops never keyed;
  it is an encoding-efficiency metric at the default cap.
* ``mean_latency_ticks`` / ``p95_latency_ticks`` -- delivery time
  minus arrival time over delivered messages (p95 by nearest rank);
  0.0 if none delivered.  ``urgent_mean_latency`` and
  ``routine_mean_latency`` are the per-class means, 0.0 if no message
  of that class was delivered.
"""

from __future__ import annotations

import heapq
import random

__all__ = [
    "MORSE",
    "OPERATORS",
    "POLICIES",
    "SCENARIOS",
    "encode_text",
    "units_for_text",
    "generate_stream",
    "simulate",
]

# ---------------------------------------------------------------------------
# Morse table and timing
# ---------------------------------------------------------------------------

MORSE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".",
    "F": "..-.", "G": "--.", "H": "....", "I": "..", "J": ".---",
    "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---",
    "P": ".--.", "Q": "--.-", "R": ".-.", "S": "...", "T": "-",
    "U": "..-", "V": "...-", "W": ".--", "X": "-..-", "Y": "-.--",
    "Z": "--..",
    "0": "-----", "1": ".----", "2": "..---", "3": "...--",
    "4": "....-", "5": ".....", "6": "-....", "7": "--...",
    "8": "---..", "9": "----.",
    " ": "",  # space is the word gap; it has no elements of its own
}

DOT_UNITS = 1
DASH_UNITS = 3
INTRA_LETTER_GAP = 1
LETTER_GAP = 3
WORD_GAP = 7

_REVERSE_MORSE = {code: ch for ch, code in MORSE.items() if code}

# A character a repeater heard but could not decode is re-keyed as an
# unassigned six-dot pattern, which decodes as unknown again at the
# next hop.  Unknowns are preserved and counted, never dropped.
_UNKNOWN_CODE = "......"


def _normalise(text):
    """Upper-case, collapse whitespace runs to single spaces, strip."""
    return " ".join(str(text).upper().split())


def encode_text(text):
    """Encode text as a list of ``(is_on, units)`` timing segments.

    Segments alternate on/off, carry no leading/trailing gap, and use
    PARIS timing (dot 1, dash 3, intra-letter gap 1, letter gap 3,
    word gap 7).  Input is case-insensitive; runs of whitespace become
    one word gap and leading/trailing whitespace is dropped.  Raises
    ``ValueError`` for characters outside A-Z, 0-9 and space.
    """
    return _encode_segments(_normalise(text), allow_unknown=False)


def _encode_segments(text, allow_unknown):
    segments = []
    words = text.split(" ") if text else []
    for wi, word in enumerate(words):
        if wi:
            segments.append((False, WORD_GAP))
        for li, ch in enumerate(word):
            if li:
                segments.append((False, LETTER_GAP))
            if ch == "?" and allow_unknown:
                code = _UNKNOWN_CODE
            elif ch in MORSE and MORSE[ch]:
                code = MORSE[ch]
            else:
                raise ValueError(f"unsupported character for Morse: {ch!r}")
            for ei, element in enumerate(code):
                if ei:
                    segments.append((False, INTRA_LETTER_GAP))
                segments.append(
                    (True, DOT_UNITS if element == "." else DASH_UNITS)
                )
    return segments


def units_for_text(text):
    """Total Morse timing units to key ``text`` (no trailing gap)."""
    return sum(units for _on, units in encode_text(text))


# ---------------------------------------------------------------------------
# Fixed-length 5-element (Baudot-style) code
# ---------------------------------------------------------------------------

FIXED_FRAME_UNITS = 7  # 1 start + 5 data + 1 stop, async framing
_FIXED_SPACE = 27
_FIXED_FIGS = 28
_FIXED_LTRS = 29
_FIXED_UNKNOWN = 0
# Sequential assignment: 1-26 = A-Z, 27 = space, 28/29 = shifts.
# In FIGS mode 1-10 = 1-9,0.  Codes 0, 30, 31 are unassigned.
_FIXED_LETTER = {chr(ord("A") + i): i + 1 for i in range(26)}
_FIXED_DIGIT = {str(d): (d if d else 10) for d in range(10)}


def _fixed_encode(text):
    """Encode normalised text as a list of 5-bit frame codes."""
    frames = []
    figs = False
    for ch in text:
        if ch == " ":
            frames.append(_FIXED_SPACE)
            figs = False  # unshift-on-space, sender and receiver agree
        elif ch == "?":
            frames.append(_FIXED_UNKNOWN)
        elif ch.isdigit():
            if not figs:
                frames.append(_FIXED_FIGS)
                figs = True
            frames.append(_FIXED_DIGIT[ch])
        elif ch in _FIXED_LETTER:
            if figs:
                frames.append(_FIXED_LTRS)
                figs = False
            frames.append(_FIXED_LETTER[ch])
        else:
            raise ValueError(f"unsupported character for fixed code: {ch!r}")
    return frames


def _fixed_decode(frames):
    chars = []
    figs = False
    for code in frames:
        if code == _FIXED_SPACE:
            chars.append(" ")
            figs = False  # unshift-on-space bounds shift garbling
        elif code == _FIXED_FIGS:
            figs = True
        elif code == _FIXED_LTRS:
            figs = False
        elif figs and 1 <= code <= 10:
            chars.append(str(code % 10))
        elif not figs and 1 <= code <= 26:
            chars.append(chr(ord("A") + code - 1))
        else:
            chars.append("?")
    return _normalise("".join(chars))


# ---------------------------------------------------------------------------
# Operators, policies, scenarios
# ---------------------------------------------------------------------------

OPERATORS = {
    # speed: units per tick multiplier.  error: per-element keying
    # error probability, added to line noise on keyed elements.
    "novice": {"speed": 0.6, "error": 0.004},
    "trained": {"speed": 1.0, "error": 0.0005},
    "expert": {"speed": 1.6, "error": 0.0002},
}

POLICIES = {
    "morse": {
        "code": "morse",
        "priority": True,
        "readback": False,
        "description": "Variable-length Morse + priority queue.",
    },
    "morse_fifo": {
        "code": "morse",
        "priority": False,
        "readback": False,
        "description": "Morse, first-in-first-out queues (priority ablation).",
    },
    "fixed": {
        "code": "fixed",
        "priority": True,
        "readback": False,
        "description": (
            "Fixed-length 5-element Baudot-style code, 7 units/char "
            "framed, priority queue (same queue discipline as morse, "
            "so the comparison isolates the code)."
        ),
    },
    "morse_readback": {
        "code": "morse",
        "priority": True,
        "readback": True,
        "description": (
            "Morse + one readback round per hop: receiver keys the "
            "received text back, sender re-keys only the words that "
            "differ (whole message if word counts differ)."
        ),
    },
}

# Standard English letter frequencies (percent).
_ENGLISH_FREQ = {
    "E": 12.7, "T": 9.1, "A": 8.2, "O": 7.5, "I": 7.0, "N": 6.7,
    "S": 6.3, "H": 6.1, "R": 6.0, "D": 4.3, "L": 4.0, "C": 2.8,
    "U": 2.8, "M": 2.4, "W": 2.4, "F": 2.2, "G": 2.0, "Y": 2.0,
    "P": 1.9, "B": 1.5, "V": 1.0, "K": 0.8, "J": 0.15, "X": 0.15,
    "Q": 0.10, "Z": 0.07,
}

_DISTRIBUTIONS = {
    "english": _ENGLISH_FREQ,
    "uniform": {ch: 1.0 for ch in _ENGLISH_FREQ},
    # Strongly ETAOIN-sharpened synthetic traffic (formulaic telegrams):
    # weight proportional to English frequency cubed.  Labelled as a
    # sharpening, not claimed as natural text.
    "skewed": {ch: f ** 3 for ch, f in _ENGLISH_FREQ.items()},
}

_BASE_SCENARIO = {
    "hops": 3,
    "noise": 0.0002,          # per-unit-time line-noise probability
    "operator": "trained",
    "distribution": "english",
    "n_messages": 48,
    "mean_interarrival": 600.0,  # ticks; offered load below capacity
    "urgent_fraction": 0.15,
}


def _scenario(**overrides):
    params = dict(_BASE_SCENARIO)
    params.update(overrides)
    return params


# Scenarios are single-factor variations on "clear" (except the two
# noise levels), so each comparison isolates one mechanism.
SCENARIOS = {
    "clear": _scenario(),
    "noisy_line": _scenario(noise=0.0025),
    "storm_static": _scenario(noise=0.010),
    "long_line": _scenario(hops=10),
    "novice_operator": _scenario(operator="novice"),
    "expert_operator": _scenario(operator="expert"),
    "priority_burst": _scenario(
        mean_interarrival=150.0, urgent_fraction=0.5
    ),
    "uniform_text": _scenario(distribution="uniform"),
    "skewed_text": _scenario(distribution="skewed"),
}

DEFAULT_TICKS = 200_000.0


# ---------------------------------------------------------------------------
# Traffic stream (identical across policies for a scenario + seed)
# ---------------------------------------------------------------------------

def generate_stream(scenario, seed=42):
    """Generate the message stream for ``scenario`` and ``seed``.

    Returns a list of dicts with ``arrival`` (tick), ``urgent`` (bool)
    and ``text``.  Depends only on ``(scenario, seed)`` -- never on the
    policy -- so all policies face identical traffic.
    """
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario: {scenario!r}")
    params = SCENARIOS[scenario]
    rng = random.Random(f"telegraph-stream:{scenario}:{seed}")
    dist = _DISTRIBUTIONS[params["distribution"]]
    letters = sorted(dist)
    weights = [dist[ch] for ch in letters]
    stream = []
    arrival = 0.0
    for _ in range(params["n_messages"]):
        arrival += rng.expovariate(1.0 / params["mean_interarrival"])
        urgent = rng.random() < params["urgent_fraction"]
        words = []
        for _ in range(rng.randint(4, 7)):
            length = rng.randint(3, 7)
            words.append("".join(rng.choices(letters, weights, k=length)))
        stream.append(
            {"arrival": arrival, "urgent": urgent, "text": " ".join(words)}
        )
    return stream


# ---------------------------------------------------------------------------
# One hop of transmission, with corruption
# ---------------------------------------------------------------------------

def _segment_corruption_prob(units, noise, operator_error):
    """P(segment corrupted): line noise per unit time, plus the
    operator's per-element keying error on keyed elements."""
    survive = (1.0 - noise) ** units * (1.0 - operator_error)
    return 1.0 - survive


def _morse_transmit(text, rng, noise, operator_error):
    """Key ``text`` over one Morse hop.  Returns (received, units_keyed).

    Corruption acts on the timing stream: an on-element flips
    dot<->dash or is dropped (merging its gaps); a gap gains a
    spurious dot element (splitting the gap).  Decoding classifies
    on-segments as dot (1 unit) or dash (>=2) and gaps as intra-letter
    (1), letter (2-4) or word (>=5), so drops/spurious elements slip
    letter and word boundaries and garble neighbours.
    """
    segments = _encode_segments(text, allow_unknown=True)
    units_keyed = sum(u for _on, u in segments)
    corrupted = []
    for is_on, units in segments:
        if is_on:
            p = _segment_corruption_prob(units, noise, operator_error)
            if rng.random() < p:
                if rng.random() < 0.7:
                    # Flip dot<->dash (timing distortion, the common
                    # case; outright drops are rarer).
                    corrupted.append(
                        (True, DASH_UNITS if units == DOT_UNITS else DOT_UNITS)
                    )
                else:
                    # Dropped element: the key stays up, gaps merge.
                    corrupted.append((False, units))
            else:
                corrupted.append((True, units))
        else:
            # Spurious element from line noise only (operator is not
            # keying during a gap).  It splits the gap around a dot.
            p = 1.0 - (1.0 - noise) ** units
            if rng.random() < p:
                left = (units - 1) // 2
                right = units - 1 - left
                if left:
                    corrupted.append((False, left))
                corrupted.append((True, DOT_UNITS))
                if right:
                    corrupted.append((False, right))
            else:
                corrupted.append((False, units))
    return _morse_decode(corrupted), units_keyed


def _morse_decode(segments):
    # Merge adjacent same-state segments; trim leading/trailing gaps.
    merged = []
    for is_on, units in segments:
        if merged and merged[-1][0] == is_on:
            merged[-1] = (is_on, merged[-1][1] + units)
        else:
            merged.append((is_on, units))
    while merged and not merged[0][0]:
        merged.pop(0)
    while merged and not merged[-1][0]:
        merged.pop()
    words = []
    word = []
    code = []
    for is_on, units in merged:
        if is_on:
            code.append("." if units <= DOT_UNITS else "-")
        elif units <= INTRA_LETTER_GAP:
            continue  # gap inside a letter
        else:
            if code:
                word.append(_REVERSE_MORSE.get("".join(code), "?"))
                code = []
            if units >= 5:  # word gap (nominal 7)
                if word:
                    words.append("".join(word))
                    word = []
    if code:
        word.append(_REVERSE_MORSE.get("".join(code), "?"))
    if word:
        words.append("".join(word))
    return " ".join(words)


def _fixed_transmit(text, rng, noise, operator_error):
    """Key ``text`` over one fixed-code hop.  Returns (received, units).

    Each 5-bit frame is resynchronised by its start/stop framing, so a
    slot error (modelled as a bit flip; a dropped slot reads as 0 and
    a spurious slot as 1) garbles at most its own character.
    """
    frames = _fixed_encode(text)
    units_keyed = FIXED_FRAME_UNITS * len(frames)
    p_bit = _segment_corruption_prob(1, noise, operator_error)
    received_frames = []
    for code in frames:
        received = code
        for bit in range(5):
            if rng.random() < p_bit:
                received ^= 1 << bit
        received_frames.append(received)
    return _fixed_decode(received_frames), units_keyed


def _transmit(code, text, rng, noise, operator_error):
    if code == "fixed":
        return _fixed_transmit(text, rng, noise, operator_error)
    return _morse_transmit(text, rng, noise, operator_error)


def _hop_with_readback(text, rng, noise, operator_error):
    """One Morse hop with a single readback round.

    Returns (received_text, total_units_keyed) where the units include
    the forward transmission, the readback, and any re-keyed words.
    """
    received, units = _morse_transmit(text, rng, noise, operator_error)
    # Receiver keys back what it heard; sender hears a noisy readback.
    readback_heard, readback_units = _morse_transmit(
        received, rng, noise, operator_error
    )
    units += readback_units
    sent_words = text.split(" ") if text else []
    heard_words = readback_heard.split(" ") if readback_heard else []
    received_words = received.split(" ") if received else []
    if len(heard_words) != len(sent_words) or len(received_words) != len(
        sent_words
    ):
        # Boundary slip changed the word structure: the sender cannot
        # localise the garble, so it re-keys the whole message once
        # and the receiver adopts that copy wholesale.
        resent, resent_units = _morse_transmit(
            text, rng, noise, operator_error
        )
        return resent, units + resent_units
    differing = [
        i for i, (sent, heard) in enumerate(zip(sent_words, heard_words))
        if sent != heard
    ]
    if not differing:
        return received, units
    resent_text = " ".join(sent_words[i] for i in differing)
    resent_heard, resent_units = _morse_transmit(
        resent_text, rng, noise, operator_error
    )
    units += resent_units
    resent_words = resent_heard.split(" ") if resent_heard else []
    if len(resent_words) == len(differing):
        for index, word in zip(differing, resent_words):
            received_words[index] = word
    # If the re-key itself slipped boundaries, the receiver cannot
    # align it and keeps its original copy of those words.
    return " ".join(received_words), units


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------

def _levenshtein(a, b):
    if a == b:
        return 0
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        current = [i]
        for j, cb in enumerate(b, start=1):
            current.append(
                min(previous[j] + 1, current[j - 1] + 1,
                    previous[j - 1] + (ca != cb))
            )
        previous = current
    return previous[-1]


def simulate(policy, scenario, seed=42, ticks=None):
    """Simulate ``policy`` on ``scenario`` and return a metrics dict.

    Deterministic per ``(policy, scenario, seed)``; JSON-serialisable.
    ``ticks`` is the simulation time cap (default generous enough to
    drain every scenario); messages not delivered by the cap are
    counted in ``undelivered``.  See the module docstring for metric
    definitions.
    """
    if policy not in POLICIES:
        raise ValueError(f"unknown policy: {policy!r}")
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario: {scenario!r}")
    if ticks is None:
        ticks = DEFAULT_TICKS
    if ticks <= 0:
        raise ValueError("ticks must be positive")

    policy_cfg = POLICIES[policy]
    params = SCENARIOS[scenario]
    operator = OPERATORS[params["operator"]]
    hops = params["hops"]
    stream = generate_stream(scenario, seed)
    # Noise draws are seeded by (scenario, seed) only -- paired across
    # policies, so policy comparisons share as much of the noise
    # stream as their different element counts allow.
    rng = random.Random(f"telegraph-noise:{scenario}:{seed}")

    messages = [
        {
            "arrival": entry["arrival"],
            "urgent": entry["urgent"],
            "original": entry["text"],
            "current": entry["text"],
            "hop": 0,
        }
        for entry in stream
    ]

    # Discrete-event simulation.  Each repeater is a single server
    # with a queue; urgent messages jump waiting routine ones when
    # the policy has priority (non-preemptive).
    queues = [[] for _ in range(hops)]       # heap per repeater
    busy = [False] * hops
    events = []                              # (time, seq, kind, msg)
    seq = 0

    def push_event(time, kind, msg):
        nonlocal seq
        heapq.heappush(events, (time, seq, kind, msg))
        seq += 1

    def enqueue(msg, stage, now):
        nonlocal seq
        rank = 0 if (policy_cfg["priority"] and msg["urgent"]) else 1
        if not policy_cfg["priority"]:
            rank = 0
        heapq.heappush(queues[stage], (rank, seq, msg))
        seq += 1
        try_start(stage, now)

    def try_start(stage, now):
        if busy[stage] or not queues[stage]:
            return
        _rank, _seq, msg = heapq.heappop(queues[stage])
        busy[stage] = True
        if policy_cfg["readback"]:
            received, units = _hop_with_readback(
                msg["current"], rng, params["noise"], operator["error"]
            )
        else:
            received, units = _transmit(
                policy_cfg["code"], msg["current"], rng,
                params["noise"], operator["error"],
            )
        msg["current"] = received
        msg["units_keyed"] = msg.get("units_keyed", 0) + units
        duration = units / operator["speed"]
        push_event(now + duration, "complete", msg)

    for msg in messages:
        push_event(msg["arrival"], "arrival", msg)

    delivered = []
    while events:
        now, _seq, kind, msg = heapq.heappop(events)
        if now > ticks:
            break
        if kind == "arrival":
            enqueue(msg, 0, now)
        else:  # a hop finished keying
            stage = msg["hop"]
            busy[stage] = False
            msg["hop"] += 1
            if msg["hop"] >= hops:
                msg["delivered_at"] = now
                delivered.append(msg)
            else:
                enqueue(msg, msg["hop"], now)
            try_start(stage, now)

    messages_sent = len(messages)
    messages_delivered = len(delivered)
    chars_sent = sum(len(m["original"]) for m in messages)
    total_units_keyed = sum(m.get("units_keyed", 0) for m in messages)

    exact = sum(1 for m in delivered if m["current"] == m["original"])
    delivered_chars = sum(len(m["original"]) for m in delivered)
    edit_distance = sum(
        _levenshtein(m["original"], m["current"]) for m in delivered
    )
    if delivered_chars:
        char_error_rate = min(1.0, edit_distance / delivered_chars)
    else:
        char_error_rate = 1.0

    latencies = sorted(m["delivered_at"] - m["arrival"] for m in delivered)
    urgent_lat = [
        m["delivered_at"] - m["arrival"] for m in delivered if m["urgent"]
    ]
    routine_lat = [
        m["delivered_at"] - m["arrival"] for m in delivered if not m["urgent"]
    ]

    def mean(values):
        return sum(values) / len(values) if values else 0.0

    if latencies:
        rank = max(1, -(-95 * len(latencies) // 100))  # ceil(0.95 * n)
        p95 = latencies[min(rank, len(latencies)) - 1]
    else:
        p95 = 0.0

    undelivered = messages_sent - messages_delivered
    elapsed = ticks if undelivered else (
        max((m["delivered_at"] for m in delivered), default=0.0)
    )
    throughput = delivered_chars / elapsed if elapsed > 0 else 0.0

    return {
        "policy": policy,
        "scenario": scenario,
        "seed": seed,
        "hops": hops,
        "messages_sent": messages_sent,
        "messages_delivered": messages_delivered,
        "message_success_rate": (
            exact / messages_sent if messages_sent else 0.0
        ),
        "chars_sent": chars_sent,
        "char_error_rate": char_error_rate,
        "throughput_chars_per_tick": throughput,
        "mean_units_per_char": (
            total_units_keyed / (chars_sent * hops) if chars_sent else 0.0
        ),
        "mean_latency_ticks": mean(latencies),
        "p95_latency_ticks": p95,
        "urgent_mean_latency": mean(urgent_lat),
        "routine_mean_latency": mean(routine_lat),
        "undelivered": undelivered,
    }
