#!/usr/bin/env python3
"""Audit rendered colour contrast across representative KVB page templates."""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright

BASE_URL = os.environ.get(
    "KVB_AUDIT_URL", "https://viviberi.github.io/tax-business/"
).rstrip("/") + "/"
REQUIRE_LOCAL = os.environ.get("KVB_REQUIRE_LOCAL_AUDIT") == "1"
AXE_PATH = Path("node_modules/axe-core/axe.min.js")

if REQUIRE_LOCAL and urlparse(BASE_URL).hostname not in {"127.0.0.1", "localhost"}:
    raise SystemExit(f"FAIL: PR audit base must be loopback, got {BASE_URL!r}")
if not AXE_PATH.is_file():
    raise SystemExit("FAIL: axe-core is missing; install the pinned npm dependency")

AXE_SOURCE = AXE_PATH.read_text(encoding="utf-8")
# Full-page template coverage plus focused FAQ and contact-section checks.
PAGES = (
    ("english-service", "services/gst-registration.html", None),
    ("tamil-service", "ta/services/gst.html", None),
    ("location", "locations/gst-registration-puducherry.html", None),
    ("calculator-tool", "tools/gst-calculator.html", None),
    ("faq-section", "services/gst-registration.html", ".faq-list"),
    ("contact-section", "", "#contact"),
)
SCHEMES = ("light", "dark")
failures: list[str] = []
incomplete_count = 0

with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    for page_name, route, context_selector in PAGES:
        for scheme in SCHEMES:
            label = f"{page_name}-{scheme}"
            page = browser.new_page(
                viewport={"width": 390, "height": 844},
                color_scheme=scheme,
                is_mobile=True,
                has_touch=True,
            )
            try:
                target_url = urljoin(BASE_URL, route)
                response = page.goto(target_url, wait_until="networkidle", timeout=60000)
                final_url = page.url
                parsed_final = urlparse(final_url)
                print(f"{label}: audited_url={final_url}")
                if REQUIRE_LOCAL and parsed_final.hostname not in {"127.0.0.1", "localhost"}:
                    failures.append(f"{label}: escaped local audit host: {final_url}")
                    continue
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
                        f"{label}: preference emulation mismatch; "
                        f"expected dark={scheme == 'dark'}, found {emulated_dark}"
                    )

                if context_selector:
                    context = page.locator(context_selector)
                    if context.count() != 1:
                        failures.append(
                            f"{label}: expected one context {context_selector!r}, "
                            f"found {context.count()}"
                        )
                        continue
                    context.evaluate("element => element.scrollIntoView()")
                    axe_context = context
                else:
                    axe_context = page.locator("html")

                page.add_script_tag(content=AXE_SOURCE)
                result = axe_context.evaluate("""async element => {
                    const audit = await axe.run(element, {
                        runOnly: { type: "rule", values: ["color-contrast"] }
                    });
                    const summarize = item => ({
                        id: item.id,
                        impact: item.impact,
                        nodes: item.nodes.map(node => ({
                            target: node.target,
                            summary: node.failureSummary
                        }))
                    });
                    return {
                        passes: audit.passes.length,
                        violations: audit.violations.map(summarize),
                        incomplete: audit.incomplete.map(summarize)
                    };
                }""")
                print(
                    f"{label}: axe color-contrast passes={result['passes']} "
                    f"violations={len(result['violations'])} "
                    f"incomplete={len(result['incomplete'])}"
                )
                for item in result["violations"]:
                    for node in item["nodes"]:
                        failures.append(
                            f"{label}: {item['id']} {node['target']}: {node['summary']}"
                        )
                for item in result["incomplete"]:
                    for node in item["nodes"]:
                        summary = node["summary"] or "Manual review required; axe could not determine contrast."
                        print(
                            f"INCOMPLETE {label}: {item['id']} {node['target']}: {summary}"
                        )
                        incomplete_count += 1
            except Exception as error:
                failures.append(f"{label}: audit failed: {error}")
            finally:
                page.close()
    browser.close()

if failures:
    raise SystemExit("FAIL: accessibility audit\n" + "\n".join(failures))

print(
    f"PASS: zero axe color-contrast violations across {len(PAGES)} page/section "
    f"targets in both schemes; {incomplete_count} incomplete node(s) reported for review"
)
