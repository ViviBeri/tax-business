#!/usr/bin/env python3
"""Read-only dark/light rendering diagnostic for the deployed KVB homepage."""
from __future__ import annotations

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_URL = os.environ.get("KVB_LIVE_URL", "https://viviberi.github.io/tax-business/")
OUT = Path("live-dark-mode-artifacts")
OUT.mkdir(parents=True, exist_ok=True)

SELECTORS = {
    "hero_stat_text": ".glass-card h3, .glass-card p",
    "process_headings_and_text": ".timeline-steps .step h3, .timeline-steps .step p",
    "trust_badges": ".proof-strip .proof-chip",
    "business_category_chips": "#business .chips > *",
}

INSPECT_JS = r"""
element => {
  const parse = value => {
    const match = value.match(/rgba?\(([^)]+)\)/i);
    if (!match) return null;
    const parts = match[1].replace(/\s*\/\s*/g, ",").split(",").map(v => v.trim());
    if (parts.length < 3) return null;
    const channel = v => v.endsWith("%") ? Number(v.slice(0, -1)) * 2.55 : Number(v);
    return {
      r: channel(parts[0]), g: channel(parts[1]), b: channel(parts[2]),
      a: parts.length > 3 ? (parts[3].endsWith("%") ? Number(parts[3].slice(0, -1)) / 100 : Number(parts[3])) : 1
    };
  };
  const composite = (front, back, opacity = 1) => {
    const a = Math.max(0, Math.min(1, front.a * opacity));
    return {
      r: front.r * a + back.r * (1 - a),
      g: front.g * a + back.g * (1 - a),
      b: front.b * a + back.b * (1 - a),
      a: 1
    };
  };
  const luminance = c => {
    const linear = v => {
      const x = v / 255;
      return x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * linear(c.r) + 0.7152 * linear(c.g) + 0.0722 * linear(c.b);
  };
  const ratio = (a, b) => {
    const l1 = luminance(a), l2 = luminance(b);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  };
  const chain = [];
  for (let node = element; node && node.nodeType === 1; node = node.parentElement) {
    const style = getComputedStyle(node);
    chain.push({
      tag: node.tagName.toLowerCase(),
      className: typeof node.className === "string" ? node.className : "",
      opacity: Number(style.opacity),
      color: style.color,
      backgroundColor: style.backgroundColor
    });
  }
  const foreground = parse(getComputedStyle(element).color);
  let background = {r: 255, g: 255, b: 255, a: 1};
  for (const item of chain.slice().reverse()) {
    const bg = parse(item.backgroundColor);
    if (bg && bg.a > 0) background = composite(bg, background, item.opacity);
  }
  const effectiveOpacity = chain.reduce((value, item) => value * item.opacity, 1);
  const renderedForeground = foreground
    ? composite(foreground, background, effectiveOpacity)
    : null;
  const text = (element.innerText || element.textContent || "").trim().replace(/\s+/g, " ").slice(0, 180);
  return {
    text,
    selectorTag: element.tagName.toLowerCase(),
    foreground: getComputedStyle(element).color,
    computedBackground: getComputedStyle(element).backgroundColor,
    ancestorOpacity: chain.map(({tag, className, opacity}) => ({tag, className, opacity})),
    effectiveOpacity: Number(effectiveOpacity.toFixed(4)),
    resolvedBackground: "rgb(" + Math.round(background.r) + ", " + Math.round(background.g) + ", " + Math.round(background.b) + ")",
    estimatedContrast: foreground && renderedForeground
      ? Number(ratio(renderedForeground, background).toFixed(2))
      : null
  };
}
"""

with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    for scheme in ("dark", "light"):
        context = browser.new_context(
            viewport={"width": 390, "height": 844},
            screen={"width": 390, "height": 844},
            device_scale_factor=1,
            is_mobile=True,
            has_touch=True,
            color_scheme=scheme,
            reduced_motion="no-preference",
        )
        page = context.new_page()
        response = page.goto(BASE_URL, wait_until="networkidle", timeout=90000)
        if response is None or response.status >= 400:
            raise SystemExit(f"{scheme}: homepage request failed: {response.status if response else 'no response'}")

        records = []
        for group, selector in SELECTORS.items():
            locator = page.locator(selector)
            count = locator.count()
            for index in range(count):
                item = locator.nth(index)
                item.scroll_into_view_if_needed(timeout=15000)
                page.wait_for_timeout(700)
                details = item.evaluate(INSPECT_JS)
                details.update({"group": group, "selector": selector, "index": index})
                records.append(details)

        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(800)
        screenshot = OUT / f"homepage-{scheme}-390px.png"
        page.screenshot(path=str(screenshot), full_page=True, animations="disabled")
        report = {
            "url": page.url,
            "scheme": scheme,
            "viewport": {"width": 390, "height": 844},
            "mediaPreferenceDark": page.evaluate("matchMedia('(prefers-color-scheme: dark)').matches"),
            "elements": records,
        }
        (OUT / f"report-{scheme}.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(report, ensure_ascii=False))
        context.close()
    browser.close()
