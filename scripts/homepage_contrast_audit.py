#!/usr/bin/env python3
"""Compare WCAG contrast on the hotfix pages against main in light/dark emulation."""
from __future__ import annotations

import json
import contextlib
import io
from html.parser import HTMLParser
import os
import re
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import sync_playwright
from PIL import Image

CURRENT_URL = os.environ.get("KVB_AUDIT_URL", "http://127.0.0.1:8000/").rstrip("/") + "/"
BASELINE_URL = os.environ.get("KVB_BASELINE_URL", "http://127.0.0.1:8001/").rstrip("/") + "/"
AXE_PATH = Path("node_modules/axe-core/axe.min.js")
AUDIT_STABILITY_CSS = "*, *::before, *::after { transition: none !important; animation: none !important; scroll-behavior: auto !important; }"
REPO_ROOT = Path(__file__).resolve().parents[1]
IGNORED_ASSET_PARTS = {".git", "node_modules", ".venv", "__pycache__"}
LOCAL_CSS_FILES = {
    Path(os.path.abspath(path))
    for path in REPO_ROOT.rglob("*.css")
    if not any(part in IGNORED_ASSET_PARTS for part in path.parts)
    and not path.is_symlink()
    and path.is_file()
}
OUT = Path("contrast-audit")
OUT.mkdir(parents=True, exist_ok=True)

TARGET_ROUTES = {
    "": "english-home",
    "ta/": "tamil-home",
    "tools/gst-calculator.html": "calculator",
}
SAMPLES = {
    "english-home": ("#why-kvb .glass-card h3", "#why-kvb .glass-card p", "#compliance-timeline .timeline-steps .step h3",
                     "#compliance-timeline .timeline-steps .step p", ".proof-strip .proof-chip", "#business .chips > *"),
    "tamil-home": ("#why-kvb .glass-card h3", "#why-kvb .glass-card p", "#compliance-timeline .timeline-steps .step h3",
                   "#compliance-timeline .timeline-steps .step p", ".proof-strip .proof-chip", "#business .chips > *"),
    "calculator": (".tool-page h1", ".tool-page p", ".calculator label", ".calculator .result"),
}

SAMPLE_JS = r"""
selector => {
  const parse = value => {
    const match = value.match(/rgba?\(([^)]+)\)/i);
    if (!match) {
      const srgb = value.match(/color\(srgb\s+([^)]+)\)/i);
      if (!srgb) return null;
      const parts = srgb[1].trim().split(/\s+/).map(Number);
      if (parts.length < 3 || parts.slice(0, 3).some(Number.isNaN)) return null;
      return {r:parts[0]*255,g:parts[1]*255,b:parts[2]*255,a:parts.length>3?parts[3]:1};
    }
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
  const contrast = (a, b) => {
    const x = luminance(a), y = luminance(b);
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
  };
  return [...document.querySelectorAll(selector)].map(element => {
    const chain = [];
    for (let node = element; node && node.nodeType === 1; node = node.parentElement) {
      const style = getComputedStyle(node);
      chain.push({
        tag: node.tagName.toLowerCase(),
        className: typeof node.className === "string" ? node.className : "",
        opacity: Number(style.opacity),
        backgroundColor: style.backgroundColor,
        backgroundImage: style.backgroundImage
      });
    }
    const style = getComputedStyle(element);
    const foreground = parse(style.color);
    let background = parse(getComputedStyle(document.documentElement).backgroundColor) || {r:255,g:255,b:255,a:1};
    let backgroundSource = "documentElement";
    const backgroundImages = [];
    for (const item of chain.slice().reverse()) {
      const bg = parse(item.backgroundColor);
      if (bg && bg.a > 0) {
        background = composite(bg, background, item.opacity);
        backgroundSource = item.tag + (item.className ? "." + item.className.trim().replace(/\s+/g, ".") : "");
      }
      if (item.backgroundImage !== "none") backgroundImages.push({tag:item.tag,className:item.className,backgroundImage:item.backgroundImage});
    }
    const effectiveOpacity = chain.reduce((value, item) => value * item.opacity, 1);
    const hasTranslucentAncestor = chain.some(item => item.opacity < 0.9999);
    const renderedForeground = foreground ? composite(foreground, background, effectiveOpacity) : null;
    const fontSize = Number.parseFloat(style.fontSize);
    const fontWeight = Number.parseInt(style.fontWeight, 10) || 400;
    const large = fontSize >= 24 || (fontSize >= 18.66 && fontWeight >= 700);
    const ratio = renderedForeground ? contrast(renderedForeground, background) : null;
    return {
      selector,
      text: (element.innerText || element.textContent || "").trim().replace(/\s+/g, " ").slice(0, 140),
      color: style.color,
      backgroundColor: style.backgroundColor,
      backgroundImage: style.backgroundImage,
      effectiveBackground: background,
      backgroundSource,
      backgroundImages,
      effectiveOpacity: Number(effectiveOpacity.toFixed(4)),
      hasTranslucentAncestor,
      ancestorOpacity: chain.map(({tag,className,opacity}) => ({tag,className,opacity})),
      estimatedContrast: ratio === null || backgroundImages.length || hasTranslucentAncestor ? null : Number(ratio.toFixed(2)),
      contrastEstimateNote: hasTranslucentAncestor
        ? "Not calculated: ancestor opacity applies to the rendered descendant group; refusing a non-group-aware estimate."
        : backgroundImages.length
          ? "Not calculated: ancestor has a background image/gradient; inspect rendered screenshot."
          : "DOM ancestor colour compositing estimate",
      requiredContrast: large ? 3 : 4.5
    };
  });
}
"""

def find_new_axe_violations(baseline: set[tuple[str, tuple[str, ...]]],
                            current: set[tuple[str, tuple[str, ...]]]) -> set[tuple[str, tuple[str, ...]]]:
    return current - baseline


def verify_axe_regression_guard() -> None:
    baseline = {('color-contrast', ('p.intro',))}
    current = baseline | {('color-contrast', ('div.new-copy',))}
    expected = {('color-contrast', ('div.new-copy',))}
    detected = find_new_axe_violations(baseline, current)
    if detected != expected:
        raise AssertionError(f'axe regression guard self-test failed: {detected!r}')


verify_axe_regression_guard()
print("PASS: axe regression guard self-test")

def _rgba_from_css(value: str) -> tuple[int, int, int, float]:
    match = re.search(
        r"rgba?\(\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)(?:\s*,\s*(\d+(?:\.\d+)?%?))?",
        value,
    )
    if not match:
        raise ValueError(f"Unsupported computed text colour: {value!r}")
    channels = tuple(max(0, min(255, round(float(channel)))) for channel in match.groups()[:3])
    alpha_value = match.group(4)
    alpha = 1.0 if alpha_value is None else (
        float(alpha_value[:-1]) / 100 if alpha_value.endswith("%") else float(alpha_value)
    )
    return (*channels, max(0.0, min(1.0, alpha)))


def _composite_foreground(
    foreground: tuple[int, int, int, float],
    background: tuple[int, int, int],
    opacity: float,
) -> tuple[int, int, int]:
    alpha = foreground[3] * max(0.0, min(1.0, opacity))
    return tuple(
        round(foreground[index] * alpha + background[index] * (1 - alpha))
        for index in range(3)
    )

def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    channels = [channel / 255 for channel in rgb]
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast_ratio(foreground: tuple[int, int, int], background: tuple[int, int, int]) -> float:
    first, second = _relative_luminance(foreground), _relative_luminance(background)
    return (max(first, second) + 0.05) / (min(first, second) + 0.05)


def _requires_group_opacity_measurement(sample: dict) -> bool:
    """Identify samples that cannot use the non-group-aware opacity estimate."""
    return bool(sample.get("hasTranslucentAncestor")) or float(sample.get("effectiveOpacity", 1.0)) < 0.9999


def verify_ancestor_opacity_guard() -> None:
    """Keep translucent descendant groups from receiving optimistic contrast scores."""
    if _requires_group_opacity_measurement({"effectiveOpacity": 1.0}):
        raise AssertionError("opaque samples must retain the existing contrast path")
    if not _requires_group_opacity_measurement({"effectiveOpacity": 0.5, "hasTranslucentAncestor": True}):
        raise AssertionError("translucent ancestor groups must use the fail-closed path")


verify_ancestor_opacity_guard()
print("PASS: ancestor-opacity guard self-test")


def apply_rendered_pixel_fallback(page, samples: list[dict]) -> list[dict]:
    """Measure gradient-backed text against rendered pixels with the text hidden."""
    seen: dict[str, int] = {}
    for sample in samples:
        selector = sample["selector"]
        index = seen.get(selector, 0)
        seen[selector] = index + 1
        if _requires_group_opacity_measurement(sample):
            sample["estimatedContrast"] = None
            sample["contrastEstimateNote"] = (
                "Not calculated: ancestor opacity requires group-aware compositing; "
                "the audit fails closed rather than accepting an optimistic estimate."
            )
            sample["pixelSampling"] = {
                "status": "inconclusive",
                "reason": "Ancestor opacity requires group-aware compositing.",
            }
            continue
        foreground_alpha = _rgba_from_css(sample["color"])[3]
        effective_opacity = float(sample.get("effectiveOpacity", 1.0))
        if not sample.get("backgroundImages") and foreground_alpha >= 0.9999 and effective_opacity >= 0.9999:
            continue
        target = page.locator(selector).nth(index)
        target.evaluate("el => el.scrollIntoView({block:'center', inline:'nearest', behavior:'instant'})")
        page.wait_for_timeout(120)
        line_rects = target.evaluate("""el => {
          const range = document.createRange();
          range.selectNodeContents(el);
          return Array.from(range.getClientRects()).filter(r => r.width > 0 && r.height > 0).map(r => ({
            x:r.x, y:r.y, width:r.width, height:r.height
          }));
        }""")
        if line_rects:
            center_y = sum(rect["y"] + rect["height"] / 2 for rect in line_rects) / len(line_rects)
            viewport_height = page.evaluate("() => window.innerHeight")
            page.evaluate("(delta) => window.scrollBy(0, delta)", center_y - viewport_height / 2)
            page.wait_for_timeout(150)
            line_rects = target.evaluate("""el => {
              const range = document.createRange();
              range.selectNodeContents(el);
              return Array.from(range.getClientRects()).filter(r => r.width > 0 && r.height > 0).map(r => ({
                x:r.x, y:r.y, width:r.width, height:r.height
              }));
            }""")
        if not line_rects:
            sample["pixelSampling"] = {"status":"inconclusive","reason":"No rendered text line rectangles"}
            continue
        foreground_rgba = _rgba_from_css(sample["color"])
        target.evaluate("el => el.setAttribute('data-kvb-contrast-pixel-target', 'true')")
        page.add_style_tag(content='[data-kvb-contrast-pixel-target], [data-kvb-contrast-pixel-target] * { color: transparent !important; -webkit-text-fill-color: transparent !important; text-shadow: none !important; }')
        try:
            page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
            screenshot = page.screenshot(animations="disabled")
        finally:
            target.evaluate("el => el.removeAttribute('data-kvb-contrast-pixel-target')")
        image = Image.open(io.BytesIO(screenshot)).convert("RGB")
        line_evidence = []
        ratios = []
        viewport = page.evaluate("() => ({width:window.innerWidth,height:window.innerHeight})")
        for line_number, rect in enumerate(line_rects, 1):
            points = []
            rect_inside_viewport = (
                rect["x"] >= 0 and rect["y"] >= 0
                and rect["x"] + rect["width"] <= viewport["width"]
                and rect["y"] + rect["height"] <= viewport["height"]
            )
            if not rect_inside_viewport:
                line_evidence.append({"line":line_number,"status":"inconclusive","reason":"Text line remains clipped after centering","rect":rect})
                continue
            for yf in (0.2, 0.5, 0.8):
                for xf in (0.1, 0.3, 0.5, 0.7, 0.9):
                    x = round(rect["x"] + rect["width"] * xf)
                    y = round(rect["y"] + rect["height"] * yf)
                    if x < 0 or y < 0 or x >= image.width or y >= image.height:
                        continue
                    background = image.getpixel((x, y))
                    foreground = _composite_foreground(foreground_rgba, background, effective_opacity)
                    ratio = _contrast_ratio(foreground, background)
                    ratios.append(ratio)
                    points.append({"x":x,"y":y,"backgroundRgb":list(background),"contrast":round(ratio,2)})
            line_evidence.append({"line":line_number,"points":points})
        sample["estimatedContrast"] = round(min(ratios), 2) if ratios else None
        sample["contrastEstimateNote"] = "Worst sampled rendered-pixel contrast; target text hidden while preserving rendered backgrounds"
        sample["pixelSampling"] = {
            "status":"measured" if ratios else "inconclusive",
            "method":"viewport screenshot after centering text lines; clipped lines excluded; text transparent; up to 15 background samples per line",
            "viewport":viewport,
            "lineRects":line_rects,
            "foregroundRgb":list(foreground_rgba[:3]),
            "foregroundAlpha":foreground_rgba[3],
            "effectiveOpacity":effective_opacity,
            "worstContrast":sample["estimatedContrast"],
            "lineSamples":line_evidence,
        }
    return samples


def audit_page(
    browser, base_url: str, route: str, scheme: str, capture: bool,
    require_light_scheme: bool, allow_missing_baseline: bool = False
) -> dict:
    context = browser.new_context(
        viewport={"width": 390, "height": 844},
        screen={"width": 390, "height": 844},
        device_scale_factor=1,
        is_mobile=True,
        has_touch=True,
        color_scheme=scheme,
        reduced_motion="reduce",
    )
    page = context.new_page()
    try:
        url = urljoin(base_url, route)
        response = page.goto(url, wait_until="domcontentloaded", timeout=90000)
        if response is None or response.status >= 400:
            if allow_missing_baseline and response is not None and response.status == 404:
                return {"axeViolations": [], "axeIncomplete": []}
            raise RuntimeError(f"{url} returned {response.status if response else 'no response'}")
        page.add_style_tag(content=AUDIT_STABILITY_CSS)
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        page.wait_for_timeout(100)

        for selector in SAMPLES.get(PAGE_NAME, ()):
            locator = page.locator(selector)
            match_count = locator.count()
            if match_count == 0:
                raise RuntimeError(
                    f"{PAGE_NAME}-{scheme}: required contrast selector has no matches: {selector}"
                )
            for index in range(match_count):
                locator.nth(index).scroll_into_view_if_needed(timeout=15000)
                page.wait_for_timeout(550)

        loaded_stylesheets = page.evaluate("""() => Array.from(document.styleSheets).map(sheet => ({
          href: sheet.href, disabled: sheet.disabled, media: sheet.media ? sheet.media.mediaText : ""
        }))""")
        meta_locator = page.locator('meta[name="color-scheme"]')
        meta = meta_locator.first.get_attribute("content") if meta_locator.count() else None
        css_scheme = page.locator("html").evaluate("el => getComputedStyle(el).colorScheme")
        if require_light_scheme and (meta != "light" or css_scheme != "light"):
            raise RuntimeError(f"{PAGE_NAME}-{scheme}: expected light color scheme, meta={meta!r}, css={css_scheme!r}")

        page.add_script_tag(content=AXE_SOURCE)
        axe = page.evaluate("""async () => {
          const result = await axe.run(document, {
            runOnly: {type: "rule", values: ["color-contrast"]}
          });
          return {
            violations: result.violations.map(v => ({
              id: v.id,
              nodes: v.nodes.map(n => ({target: n.target, summary: n.failureSummary}))
            })),
            incomplete: result.incomplete.map(v => ({
              id: v.id,
              nodes: v.nodes.map(n => ({target: n.target, summary: n.failureSummary}))
            }))
          };
        }""")
        samples = page.evaluate(SAMPLE_JS, ", ".join(SAMPLES[PAGE_NAME])) if SAMPLES.get(PAGE_NAME) else []
        if samples:
            samples = apply_rendered_pixel_fallback(page, samples)

        if capture:
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(700)
            page.screenshot(
                path=str(OUT / f"{PAGE_NAME}-{scheme}-390px.png"),
                full_page=True,
                animations="disabled",
            )

        return {
            "page": PAGE_NAME,
            "route": route,
            "scheme": scheme,
            "url": page.url,
            "viewport": {"width": 390, "height": 844},
            "metaColorScheme": meta,
            "computedColorScheme": css_scheme,
            "loadedStylesheets": loaded_stylesheets,
            "reducedMotion": "reduce",
            "stabilityCssInjected": True,
            "axeViolations": axe["violations"],
            "axeIncomplete": axe["incomplete"],
            "samples": samples,
        }
    finally:
        context.close()

if not AXE_PATH.is_file():
    raise SystemExit("FAIL: axe-core missing; install axe-core@4.10.3 first")
AXE_SOURCE = AXE_PATH.read_text(encoding="utf-8")

def resolve_local_asset(base: Path, href: str) -> Path | None:
    """Return only a pre-indexed repository CSS asset for a local reference."""
    if not href or href.startswith(("https://", "http://", "//", "data:")):
        return None

    local_href = href.split("?", 1)[0].split("#", 1)[0]
    candidate = REPO_ROOT / local_href.lstrip("/") if local_href.startswith("/") else base / local_href
    candidate = Path(os.path.abspath(candidate))
    return candidate if candidate in LOCAL_CSS_FILES else None


class StylesheetLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []
    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        rel = values.get("rel", "").lower().split()
        href = values.get("href", "")
        if tag.lower() == "link" and "stylesheet" in rel and href and not href.startswith(("https://", "http://", "//", "data:")):
            self.hrefs.append(href.split("?", 1)[0].split("#", 1)[0])


def linked_stylesheet_paths() -> set[Path]:
    linked = set()
    for html_path in Path(".").rglob("*.html"):
        if ".git" in html_path.parts or "node_modules" in html_path.parts:
            continue
        parser = StylesheetLinks()
        parser.feed(html_path.read_text(encoding="utf-8"))
        for href in parser.hrefs:
            candidate = resolve_local_asset(html_path.parent, href)
            if candidate is not None:
                linked.add(candidate.relative_to(REPO_ROOT))
    return linked



def scan_literal_tokens() -> list[str]:
    """Scan HTML and its recursively linked CSS graph, excluding unreferenced CSS."""
    scanned: set[Path] = set()
    failures_found: list[str] = []
    queue = [path.resolve() for path in Path(".").rglob("*.html")
             if not any(part in {".git", "node_modules", ".venv", "__pycache__"} for part in path.parts)]
    tokens = ("prefers-color-scheme", "light-dark(", "color-scheme")
    while queue:
        resolved = queue.pop(0)
        if resolved in scanned:
            continue
        scanned.add(resolved)
        try:
            source = resolved.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            failures_found.append(f"Unable to scan {resolved}: {exc}")
            print(f"LITERAL_SCAN_READ_ERROR {resolved}: {exc}")
            continue
        for number, line in enumerate(source.splitlines(), 1):
            lowered = line.lower()
            for token in tokens:
                offset = lowered.find(token)
                if offset >= 0:
                    print(f"LITERAL_HIT {resolved}:{number}:{offset + 1} token={token!r} line={line.strip()}")
                    if token == "prefers-color-scheme" and re.search(r"prefers-color-scheme\s*:\s*dark", line, re.IGNORECASE):
                        failures_found.append(f"{resolved}:{number}: active dark prefers-color-scheme rule")
        if resolved.suffix.lower() == ".html":
            parser = StylesheetLinks()
            parser.feed(source)
            for href in parser.hrefs:
                css_path = resolve_local_asset(resolved.parent, href)
                if css_path is not None:
                    queue.append(css_path)
        elif resolved.suffix.lower() == ".css":
            for match in re.finditer(r"""@import\s+(?:url\()?["']?([^"')\s;]+)""", source, re.IGNORECASE):
                imported = resolve_local_asset(resolved.parent, match.group(1))
                if imported is not None:
                    queue.append(imported)
    print(f"LITERAL_SCAN_FILES {len(scanned)}")
    return failures_found

def trace_location_summary() -> None:
    """Capture summary colours for the selected location page or all location pages."""
    available_routes = sorted(
        path.relative_to(Path(".")).as_posix()
        for path in Path("locations").rglob("*.html")
    )
    selected_route = os.environ.get("KVB_TRACE_ROUTE", "").strip().lstrip("/")
    if selected_route:
        if selected_route not in available_routes:
            raise SystemExit(f"KVB_TRACE_ROUTE is not a known location page: {selected_route}")
        routes = [selected_route]
    else:
        routes = available_routes
    targets = (("PR", os.environ.get("KVB_AUDIT_URL", "http://127.0.0.1:8000/")),
               ("MAIN", os.environ.get("KVB_BASELINE_URL", "http://127.0.0.1:8001/")))
    records = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for route in routes:
                for build, base_url in targets:
                    for scheme in ("light", "dark"):
                        context = browser.new_context(color_scheme=scheme, reduced_motion="reduce", viewport={"width":390,"height":844})
                        page = context.new_page()
                        try:
                            url = urljoin(base_url.rstrip("/") + "/", route)
                            response = page.goto(url, wait_until="domcontentloaded", timeout=60000)
                            if response is None or response.status >= 400:
                                record = {"route":route,"build":build,"scheme":scheme,"error":str(response.status if response else "no response")}
                                records.append(record)
                                print("TRACE_ERROR " + json.dumps(record, ensure_ascii=False))
                                continue
                            page.add_style_tag(content=AUDIT_STABILITY_CSS)
                            page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                            root_scheme = page.locator(":root").evaluate("el => getComputedStyle(el).colorScheme")
                            values = page.locator("details > summary").evaluate_all("""els => els.map((el,index) => {
                              const s=getComputedStyle(el), p=el.parentElement, ps=p?getComputedStyle(p):null;
                              return {index:index+1,text:(el.innerText||el.textContent||"").trim().replace(/\\s+/g," ").slice(0,120),
                                color:s.color,backgroundColor:s.backgroundColor,backgroundImage:s.backgroundImage,
                                parentBackgroundColor:ps?ps.backgroundColor:null};
                            })""")
                            record = {"route":route,"build":build,"scheme":scheme,"rootColorScheme":root_scheme,"summaries":values}
                            records.append(record)
                            print("TRACE_LOCATION " + json.dumps(record, ensure_ascii=False))
                        except Exception as exc:
                            record = {"route":route,"build":build,"scheme":scheme,"error":str(exc)}
                            records.append(record)
                            print("TRACE_ERROR " + json.dumps(record, ensure_ascii=False))
                        finally:
                            context.close()
        finally:
            browser.close()
    (OUT / "location-summary-colours.json").write_text(json.dumps({"routes":routes,"records":records},ensure_ascii=False,indent=2) + "\n", encoding="utf-8")

def write_step_summary(heading: str, body: str) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with Path(summary_path).open("a", encoding="utf-8") as stream:
            stream.write(f"## {heading}\n\n{body}\n\n")


if __name__ == "__main__" and "--trace-only" in os.sys.argv:
    trace_output = io.StringIO()
    with contextlib.redirect_stdout(trace_output):
        trace_location_summary()
    trace_text = trace_output.getvalue()
    (OUT / "trace.log").write_text(trace_text, encoding="utf-8")
    (OUT / "trace.json").write_text(
        json.dumps({"routes": re.findall(r'"route":\s*"([^"]+)"', trace_text),
                    "output": trace_text}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    write_step_summary("Location summary style trace",
                       "Full trace is retained in the `kvb-homepage-contrast-audit` artifact as `trace.log` and `trace.json`.\n\n```text\n" + trace_text + "```")
    print(trace_text, end="")
    raise SystemExit(0)


literal_output = io.StringIO()
with contextlib.redirect_stdout(literal_output):
    failures: list[str] = scan_literal_tokens()
literal_text = literal_output.getvalue()
(OUT / "literal-scan.txt").write_text(literal_text, encoding="utf-8")
literal_hits = [line for line in literal_text.splitlines() if line.startswith("LITERAL_HIT ")]
literal_summary = {"filesScanned": next((int(line.split()[-1]) for line in literal_text.splitlines()
                                         if line.startswith("LITERAL_SCAN_FILES ")), None),
                   "hitCount": len(literal_hits), "hits": literal_hits}
(OUT / "literal-scan.json").write_text(
    json.dumps(literal_summary, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)
write_step_summary("Literal token scan",
                   f"Files scanned: {literal_summary['filesScanned']}\n\nHits: {len(literal_hits)}\n\n" +
                   "```text\n" + "\n".join(literal_hits) + "\n```")
print(literal_text, end="")
for css_path in sorted(linked_stylesheet_paths()):
    css_source = css_path.read_text(encoding="utf-8")
    if re.search(r"@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)", css_source, re.IGNORECASE):
        failures.append(f"{css_path}: linked stylesheet contains dark prefers-color-scheme block")
for html_path in Path(".").rglob("*.html"):
    if ".git" in html_path.parts:
        continue
    html_source = html_path.read_text(encoding="utf-8")
    scheme_tags = re.findall(r'<meta\s+name="color-scheme"\s+content="([^"]+)"', html_source, re.IGNORECASE)
    if scheme_tags != ["light"]:
        failures.append(f"{html_path}: expected exactly one color-scheme=light meta tag, found {scheme_tags!r}")
new_violations: list[str] = []
all_page_new_violations: list[dict] = []
current_reports: list[dict] = []
report_only_sweep: list[dict] = []
blocking_axe_pages = {"english-home", "tamil-home"}

with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    public_pages = []
    for html_path in sorted(Path(".").rglob("*.html")):
        if ".git" in html_path.parts or "node_modules" in html_path.parts or "admin" in html_path.parts:
            continue
        route = "" if html_path.as_posix() == "index.html" else (
            "ta/" if html_path.as_posix() == "ta/index.html" else html_path.as_posix()
        )
        page_name = TARGET_ROUTES.get(route, route.replace("/", "-").replace(".html", ""))
        public_pages.append((page_name, route))

    for PAGE_NAME, route in public_pages:
        is_hotfix_target = PAGE_NAME in SAMPLES
        for scheme in ("light", "dark"):
            baseline = audit_page(
                browser, BASELINE_URL, route, scheme, capture=False,
                require_light_scheme=False, allow_missing_baseline=True
            )
            current = audit_page(browser, CURRENT_URL, route, scheme, capture=is_hotfix_target, require_light_scheme=True)
            current_reports.append(current)

            baseline_keys = {
                (item["id"], selector)
                for item in baseline["axeViolations"]
                for node in item["nodes"]
                for selector in node["target"]
            }
            current_keys = {
                (item["id"], selector)
                for item in current["axeViolations"]
                for node in item["nodes"]
                for selector in node["target"]
            }
            page_violations = [
                {"rule": rule, "selectors": [selector]}
                for rule, selector in sorted(current_keys)
            ]
            baseline_violations = [
                {"rule": rule, "selectors": [selector]}
                for rule, selector in sorted(baseline_keys)
            ]
            page_delta = [
                {"rule": rule, "selectors": [selector]}
                for rule, selector in sorted(find_new_axe_violations(baseline_keys, current_keys))
            ]
            page_incomplete = [
                {"rule": item["id"], "selector": selector, "summary": node["summary"]}
                for item in current["axeIncomplete"]
                for node in item["nodes"]
                for selector in node["target"]
            ]
            report_only_sweep.append({
                "page": PAGE_NAME, "route": route, "scheme": scheme,
                "baselineAxeContrastViolations": baseline_violations,
                "currentAxeContrastViolations": page_violations,
                "newAxeContrastViolations": page_delta,
                "axeIncompleteNodes": page_incomplete,
            })
            all_page_new_violations.extend(
                {"page": PAGE_NAME, "route": route, "scheme": scheme, **item}
                for item in page_delta
            )
            if PAGE_NAME in blocking_axe_pages:
                for key in sorted(find_new_axe_violations(baseline_keys, current_keys)):
                    new_violations.append(f"{PAGE_NAME}-{scheme}: new axe violation {key}")

            if is_hotfix_target:
                for sample in current["samples"]:
                    if sample["estimatedContrast"] is None:
                        failures.append(f"{PAGE_NAME}-{scheme}: unable to calculate sample contrast: {sample['text']}")
                    elif sample["estimatedContrast"] + 0.01 < sample["requiredContrast"]:
                        failures.append(
                            f"{PAGE_NAME}-{scheme}: sample contrast {sample['estimatedContrast']}:1 "
                            f"< {sample['requiredContrast']}:1 for {sample['text']!r}"
                        )

            if is_hotfix_target:
                report_path = OUT / f"{PAGE_NAME}-{scheme}.json"
                report_path.write_text(
                    json.dumps({"baseline": baseline, "current": current}, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
            print(
                f"{PAGE_NAME}-{scheme}: baseline_violations={len(baseline_keys)} "
                f"current_violations={len(current_keys)} sampled_elements={len(current['samples'])}"
            )
    browser.close()

summary = {
    "pages": len(public_pages),
    "schemes": ["light", "dark"],
    "runs": len(current_reports),
    "failures": failures,
    "newAxeViolationsOnBlockingPages": new_violations,
    "allPageNewAxeViolations": all_page_new_violations,
    "axeViolationCount": sum(len(item["axeViolations"]) for item in current_reports),
    "axeIncompleteCount": sum(len(item["axeIncomplete"]) for item in current_reports),
    "reportOnlySweep": report_only_sweep,
    "reports": current_reports,
}
(OUT / "summary.json").write_text(
    json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)
if new_violations:
    failures.extend(new_violations)
sweep_lines = []
for item in report_only_sweep:
    violations = ", ".join(
        f"{node['rule']} {', '.join(node['selectors'])}"
        for node in item["currentAxeContrastViolations"]
    ) or "none"
    new_violations_for_page = ", ".join(
        f"{node['rule']} {', '.join(node['selectors'])}"
        for node in item["newAxeContrastViolations"]
    ) or "none"
    incomplete = ", ".join(
        f"{node['rule']} {node['selector']}"
        for node in item["axeIncompleteNodes"]
    ) or "none"
    sweep_lines.append(
        f"- {item['page']} ({item['scheme']}): current violations: {violations}; "
        f"new vs main: {new_violations_for_page}; incomplete: {incomplete}"
    )
write_step_summary(
    "Report-only public-page contrast sweep",
    "All public pages are compared against main in light and dark mode. Only new English/Tamil homepage violations block this PR; other public-page differences are report-only.\n\n" +
    ("\n".join(sweep_lines) or "No public pages were audited.") +
    f"\n\nAxe incomplete nodes: {summary['axeIncompleteCount']} (reported separately; never counted as passes)."
)
if failures:
    raise SystemExit("FAIL: homepage contrast regression audit\n" + "\n".join(failures))
print("PASS: focused targets meet absolute WCAG AA thresholds; no new axe violations on blocking homepage pages versus main.")
