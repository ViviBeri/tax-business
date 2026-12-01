#!/usr/bin/env python3
"""Verify the shared KVB palette tokens and approved WCAG contrast pairings."""
from __future__ import annotations

import re
from pathlib import Path

CSS = Path("styles/kvb-claret.css")
EXPECTED = {
    "--green": "#205A28",
    "--green-deep": "#143D1B",
    "--gold": "#D9A441",
    "--red": "#C72B32",
    "--bg": "#F7F9F5",
    "--surface": "#FFFFFF",
    "--ink": "#14231A",
    "--muted": "#4A5A4F",
    "--border": "#DDE5DA",
}


def luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [
        value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
        for value in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(first: str, second: str) -> float:
    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


source = CSS.read_text(encoding="utf-8")
tokens: dict[str, str] = {}
for name, value in re.findall(r"(--[a-z-]+)\s*:\s*(#[0-9A-Fa-f]{6})\s*;", source):
    if name in tokens:
        raise SystemExit(f"FAIL: duplicate palette token {name}")
    tokens[name] = value.upper()

if tokens != EXPECTED:
    missing = sorted(set(EXPECTED) - set(tokens))
    unexpected = sorted(set(tokens) - set(EXPECTED))
    mismatched = {
        key: (EXPECTED[key], tokens.get(key))
        for key in EXPECTED
        if tokens.get(key) != EXPECTED[key]
    }
    raise SystemExit(
        f"FAIL: palette token mismatch; missing={missing}, unexpected={unexpected}, "
        f"mismatched={mismatched}"
    )

text_pairs = [
    ("ink on page background", "--ink", "--bg"),
    ("muted text on page background", "--muted", "--bg"),
    ("green text on white surface", "--green", "--surface"),
    ("deep-green text on white surface", "--green-deep", "--surface"),
    ("red warning text on white surface", "--red", "--surface"),
    ("gold text on deep-green surface", "--gold", "--green-deep"),
]
ui_pairs = [
    ("green control boundary on white surface", "--green", "--surface"),
    ("red warning indicator on white surface", "--red", "--surface"),
    ("gold accent on deep-green surface", "--gold", "--green-deep"),
]

failures = []
for label, foreground, background in text_pairs:
    ratio = contrast(tokens[foreground], tokens[background])
    print(f"TEXT {label}: {ratio:.2f}:1 (required 4.5:1)")
    if ratio < 4.5:
        failures.append(f"{label}: {ratio:.2f}:1 < 4.5:1")

for label, foreground, background in ui_pairs:
    ratio = contrast(tokens[foreground], tokens[background])
    print(f"UI   {label}: {ratio:.2f}:1 (required 3:1)")
    if ratio < 3:
        failures.append(f"{label}: {ratio:.2f}:1 < 3:1")

if failures:
    raise SystemExit("FAIL: " + "; ".join(failures))

print(f"PASS: {len(EXPECTED)} unique shared tokens and {len(text_pairs) + len(ui_pairs)} contrast pairings")
