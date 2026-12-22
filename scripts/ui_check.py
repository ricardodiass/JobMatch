"""Responsive visual and accessibility checks for the local JobMatch UI.

Install with: pip install -e ".[ui-qa]" && playwright install chromium
Run with:    python scripts/ui_check.py
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen

ROUTES = (
    ("/dashboard", "visao-geral"),
    ("/", "meu-perfil"),
    ("/sources", "fontes-de-vagas"),
    ("/applications", "minhas-candidaturas"),
)
VIEWPORTS = (390, 768, 1024, 1440, 1920)
THEMES = ("light", "dark")
AXE_URL = "https://cdnjs.cloudflare.com/ajax/libs/axe-core/4.10.3/axe.min.js"
AXE_TAGS = ("wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa")
AXE_RULES = {
    "button-name",
    "input-button-name",
    "label",
    "link-name",
    "select-name",
    "color-contrast",
}
TEXT_PATTERNS = {
    "(s)": re.compile(r"\(s\)", re.IGNORECASE),
    "dia(s)": re.compile(r"dia\(s\)", re.IGNORECASE),
    "HTML entity": re.compile(r"(?:&#\w*;|&amp;)", re.IGNORECASE),
    "Brazil": re.compile(r"\bBrazil\b", re.IGNORECASE),
    "Remote": re.compile(r"\bRemote\b", re.IGNORECASE),
    "Entry-Level": re.compile(r"\bEntry-Level\b", re.IGNORECASE),
    "Midweight": re.compile(r"\bMidweight\b", re.IGNORECASE),
    "undefined": re.compile(r"\bundefined\b", re.IGNORECASE),
    "null": re.compile(r"\bnull\b", re.IGNORECASE),
    "NaN": re.compile(r"\bNaN\b", re.IGNORECASE),
    "--h": re.compile(r"--h", re.IGNORECASE),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.environ.get("JOBMATCH_BASE_URL", "http://127.0.0.1:8000"),
        help="Base URL of the running JobMatch instance.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("/tmp/ui_check"),
        help="Directory used to store screenshots.",
    )
    return parser.parse_args()


def wait_for_health(base_url: str, timeout_seconds: int = 45) -> bool:
    health_url = f"{base_url.rstrip('/')}/health"
    deadline = time.monotonic() + timeout_seconds
    last_error = "sem resposta HTTP"

    while time.monotonic() < deadline:
        try:
            with urlopen(health_url, timeout=2) as response:
                if response.status == 200:
                    print(f"Servidor disponível: {health_url}")
                    return True
                last_error = f"HTTP {response.status}"
        except (OSError, URLError, TimeoutError) as exc:
            last_error = str(exc)
        time.sleep(1)

    print(
        f"Servidor não ficou saudável em {timeout_seconds}s: {health_url} ({last_error})",
        file=sys.stderr,
    )
    return False


def visible_text_issues(text: str) -> list[str]:
    # "Remote OK" is a registered source name, not an untranslated work-mode label.
    normalized = re.sub(r"https?://\S+", "", text)
    normalized = normalized.replace("Remote OK", "")
    return [name for name, pattern in TEXT_PATTERNS.items() if pattern.search(normalized)]


def audit_snapshot(page: Any, viewport_width: int) -> dict[str, Any]:
    return page.evaluate(
        """(width) => {
          const visible = (element) => {
            const style = getComputedStyle(element);
            if (style.display === "none" || style.visibility === "hidden" ||
                Number.parseFloat(style.opacity || "1") === 0) return false;
            if (element.matches(".skip-link") && document.activeElement !== element) return false;
            if (element.closest(".sidebar") &&
                matchMedia("(max-width: 820px)").matches &&
                !element.closest(".sidebar")?.classList.contains("is-open")) return false;
            return element.getClientRects().length > 0;
          };
          const insideHorizontalScroller = (element) => {
            let ancestor = element.parentElement;
            while (ancestor && ancestor !== document.body) {
              const style = getComputedStyle(ancestor);
              const scrollable = ["auto", "scroll", "overlay"].includes(style.overflowX);
              if (scrollable && ancestor.scrollWidth > ancestor.clientWidth + 1) return true;
              ancestor = ancestor.parentElement;
            }
            return false;
          };
          const offenders = [...document.body.querySelectorAll("*")]
            .filter(visible)
            .map((element) => {
              const rect = element.getBoundingClientRect();
              const classes = [...element.classList].slice(0, 2).join(".");
              const selector = element.id
                ? "#" + element.id
                : element.tagName.toLowerCase() + (classes ? "." + classes : "");
              return {
                selector,
                left: Math.round(rect.left * 10) / 10,
                right: Math.round(rect.right * 10) / 10,
                insideHorizontalScroller: insideHorizontalScroller(element)
              };
            })
            .filter((rect) => !rect.insideHorizontalScroller &&
              (rect.left < -1 || rect.right > width + 1))
            .slice(0, 12);
          const fontFamily = getComputedStyle(document.body).fontFamily;
          const firstFont = fontFamily.split(",")[0].trim()
            .replace(/^["']|["']$/g, "").toLowerCase();
          const matchingFaces = [...document.fonts].filter((face) =>
            ["inter", "geist"].includes(face.family.replace(/^["']|["']$/g, "").toLowerCase()) &&
            face.status === "loaded"
          );
          return {
            scrollWidth: document.documentElement.scrollWidth,
            clientWidth: document.documentElement.clientWidth,
            fontFamily,
            firstFont,
            matchingFaces: matchingFaces.map((face) => face.family),
            text: (() => {
              let text = document.body.innerText;
              document.querySelectorAll(".match-role-line h3, h4[title]").forEach(el => {
                if (el.innerText) text = text.replace(el.innerText, "");
              });
              return text;
            })(),
            offenders
          };
        }""",
        viewport_width,
    )


def main() -> int:
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    if not wait_for_health(args.base_url):
        return 2

    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(
            'Playwright não instalado. Execute: pip install -e ".[ui-qa]" '
            " && playwright install chromium",
            file=sys.stderr,
        )
        return 2

    passed = 0
    failed = 0
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except PlaywrightError as exc:
            print(
                f"Não foi possível iniciar o Chromium: {exc}\n"
                "Execute: playwright install chromium",
                file=sys.stderr,
            )
            return 2

        for route, route_name in ROUTES:
            for theme in THEMES:
                for width in VIEWPORTS:
                    label = f"{route_name} | {theme} | {width}px"
                    issues: list[str] = []
                    page = browser.new_page(
                        viewport={"width": width, "height": 900},
                        color_scheme=theme,
                    )
                    try:
                        response = page.goto(
                            f"{args.base_url.rstrip('/')}{route}",
                            wait_until="domcontentloaded",
                            timeout=30_000,
                        )
                        if response is not None and response.status >= 400:
                            issues.append(f"HTTP {response.status}")
                        page.evaluate(
                            "(theme) => { document.documentElement.dataset.theme = theme; }",
                            theme,
                        )
                        page.evaluate("async () => { await document.fonts.ready; return true; }")
                        page.wait_for_timeout(250)

                        snapshot = audit_snapshot(page, width)
                        if snapshot["scrollWidth"] > snapshot["clientWidth"]:
                            issues.append(
                                f"overflow horizontal: scrollWidth={snapshot['scrollWidth']} "
                                f"> clientWidth={snapshot['clientWidth']}"
                            )
                        if snapshot["offenders"]:
                            issues.append(f"elementos fora do viewport: {snapshot['offenders']}")
                        issues.extend(
                            f"possível inconsistência de tradução: {pattern}"
                            for pattern in visible_text_issues(snapshot["text"])
                        )
                        if snapshot["firstFont"] not in {"inter", "geist"}:
                            issues.append(f"fonte computada inesperada: {snapshot['fontFamily']}")
                        elif not snapshot["matchingFaces"]:
                            issues.append(
                                f"{snapshot['firstFont']} aparece no CSS, mas "
                                "nenhuma face está carregada"
                            )

                        try:
                            page.add_script_tag(url=AXE_URL)
                            violations = page.evaluate(
                                """async (tags) => {
                                  const result = await axe.run(document, {
                                    runOnly: { type: "tag", values: tags }
                                  });
                                  return result.violations
                                    .filter((item) => item.id === "color-contrast" ||
                                      item.id.startsWith("aria-") ||
                                      ["button-name", "input-button-name", "label",
                                       "link-name", "select-name"].includes(item.id))
                                    .map((item) => ({
                                      id: item.id,
                                      impact: item.impact,
                                      description: item.help,
                                      nodes: item.nodes.length,
                                      affected: item.nodes.slice(0, 8).map((node) => ({
                                        target: node.target,
                                        html: node.html.slice(0, 180),
                                        failureSummary: (node.failureSummary || "").slice(0, 500)
                                      }))
                                    }));
                                }""",
                                list(AXE_TAGS),
                            )
                            issues.extend(
                                f"axe {item['id']} ({item['impact']}): {item['description']} "
                                f"[{item['nodes']} elemento(s)] "
                                f"{json.dumps(item['affected'], ensure_ascii=False)}"
                                for item in violations
                            )
                        except PlaywrightError as exc:
                            issues.append(f"axe-core indisponível: {exc}")

                        screenshot = args.output_dir / f"{route_name}-{theme}-{width}.png"
                        page.screenshot(path=str(screenshot), full_page=True)
                    except PlaywrightError as exc:
                        issues.append(f"falha Playwright: {exc}")
                    finally:
                        page.close()

                    if issues:
                        failed += 1
                        print(f"FAIL {label}")
                        for issue in issues:
                            print(f"  - {issue}")
                    else:
                        passed += 1
                        print(f"PASS {label}")

        browser.close()

    total = passed + failed
    print(f"Resultado: {passed}/{total} combinações aprovadas; {failed} reprovadas.")
    print(f"Screenshots: {args.output_dir}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
