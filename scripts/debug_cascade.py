#!/usr/bin/env python3
"""Print Chromium's runtime cascade evidence for the two KVB contrast failures."""
from __future__ import annotations

import os
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright

BASE_URL = os.environ.get("KVB_AUDIT_URL", "http://127.0.0.1:8000/").rstrip("/") + "/"
if urlparse(BASE_URL).hostname not in {"127.0.0.1", "localhost"}:
    raise SystemExit(f"FAIL: cascade diagnostic requires loopback, got {BASE_URL!r}")

TARGETS = (
    ("aside > p:nth-child(2)", "services/gst-registration.html"),
    (".footer-brand > div > p", "services/gst-registration.html"),
    ("aside > p:nth-child(2)", "ta/services/gst.html"),
    (".footer-brand > div > p", "ta/services/gst.html"),
)

with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    for selector, route in TARGETS:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.route("**/*", lambda route: route.continue_() if urlparse(route.request.url).hostname in {"127.0.0.1", "localhost"} else route.abort())
        url = urljoin(BASE_URL, route)
        response = page.goto(url, wait_until="networkidle", timeout=60000)
        print(f"\n=== TARGET {selector} PAGE {url} STATUS {response.status if response else 'NO_RESPONSE'} ===")
        if response is None or response.status >= 400:
            print("ERROR: page did not load successfully")
            page.close()
            continue

        locator = page.locator(selector)
        if locator.count() != 1:
            print(f"ERROR: expected exactly one match, found {locator.count()}")
            page.close()
            continue

        print("OUTER_HTML:", locator.evaluate("element => element.outerHTML"))
        print("ANCESTOR_CLASSES:", locator.evaluate("""element => {
            const chain = [];
            for (let node = element; node && node.nodeType === 1; node = node.parentElement) {
                chain.push({
                    tag: node.tagName.toLowerCase(),
                    id: node.id || "",
                    className: typeof node.className === "string" ? node.className : ""
                });
            }
            return JSON.stringify(chain);
        }"""))
        print("COMPUTED_STYLE:", locator.evaluate("""element => {
            const style = getComputedStyle(element);
            const parent = getComputedStyle(element.parentElement);
            return JSON.stringify({
                color: style.color,
                backgroundColor: style.backgroundColor,
                backgroundImage: style.backgroundImage,
                parentColor: parent.color,
                parentBackgroundColor: parent.backgroundColor,
                fontSize: style.fontSize,
                fontWeight: style.fontWeight
            });
        }"""))

        cdp = page.context.new_cdp_session(page)
        stylesheet_headers = []
        cdp.on("CSS.styleSheetAdded", lambda event: stylesheet_headers.append(event["header"]))
        cdp.send("DOM.enable")
        cdp.send("CSS.enable")
        document = cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})["root"]
        node_id = cdp.send("DOM.querySelector", {
            "nodeId": document["nodeId"],
            "selector": selector
        })["nodeId"]
        if not node_id:
            print("CDP_MATCHED_RULES: no node returned")
            page.close()
            continue

        header_by_id = {item["styleSheetId"]: item for item in stylesheet_headers}
        matched = cdp.send("CSS.getMatchedStylesForNode", {"nodeId": node_id})
        count = 0
        for group_name in ("matchedCSSRules",):
            for entry in matched.get(group_name, []):
                rule = entry.get("rule", {})
                style = rule.get("style", {})
                declarations = [
                    prop for prop in style.get("cssProperties", [])
                    if prop.get("name") in {"color", "background", "background-color"}
                ]
                if not declarations:
                    continue
                header = header_by_id.get(rule.get("styleSheetId"), {})
                selector_text = rule.get("selectorList", {}).get("text", "<unknown selector>")
                start = style.get("range", {})
                line = header.get("startLine", 0) + start.get("startLine", 0) + 1
                matching = entry.get("matchingSelectors", [])
                source = header.get("sourceURL", header.get("origin", "<unknown source>"))
                print(
                    "MATCHED_RULE:",
                    f"source={source}",
                    f"line={line}",
                    f"selector={selector_text!r}",
                    f"matching_selector_indexes={matching!r}",
                    f"declarations={declarations!r}"
                )
                count += 1
        for inherited in matched.get("inherited", []):
            for entry in inherited.get("matchedCSSRules", []):
                rule = entry.get("rule", {})
                declarations = [
                    prop for prop in rule.get("style", {}).get("cssProperties", [])
                    if prop.get("name") in {"color", "background", "background-color"}
                ]
                if not declarations:
                    continue
                header = header_by_id.get(rule.get("styleSheetId"), {})
                start = rule.get("style", {}).get("range", {})
                line = header.get("startLine", 0) + start.get("startLine", 0) + 1
                print(
                    "INHERITED_RULE:",
                    f"source={header.get('sourceURL', header.get('origin', '<unknown source>'))}",
                    f"line={line}",
                    f"selector={rule.get('selectorList', {}).get('text', '<unknown selector>')!r}",
                    f"declarations={declarations!r}"
                )
                count += 1
        print(f"RULE_COUNT: {count}")
        page.close()
    browser.close()
