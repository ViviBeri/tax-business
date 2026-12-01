#!/usr/bin/env python3
"""Run axe color-contrast checks on key KVB pages in light and dark emulation."""
from __future__ import annotations

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_URL = os.environ.get(
    "KVB_AUDIT_URL", "https://viviberi.github.io/tax-business/"
).rstrip("/") + "/"
AXE_PATH = Path("node_modules/axe-core/axe.min.js")
if not AXE_PATH.is_file():
    raise SystemExit("FAIL: axe-core is missing; install the pinned npm dependency")

AXE_SOURCE = AXE_PATH.read_text(encoding="utf-8")
PAGES = (
    ("english-home", ""),
    ("gst-registration", "services/gst-registration.html"),
    ("tamil-home", "ta/"),
)
SCHEMES = ("light", "dark")
failures: list[str] = []

with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    for page_name, route in PAGES:
        for scheme in SCHEMES:
            label = f"{page_name}-{scheme}"
            page = browser.new_page(
                viewport={"width": 390, "height": 844},
                color_scheme=scheme,
                is_mobile=True,
                has_touch=True,
            )
            try:
                response = page.goto(
                    f"{BASE_URL}{route}", wait_until="networkidle", timeout=60000
                )
                if response is None or response.status >= 400:
                    failures.append(
                        f"{label}: page returned {response.status if response else 'no response'}"
                    )
                    continue

                color_scheme = page.locator('meta[name="color-scheme"]').get_attribute("content")
                if color_scheme != "light":
                    failures.append(
                        f"{label}: expected meta color-scheme=light, found {color_scheme!r}"
                    )
                css_scheme = page.locator("html").evaluate(
                    "element => getComputedStyle(element).colorScheme"
                )
                if css_scheme != "light":
                    failures.append(
                        f"{label}: expected computed color-scheme light, found {css_scheme!r}"
                    )
                emulated_dark = page.evaluate(
                    "window.matchMedia('(prefers-color-scheme: dark)').matches"
                )
                if emulated_dark != (scheme == "dark"):
                    failures.append(
                        f"{label}: Playwright preference emulation mismatch; "
                        f"expected dark={scheme == 'dark'}, found {emulated_dark}"
                    )

                page.add_script_tag(content=AXE_SOURCE)
                result = page.evaluate("""async () => {
                    const audit = await axe.run(document, {
                        runOnly: { type: "rule", values: ["color-contrast"] }
                    });
                    return {
                        passes: audit.passes.length,
                        violations: audit.violations.map(violation => ({
                            id: violation.id,
                            impact: violation.impact,
                            nodes: violation.nodes.map(node => ({
                                target: node.target,
                                summary: node.failureSummary
                            }))
                        }))
                    };
                }""")
                print(
                    f"{label}: axe color-contrast passes={result['passes']} "
                    f"violations={len(result['violations'])}"
                )
                for violation in result["violations"]:
                    for node in violation["nodes"]:
                        failures.append(
                            f"{label}: {violation['id']} {node['target']}: {node['summary']}"
                        )
            except Exception as error:
                failures.append(f"{label}: audit failed: {error}")
            finally:
                page.close()
    browser.close()

if failures:
    raise SystemExit("FAIL: accessibility audit\n" + "\n".join(failures))

print("PASS: axe color-contrast checks passed for all three pages in both colour schemes")
