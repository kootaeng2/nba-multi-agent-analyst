"""Check that every number an agent writes appears in FACTS (principle: code computes, LLM interprets).

A number in agent text is grounded if it matches some FACTS value at the precision written
(e.g. "8.8" matches 8.83, "56%" or "56" matches 0.558 or 55.8). Small integers (0-10) are allowed
freely because they are counts ("3 games", "2nd round"), and so are years and dates.
"""

from __future__ import annotations

import re

# ASCII-only boundaries: Korean text puts units right after numbers ("8.8점"), and Hangul is \w.
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_.])[-+−]?\d+(?:\.\d+)?(?![A-Za-z0-9_]|\.\d)")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}(?:/\d{2,4})?")
FREE_INTEGERS = set(range(0, 11))


def collect_numbers(obj) -> list[float]:
    out: list[float] = []
    if isinstance(obj, bool):
        return out
    if isinstance(obj, (int, float)):
        out.append(float(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            out += collect_numbers(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out += collect_numbers(v)
    elif isinstance(obj, str):
        out += [float(m.replace("−", "-")) for m in NUMBER_RE.findall(DATE_RE.sub(" ", obj))]
    return out


def _decimals(token: str) -> int:
    return len(token.split(".")[1]) if "." in token else 0


def _matches(token: str, value: float, known: list[float]) -> bool:
    d = _decimals(token)
    tol = 0.5 * 10 ** -d + 1e-9
    for k in known:
        for candidate in (k, abs(k), k * 100, abs(k) * 100):
            if abs(candidate - abs(value)) <= tol:
                return True
    return False


def ungrounded_numbers(text: str, facts: dict) -> list[str]:
    known = collect_numbers(facts)
    bad = []
    for token in NUMBER_RE.findall(DATE_RE.sub(" ", text)):
        value = float(token.replace("−", "-"))
        if value.is_integer() and abs(value) in FREE_INTEGERS:
            continue
        if 1900 <= abs(value) <= 2100 and value.is_integer():
            continue
        if not _matches(token.lstrip("+-−"), value, known):
            bad.append(token)
    return bad


def text_of(output: dict) -> str:
    """All string content of an agent's structured output, joined."""
    parts: list[str] = []

    def walk(o):
        if isinstance(o, str):
            parts.append(o)
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(output)
    return "\n".join(parts)
