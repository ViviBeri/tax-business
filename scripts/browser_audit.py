#!/usr/bin/env python3
"""Audit English and Tamil homepages at desktop and mobile breakpoints.

Scroll through the complete page before taking full-page screenshots so
IntersectionObserver-driven reveal effects are exercised rather than captured
in their initial hidden state.
"""
import os
from pathlib import Path
from xml.etree import ElementTree

from playwright.sync_api import sync_playwright

BASE_URL = os.environ.get("KVB_AUDIT_URL", "https://viviberi.github.io/tax-business/")
EXPECT_CLARET_STYLESHEET = "KVB_AUDIT_URL" in os.environ
IS_DEPLOYED_AUDIT = "KVB_AUDIT_URL" not in os.environ
OUTPUT = Path("browser-audit")
OUTPUT.mkdir(exist_ok=True)

failures = []

with sync_playwright() as playwright:
    browser = playwright.chromium.launch()
    for locale, route in [("english", ""), ("tamil", "ta/")]:
        for name, width, height in [
            ("desktop", 1440, 1000),
            ("mobile", 390, 844),
        ]:
            label = f"{locale}-{name}"
            page = browser.new_page(
                viewport={"width": width, "height": height},
                device_scale_factor=1,
                is_mobile=name == "mobile",
                has_touch=name == "mobile",
            )
            page.on("pageerror", lambda error, view=label: failures.append(f"{view}: page error: {error}"))
            page.on(
                "console",
                lambda message, view=label: failures.append(f"{view}: console error: {message.text}")
                if message.type == "error" else None,
            )
            response = page.goto(
                f"{BASE_URL.rstrip('/')}/{route}",
                wait_until="domcontentloaded",
                timeout=60000,
            )
            if response is None or response.status >= 400:
                failures.append(f"{label}: homepage returned {response.status if response else 'no response'}")
                page.close()
                continue

            page.wait_for_timeout(500)
            metrics = page.evaluate("""() => ({
                title: document.title,
                width: document.documentElement.clientWidth,
                scrollWidth: document.documentElement.scrollWidth,
                height: document.documentElement.scrollHeight,
                hero: Boolean(document.querySelector('.hero h1')),
                services: document.querySelectorAll('#services .tile').length,
                claretStylesheet: [...document.styleSheets].some(sheet =>
                    sheet.href && sheet.href.includes('kvb-claret.css')
                )
            })""")
            print(f"{label}: initial metrics {metrics}")

            # Verify theme selection, persistence, preview-card interaction and route continuity.
            theme_select = page.locator("[data-theme-select]")
            if theme_select.count() != 1:
                failures.append(f"{label}: theme selector is missing or duplicated")
            else:
                theme_select.select_option("winter-white")
                selected = page.evaluate("""() => ({
                    theme: document.documentElement.getAttribute("data-theme"),
                    saved: localStorage.getItem("kvb-site-theme")
                })""")
                if selected != {"theme": "winter-white", "saved": "winter-white"}:
                    failures.append(f"{label}: Winter White selection did not persist: {selected}")
                page.goto(f"{BASE_URL.rstrip('/')}/theme-preview.html", wait_until="domcontentloaded", timeout=30000)
                if page.locator('[data-apply-theme="trusted-green"]').count() != 1:
                    failures.append(f"{label}: Trusted Green preview action is missing")
                else:
                    page.locator('[data-apply-theme="trusted-green"]').click()
                    preview_state = page.evaluate("""() => ({
                        theme: document.documentElement.getAttribute("data-theme"),
                        saved: localStorage.getItem("kvb-site-theme"),
                        pressed: document.querySelector('[data-apply-theme="trusted-green"]')?.getAttribute("aria-pressed")
                    })""")
                    if preview_state != {"theme": "trusted-green", "saved": "trusted-green", "pressed": "true"}:
                        failures.append(f"{label}: preview card did not apply and persist Trusted Green: {preview_state}")
                page.goto(f"{BASE_URL.rstrip('/')}/{route}", wait_until="domcontentloaded", timeout=30000)
                persisted = page.evaluate("() => document.documentElement.getAttribute('data-theme')")
                if persisted != "trusted-green":
                    failures.append(f"{label}: selected theme did not persist across routes: {persisted}")
                page.locator("[data-theme-select]").select_option("seedling")
                if page.evaluate("() => document.documentElement.getAttribute('data-theme')") != "seedling":
                    failures.append(f"{label}: selector could not restore the Seedling default")
            if not metrics["title"].strip():
                failures.append(f"{label}: missing document title")
            if metrics["scrollWidth"] > metrics["width"] + 2:
                failures.append(f"{label}: horizontal overflow ({metrics['scrollWidth']} > {metrics['width']})")
            if not metrics["hero"]:
                failures.append(f"{label}: hero heading is missing")
            if metrics["services"] < 8:
                failures.append(f"{label}: expected at least 8 service tiles, found {metrics['services']}")
            if EXPECT_CLARET_STYLESHEET and not metrics["claretStylesheet"]:
                failures.append(f"{label}: Claret stylesheet was not loaded")

            # Exercise each reveal target in sequence. Waiting between scrolls
            # gives IntersectionObserver a frame to reveal intermediate cards,
            # including horizontally off-screen carousel slides on mobile.
            page.evaluate("""async () => {
                document.documentElement.style.scrollBehavior = "auto";
                const items = [...document.querySelectorAll(".kvb-reveal")];
                for (const item of items) {
                    if (!item.getClientRects().length) continue;
                    item.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
                    await new Promise(resolve => requestAnimationFrame(() =>
                        requestAnimationFrame(() => setTimeout(resolve, 35))
                    ));
                }
                window.scrollTo({ top: 0, behavior: "instant" });
                await new Promise(resolve => requestAnimationFrame(() =>
                    requestAnimationFrame(resolve)
                ));
            }""")
            page.wait_for_timeout(700)

            reveal_state = page.evaluate("""() => {
                const items = [...document.querySelectorAll(".kvb-reveal")];
                const inLayout = items.filter(item => item.getClientRects().length > 0);
                const serviceTiles = [...document.querySelectorAll("#services .tile")];
                return {
                    revealCount: items.length,
                    visibleRevealCount: inLayout.length,
                    hiddenVisibleRevealCount: inLayout.filter(item => !item.classList.contains("is-visible")).length,
                    serviceTileCount: serviceTiles.length,
                    unrevealedServiceTileCount: serviceTiles.filter(item =>
                        item.classList.contains("kvb-reveal") && !item.classList.contains("is-visible")
                    ).length
                };
            }""")
            print(f"{label}: scrolled reveal state {reveal_state}")
            if reveal_state["hiddenVisibleRevealCount"]:
                failures.append(
                    f"{label}: {reveal_state['hiddenVisibleRevealCount']} visible reveal elements remain hidden after scrolling"
                )
            if reveal_state["serviceTileCount"] < 8:
                failures.append(
                    f"{label}: expected 8 service tiles after scrolling, found {reveal_state['serviceTileCount']}"
                )
            if reveal_state["unrevealedServiceTileCount"]:
                failures.append(
                    f"{label}: {reveal_state['unrevealedServiceTileCount']} service tiles remain unrevealed"
                )

            image_report = page.evaluate("""async () => {
                const images = [...document.images];
                images.forEach(image => { image.loading = "eager"; });
                await Promise.all(images.map(image => image.decode().catch(() => null)));
                return images.map(image => ({
                    src: image.currentSrc || image.src,
                    loaded: image.complete && image.naturalWidth > 0
                }));
            }""")
            for item in image_report:
                if not item["loaded"]:
                    failures.append(f"{label}: image failed to load: {item['src']}")

            page.screenshot(path=str(OUTPUT / f"{label}.png"), full_page=True)
            page.close()

    # Smoke-test every sitemap URL at desktop and mobile widths. The detailed
    # reveal/image checks above remain focused on the two homepages.
    sitemap = ElementTree.parse("sitemap.xml").getroot()
    namespace = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    urls = [
        node.text.replace(
            "https://viviberi.github.io/tax-business/",
            BASE_URL.rstrip("/") + "/",
            1,
        )
        for node in sitemap.findall("sm:url/sm:loc", namespace)
        if node.text
    ]
    print(f"Running responsive smoke checks for {len(urls)} sitemap URLs")
    for index, url in enumerate(urls, start=1):
        for name, width, height in [("desktop", 1440, 900), ("mobile", 390, 844)]:
            label = f"sitemap-{index}-{name}"
            page = browser.new_page(
                viewport={"width": width, "height": height},
                device_scale_factor=1,
                is_mobile=name == "mobile",
                has_touch=name == "mobile",
            )
            page.on("pageerror", lambda error, view=label: failures.append(f"{view}: page error: {error}"))
            try:
                response = page.goto(url, wait_until="domcontentloaded", timeout=20000)
                if response is None or response.status >= 400:
                    failures.append(f"{label}: {url} returned {response.status if response else 'no response'}")
                else:
                    metrics = page.evaluate("""() => ({
                        title: document.title.trim(),
                        h1: document.querySelectorAll("h1").length,
                        width: document.documentElement.clientWidth,
                        scrollWidth: document.documentElement.scrollWidth
                    })""")
                    if not metrics["title"]:
                        failures.append(f"{label}: missing title at {url}")
                    theme_state = page.evaluate("""() => ({
                        selector: document.querySelectorAll("[data-theme-select]").length,
                        theme: document.documentElement.getAttribute("data-theme"),
                        stylesheet: [...document.styleSheets].some(sheet =>
                            sheet.href && sheet.href.includes("styles/theme-preview.css")
                        )
                    })""")
                    if theme_state["selector"] != 1:
                        failures.append(f"{label}: theme selector missing or duplicated at {url}")
                    if theme_state["theme"] != "seedling":
                        failures.append(f"{label}: Seedling is not the default theme at {url}: {theme_state['theme']}")
                    if not theme_state["stylesheet"]:
                        failures.append(f"{label}: theme stylesheet missing at {url}")
                    if metrics["h1"] != 1:
                        failures.append(f"{label}: expected one h1, found {metrics['h1']} at {url}")
                    if metrics["scrollWidth"] > metrics["width"] + 2:
                        failures.append(
                            f"{label}: horizontal overflow ({metrics['scrollWidth']} > {metrics['width']}) at {url}"
                        )
            except Exception as error:
                failures.append(f"{label}: failed to load {url}: {error}")
            finally:
                page.close()
            print(f"{label}: checked {url}")
    # Verify calculations using known, deterministic values. These checks
    # exercise the deployed JavaScript rather than only checking page layout.
    for tool in ("gst-calculator", "invoice-generator", "quotation-generator"):
        page = browser.new_page(viewport={"width": 390, "height": 844})
        label = f"functional-{tool}"
        page.on("pageerror", lambda error, view=label: failures.append(f"{view}: page error: {error}"))
        try:
            response = page.goto(
                f"{BASE_URL.rstrip('/')}/tools/{tool}.html",
                wait_until="domcontentloaded",
                timeout=30000,
            )
            if response is None or response.status >= 400:
                failures.append(f"{label}: tool did not load")
                continue
            if tool == "gst-calculator":
                page.locator("#amt").fill("1000")
                page.locator("#rate").select_option("18")
                page.locator("#mode").select_option("exclusive")
                page.get_by_role("button", name="Calculate").click()
                result = page.locator("#out").inner_text()
                if not all(value in result for value in ("1,000.00", "180.00", "1,180.00")):
                    # The GST calculator formats numbers without grouping.
                    if not all(value in result for value in ("1000.00", "180.00", "1180.00")):
                        failures.append(f"{label}: exclusive GST calculation incorrect: {result}")
                page.locator("#mode").select_option("inclusive")
                page.locator("#amt").fill("1180")
                page.get_by_role("button", name="Calculate").click()
                result = page.locator("#out").inner_text()
                if not all(value in result for value in ("1000.00", "180.00", "1180.00")):
                    failures.append(f"{label}: inclusive GST calculation incorrect: {result}")
            elif tool == "invoice-generator":
                page.locator("#items tr").first.locator(".qty").fill("2")
                page.locator("#items tr").first.locator(".rate").fill("500")
                page.locator("#items tr").first.locator(".gst").select_option("18")
                page.locator("#taxMode").select_option("intra")
                grand = page.locator("#pGrand").inner_text()
                cgst = page.locator("#pCgst").inner_text()
                sgst = page.locator("#pSgst").inner_text()
                if "1,180.00" not in grand or "90.00" not in cgst or "90.00" not in sgst:
                    failures.append(f"{label}: intra-state calculation incorrect: {grand}, {cgst}, {sgst}")
                page.locator("#taxMode").select_option("inter")
                igst = page.locator("#pIgst").inner_text()
                if "180.00" not in igst or "1,180.00" not in page.locator("#pGrand").inner_text():
                    failures.append(f"{label}: inter-state calculation incorrect: {igst}")
            else:
                page.locator("#rows tr").first.locator(".q").fill("2")
                page.locator("#rows tr").first.locator(".r").fill("500")
                page.locator("#rows tr").first.locator(".g").select_option("18")
                result = page.locator("#total").inner_text()
                if "1,180.00" not in result or "180.00" not in result:
                    failures.append(f"{label}: exclusive calculation incorrect: {result}")
                page.locator("#basis").select_option("inclusive")
                page.locator("#rows tr").first.locator(".r").fill("590")
                result = page.locator("#total").inner_text()
                if "1,180.00" not in result or "180.00" not in result:
                    failures.append(f"{label}: inclusive calculation incorrect: {result}")
            print(f"{label}: checked")
        except Exception as error:
            failures.append(f"{label}: interaction failed: {error}")
        finally:
            page.close()
    # Validate the enquiry form and capture its WhatsApp hand-off without
    # opening an external chat or sending any message during CI.
    for route, language in (("", "en"), ("ta/", "ta")):
        page = browser.new_page(viewport={"width": 390, "height": 844})
        label = f"enquiry-form-{language}"
        try:
            page.add_init_script("""window.open = (url) => { window.__capturedWhatsAppUrl = url; return {}; };""")
            response = page.goto(f"{BASE_URL}{route}", wait_until="domcontentloaded", timeout=30000)
            if response is None or response.status >= 400:
                failures.append(f"{label}: homepage did not load")
                continue
            form = page.locator("#enquiryForm")
            if form.count() != 1:
                failures.append(f"{label}: enquiry form missing")
                continue
            page.locator('#enquiryForm [name="name"]').fill("Test Customer")
            page.locator('#enquiryForm [name="phone"]').fill("9876543210")
            page.locator('#enquiryForm [name="service"]').select_option(label="GST Registration")
            page.locator('#enquiryForm [name="message"]').fill("Automated test enquiry")
            page.locator('#enquiryForm button[type="submit"]').click()
            page.wait_for_timeout(150)
            captured = page.evaluate("() => window.__capturedWhatsAppUrl || ''")
            from urllib.parse import parse_qs, urlparse
            parsed = urlparse(captured)
            query = parse_qs(parsed.query)
            message = query.get("text", [""])[0]
            if parsed.netloc != "wa.me" or parsed.path != "/919003633696":
                failures.append(f"{label}: form did not prepare the expected WhatsApp destination")
            if not all(value in message for value in ("Test Customer", "9876543210", "Automated test enquiry")):
                failures.append(f"{label}: enquiry details missing from WhatsApp message")
            print(f"{label}: checked")
        except Exception as error:
            failures.append(f"{label}: interaction failed: {error}")
        finally:
            page.close()
    # Check the mobile navigation's open, Escape-close and link-close paths.
    for route, language in (("", "en"), ("ta/", "ta")):
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        label = f"mobile-menu-{language}"
        try:
            response = page.goto(f"{BASE_URL}{route}", wait_until="domcontentloaded", timeout=30000)
            if response is None or response.status >= 400:
                failures.append(f"{label}: homepage did not load")
                continue
            menu = page.locator("#menuBtn")
            nav = page.locator("#mainNav")
            menu.click()
            if menu.get_attribute("aria-expanded") != "true" or "is-open" not in (nav.get_attribute("class") or ""):
                failures.append(f"{label}: menu did not open")
            page.keyboard.press("Escape")
            if menu.get_attribute("aria-expanded") != "false" or "is-open" in (nav.get_attribute("class") or ""):
                failures.append(f"{label}: Escape did not close the menu")
            menu.click()
            nav.locator("a").first.click()
            if menu.get_attribute("aria-expanded") != "false" or "is-open" in (nav.get_attribute("class") or ""):
                failures.append(f"{label}: selecting a navigation link did not close the menu")
            print(f"{label}: checked")
        except Exception as error:
            failures.append(f"{label}: interaction failed: {error}")
        finally:
            page.close()
    if IS_DEPLOYED_AUDIT:
        # The deployed Pages artifact intentionally excludes the admin prototype.
        # Treat only an explicit 404 on both paths as the expected secure result.
        for path in ("/admin/", "/admin/index.html"):
            page = browser.new_page()
            try:
                response = page.goto(
                    f"{BASE_URL.rstrip('/')}{path}",
                    wait_until="domcontentloaded",
                    timeout=30000,
                )
                status = response.status if response else "no response"
                if status != 404:
                    failures.append(f"deployed-admin: expected HTTP 404 for {path}, got {status}")
                else:
                    print(f"deployed-admin: {path} returned HTTP 404 as expected")
            except Exception as error:
                failures.append(f"deployed-admin: failed to check {path}: {error}")
            finally:
                page.close()
    else:
        # Exercise the separate admin prototype at desktop and mobile sizes.
        for name, width, height in [("desktop", 1440, 900), ("mobile", 390, 844)]:
            label = f"admin-{name}"
            page = browser.new_page(
                viewport={"width": width, "height": height},
                device_scale_factor=1,
                is_mobile=name == "mobile",
                has_touch=name == "mobile",
            )
            page.on("pageerror", lambda error, view=label: failures.append(f"{view}: page error: {error}"))
            try:
                response = page.goto(
                    f"{BASE_URL.rstrip('/')}/admin/",
                    wait_until="domcontentloaded",
                    timeout=30000,
                )
                if response is None or response.status >= 400:
                    failures.append(f"{label}: admin page did not load")
                    continue
                metrics = page.evaluate("""() => ({
                    title: document.title,
                    width: document.documentElement.clientWidth,
                    scrollWidth: document.documentElement.scrollWidth,
                    warning: document.querySelector(".notice")?.innerText || "",
                    navItems: document.querySelectorAll(".nav-item").length
                })""")
                if not metrics["title"].strip():
                    failures.append(f"{label}: missing document title")
                if metrics["scrollWidth"] > metrics["width"] + 2:
                    failures.append(f"{label}: horizontal overflow ({metrics['scrollWidth']} > {metrics['width']})")
                if "Prototype only" not in metrics["warning"]:
                    failures.append(f"{label}: prototype security warning is missing")
                if metrics["navItems"] != 5:
                    failures.append(f"{label}: expected 5 admin navigation items, found {metrics['navItems']}")
                page.screenshot(path=str(OUTPUT / f"admin-{name}.png"), full_page=True)

                if name == "mobile":
                    sidebar = page.locator("#sidebar")
                    if not sidebar.evaluate("(element) => element.inert"):
                        failures.append(f"{label}: closed mobile sidebar remains focusable")
                    page.get_by_role("button", name="Toggle navigation").click()
                    if sidebar.evaluate("(element) => element.inert"):
                        failures.append(f"{label}: opened mobile sidebar is still inert")
                page.get_by_role("button", name="Enquiries").click()
                if page.locator("#pageTitle").inner_text() != "Enquiries":
                    failures.append(f"{label}: navigation heading contains decorative content")
                if name == "mobile":
                    page.wait_for_timeout(50)
                    if page.locator("#pageTitle").evaluate("(element) => document.activeElement !== element"):
                        failures.append(f"{label}: focus did not move to the visible page heading after navigation")
                page.get_by_role("button", name="Add enquiry").click()
                if page.locator("#leadDialog").get_attribute("aria-labelledby") != "leadDialogTitle":
                    failures.append(f"{label}: enquiry dialog has no accessible name")
                page.keyboard.press("Escape")
                if page.locator("#leadDialog").evaluate("(dialog) => dialog.open"):
                    failures.append(f"{label}: Escape did not dismiss the enquiry dialog")
                page.get_by_role("button", name="Add enquiry").click()
                page.locator('#leadForm [name="name"]').fill("   ")
                page.locator('#leadForm [name="service"]').select_option(label="FSSAI")
                page.get_by_role("button", name="Save sample").click()
                if not page.locator("#leadDialog").evaluate("(dialog) => dialog.open"):
                    failures.append(f"{label}: whitespace-only name incorrectly saved")
                if not page.locator('#leadForm [name="name"]').evaluate("(element) => element.validationMessage"):
                    failures.append(f"{label}: whitespace-only name did not report a validation error")
                page.get_by_role("button", name="Cancel").click()
                if page.locator("#leadDialog").evaluate("(dialog) => dialog.open"):
                    failures.append(f"{label}: Cancel did not dismiss an invalid enquiry form")
                page.get_by_role("button", name="Add enquiry").click()
                page.get_by_role("button", name="Close").click()
                if page.locator("#leadDialog").evaluate("(dialog) => dialog.open"):
                    failures.append(f"{label}: Close did not dismiss an empty enquiry form")
                page.get_by_role("button", name="Add enquiry").click()
                page.locator('#leadForm [name="name"]').fill("Test Demo Bakery")
                page.locator('#leadForm [name="service"]').select_option(label="FSSAI")
                page.locator('#leadForm [name="status"]').select_option(label="New")
                page.get_by_role("button", name="Save sample").click()
                page.wait_for_timeout(100)
                if page.locator("#allRows").inner_text().find("Test Demo Bakery") < 0:
                    failures.append(f"{label}: newly added sample enquiry is not displayed")
                page.locator("#searchInput").fill("Test Demo Bakery")
                if page.locator("#allRows tr").count() != 1:
                    failures.append(f"{label}: enquiry search did not return exactly one match")
                page.locator("#allRows [data-status-id]").select_option(label="Completed")
                status_badge = page.locator("#allRows tr").filter(has_text="Test Demo Bakery").locator(".status")
                if status_badge.inner_text() != "Completed":
                    failures.append(f"{label}: rendered status badge did not update to Completed")
                if name == "mobile":
                    if not page.locator("#sidebar").evaluate("(element) => element.inert"):
                        failures.append(f"{label}: sidebar remained focusable after navigation")
                    page.wait_for_timeout(50)
                print(f"{label}: responsive layout and enquiry interactions checked")
            except Exception as error:
                failures.append(f"{label}: admin interaction failed: {error}")
            finally:
                page.close()


    browser.close()

if failures:
    print("\n".join(f"FAIL: {failure}" for failure in failures))
    raise SystemExit(1)

print(f"Browser audit passed for {len(urls)} sitemap URLs at desktop and mobile widths, plus detailed homepage and calculator checks.")
