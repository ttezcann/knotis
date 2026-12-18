#!/usr/bin/env python3
"""A Knotis script that fails to load must not leave the whole visit unrendered.

Zensical instant navigation swaps page content without re-running scripts, so before this
fix one failed request for knotis-core.js (or knotis-wikilinks.js) left raw [[wikilinks]] on
every page until a full reload.
"""
from __future__ import annotations

import subprocess
import unittest

from test_js_assets import ASSETS_DIR, _jsdom_entry, _node

# Shared page and helpers. The page lists the original script tags the way a built site does,
# and `document$` is a minimal stand-in for Zensical's replaying page-change stream.
PRELUDE = """
import { JSDOM } from "__JSDOM__";
import { readFileSync } from "node:fs";

const ASSETS = "https://example.test/assets/knotis/";
const dom = new JSDOM(`<!DOCTYPE html><html><head>
  <script src="${ASSETS}knotis-core.js?v=core1"></script>
  <script src="${ASSETS}knotis-wikilinks.js?v=wiki1"></script>
  </head><body>
  <header class="md-header"><nav class="md-header__inner"><div class="md-header__source"></div></nav></header>
  <main class="md-content"><article class="md-content__inner md-typeset">
    <h1>Example</h1><p>Read about [[Alpha]] first.</p>
  </article></main>
  </body></html>`, {
  pretendToBeVisual: true,
  runScripts: "outside-only",
  url: "https://example.test/modules/example/",
});
const win = dom.window;
const doc = win.document;
win.requestAnimationFrame = (callback) => win.setTimeout(callback, 0);
win.HTMLElement.prototype.scrollTo = function () {};
win.HTMLElement.prototype.scrollIntoView = function () {};
win.fetch = async () => ({ ok: true, status: 200, json: async () => ({}) });
win.matchMedia = win.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

const pageSubscribers = [];
let lastPage = null;
win.document$ = {
  subscribe(fn) { pageSubscribers.push(fn); if (lastPage) fn(lastPage); return { unsubscribe() {} }; },
  next(value) { lastPage = value; pageSubscribers.slice().forEach((fn) => fn(value)); },
};

const errors = [];
const originalError = win.console.error.bind(win.console);
win.console.error = (...args) => { errors.push(args.map(String).join(" ")); };
win.console.warn = () => {};

let openPaneListeners = 0;
const addDocListener = doc.addEventListener.bind(doc);
doc.addEventListener = (type, ...rest) => {
  if (type === "wikilink:open-pane") openPaneListeners += 1;
  return addDocListener(type, ...rest);
};

function runAsset(name, src) {
  Object.defineProperty(doc, "currentScript", { configurable: true, value: { src } });
  win.eval(readFileSync("__ASSETS__/" + name, "utf8"));
  Object.defineProperty(doc, "currentScript", { configurable: true, value: null });
}
const retryScripts = () => Array.from(doc.querySelectorAll("script[src]"))
  .map((el) => el.src)
  .filter((src) => src.includes("knotis-retry="));
const rawCount = () => (doc.querySelector(".md-content__inner").textContent.match(/\\[\\[[^\\]]+\\]\\]/g) || []).length;
const renderedCount = () => doc.querySelectorAll(".md-content__inner .wikilink").length;
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
function fail(message) { console.error(message); process.exit(1); }
function failLoad(src) {
  const el = Array.from(doc.querySelectorAll("script[src]")).find((item) => item.src === src);
  if (!el) fail("no script element for " + src);
  el.dispatchEvent(new win.Event("error"));
}
function swapPage(html) {
  doc.querySelector(".md-content__inner").innerHTML = html;
  win.document$.next(doc);
}
"""


class ScriptRecoveryTests(unittest.TestCase):
    def _run(self, body: str) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = (PRELUDE + body).replace("__JSDOM__", str(jsdom)).replace("__ASSETS__", str(ASSETS_DIR))
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_healthy_load_starts_once_and_requests_no_retries(self) -> None:
        self._run(
            """
            win.document$.next(doc);
            runAsset("knotis-core.js", ASSETS + "knotis-core.js?v=core1");
            runAsset("knotis-wikilinks.js", ASSETS + "knotis-wikilinks.js?v=wiki1");
            doc.dispatchEvent(new win.Event("DOMContentLoaded", { bubbles: true }));
            await wait(50);
            if (renderedCount() !== 1 || rawCount() !== 0) fail("wikilink not rendered on a healthy load");
            if (retryScripts().length) fail("healthy load requested retries: " + retryScripts());
            if (openPaneListeners !== 1) fail("wikilinks started " + openPaneListeners + " times");
            if (errors.some((line) => line.includes("knotis-core.js"))) fail("unexpected core error: " + errors);
            console.log("ok");
            process.exit(0);
            """
        )

    def test_consumers_wait_for_a_retried_core_and_render(self) -> None:
        self._run(
            """
            win.document$.next(doc);
            // knotis-core.js failed to load: its consumers run without window.KnotisCore.
            runAsset("knotis-wikilinks.js", ASSETS + "knotis-wikilinks.js?v=wiki1");
            runAsset("knotis-search.js", ASSETS + "knotis-search.js?v=search1");
            runAsset("knotis-graph.js", ASSETS + "knotis-graph.js?v=graph1");
            doc.dispatchEvent(new win.Event("DOMContentLoaded", { bubbles: true }));
            await wait(20);
            const expected = ASSETS + "knotis-core.js?v=core1&knotis-retry=1";
            if (JSON.stringify(retryScripts()) !== JSON.stringify([expected])) {
              fail("consumers should request core once, under a new URL: " + JSON.stringify(retryScripts()));
            }
            if (rawCount() !== 1) fail("nothing should render before core arrives");

            // The retried core loads: every consumer starts, the page renders, nothing runs twice.
            runAsset("knotis-core.js", expected);
            await wait(50);
            if (renderedCount() !== 1 || rawCount() !== 0) fail("wikilink not rendered after core retry");
            if (!win.Knotis || typeof win.Knotis.initPageGraph !== "function") fail("graph did not start after core retry");
            if (!win.KnotisWikilinks) fail("wikilinks did not start after core retry");
            if (!doc.querySelector(".knotis-search-trigger")) fail("search did not start after core retry");
            if (openPaneListeners !== 1) fail("wikilinks started " + openPaneListeners + " times");
            if (errors.some((line) => line.includes("must load before"))) fail("gave up although core arrived: " + errors);

            // Instant navigation after recovery keeps rendering, with no further retries.
            swapPage("<h1>Next</h1><p>Then [[Beta]] and [[Gamma]].</p>");
            await wait(50);
            if (renderedCount() !== 2 || rawCount() !== 0) fail("next page not rendered after recovery");
            if (retryScripts().length !== 1) fail("recovered page requested more retries: " + retryScripts());
            console.log("ok");
            process.exit(0);
            """
        )

    def test_core_retry_stops_after_two_attempts(self) -> None:
        self._run(
            """
            win.document$.next(doc);
            runAsset("knotis-wikilinks.js", ASSETS + "knotis-wikilinks.js?v=wiki1");
            runAsset("knotis-graph.js", ASSETS + "knotis-graph.js?v=graph1");
            const first = ASSETS + "knotis-core.js?v=core1&knotis-retry=1";
            const second = ASSETS + "knotis-core.js?v=core1&knotis-retry=2";
            failLoad(first);
            if (retryScripts().length !== 1) fail("a failed retry should wait for the next page: " + retryScripts());
            swapPage("<p>[[Beta]]</p>");
            if (JSON.stringify(retryScripts()) !== JSON.stringify([first, second])) {
              fail("next page should retry core once more: " + JSON.stringify(retryScripts()));
            }
            failLoad(second);
            const gaveUpFor = (name) => errors.filter((line) => line.includes("knotis-core.js must load before " + name)).length;
            // Said at once, for every waiting script, not only on a later page.
            if (gaveUpFor("knotis-wikilinks.js") !== 1 || gaveUpFor("knotis-graph.js") !== 1) {
              fail("the last failed retry should report at once: " + JSON.stringify(errors));
            }
            swapPage("<p>[[Gamma]]</p>");
            swapPage("<p>[[Delta]]</p>");
            if (retryScripts().length !== 2) fail("core retried more than twice: " + retryScripts());
            if (gaveUpFor("knotis-wikilinks.js") !== 1) fail("give-up error repeated: " + JSON.stringify(errors));
            console.log("ok");
            process.exit(0);
            """
        )

    def test_core_reloads_a_failed_knotis_script(self) -> None:
        self._run(
            """
            win.document$.next(doc);
            runAsset("knotis-core.js", ASSETS + "knotis-core.js?v=core1");
            const original = ASSETS + "knotis-wikilinks.js?v=wiki1";
            const first = original + "&knotis-retry=1";
            const second = original + "&knotis-retry=2";
            failLoad(original);
            if (JSON.stringify(retryScripts()) !== JSON.stringify([first])) {
              fail("failed wikilinks script should load again at once: " + JSON.stringify(retryScripts()));
            }
            const retried = doc.querySelector(`script[src="${first}"]`);
            if (retried.async !== false) fail("retried scripts must keep their order (async=false)");

            failLoad(first);
            if (retryScripts().length !== 1) fail("a failed retry should wait for the next page");
            swapPage("<p>[[Beta]]</p>");
            if (JSON.stringify(retryScripts()) !== JSON.stringify([first, second])) {
              fail("next page should retry the script once more: " + JSON.stringify(retryScripts()));
            }
            failLoad(second);
            if (!errors.some((line) => line.includes("knotis-wikilinks.js") && line.includes("could not be loaded"))) {
              fail("giving up should be logged at once: " + JSON.stringify(errors));
            }
            swapPage("<p>[[Gamma]]</p>");
            if (retryScripts().length !== 2) fail("script retried more than twice: " + retryScripts());

            // Only Knotis's own scripts are retried; site scripts and other elements are left alone.
            const siteScript = doc.createElement("script");
            siteScript.src = "https://example.test/javascripts/glossary.js";
            doc.body.appendChild(siteScript);
            siteScript.dispatchEvent(new win.Event("error"));
            const image = doc.createElement("img");
            image.src = ASSETS + "missing.png";
            doc.body.appendChild(image);
            image.dispatchEvent(new win.Event("error"));
            if (retryScripts().length !== 2) fail("retried a non-Knotis resource: " + retryScripts());
            console.log("ok");
            process.exit(0);
            """
        )

    def test_legacy_layout_retries_only_core_folder_scripts(self) -> None:
        # Legacy sites keep Knotis scripts directly in assets/, next to Zensical's assets/javascripts/.
        self._run(
            """
            win.document$.next(doc);
            const LEGACY = "https://example.test/assets/";
            runAsset("knotis-core.js", LEGACY + "knotis-core.js?v=core1");
            for (const src of [LEGACY + "javascripts/bundle.min.js", LEGACY + "knotis-search.js?v=s1"]) {
              const el = doc.createElement("script");
              el.src = src;
              doc.body.appendChild(el);
              el.dispatchEvent(new win.Event("error"));
            }
            const expected = [LEGACY + "knotis-search.js?v=s1&knotis-retry=1"];
            if (JSON.stringify(retryScripts()) !== JSON.stringify(expected)) {
              fail("only the Knotis script in core's folder should be retried: " + JSON.stringify(retryScripts()));
            }
            console.log("ok");
            process.exit(0);
            """
        )


if __name__ == "__main__":
    unittest.main()
