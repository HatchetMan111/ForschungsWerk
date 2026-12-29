#!/usr/bin/env python3
"""UI-, PWA- und Offline-Prüfung für ForschungsWerk (Playwright/Chromium).

Aufruf:
    python3 harness/ui_check.py --base http://10.120.x.y:8798 \
        --password '<admin-passwort>' [--localhost-base http://localhost:8798] \
        [--shots /tmp/forschungswerk-ui-shots] [--save-previews docs]

Prüft:
  * Login, Projektanlage, Thread-Autoanlage
  * optional funktionalen Workflow (wenn meta.configured == true): Deep Research,
    Tool-Karte, Antwort, Artefakt im Artefakte-Tab
  * Desktop/Tablet 768–1920 px + Mobile 320–430 px: kein horizontales Scrollen,
    keine Überläufer, Inputs >= 16 px mobil, Touch-Ziele >= 40 px, Sidebar-Drawer
  * Modals (Neues Projekt, Workflow, Modellwahl)
  * PWA: Manifest, Icons 192/512/maskable, apple-touch, Meta-Tags, sw.js
  * Offline (über --localhost-base): App-Shell + Offline-Banner, kein weißer Screen
  * Browser-Konsole: keine JS-Fehler/404-Assets (online)
  * Screenshots inkl. docs/preview.png (1440x900) + docs/preview-mobile.png (390x844)
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

MOBILE_WIDTHS = [320, 360, 375, 390, 414, 430]
DESKTOP_WIDTHS = [768, 1024, 1280, 1440, 1920]

passed = 0
failed = 0
warned = 0
errors_seen: list[str] = []


def warn(name: str, detail: str = "") -> None:
    global warned
    warned += 1
    print(f"WARN (Hinweis): {name}" + (f" – {detail}" if detail else ""))


def check(name: str, cond: bool, detail: str = "") -> bool:
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS: {name}")
    else:
        failed += 1
        print(f"FAIL: {name}" + (f" – {detail}" if detail else ""))
    return cond


def http_get(url: str, timeout: int = 15) -> tuple[int, str, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": "forschungswerk-ui-check"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.headers.get("content-type", ""), r.read()
    except Exception as exc:  # noqa: BLE001
        return 0, str(exc), b""


OVERFLOW_JS = """() => {
  const vw = window.innerWidth;
  const bad = [];
  const scroller = (el) => {
    let n = el;
    while (n && n !== document.documentElement) {
      const s = getComputedStyle(n);
      if ((s.overflowX === 'auto' || s.overflowX === 'scroll' || s.overflowX === 'hidden' || s.overflowX === 'clip') && n.scrollWidth > n.clientWidth + 2) return true;
      n = n.parentElement;
    }
    return false;
  };
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) continue;
    const s = getComputedStyle(el);
    if (s.visibility === 'hidden' || s.display === 'none') continue;
    if (r.right > vw + 0.5 || r.left < -0.5) {
      if (scroller(el)) continue;
      bad.push((el.tagName || '?') + '.' + (el.className || '').toString().slice(0, 48) + ' [' + Math.round(r.left) + '..' + Math.round(r.right) + ']');
      if (bad.length >= 6) break;
    }
  }
  return { bad, docWidth: document.documentElement.scrollWidth, bodyWidth: document.body.scrollWidth, innerWidth: vw, overflowX: getComputedStyle(document.documentElement).overflowX };
}"""

SMALL_INPUTS_JS = """() => {
  const out = [];
  for (const el of document.querySelectorAll('input, select, textarea')) {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || s.visibility === 'hidden') continue;
    if (el.tagName === 'INPUT' && ['checkbox','radio','file','hidden'].includes((el.type || '').toLowerCase())) continue;
    const fs = parseFloat(s.fontSize || '0');
    if (fs < 16) out.push((el.tagName || '?') + ' font=' + fs);
  }
  return out;
}"""

SMALL_TARGETS_JS = """() => {
  const out = [];
  for (const el of document.querySelectorAll('button, [role="button"], .side-link, .side-project, .project-tab, .btn')) {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || s.visibility === 'hidden') continue;
    if (el.closest('.markdown')) continue;
    // 39.5 statt 40: gerundete CSS-Pixel (40px kann als 39.6 gemessen werden)
    if (r.height < 39.5) out.push((el.tagName || '?') + ' "' + (el.textContent || '').trim().slice(0, 24) + '" h=' + Math.round(r.height));
  }
  return out.slice(0, 10);
}"""


def wait_ready(page, timeout_ms: int = 15000) -> None:
    page.wait_for_load_state("domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=timeout_ms)
    except Exception:  # noqa: BLE001
        pass
    page.wait_for_timeout(500)


def login(page, base: str, username: str, password: str) -> None:
    page.goto(base + "/", wait_until="domcontentloaded")
    wait_ready(page)
    if page.locator(".login-card").count():
        page.fill('input[autocomplete="username"]', username)
        page.fill('input[autocomplete="current-password"]', password)
        page.click('.login-form button[type="submit"]')
        page.wait_for_selector(".projects-page", timeout=15000)
        wait_ready(page)


def check_console(page, label: str) -> None:
    check(f"Keine JS-Fehler/Konsolenfehler: {label}", len(errors_seen) == 0, "; ".join(errors_seen[:5]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--localhost-base", default="", help="gleiche Instanz über localhost (für Service Worker/Offline)")
    ap.add_argument("--username", default="admin")
    ap.add_argument("--password", required=True)
    ap.add_argument("--shots", default="/tmp/forschungswerk-ui-shots")
    ap.add_argument("--save-previews", default="")
    ap.add_argument("--skip-functional", action="store_true")
    args = ap.parse_args()

    base = args.base.rstrip("/")
    shots = Path(args.shots)
    shots.mkdir(parents=True, exist_ok=True)
    previews = Path(args.save_previews) if args.save_previews else None
    if previews:
        previews.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        project_url = ""

        # ── 1. Desktop-Hauptkontext: Login, Projekt anlegen, Workflow ───────
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors_seen.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors_seen.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        page.on("response", lambda r: errors_seen.append(f"HTTP {r.status} {r.url}") if r.status >= 400 else None)

        page.goto(base + "/", wait_until="domcontentloaded")
        wait_ready(page)
        check("Login-Seite wird angezeigt", page.locator(".login-card").count() == 1)
        page.screenshot(path=str(shots / "01-login-1440.png"))
        login(page, base, args.username, args.password)
        check("Login erfolgreich (Projekte-Seite)", page.locator(".projects-page").count() == 1)
        page.wait_for_timeout(600)
        page.screenshot(path=str(shots / "02-projects-1440.png"))

        name = f"UI-Check {time.strftime('%d.%m. %H:%M')}"
        page.click('button:has-text("Neues Projekt")')
        page.wait_for_selector(".modal", timeout=5000)
        modal_overflow = page.evaluate(OVERFLOW_JS)
        check("Modal 'Neues Projekt' ohne Überlauf (1440)", not modal_overflow["bad"], str(modal_overflow["bad"]))
        page.fill('.modal input', name)
        page.fill('.modal textarea[placeholder="Was soll das Projekt klären?"]', "Automatischer UI-Check: Wie belastbar sind die Ergebnisse?")
        page.click('.modal button:has-text("Projekt anlegen")')
        page.wait_for_url("**/p/**", timeout=15000)
        wait_ready(page)
        page.wait_for_timeout(600)
        project_url = page.url.split("?")[0]
        check("Projektseite geöffnet", "/p/" in page.url)
        # Auf echten Instanzen kann der erste Projekt-Load inkl. Auto-Thread
        # länger dauern als lokal – deshalb gezielt auf die Elemente warten.
        try:
            page.wait_for_selector(".thread-item", timeout=15000)
            has_thread = True
        except Exception:
            has_thread = False
        check("Thread wurde automatisch angelegt", has_thread)
        try:
            page.wait_for_selector(".workflow-card", timeout=15000)
            has_cards = page.locator(".workflow-card").count() >= 4
        except Exception:
            has_cards = False
        check("Workflow-Karten im leeren Chat sichtbar", has_cards)
        page.screenshot(path=str(shots / "03-project-empty-1440.png"))

        # Workflow-Modal testen (öffnen + schließen) – nur wenn konfiguriert;
        # ohne Key sind die Workflow-Buttons absichtlich deaktiviert.
        meta = page.evaluate("async () => (await fetch('/api/meta')).json()")
        configured = bool(meta.get("configured"))
        if configured:
            page.locator('.wf-chip:has-text("Literaturreview")').first.click()
            page.wait_for_selector(".modal", timeout=5000)
            check("Workflow-Modal öffnet", page.locator(".modal textarea").count() == 1)
            page.fill(".modal textarea", "Testthema")
            page.screenshot(path=str(shots / "04-workflow-modal-1440.png"))
            page.click('.modal button:has-text("Abbrechen")')
            page.wait_for_timeout(300)
        else:
            try:
                page.locator(".setup-banner, .setup-inline").first.wait_for(state="visible", timeout=8000)
                has_setup_hint = True
            except Exception:
                has_setup_hint = False
            check("Ohne Key: Setup-Banner sichtbar", has_setup_hint)
            check("Ohne Key: Workflow-Buttons deaktiviert", page.locator(".wf-chip").first.is_disabled())

        # Modellwahl-Modal testen
        page.locator(".model-trigger").first.click()
        page.wait_for_selector(".modal", timeout=7000)
        page.wait_for_timeout(900)
        models_visible = page.locator(".model-item").count()
        check("Modellwahl zeigt Modelle", models_visible > 0, f"{models_visible} Einträge")
        if models_visible:
            page.fill(".model-search input", "claude")
            page.wait_for_timeout(350)
            check("Modellsuche filtert", page.locator(".model-item").count() > 0)
        page.screenshot(path=str(shots / "05-model-picker-1440.png"))
        page.locator(".modal-head .icon-btn").click()
        page.wait_for_timeout(250)

        # Funktionaler Workflow (nur wenn Backend konfiguriert ist)
        functional_done = False
        if configured and not args.skip_functional:
            page.locator('.wf-chip:has-text("Deep Research")').first.click()
            page.wait_for_selector(".modal textarea", timeout=5000)
            page.fill(".modal textarea", "Testthema zu Tool und Artefakt")
            page.click('.modal button:has-text("Recherche starten")')
            page.wait_for_selector(".msg-assistant", timeout=30000)
            page.wait_for_timeout(1200)
            page.screenshot(path=str(shots / "06-chat-running-1440.png"))
            for _ in range(180):
                if page.locator(".composer-send").count():
                    break
                page.wait_for_timeout(250)
            page.wait_for_timeout(900)
            check("Workflow-Antwort erscheint im Chat", page.locator(".msg-assistant").count() >= 1)
            check("Lauf beendet (Senden wieder aktiv)", page.locator(".composer-send").count() == 1)
            check("Tool-Karte wurde angezeigt", page.locator(".tool-card").count() >= 1)
            page.screenshot(path=str(shots / "07-chat-done-1440.png"))
            # Artefakte prüfen
            page.click('.project-tab:has-text("Artefakte")')
            page.wait_for_timeout(900)
            if page.locator('.file-row:has-text("outputs")').count():
                page.locator('.file-row:has-text("outputs")').first.click()
                page.wait_for_timeout(600)
                md_rows = page.locator(".file-row").filter(has_text=".md")
                if md_rows.count() == 0:
                    md_rows = page.locator('.file-row:has-text("testthema")')
                if md_rows.count():
                    md_rows.first.click()
                    page.wait_for_timeout(800)
                    check("Markdown-Artefakt wird gerendert", page.locator(".preview-markdown").count() == 1)
                    page.screenshot(path=str(shots / "08-artifact-1440.png"))
                    if previews:
                        shutil.copyfile(shots / "08-artifact-1440.png", previews / "preview-artifact.png")
                else:
                    warn("Kein Markdown-Artefakt gefunden (Backend ggf. anderer Agent)")
            else:
                warn("outputs/-Ordner nicht sichtbar")
            # zurück zum Chat für Preview
            page.click('.project-tab:has-text("Recherche")')
            page.wait_for_timeout(700)
            if previews:
                shutil.copyfile(shots / "07-chat-done-1440.png", previews / "preview.png")
            functional_done = True
        else:
            warn("Funktionaler Workflow-Lauf übersprungen (Backend nicht konfiguriert oder --skip-functional)")
            if previews:
                shutil.copyfile(shots / "03-project-empty-1440.png", previews / "preview.png")

        # Übersicht- & Einstellungen-Screens
        page.click('.project-tab:has-text("Übersicht")')
        page.wait_for_timeout(700)
        page.screenshot(path=str(shots / "09-overview-1440.png"))
        page.goto(base + "/settings", wait_until="domcontentloaded")
        wait_ready(page)
        page.wait_for_timeout(800)
        page.screenshot(path=str(shots / "10-settings-1440.png"))
        check("Einstellungen zeigen OpenRouter-Karte", page.locator(".settings-card").count() >= 2)
        errors_before = len(errors_seen)
        check_console(page, "Desktop-Hauptflow")
        state = ctx.storage_state()
        ctx.close()

        routes = [
            ("Projekte", "/"),
            ("Projekt/Chat", project_url.replace(base, "") if project_url else "/"),
            ("Projekt/Artefakte", (project_url.replace(base, "") if project_url else "/") + ("&" if "?" in project_url else "?") + "tab=artifacts"),
            ("Projekt/Übersicht", (project_url.replace(base, "") if project_url else "/") + ("&" if "?" in project_url else "?") + "tab=overview"),
            ("Einstellungen", "/settings"),
        ]

        # ── 2. Overflow-Checks über alle Breiten ────────────────────────────
        for width in DESKTOP_WIDTHS + MOBILE_WIDTHS:
            is_mobile = width <= 430
            c = browser.new_context(
                viewport={"width": width, "height": 900 if not is_mobile else 844},
                is_mobile=is_mobile,
                has_touch=is_mobile,
                device_scale_factor=3 if is_mobile else 1,
                storage_state=state,
            )
            p = c.new_page()
            local_errors: list[str] = []
            p.on("pageerror", lambda e: local_errors.append(f"pageerror: {e}"))
            for route_name, route in routes:
                p.goto(base + route, wait_until="domcontentloaded")
                wait_ready(p)
                p.wait_for_timeout(400)
                o = p.evaluate(OVERFLOW_JS)
                ok = not o["bad"] and o["docWidth"] <= o["innerWidth"] + 1 and o["bodyWidth"] <= o["innerWidth"] + 1
                check(f"Kein horizontaler Überlauf: {route_name} @ {width}px", ok, f"{o['bad']} doc={o['docWidth']} body={o['bodyWidth']} vw={o['innerWidth']}")
                if is_mobile:
                    small_in = p.evaluate(SMALL_INPUTS_JS)
                    check(f"Inputs >= 16px: {route_name} @ {width}px", not small_in, str(small_in))
                    small_t = p.evaluate(SMALL_TARGETS_JS)
                    check(f"Touch-Ziele >= 40px: {route_name} @ {width}px", not small_t, str(small_t))
                if width in (320, 390, 768, 1440) and route_name in ("Projekt/Chat", "Einstellungen"):
                    p.screenshot(path=str(shots / f"layout-{width}-{route_name.replace('/', '-')}.png"))
            if is_mobile and width == 390:
                # Sidebar-Drawer
                p.goto(base + "/", wait_until="domcontentloaded")
                wait_ready(p)
                p.click('button[aria-label="Menü öffnen"]')
                p.wait_for_timeout(450)
                check("Sidebar-Drawer öffnet mobil", p.locator(".sidebar.open").count() == 1)
                p.screenshot(path=str(shots / "mobile-390-sidebar.png"))
                p.click(".sidebar-close")
                p.wait_for_timeout(400)
                check("Sidebar-Drawer schließt mobil", p.locator(".sidebar.open").count() == 0)
                if project_url:
                    p.goto(project_url, wait_until="domcontentloaded")
                    wait_ready(p)
                    p.wait_for_timeout(500)
                    p.screenshot(path=str(shots / "mobile-390-project.png"))
                    if previews:
                        shutil.copyfile(shots / "mobile-390-project.png", previews / "preview-mobile.png")
            check(f"Keine JS-Fehler @ {width}px", not local_errors, "; ".join(local_errors[:3]))
            c.close()

        # ── 3. PWA-Bausteine ────────────────────────────────────────────────
        status, ctype, body = http_get(base + "/manifest.webmanifest")
        check("Manifest liefert HTTP 200", status == 200, f"{status} {ctype}")
        manifest = {}
        try:
            manifest = json.loads(body.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            check("Manifest ist gültiges JSON", False, str(exc))
        if manifest:
            check("Manifest: name/short_name/start_url/display", all(manifest.get(k) for k in ("name", "short_name", "start_url")) and manifest.get("display") == "standalone")
            check("Manifest: theme_color/background_color", bool(manifest.get("theme_color")) and bool(manifest.get("background_color")))
            icons = manifest.get("icons") or []
            sizes = {i.get("sizes") for i in icons}
            check("Manifest: Icons 192 + 512 + maskable", "192x192" in sizes and "512x512" in sizes and any(i.get("purpose") == "maskable" for i in icons), str(sizes))
            for icon in icons:
                s, ct, _ = http_get(base + "/" + icon["src"].lstrip("/"))
                check(f"Icon {icon['src']} = 200 ({ct.split(';')[0]})", s == 200)
        for path in ("/icons/apple-touch-icon-180.png", "/favicon.svg"):
            s, ct, _ = http_get(base + path)
            check(f"{path} = 200", s == 200, str(s))
        s, ct, _ = http_get(base + "/sw.js")
        check("sw.js = 200 mit JavaScript-Content-Type", s == 200 and "javascript" in ct, f"{s} {ct}")

        c = browser.new_context(viewport={"width": 1440, "height": 900}, storage_state=state)
        p = c.new_page()
        p.goto(base + "/", wait_until="domcontentloaded")
        wait_ready(p)
        meta_checks = p.evaluate("""() => ({
          manifest: !!document.querySelector('link[rel="manifest"]'),
          apple: !!document.querySelector('link[rel="apple-touch-icon"]'),
          viewport: document.querySelector('meta[name="viewport"]')?.content || '',
          theme: document.querySelector('meta[name="theme-color"]')?.content || '',
          appleCapable: !!document.querySelector('meta[name="apple-mobile-web-app-capable"]'),
          appleTitle: document.querySelector('meta[name="apple-mobile-web-app-title"]')?.content || ''
        })""")
        check("index.html: Manifest-Link + apple-touch-icon", meta_checks["manifest"] and meta_checks["apple"])
        check("index.html: viewport-fit=cover + theme-color + Apple-Metas", "viewport-fit=cover" in meta_checks["viewport"] and bool(meta_checks["theme"]) and meta_checks["appleCapable"])
        icons_nat = p.evaluate("""async () => {
          const out = {};
          for (const src of ['/icons/icon-192.png','/icons/icon-512.png','/icons/icon-maskable-512.png','/icons/apple-touch-icon-180.png']) {
            out[src] = await new Promise((res) => { const i = new Image(); i.onload = () => res(i.naturalWidth); i.onerror = () => res(0); i.src = src; });
          }
          return out;
        }""")
        check("Icons laden mit erwarteter Größe", icons_nat.get("/icons/icon-192.png") == 192 and icons_nat.get("/icons/icon-512.png") == 512 and icons_nat.get("/icons/icon-maskable-512.png") == 512 and icons_nat.get("/icons/apple-touch-icon-180.png") == 180, str(icons_nat))
        c.close()

        # ── 4. Service Worker + Offline über localhost ──────────────────────
        if args.localhost_base:
            lb = args.localhost_base.rstrip("/")
            c = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=3)
            p = c.new_page()
            off_errors: list[str] = []
            p.on("pageerror", lambda e: off_errors.append(str(e)))
            login(p, lb, args.username, args.password)
            sw_ready = p.evaluate("""async () => {
              if (!('serviceWorker' in navigator)) return 'kein API';
              try { const reg = await Promise.race([navigator.serviceWorker.ready, new Promise((_, rej) => setTimeout(() => rej(new Error('timeout')), 8000))]); return reg.active ? 'ready' : 'kein active'; }
              catch (e) { return 'fehler: ' + e.message; }
            }""")
            check("Service Worker auf localhost aktiv", sw_ready == "ready", sw_ready)
            p.reload(wait_until="domcontentloaded")
            wait_ready(p)
            if project_url:
                local_project = project_url.replace(base, lb)
                p.goto(local_project, wait_until="domcontentloaded")
                wait_ready(p)
                p.wait_for_timeout(700)
            c.set_offline(True)
            try:
                p.reload(wait_until="domcontentloaded", timeout=15000)
            except Exception:  # noqa: BLE001
                pass
            p.wait_for_timeout(1200)
            body_text = p.locator("body").inner_text()
            check("Offline: App-Shell sichtbar (kein weißer Screen)", len(body_text.strip()) > 20 and p.locator("#root *").count() > 0, body_text[:80])
            check("Offline: klare Offline-Meldung", "Offline" in body_text, body_text[:160])
            p.screenshot(path=str(shots / "offline-390.png"))
            c.set_offline(False)
            c.close()
        else:
            warn("Service-Worker/Offline-Check ohne --localhost-base übersprungen")

        browser.close()

    print("\n==================================================")
    print(f"Ergebnis: {passed} PASS, {failed} FAIL, {warned} WARN")
    print(f"Screenshots: {shots}")
    if errors_seen:
        print("Konsolen-/HTTP-Fehler (online):")
        for e in errors_seen[:12]:
            print("  -", e)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
