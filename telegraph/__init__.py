"""Telegraph Protocol: Morse-era messaging as a protocol (simulation)."""

from .core import (
    MORSE,
    OPERATORS,
    POLICIES,
    SCENARIOS,
    encode_text,
    generate_stream,
    simulate,
    units_for_text,
)

__all__ = [
    "MORSE",
    "OPERATORS",
    "POLICIES",
    "SCENARIOS",
    "encode_text",
    "generate_stream",
    "simulate",
    "units_for_text",
]
