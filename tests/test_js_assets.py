#!/usr/bin/env python3
from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parents[1] / "src" / "knotis" / "assets"
SITE_ROOT = Path(__file__).resolve().parents[2]

KNOTIS_JS_ASSETS = sorted(
    p for p in ASSETS_DIR.glob("knotis-*.js") if ".min." not in p.name
)


def _node() -> str | None:
    return shutil.which("node")


def _jsdom_entry() -> Path | None:
    for root in (SITE_ROOT, *SITE_ROOT.parents):
        candidate = root / "node_modules" / "jsdom" / "lib" / "api.js"
        if candidate.exists():
            return candidate
    return None


PREVIEW_FIT_CHECK = """
        function checkCompactPreview(modal) {
          const positions = el => [...el.querySelectorAll(".graph-node")].map(n => n.__data__);
          const small = positions(preview), large = positions(modal);
          const span = (nodes, axis) => {
            const [min, max] = win.d3.extent(nodes, n => n[axis]);
            return max - min;
          };
          const extent = nodes => Math.max(span(nodes, "x") / preview.clientWidth,
            span(nodes, "y") / preview.clientHeight);
          assert.ok(extent(small) < extent(large) * 0.95, "preview should shorten spacing relative to node size");
          for (const axis of ["x", "y"]) {
            for (const [i, a] of large.entries()) {
              for (const [j, b] of large.entries()) {
                if (a[axis] <= b[axis]) assert.ok(small[i][axis] <= small[j][axis], "keep node order");
              }
            }
          }
          for (const link of preview.querySelectorAll(".graph-link")) {
            const { source, target } = link.__data__;
            assert.equal(link.getAttribute("d"), `M${source.x},${source.y} L${target.x},${target.y}`);
          }
        }
        const zoom = win.d3.zoomTransform(preview.querySelector("svg"));
        const boxes = [...preview.querySelectorAll(".graph-node")]
          .filter(n => n.style.visibility !== "hidden")
          .map(n => {
            const box = n.getBBox();
            const x = n.__data__.x + box.x, y = n.__data__.y + box.y;
            return [zoom.applyX(x), zoom.applyY(y), zoom.applyX(x + box.width), zoom.applyY(y + box.height)];
          });
        const margins = [
          Math.min(...boxes.map(b => b[0])),
          Math.min(...boxes.map(b => b[1])),
          preview.clientWidth - Math.max(...boxes.map(b => b[2])),
          preview.clientHeight - Math.max(...boxes.map(b => b[3])),
        ];
        assert.ok(Math.min(...margins) >= 0, "preview must fit every visible node and label");
        assert.ok(Math.min(...margins) <= 0.51 + 1.5 * zoom.k, "preview should fill the limiting axis: " + margins);
        """


class JsAssetTests(unittest.TestCase):
    def test_all_knotis_js_assets_parse(self) -> None:
        node = _node()
        if node is None:
            self.skipTest("node is unavailable")
        self.assertTrue(KNOTIS_JS_ASSETS, "no knotis JS assets found")
        for asset in KNOTIS_JS_ASSETS:
            with self.subTest(asset=asset.name):
                result = subprocess.run(
                    [node, "--check", str(asset)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_core_exports_and_wikilinks_guard(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = f"""
        import {{ JSDOM }} from {str(jsdom)!r};
        import {{ readFileSync }} from "node:fs";

        const dom = new JSDOM("<!DOCTYPE html><html><body></body></html>", {{
          runScripts: "outside-only",
          url: "https://example.test/",
        }});
        const core = readFileSync({str(ASSETS_DIR / "knotis-core.js")!r}, "utf8");
        dom.window.eval(core);
        const api = dom.window.KnotisCore;
        if (!api) {{ console.error("KnotisCore missing"); process.exit(1); }}
        for (const name of ["isPlainObject", "deepClone", "deepMerge", "fetchJsonNoStore", "escapeHtml", "renderKeyChordHtml", "initMocNavPersistence", "initGeneratedAccessibility"]) {{
          if (typeof api[name] !== "function") {{ console.error("missing export: " + name); process.exit(1); }}
        }}
        const merged = api.deepMerge({{ a: {{ b: 1 }} }}, {{ a: {{ c: 2 }} }});
        if (merged.a.b !== 1 || merged.a.c !== 2) {{ console.error("deepMerge broken"); process.exit(1); }}
        if (api.escapeHtml("<a href='x'>&") !== "&lt;a href=&#39;x&#39;&gt;&amp;") {{
          console.error("escapeHtml broken: " + api.escapeHtml("<a href='x'>&"));
          process.exit(1);
        }}
        if (!api.renderKeyChordHtml("ctrl+k").includes("<kbd")) {{ console.error("renderKeyChordHtml broken"); process.exit(1); }}
        if (api.renderKeyChordHtml("") !== "") {{ console.error("empty chord fallback broken"); process.exit(1); }}
        console.log("ok");
        """
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_core_persists_moc_nav_toggle_state(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = f"""
        import {{ JSDOM }} from {str(jsdom)!r};
        import {{ readFileSync }} from "node:fs";

        const html = `
          <!DOCTYPE html><html><body>
            <li class="md-nav__item">
              <input class="md-nav__toggle md-toggle" type="checkbox" data-knotis-moc-nav-key="resources/how-to-use-this-site/">
              <nav class="md-nav"></nav>
            </li>
          </body></html>
        `;
        const dom = new JSDOM(html, {{
          runScripts: "outside-only",
          url: "https://example.test/",
        }});
        const core = readFileSync({str(ASSETS_DIR / "knotis-core.js")!r}, "utf8");
        dom.window.eval(core);
        const api = dom.window.KnotisCore;
        const input = dom.window.document.querySelector("input");
        const nav = dom.window.document.querySelector("nav");

        api.initMocNavPersistence(dom.window.document);
        input.checked = true;
        input.dispatchEvent(new dom.window.Event("change"));
        if (dom.window.localStorage.getItem("knotis:moc-nav:resources/how-to-use-this-site/") !== "expanded") {{
          console.error("expanded state was not stored");
          process.exit(1);
        }}

        input.checked = false;
        api.initMocNavPersistence(dom.window.document);
        if (!input.checked || nav.getAttribute("aria-expanded") !== "true") {{
          console.error("stored expanded state was not restored");
          process.exit(1);
        }}

        input.checked = false;
        input.dispatchEvent(new dom.window.Event("change"));
        if (dom.window.localStorage.getItem("knotis:moc-nav:resources/how-to-use-this-site/") !== "collapsed") {{
          console.error("collapsed state was not stored");
          process.exit(1);
        }}
        console.log("ok");
        """
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_consumers_guard_against_missing_core(self) -> None:
        for name in ("knotis-wikilinks.js", "knotis-graph.js", "knotis-search.js"):
            text = (ASSETS_DIR / name).read_text(encoding="utf-8")
            self.assertIn("window.KnotisCore", text, name)
            self.assertIn("knotis-core.js must load before", text, name)

    def test_accessibility_interaction_guards_are_present(self) -> None:
        search = (ASSETS_DIR / "knotis-search.js").read_text(encoding="utf-8")
        graph = (ASSETS_DIR / "knotis-graph.js").read_text(encoding="utf-8")
        wikilinks = (ASSETS_DIR / "knotis-wikilinks.js").read_text(encoding="utf-8")
        slides = (ASSETS_DIR / "knotis-slides.js").read_text(encoding="utf-8")
        theme = (ASSETS_DIR / "knotis-theme.css").read_text(encoding="utf-8")

        graph_css = (ASSETS_DIR / "knotis-graph.css").read_text(encoding="utf-8")
        self.assertIn('<a class="md-search-result__more-link"', search)
        self.assertIn("let searchOpener = null", search)
        self.assertIn("if (opener?.isConnected && !opener.hidden) opener.focus();", search)
        self.assertIn("const opener = document.activeElement", graph)
        self.assertIn("if (e.key !== \"Tab\") return;", graph)
        self.assertIn('control.className = "graph-text-control"', graph)
        self.assertIn('control.setAttribute("aria-label", "Open accessible graph view")', graph)
        self.assertNotIn('label.textContent =', graph)
        self.assertIn('graph-text-control__icon', graph)
        self.assertIn('buttonRow.appendChild(createGraphTextControl(graphData, mode))', graph)
        self.assertIn('showButtons: true', graph)
        self.assertLess(
            graph.index('zoomInBtn.className = "graph-control-btn graph-control-btn--zoom-in"'),
            graph.index('zoomOutBtn.className = "graph-control-btn graph-control-btn--zoom-out"'),
        )
        self.assertLess(
            graph.index('zoomOutBtn.className = "graph-control-btn graph-control-btn--zoom-out"'),
            graph.index('if (graphData) buttonRow.appendChild(createGraphTextControl(graphData, mode))'),
        )
        self.assertIn('renderGraph(container, cloneGraph(prepared), "full", null, { preview: true, disableHover: true });', graph)
        self.assertIn('renderGraph(container, cloneGraph(prepared), "concept", null, { preview: true, disableHover: true });', graph)
        self.assertIn('overlay.id = "graph-text-modal"', graph)
        self.assertIn("function graphNodeHref(node)", graph)
        self.assertIn("function getGraphSourceForNode(graphData, mode, node", graph)
        self.assertIn("function dispatchGraphEdgePane(edge, graphData, mode", graph)
        self.assertIn('className = "graph-text-modal__node-action"', graph)
        self.assertIn('new CustomEvent("wikilink:open-pane"', graph)
        self.assertIn('new CustomEvent("wikilink:open-edge-pane"', graph)
        self.assertIn("Open ${relationLabel} relationship between ${source.label} and ${target.label}", graph)
        self.assertIn("function graphTextDataForVisibleGraph(graphData, mode)", graph)
        self.assertIn("const { nodes, edges } = graphTextDataForVisibleGraph(graphData, mode);", graph)
        self.assertIn("graphData?._defaultVisibleNodeIds", graph)
        self.assertIn("graphData?._defaultVisibleEdgeKeys", graph)
        self.assertIn("GRAPH_TEXT_PAGE_SIZE = 50", graph)
        self.assertIn('overlay.setAttribute("aria-modal", "true")', graph)
        self.assertIn('table.className = "graph-text-modal__table"', graph)
        self.assertNotIn('caption.textContent = `${title} in this graph`', graph)
        self.assertIn('closeButton.className = "graph-modal__close"', graph)
        self.assertIn('closeButton.innerHTML = "&times;"', graph)
        self.assertIn('closeButton.setAttribute("aria-label", "Close accessible graph view")', graph)
        self.assertIn('pager.setAttribute("aria-label", `${title} pages`)', graph)
        self.assertIn("Showing ${title.toLocaleLowerCase()}", graph)
        self.assertIn(".graph-text-control", graph_css)
        self.assertIn(".graph-text-modal__node-action", graph_css)
        self.assertNotIn(".graph-a11y-trigger", graph_css)
        self.assertIn("const opener = document.activeElement", wikilinks)
        self.assertIn("if (e.key !== \"Tab\") return;", wikilinks)
        self.assertIn("let paneOpener = null", wikilinks)
        self.assertIn("function rememberPaneOpener(opts = {})", wikilinks)
        self.assertIn("if (focusNeedsRestoration && opener?.isConnected && !opener.hidden)", wikilinks)
        self.assertIn("let slidesOpener = null", slides)
        self.assertIn("if (opener?.isConnected && !opener.hidden) opener.focus();", slides)
        self.assertIn('if (event.key === "Tab")', slides)
        self.assertIn('"button, a[href], input, select, textarea, [tabindex]:not([tabindex=\'-1\'])"', slides)
        self.assertIn("if (!focusable.includes(document.activeElement))", slides)
        self.assertIn("@media (prefers-reduced-motion: reduce)", theme)

    def test_generated_inline_controls_use_native_buttons(self) -> None:
        wikilinks = (ASSETS_DIR / "knotis-wikilinks.js").read_text(encoding="utf-8")
        glossary = (ASSETS_DIR.parent / "builder" / "generate_glossary.py").read_text(encoding="utf-8")
        self.assertIn('document.createElement("button")', wikilinks)
        self.assertIn('<button type="button" class="wikilink', wikilinks)
        self.assertIn('<button type="button" class="content-tag', wikilinks)
        self.assertIn('<button type="button" class="wikilink"', glossary)
        self.assertNotIn('role="button" tabindex="0"', glossary)

    def test_site_graph_links_use_graph_meta_page_url(self) -> None:
        for name in ("knotis-wikilinks.js", "knotis-graph.js"):
            text = (ASSETS_DIR / name).read_text(encoding="utf-8")
            self.assertIn("site_graph?.page_url", text, name)
            self.assertIn('return pageUrl || "graph/"', text, name)

    def test_search_and_pane_mermaid_use_page_palette(self) -> None:
        css = (ASSETS_DIR / "knotis-pane.css").read_text(encoding="utf-8")
        for token in (
            ".wikilink-pane",
            ".knotis-search",
            ".knotis-search-diagram__surface",
            "--md-mermaid-node-bg-color",
            "--md-mermaid-node-fg-color",
            "--md-mermaid-label-bg-color",
            "--md-mermaid-label-fg-color",
            "--md-mermaid-edge-color",
        ):
            self.assertIn(token, css)

        search_js = (ASSETS_DIR / "knotis-search.js").read_text(encoding="utf-8")
        self.assertIn("window.KnotisMermaid?.configure?.()", search_js)
        self.assertNotIn("const themedSource", search_js)

    def test_search_phrase_prefix_matches_plain_titles(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = f"""
        import {{ JSDOM }} from {str(jsdom)!r};
        import {{ readFileSync }} from "node:fs";

        const dom = new JSDOM("<!DOCTYPE html><html><body></body></html>", {{
          runScripts: "outside-only",
          url: "https://example.test/assets/knotis-search.js",
        }});
        dom.window.__KNOTIS_SEARCH_TEST__ = true;
        dom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-core.js")!r}, "utf8"));
        dom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-search.js")!r}, "utf8"));
        const search = dom.window.__KnotisSearchTest;
        if (!search) {{ console.error("search test hook missing"); process.exit(1); }}

        const index = search.prepareIndex({{
          docs: [
            {{
              kind: "section",
              id: "section:juniper-interface",
              title: "Juniper interface",
              text: "",
              concepts: ["Juniper interface"],
              concept_keys: ["juniper interface"],
              location: "modules/01.-getting-started/#juniper-interface",
              page_url: "modules/01.-getting-started/",
              page_title: "01. Getting started",
              page_order: 1,
              section_order: 1,
            }},
            {{
              kind: "section",
              id: "section:input-variable",
              title: "Input variable",
              text: "The input variable explains the result variable.",
              concepts: ["Input variable"],
              concept_keys: ["input variable"],
              location: "modules/06.-group-comparison/#input-variable",
              page_url: "modules/06.-group-comparison/",
              page_title: "06. Group comparison",
              page_order: 6,
              section_order: 1,
            }},
            {{
              kind: "page",
              id: "page:03",
              title: "03. Summary methods",
              text: "",
              location: "modules/03.-summary-methods/",
              page_url: "modules/03.-summary-methods/",
              page_title: "03. Summary methods",
              page_order: 3,
              section_order: 0,
            }},
            {{
              kind: "section",
              id: "section:summary-code",
              title: "Summary table #code",
              text: "Working snippet",
              concepts: ["Summary table"],
              concept_keys: ["summary table"],
              content_tags: ["#code"],
              render_context: ["1. **[[Summary table]] #code**", "- Working snippet"],
              location: "modules/03.-summary-methods/#summary-table-code",
              page_url: "modules/03.-summary-methods/",
              page_title: "03. Summary methods",
              page_order: 3,
              section_order: 10,
            }},
            {{
              kind: "section",
              id: "section:summary-output-tagged",
              title: "Summary result #output",
              text: "A summary output table.",
              content_tags: ["#output"],
              render_context: ["1. **Summary result #output**", "- A summary output table."],
              section_lines_raw: ["1. **Summary result #output**", "- A summary output table."],
              location: "modules/tagged-output/#summary-result-output",
              page_url: "modules/tagged-output/",
              page_title: "Tagged output",
              page_order: 21,
              section_order: 1,
            }},
            {{
              kind: "section",
              id: "section:summary-output-plain",
              title: "Plain summary discussion",
              text: "The summary output word appears here as ordinary prose.",
              location: "modules/plain-output/#summary-discussion",
              page_url: "modules/plain-output/",
              page_title: "Plain output prose",
              page_order: 22,
              section_order: 1,
            }},
            {{
              kind: "section",
              id: "section:summary-code-plain",
              title: "Plain summary code discussion",
              text: "The code word appears here without a content tag.",
              location: "modules/plain-code/#summary-code-discussion",
              page_url: "modules/plain-code/",
              page_title: "Plain code prose",
              page_order: 23,
              section_order: 1,
            }},
            {{
              kind: "section",
              id: "section:random-sampling",
              title: "Random sampling",
              text: "",
              location: "modules/08.-sampling-methods/#random-sampling",
              page_url: "modules/08.-sampling-methods/",
              page_title: "08. Sampling methods",
              page_order: 8,
              section_order: 1,
            }},
            {{
              kind: "page",
              id: "page:features-video-controls-feature",
              title: "Video Controls Feature",
              text: "",
              location: "features/video-controls-feature/",
              page_url: "features/video-controls-feature/",
              page_title: "Video Controls Feature",
              page_order: 17,
              section_order: 0,
            }},
            {{
              kind: "section",
              id: "section:features-video-controls-feature-feature-video-controls",
              title: "Feature: Video controls",
              text: "- Video controls turn lesson GIFs and MP4s into classroom-friendly media players. - Students can pause and replay.",
              concepts: ["Video controls"],
              concept_keys: ["video controls"],
              context: [
                "- Video controls turn lesson GIFs and MP4s into classroom-friendly media players.",
                "    - Students can pause and replay.",
              ],
              render_context: [
                "# Feature: Video controls",
                "- [[Video controls]] turn lesson GIFs and MP4s into classroom-friendly media players.",
                "    - Students can pause and replay.",
              ],
              section_lines_raw: [
                "# Feature: Video controls",
                "- [[Video controls]] turn lesson GIFs and MP4s into classroom-friendly media players.",
                "    - Students can pause and replay.",
              ],
              section_kw_offset: 1,
              breadcrumb: ["Feature: Video controls"],
              location: "features/video-controls-feature/#feature-video-controls",
              page_url: "features/video-controls-feature/",
              page_title: "Video Controls Feature",
              page_order: 17,
              section_order: 1,
            }},
            {{
              kind: "mention",
              id: "mention:features-video-controls-feature-wikilink-video-controls-0",
              title: "Video controls",
              text: "Feature: Video controls - Video controls turn lesson GIFs and MP4s into classroom-friendly media players. - Students can pause and replay.",
              concepts: ["Video controls"],
              concept_keys: ["video controls", "video controls"],
              context: [
                "# Feature: Video controls",
                "- Video controls turn lesson GIFs and MP4s into classroom-friendly media players.",
                "    - Students can pause and replay.",
              ],
              render_context: [
                "# Feature: Video controls",
                "- [[Video controls]] turn lesson GIFs and MP4s into classroom-friendly media players.",
                "    - Students can pause and replay.",
              ],
              section_lines_raw: [
                "# Feature: Video controls",
                "- [[Video controls]] turn lesson GIFs and MP4s into classroom-friendly media players.",
                "    - Students can pause and replay.",
              ],
              section_kw_offset: 1,
              breadcrumb: [],
              location: "features/video-controls-feature/#wikilink-video-controls-0",
              page_url: "features/video-controls-feature/",
              page_title: "Video Controls Feature",
              page_order: 17,
              section_order: 0,
              primary_concept: "Video controls",
            }},
            {{
              kind: "section",
              id: "section:concept-juniper",
              title: "Juniper",
              search_title: "",
              text: "Juniper is the IDE students use.",
              search_text: "Juniper is the IDE students use.",
              concepts: ["Juniper"],
              concept_keys: ["juniper"],
              location: "module-01/#juniper",
              page_url: "module-01/",
              page_title: "01. Getting started",
              page_order: 1,
              section_order: 1,
            }},
            {{
              kind: "reference_occurrence",
              id: "reference-occurrence:juniper-console-0",
              title: "Juniper console",
              search_title: "",
              text: "Reference definition one for the console.",
              search_text: "Reference definition one for the console.",
              references: ["Juniper console"],
              reference_keys: ["juniper console"],
              location: "module-01/#wikilink-juniper-console-0",
              page_url: "module-01/",
              page_title: "01. Getting started",
              page_order: 1,
              section_order: 2,
            }},
            {{
              kind: "reference_occurrence",
              id: "reference-occurrence:juniper-console-1",
              title: "Juniper console",
              search_title: "",
              text: "Reference definition two for immediate output.",
              search_text: "Reference definition two for immediate output.",
              references: ["Juniper console"],
              reference_keys: ["juniper console"],
              location: "module-01/#wikilink-juniper-console-1",
              page_url: "module-01/",
              page_title: "01. Getting started",
              page_order: 1,
              section_order: 3,
            }},
            {{
              kind: "page",
              id: "page:module-02",
              title: "02. Working with data",
              search_title: "",
              text: "",
              search_text: "",
              location: "module-02/",
              page_url: "module-02/",
              page_title: "02. Working with data",
              page_order: 2,
              section_order: 0,
            }},
            {{
              kind: "section",
              id: "section:module-02-learning-outcomes",
              title: "Learning outcomes",
              search_title: "Learning outcomes",
              text: "Define the key terminologies of data, including variable name.",
              search_text: "Define the key terminologies of data, including variable name.",
              section_lines_raw: [
                "# Learning outcomes",
                "1. Define the key terminologies of data, including variable name.",
              ],
              section_kw_offset: 1,
              content_line: 5,
              breadcrumb: ["Module items", "Learning outcomes"],
              location: "module-02/#learning-outcomes",
              page_url: "module-02/",
              page_title: "02. Working with data",
              page_order: 2,
              section_order: 1,
            }},
            {{
              kind: "section",
              id: "section:module-02-pasting-variable-names",
              title: "Pasting variable names",
              search_title: "Pasting variable names",
              text: "Pasting variable names avoids typing mistakes.",
              search_text: "Pasting variable names avoids typing mistakes.",
              section_lines_raw: [
                "# Pasting variable names",
                "Pasting variable names avoids typing mistakes.",
              ],
              section_kw_offset: 1,
              content_line: 80,
              breadcrumb: ["Using Script files", "Pasting variable names"],
              location: "module-02/#pasting-variable-names",
              page_url: "module-02/",
              page_title: "02. Working with data",
              page_order: 2,
              section_order: 8,
            }},
            ...[
              ["value", "Value", 3],
              ["value-label", "Value label", 4],
              ["variable-name", "Variable name", 1],
              ["variable-label", "Variable label", 2],
            ].map(([slug, title, offset], occurrence) => ({{
              kind: "reference_occurrence",
              id: `reference-occurrence:${{slug}}-0`,
              title,
              search_title: "",
              text: "Shared terminology context.",
              // Deliberately reproduce the old bad payload. Reference records must
              // still match only their own reference_keys in the browser.
              search_text: "Variable name Variable label Value Value label",
              references: [title],
              reference_keys: [title.toLowerCase()],
              section_lines_raw: [
                "# Data terminology",
                "- **[[Variable name|ref]]:** Unique words assigned to each question.",
                "- **[[Variable label|ref]]:** Explains what the question is about.",
                "- **[[Value|ref]]:** Numbers representing specific responses.",
                "- **[[Value label|ref]]:** What those values mean.",
              ],
              section_kw_offset: offset,
              breadcrumb: ["Terminologies", "Data terminology"],
              location: `module-02/#wikilink-${{slug}}-0`,
              page_url: "module-02/",
              page_title: "02. Working with data",
              page_order: 2,
              section_order: occurrence + 1,
            }})),
            {{
              kind: "section",
              id: "section:ordinary-juniper-console",
              title: "Ordinary Juniper console wikilink",
              search_title: "Ordinary wikilink",
              text: "Paste code into Juniper console.",
              search_text: "Paste code into .",
              concepts: [],
              concept_keys: [],
              location: "ordinary-console/#ordinary-juniper-console-wikilink",
              page_url: "ordinary-console/",
              page_title: "Ordinary Console",
              page_order: 29,
              section_order: 1,
            }},
            {{
              kind: "section",
              id: "section:plain-juniper",
              title: "Plain Juniper text",
              text: "This sentence mentions Juniper without a wikilink.",
              location: "plain-juniper/#plain-juniper-text",
              page_url: "plain-juniper/",
              page_title: "Plain Juniper",
              page_order: 32,
              section_order: 1,
            }},
            {{
              kind: "section",
              id: "section:plain-juniper-console",
              title: "Plain Juniper console text",
              text: "This sentence mentions Juniper console without a wikilink.",
              location: "plain-console/#plain-juniper-console-text",
              page_url: "plain-console/",
              page_title: "Plain Console",
              page_order: 33,
              section_order: 1,
            }},
            {{
              kind: "section",
              id: "section:grouped-primary",
              title: "Grouped variables",
              text: "Grouped variables take on values that are labels.",
              search_text: "Grouped variables take on values that are labels.",
              concepts: ["Grouped variables"],
              concept_keys: ["grouped variables"],
              location: "grouped/#grouped-variables",
              page_url: "grouped/",
              page_title: "03. Summary methods",
              page_order: 3,
              section_order: 1,
            }},
            {{
              kind: "section",
              id: "section:grouped-secondary",
              title: "Grouped examples",
              text: "Another grouped example appears later on the page.",
              search_text: "Another grouped example appears later on the page.",
              concepts: ["Grouped examples"],
              concept_keys: ["grouped examples"],
              location: "grouped/#grouped-examples",
              page_url: "grouped/",
              page_title: "03. Summary methods",
              page_order: 3,
              section_order: 2,
            }},
          ],
        }});

        function titles(query) {{
          return search.searchIndex(query, index, new Set())
            .flatMap((group) => group.docs.map((item) => item.doc.title));
        }}
        function assertHas(query, title) {{
          const matches = titles(query);
          if (!matches.includes(title)) {{
            console.error(`${{query}} did not include ${{title}}: ${{matches.join(" | ")}}`);
            process.exit(1);
          }}
        }}
        function assertMissing(query, title) {{
          const matches = titles(query);
          if (matches.includes(title)) {{
            console.error(`${{query}} unexpectedly included ${{title}}`);
            process.exit(1);
          }}
        }}

        for (const query of ["summary me", "summary met", "summary meth", "summary metho", "summary methods"]) {{
          assertHas(query, "03. Summary methods");
        }}
        assertMissing("summary x", "03. Summary methods");
        assertHas("summary table code", "Summary table #code");
        assertHas("output", "Summary result #output");
        assertHas("output", "Plain summary discussion");
        assertHas("#output", "Summary result #output");
        assertMissing("#output", "Plain summary discussion");
        assertHas("summary #output", "Summary result #output");
        assertMissing("summary #output", "Plain summary discussion");
        assertHas("#code", "Summary table #code");
        assertMissing("#code", "Plain summary code discussion");
        assertHas("random samp", "Random sampling");
        assertHas("inp", "Input variable");
        assertMissing("fac", "Juniper interface");

        const videoGroups = search.searchIndex("video controls", index, new Set());
        const videoGroup = videoGroups.find((group) => group.id === "features/video-controls-feature/");
        if (!videoGroup) {{
          console.error("video controls feature result group missing");
          process.exit(1);
        }}
        const videoDocIds = videoGroup.docs.map((item) => item.doc.id);
        if (!videoDocIds.includes("section:features-video-controls-feature-feature-video-controls") ||
            !videoDocIds.includes("mention:features-video-controls-feature-wikilink-video-controls-0")) {{
          console.error("estimation setup did not include both section and mention hits: " + videoDocIds.join(" | "));
          process.exit(1);
        }}
        const renderedVideoGroup = search.renderGroup(videoGroup, "video controls", index, null, null);
        if (renderedVideoGroup.includes("more on this page")) {{
          console.error("duplicate section/mention snippet rendered as an extra search card: " + renderedVideoGroup);
          process.exit(1);
        }}

        const groupedGroup = search.searchIndex("grouped", index, new Set())
          .find((group) => group.id === "grouped/");
        const renderedGrouped = search.renderGroup(groupedGroup, "grouped", index, null, null);
        if (!renderedGrouped.includes("1 more on this page")) {{
          console.error("normal same-page matches must retain more on this page: " + renderedGrouped);
          process.exit(1);
        }}

        const previousSectionRender = dom.window.KnotisSectionRender;
        dom.window.KnotisSectionRender = {{
          resolveInitialWindow(lines) {{ return {{ displayStart: 0, end: lines.length }}; }},
          renderInitialWindow(lines) {{ return `<p>${{lines[0] || ""}}</p>`; }},
          wrapMarkdownSurface(body) {{ return body; }},
        }};
        for (const [query, expectedTitle] of [["value", "Value"], ["variable name", "Variable name"]]) {{
          const terminologyGroup = search.searchIndex(query, index, new Set())
            .find((group) => group.id === "module-02/");
          const matchedReferences = terminologyGroup?.docs
            .filter((item) => item.doc.kind === "reference_occurrence") || [];
          if (matchedReferences.length !== 1 || matchedReferences[0].doc.title !== expectedTitle) {{
            console.error(`${{query}} must select only its exact reference: ${{matchedReferences.map((item) => item.doc.title).join(" | ")}}`);
            process.exit(1);
          }}
          const renderedTerminology = search.renderGroup(terminologyGroup, query, index, null, null);
          if (query === "value") {{
            if (renderedTerminology.includes("md-search-result__more-link") || renderedTerminology.includes("more on this page")) {{
              console.error(`${{query}} rendered duplicate terminology cards: ${{renderedTerminology}}`);
              process.exit(1);
            }}
          }} else {{
            if (!renderedTerminology.includes("2 more on this page")) {{
              console.error("variable name should retain both distinct same-page matches: " + renderedTerminology);
              process.exit(1);
            }}
            const learningAt = renderedTerminology.indexOf("Learning outcomes");
            const pastingAt = renderedTerminology.indexOf("Pasting variable names");
            if (!(learningAt >= 0 && learningAt < pastingAt)) {{
              console.error("more-on-this-page cards must follow page appearance order: " + renderedTerminology);
              process.exit(1);
            }}
          }}
        }}

        const variablePrefixGroup = search.searchIndex("vari", index, new Set())
          .find((group) => group.id === "module-02/");
        const variablePrefixRefs = variablePrefixGroup.docs
          .filter((item) => item.doc.kind === "reference_occurrence");
        if (variablePrefixRefs.length !== 2) {{
          console.error("vari fixture should match both structured variable references");
          process.exit(1);
        }}
        const renderedVariablePrefix = search.renderGroup(variablePrefixGroup, "vari", index, null, null);
        dom.window.KnotisSectionRender = previousSectionRender;
        if (renderedVariablePrefix.split("<p># Data terminology</p>").length !== 2) {{
          console.error("identical reference windows must render once: " + renderedVariablePrefix);
          process.exit(1);
        }}
        if (!renderedVariablePrefix.includes("2 more on this page")) {{
          console.error("distinct non-reference matches must remain expandable: " + renderedVariablePrefix);
          process.exit(1);
        }}

        for (const prefix of ["ju", "jun", "juni"]) {{
          const groupIds = search.searchIndex(prefix, index, new Set()).map((group) => group.id);
          if (groupIds[0] !== "module-01/") {{
            console.error(`${{prefix}} should rank Module 01 first: ${{groupIds.join(" | ")}}`);
            process.exit(1);
          }}
          const group = search.searchIndex(prefix, index, new Set())[0];
          const rendered = search.renderGroup(group, prefix, index, null, null);
          const juniperAt = rendered.indexOf("knotis-target-text=Juniper&amp;");
          const firstRefAt = rendered.indexOf("Reference definition one for the console");
          const secondRefAt = rendered.indexOf("Reference definition two for immediate output");
          const detailsAt = rendered.indexOf('<details class="md-search-result__more">');
          if (!(juniperAt >= 0 && juniperAt < firstRefAt && firstRefAt < secondRefAt)) {{
            console.error(`${{prefix}} should show Juniper first and both refs next: ${{rendered}}`);
            process.exit(1);
          }}
          if (detailsAt >= 0 && (firstRefAt > detailsAt || secondRefAt > detailsAt)) {{
            console.error(`${{prefix}} refs must be visible outside more-on-this-page: ${{rendered}}`);
            process.exit(1);
          }}
        }}

        const juniGroupIds = search.searchIndex("juni", index, new Set()).map((group) => group.id);
        const juniperIndex = juniGroupIds.indexOf("module-01/");
        const ordinaryConsoleIndex = juniGroupIds.indexOf("ordinary-console/");
        const plainJuniperIndex = juniGroupIds.indexOf("plain-juniper/");
        const plainConsoleIndex = juniGroupIds.indexOf("plain-console/");
        if ([juniperIndex, plainJuniperIndex, plainConsoleIndex].some((index) => index < 0)) {{
          console.error("juni prefix search missed an expected group: " + juniGroupIds.join(" | "));
          process.exit(1);
        }}
        if (ordinaryConsoleIndex >= 0) {{
          console.error("juni prefix search should suppress longer ordinary wikilinks that shadow the shorter Juniper concept: " + juniGroupIds.join(" | "));
          process.exit(1);
        }}
        if (!(juniperIndex < plainJuniperIndex && plainJuniperIndex < plainConsoleIndex)) {{
          console.error("juni prefix search order should be Module 01 refs, then plain text: " + juniGroupIds.join(" | "));
          process.exit(1);
        }}

        const consoleGroups = search.searchIndex("juniper console", index, new Set());
        const consoleGroupIds = consoleGroups.map((group) => group.id);
        const consoleReferenceIndex = consoleGroupIds.indexOf("module-01/");
        const consoleOrdinaryIndex = consoleGroupIds.indexOf("ordinary-console/");
        if (consoleReferenceIndex !== 0 || consoleOrdinaryIndex >= 0) {{
          console.error("exact reference search should show explicit refs and exclude ordinary wikilinks: " + consoleGroupIds.join(" | "));
          process.exit(1);
        }}
        const renderedReferenceGroup = search.renderGroup(consoleGroups[0], "juniper console", index, null, null);
        for (const text of ["Reference definition one for the console", "Reference definition two for immediate output"]) {{
          if (renderedReferenceGroup.split(text).length !== 2) {{
            console.error("each explicit ref must render exactly once: " + renderedReferenceGroup);
            process.exit(1);
          }}
        }}
        const exactDetailsAt = renderedReferenceGroup.indexOf('<details class="md-search-result__more">');
        const secondRefAt = renderedReferenceGroup.indexOf("Reference definition two for immediate output");
        if (exactDetailsAt >= 0 && secondRefAt > exactDetailsAt) {{
          console.error("explicit refs must not move into more on this page: " + renderedReferenceGroup);
          process.exit(1);
        }}

        if (!search.lineMatchesQuery("Summary methods", ["summary", "me"], "all")) {{
          console.error("lineMatchesQuery missed adjacent prefix phrase");
          process.exit(1);
        }}
        if (search.lineMatchesQuery("Summary values and methods", ["summary", "me"], "all")) {{
          console.error("lineMatchesQuery matched scattered phrase");
          process.exit(1);
        }}
        if (!search.lineMatchesQuery("Input variable", ["inp"], "any")) {{
          console.error("lineMatchesQuery missed single-word prefix");
          process.exit(1);
        }}
        if (search.lineMatchesQuery("Juniper interface", ["fac"], "any")) {{
          console.error("lineMatchesQuery matched inside a word");
          process.exit(1);
        }}
        const logical = search.highlightQueryPhrase("a logical order", "logic");
        if (!logical.includes('<mark class="knotis-search-query-mark">logic</mark>al')) {{
          console.error("plain-text prefix highlight missed logical: " + logical);
          process.exit(1);
        }}
        const biological = search.highlightQueryPhrase("a biological order", "logic");
        if (biological.includes("mark")) {{
          console.error("plain-text highlight matched inside biological: " + biological);
          process.exit(1);
        }}
        const pathHighlight = search.highlightText("logical order", "logic");
        if (!pathHighlight.includes("<mark data-md-highlight>logic</mark>al")) {{
          console.error("breadcrumb prefix highlight missed logical: " + pathHighlight);
          process.exit(1);
        }}

        const orderedIndex = search.prepareIndex({{
          options: {{ order: ["resources", "modules"] }},
          docs: [
            {{ kind: "section", id: "ordered:module", title: "Ordered match", text: "Ordered match", search_text: "Ordered match", location: "modules/lesson/#match", page_url: "modules/lesson/", page_title: "Module", page_order: 1, section_order: 1 }},
            {{ kind: "section", id: "ordered:resource", title: "Ordered match", text: "Ordered match", search_text: "Ordered match", location: "resources/guide/#match", page_url: "resources/guide/", page_title: "Resource", page_order: 20, section_order: 1 }},
            {{ kind: "section", id: "ordered:other", title: "Ordered match", text: "Ordered match", search_text: "Ordered match", location: "other/page/#match", page_url: "other/page/", page_title: "Other", page_order: 0, section_order: 1 }},
          ],
        }});
        const orderedGroups = search.searchIndex("ordered match", orderedIndex, new Set()).map((group) => group.id);
        if (orderedGroups.join("|") !== "resources/guide/|modules/lesson/|other/page/") {{
          console.error("search order prefixes must rank configured groups first in list order: " + orderedGroups.join(" | "));
          process.exit(1);
        }}

        const paneDom = new JSDOM("<!DOCTYPE html><html><body data-knotis-offline-preview='true'></body></html>", {{
          runScripts: "outside-only",
          url: "https://example.test/assets/knotis-wikilinks.js",
        }});
        paneDom.window.fetch = async () => ({{ ok: false, status: 404, json: async () => ({{}}) }});
        paneDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-core.js")!r}, "utf8"));
        paneDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-wikilinks.js")!r}, "utf8"));
        const renderer = paneDom.window.KnotisSectionRender;
        if (!renderer) {{ console.error("section renderer missing"); process.exit(1); }}
        const renderedLogical = renderer.renderLines(["A logical order."], "", {{ searchQuery: "logic" }});
        if (!renderedLogical.includes('<mark class="knotis-search-query-mark">logic</mark>al')) {{
          console.error("shared renderer missed logical prefix: " + renderedLogical);
          process.exit(1);
        }}
        const renderedBiological = renderer.renderLines(["A biological order."], "", {{ searchQuery: "logic" }});
        if (renderedBiological.includes("knotis-search-query-mark")) {{
          console.error("shared renderer matched inside biological: " + renderedBiological);
          process.exit(1);
        }}
        const renderedPlainHeading = renderer.renderLines(["# video"], "", {{ keyword: "video" }});
        if (!renderedPlainHeading.includes('<mark class="knotis-search-query-mark">video</mark>')) {{
          console.error("plain keyword heading should use query mark, got: " + renderedPlainHeading);
          process.exit(1);
        }}
        const renderedWikilinkHeading = renderer.renderLines(["# [[video]]"], "", {{ keyword: "video" }});
        if (!renderedWikilinkHeading.includes("knotis-search-wikilink-match")) {{
          console.error("wikilink heading should keep wikilink match styling: " + renderedWikilinkHeading);
          process.exit(1);
        }}
        const renderedLiteralInlineCode = renderer.renderLines([
          "A `#content-tag` labels a section by content type.",
          "The double-bracket, `[[concept]]` syntax names a concept.",
        ], "", {{ keyword: "concept" }});
        if (!renderedLiteralInlineCode.includes("<code>#content-tag</code>")) {{
          console.error("content tag inside inline code should stay literal: " + renderedLiteralInlineCode);
          process.exit(1);
        }}
        if (!renderedLiteralInlineCode.includes("<code>[[concept]]</code>")) {{
          console.error("wikilink syntax inside inline code should stay literal: " + renderedLiteralInlineCode);
          process.exit(1);
        }}
        if (renderedLiteralInlineCode.includes("content-tag--inline") || renderedLiteralInlineCode.includes("wikilink--inline")) {{
          console.error("inline code should not become pane tokens: " + renderedLiteralInlineCode);
          process.exit(1);
        }}
        const renderedCleanContext = renderer.renderLines([
          "Write your first lesson",
          'title: "Write your first lesson"',
          "icon: lucide/pencil",
          "tags:",
          "- Workflows",
          "This page walks through one short lesson with [[pane]].",
        ], "", {{ keyword: "pane", pageTitle: "Write your first lesson" }});
        if (renderedCleanContext.includes("Write your first lesson") || renderedCleanContext.includes("title:") || renderedCleanContext.includes("Workflows")) {{
          console.error("pane context should suppress duplicate page title and YAML: " + renderedCleanContext);
          process.exit(1);
        }}
        if (!renderedCleanContext.includes("This page walks through one short lesson")) {{
          console.error("pane context cleanup removed body text: " + renderedCleanContext);
          process.exit(1);
        }}
        const renderedHighlightedFence = renderer.renderLines([
          '```r linenums="1" hl_lines="2 1"',
          "first line",
          "second line",
          "```",
        ], "modules/example/");
        if (!renderedHighlightedFence.includes('data-wl-highlight-lines="1,2"')) {{
          console.error("pane code did not retain normalized hl_lines options: " + renderedHighlightedFence);
          process.exit(1);
        }}
        const renderedOutOfRangeFence = renderer.renderLines([
          '```r linenums="1" hl_lines="1 2 3"',
          "only line",
          "```",
        ], "modules/example/");
        if (!renderedOutOfRangeFence.includes('data-wl-highlight-lines="1"')) {{
          console.error("pane code kept highlight lines outside the source range: " + renderedOutOfRangeFence);
          process.exit(1);
        }}
        const numberedCodeHost = paneDom.window.document.createElement("div");
        numberedCodeHost.dataset.pageUrl = "modules/example/";
        const numberedCodeBlock = paneDom.window.document.createElement("div");
        numberedCodeBlock.className = "wl-sec-code-block";
        numberedCodeBlock.dataset.wlCode = "first line\\nsecond line";
        numberedCodeHost.appendChild(numberedCodeBlock);
        paneDom.window.document.body.appendChild(numberedCodeHost);
        paneDom.window.fetch = async () => ({{
          ok: true,
          json: async () => ({{}}),
          text: async () => `<article><div class="language-r highlight"><table class="highlighttable"><tr>
            <td class="linenos"><div class="linenodiv"><pre><span class="normal"><a href="#__codelineno-1-5">5</a></span>\n<span class="normal"><a href="#__codelineno-1-6">6</a></span></pre></div></td>
            <td class="code"><div><pre><span></span><code><span id="__span-1-5"><a id="__codelineno-1-5" name="__codelineno-1-5"></a><span class="hll"><span class="n">first</span> line\n</span></span><span id="__span-1-6"><a id="__codelineno-1-6" name="__codelineno-1-6"></a><span class="hll"><span class="n">second</span> line\n</span></span></code></pre></div></td>
          </tr></table></div><div class="language-r highlight"><table class="highlighttable"><tr>
            <td class="linenos"><div class="linenodiv"><pre><span class="normal"><a href="#__codelineno-2-5">5</a></span>\n<span class="normal"><a href="#__codelineno-2-6">6</a></span></pre></div></td>
            <td class="code"><div><pre><span></span><code><span id="__span-2-5"><a id="__codelineno-2-5" name="__codelineno-2-5"></a><span class="n">first</span> line\n</span><span id="__span-2-6"><a id="__codelineno-2-6" name="__codelineno-2-6"></a><span class="n">second</span> line\n</span></code></pre></div></td>
          </tr></table></div></article>`,
        }});
        await renderer.upgradePaneCodeBlocks(numberedCodeHost);
        const renderedGutter = numberedCodeHost.querySelector("td.linenos");
        const renderedGutterLabels = [...(renderedGutter?.querySelectorAll(".normal") || [])]
          .map((node) => node.textContent.trim())
          .join(" ");
        if (renderedGutterLabels !== "5 6") {{
          console.error("numbered pane code did not preserve the page gutter: " + numberedCodeHost.innerHTML);
          process.exit(1);
        }}
        if ([...renderedGutter.querySelector("pre").childNodes].some((node) => !node.textContent.trim())) {{
          console.error("numbered pane code kept an empty gutter row: " + numberedCodeHost.innerHTML);
          process.exit(1);
        }}
        if ([...numberedCodeHost.querySelector("td.code pre").childNodes]
          .some((node) => node.tagName !== "CODE" && !node.textContent.trim())) {{
          console.error("numbered pane code kept an empty code spacer: " + numberedCodeHost.innerHTML);
          process.exit(1);
        }}
        if (numberedCodeHost.querySelector("[id], [name]")) {{
          console.error("numbered pane code kept page-local ids: " + numberedCodeHost.innerHTML);
          process.exit(1);
        }}
        const renderedCodeText = numberedCodeHost.querySelector("td.code code")?.textContent || "";
        if (!renderedCodeText.includes("first line") || !renderedCodeText.includes("second line")) {{
          console.error("numbered pane code changed source text: " + numberedCodeHost.innerHTML);
          process.exit(1);
        }}
        if (numberedCodeHost.querySelector("td.code .hll")) {{
          console.error("unhighlighted duplicate received highlighted rendered markup: " + numberedCodeHost.innerHTML);
          process.exit(1);
        }}
        const paneCopyNav = numberedCodeBlock.querySelector(":scope > .md-code__nav");
        if (!paneCopyNav?.querySelector(".md-code__button.wl-sec-code__copy")) {{
          console.error("pane copy control must sit outside the horizontal scroll rail: " + numberedCodeHost.innerHTML);
          process.exit(1);
        }}
        const highlightedCodeHost = paneDom.window.document.createElement("div");
        highlightedCodeHost.dataset.pageUrl = "modules/example/";
        const highlightedCodeBlock = paneDom.window.document.createElement("div");
        highlightedCodeBlock.className = "wl-sec-code-block";
        highlightedCodeBlock.dataset.wlCode = "first line\\nsecond line";
        highlightedCodeBlock.dataset.wlHighlightLines = "1,2";
        highlightedCodeHost.appendChild(highlightedCodeBlock);
        paneDom.window.document.body.appendChild(highlightedCodeHost);
        await renderer.upgradePaneCodeBlocks(highlightedCodeHost);
        if (highlightedCodeHost.querySelectorAll("td.code .hll").length !== 2) {{
          console.error("highlighted duplicate did not retain its authored line highlights: " + highlightedCodeHost.innerHTML);
          process.exit(1);
        }}
        const paneOpenDom = new JSDOM(`<!DOCTYPE html><html><body>
          <main class="md-content__inner">
            <span id="pane-test-wikilink" class="wikilink" data-keyword="wikilink" data-occurrence-index="0" data-focus-page-url="features/wikilinks-feature/" role="button" tabindex="0">wikilink</span>
          </main>
        </body></html>`, {{
          pretendToBeVisual: true,
          runScripts: "outside-only",
          url: "https://example.test/features/wikilinks-feature/",
        }});
        paneOpenDom.window.requestAnimationFrame = (callback) => paneOpenDom.window.setTimeout(callback, 0);
        paneOpenDom.window.HTMLElement.prototype.scrollTo = function () {{}};
        const conceptPreviewCalls = [];
        paneOpenDom.window.Knotis = {{
          renderConceptGraphPreview: async (_container, keyword, options = {{}}) => {{
            conceptPreviewCalls.push({{ keyword, options }});
          }},
        }};
        const fakeWikilinks = {{
          wikilink: [{{
            title: "wikilink",
            page_title: "Wikilinks Feature",
            page_url: "features/wikilinks-feature/",
            context: "- A [[wikilink]] is a concept written in double brackets.",
            child_items: [],
            occurrence_index: 0,
            heading_path: ["Wikilinks Feature"],
            parent_chain: ["# Wikilinks Feature"],
            section_lines: [
              "# Wikilinks Feature",
              "## Feature: [[Wikilinks]]",
              "- A [[wikilink]] is a concept written in double brackets.",
            ],
            section_lines_raw: [
              "# Wikilinks Feature",
              "## Feature: [[Wikilinks]]",
              "- A [[wikilink]] is a concept written in double brackets.",
            ],
            section_kw_offset: 2,
            line_idx: 2,
          }}],
        }};
        const fakeReferences = {{
          wikilink: [{{
            title: "wikilink",
            page_title: "Wikilinks Feature",
            page_url: "features/wikilinks-feature/",
            context: "- A [[wikilink|ref]] is a reference definition.",
            child_items: [],
            occurrence_index: 1,
            heading_path: ["Wikilinks Feature"],
            parent_chain: ["# Wikilinks Feature"],
            section_lines: [
              "# Wikilinks Feature",
              "## Feature: [[Wikilinks|ref]]",
              "- A [[wikilink|ref]] is a reference definition.",
            ],
            section_lines_raw: [
              "# Wikilinks Feature",
              "## Feature: [[Wikilinks|ref]]",
              "- A [[wikilink|ref]] is a reference definition.",
            ],
            section_kw_offset: 2,
          }}],
        }};
        paneOpenDom.window.fetch = async (url) => {{
          const href = String(url);
          if (href.includes("wikilinks.json")) return {{ ok: true, json: async () => fakeWikilinks }};
          if (href.includes("references.json")) return {{ ok: true, json: async () => fakeReferences }};
          if (href.includes("nav_order.json")) return {{ ok: true, json: async () => ({{ "features/wikilinks-feature/": 1 }}) }};
          if (href.includes("graph.json")) return {{ ok: true, json: async () => ({{ meta: {{ knotis: {{ pane: {{ context_scope: "all_pages" }} }} }} }}) }};
          if (href.includes("content-tags.json")) return {{ ok: true, json: async () => ({{}}) }};
          return {{ ok: false, status: 404, json: async () => ({{}}) }};
        }};
        paneOpenDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-core.js")!r}, "utf8"));
        paneOpenDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-wikilinks.js")!r}, "utf8"));
        paneOpenDom.window.document.dispatchEvent(new paneOpenDom.window.Event("DOMContentLoaded", {{ bubbles: true }}));
        await new Promise((resolve) => setTimeout(resolve, 20));
        const paneActivator = paneOpenDom.window.document.getElementById("pane-test-wikilink");
        paneActivator.focus();
        paneActivator.click();
        await new Promise((resolve) => setTimeout(resolve, 80));
        const openedPane = paneOpenDom.window.document.getElementById("wikilink-pane");
        if (!openedPane || !openedPane.classList.contains("wikilink-pane--open")) {{
          console.error("fake pane did not open");
          process.exit(1);
        }}
        if (openedPane.dataset.paneType !== "keyword") {{
          console.error("plain wikilink should open keyword pane, not reference pane: " + openedPane.dataset.paneType);
          process.exit(1);
        }}
        if (conceptPreviewCalls.length !== 1 || conceptPreviewCalls[0].keyword !== "wikilink") {{
          console.error("concept preview did not render once: " + JSON.stringify(conceptPreviewCalls));
          process.exit(1);
        }}
        if (conceptPreviewCalls[0].options.focusPageUrl) {{
          console.error("pane card focus must not scope the concept graph: " + JSON.stringify(conceptPreviewCalls[0]));
          process.exit(1);
        }}
        const moduleTitles = [...openedPane.querySelectorAll(".wikilink-module__page")]
          .map((node) => node.textContent.trim())
          .filter((text) => text === "Wikilinks Feature");
        const cardTitles = [...openedPane.querySelectorAll(".wikilink-card__page")]
          .map((node) => node.textContent.trim())
          .filter((text) => text === "Wikilinks Feature");
        if (moduleTitles.length !== 1 || cardTitles.length !== 0) {{
          console.error("page title should appear only as module header, got module=" + moduleTitles.length + " card=" + cardTitles.length + ": " + openedPane.innerHTML);
          process.exit(1);
        }}
        const paneClose = openedPane.querySelector(".wikilink-pane__close");
        paneClose.focus();
        paneClose.click();
        if (paneOpenDom.window.document.activeElement !== paneActivator) {{
          console.error("closing the pane did not restore focus to its opener");
          process.exit(1);
        }}
        paneOpenDom.window.close();
        const contentTagSlice = [
          "2. **[[Flipping values]] #code structure:**",
          "    - **[[Model snippet]]**",
          "        - ```r linenums=\\"1\\"",
          "        survey$new_variable_here <-",
          "        ```",
          "    - **[[Working snippet]]**",
          "        - ```r linenums=\\"1\\"",
          "        survey$ratingreversed <-",
          "        ```",
          "            - **Line 1:** We put the new variable name here.",
          "            - **Line 2:** We put the original variable here.",
        ];
        const renderedContentTag = renderer.wrapMarkdownSurface(renderer.renderLines(contentTagSlice, "modules/04.-reshaping-variables/", {{
          keyword: "#code",
          renderMode: "content_tag",
          sourceLines: contentTagSlice,
          baseLineIndex: 0,
        }}));
        const holder = paneDom.window.document.createElement("div");
        holder.innerHTML = renderedContentTag;
        const outerOl = holder.querySelector("ol");
        if (!outerOl || outerOl.getAttribute("start") !== "2") {{
          console.error("content tag list slice did not preserve start=2: " + renderedContentTag);
          process.exit(1);
        }}
        const olStyle = outerOl.getAttribute("style") || "";
        if (!olStyle.includes("--knotis-ol-start:1") || !olStyle.includes("counter-reset:level1")) {{
          console.error("content tag list slice did not seed custom list counters from start=2: " + renderedContentTag);
          process.exit(1);
        }}
        const topItem = outerOl.children[0];
        if (!topItem || !topItem.textContent.includes("Flipping values") || topItem.classList.contains("knotis-nested-list-shell")) {{
          console.error("content tag list slice rendered a shell instead of the tagged item: " + renderedContentTag);
          process.exit(1);
        }}
        if (!topItem.querySelector(":scope > ul")) {{
          console.error("content tag list slice did not keep child bullets under the tagged item: " + renderedContentTag);
          process.exit(1);
        }}
        const lineItem = [...topItem.querySelectorAll("li")].find((li) => li.textContent.includes("Line 1:"));
        if (!lineItem) {{
          console.error("content tag list slice omitted nested line explanation bullets: " + renderedContentTag);
          process.exit(1);
        }}
        const workingItem = [...topItem.querySelectorAll(":scope > ul > li")].find((li) => li.textContent.includes("Working snippet"));
        const workingCodeItem = workingItem?.querySelector(":scope > ul > li");
        if (!workingCodeItem?.querySelector(":scope > .wl-sec-code-block")) {{
          console.error("content tag list slice did not render the working snippet block as a child bullet: " + renderedContentTag);
          process.exit(1);
        }}
        if (!workingCodeItem.querySelector(":scope > ul > li")) {{
          console.error("content tag list slice did not keep line bullets under the working snippet block: " + renderedContentTag);
          process.exit(1);
        }}
        console.log("ok");
        """
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_admonition_trailing_children_render_outside_in_pane_and_search(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = f"""
        import {{ JSDOM }} from {str(jsdom)!r};
        import {{ readFileSync }} from "node:fs";

        const lines = [
          '    - !!! info "Box title"',
          '        - First box item',
          '            - Second box item',
          '                - Final nested box item',
          '',
          '        - Child after the box',
        ];
        const nestedLines = [
          '- !!! note "Outer box"',
          '    - !!! question "Nested box"',
          '        - First nested item',
          '',
          '        - Second nested item',
        ];

        function assertAdmonitionBoundaries(holder, label) {{
          const child = [...holder.querySelectorAll("li")]
            .find((item) => item.textContent.trim() === "Child after the box");
          const first = [...holder.querySelectorAll("li")]
            .find((item) => item.textContent.trim() === "Final nested box item");
          if (!child || child.closest(".admonition")) {{
            console.error(label + " kept the trailing child inside the admonition: " + holder.innerHTML);
            process.exit(1);
          }}
          if (!first?.closest(".admonition")) {{
            console.error(label + " moved ordinary admonition content outside: " + holder.innerHTML);
            process.exit(1);
          }}
        }}

        function assertNestedAdmonition(holder, label) {{
          const second = [...holder.querySelectorAll("li")]
            .find((item) => item.textContent.trim() === "Second nested item");
          if (!second?.closest(".admonition.question")) {{
            console.error(label + " split nested admonition content: " + holder.innerHTML);
            process.exit(1);
          }}
        }}

        const paneDom = new JSDOM("<!DOCTYPE html><html><body data-knotis-offline-preview='true'></body></html>", {{
          runScripts: "outside-only",
          url: "https://example.test/assets/knotis-wikilinks.js",
        }});
        paneDom.window.fetch = async () => ({{ ok: false, status: 404, json: async () => ({{}}) }});
        paneDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-core.js")!r}, "utf8"));
        paneDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-wikilinks.js")!r}, "utf8"));
        const paneRenderer = paneDom.window.KnotisSectionRender;
        const paneHolder = paneDom.window.document.createElement("div");
        paneHolder.innerHTML = paneRenderer.renderLines(lines, "modules/example/");
        assertAdmonitionBoundaries(paneHolder, "pane");
        paneHolder.innerHTML = paneRenderer.renderLines(nestedLines, "modules/example/");
        assertNestedAdmonition(paneHolder, "pane");
        paneDom.window.close();

        const searchDom = new JSDOM("<!DOCTYPE html><html><body></body></html>", {{
          runScripts: "outside-only",
          url: "https://example.test/assets/knotis-search.js",
        }});
        searchDom.window.__KNOTIS_SEARCH_TEST__ = true;
        searchDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-core.js")!r}, "utf8"));
        searchDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-search.js")!r}, "utf8"));
        const searchRenderer = searchDom.window.__KnotisSearchTest;
        const searchHolder = searchDom.window.document.createElement("div");
        searchHolder.innerHTML = searchRenderer.renderSnippetLines(lines, "", "modules/example/", []);
        assertAdmonitionBoundaries(searchHolder, "search");
        searchHolder.innerHTML = searchRenderer.renderSnippetLines(nestedLines, "", "modules/example/", []);
        assertNestedAdmonition(searchHolder, "search");
        searchDom.window.close();
        console.log("ok");
        """
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_search_snippet_images_follow_color_scheme_and_page_width(self) -> None:
        # A page with light/dark copies of an image shows one of them; search showed both, each
        # at full preview size, because the snippet ignored #only-light/#only-dark and width.
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = f"""
        import {{ JSDOM }} from {str(jsdom)!r};
        import {{ readFileSync }} from "node:fs";
        const fail = (message) => {{ console.error(message); process.exit(1); }};
        const dom = new JSDOM("<!DOCTYPE html><html><body></body></html>", {{
          runScripts: "outside-only",
          url: "https://example.test/assets/knotis-search.js",
        }});
        dom.window.__KNOTIS_SEARCH_TEST__ = true;
        dom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-core.js")!r}, "utf8"));
        dom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-search.js")!r}, "utf8"));
        const holder = dom.window.document.createElement("div");
        holder.innerHTML = dom.window.__KnotisSearchTest.renderSnippetLines([
          '![Logo.](assets/logo.png#only-light){{align=left width="150" }}',
          '![Logo.](assets/logo-dark.png#only-dark){{align=left width="150" }}',
          "Example is an app.",
          "![Screen.](assets/screen.png)",
        ], "", "", []);
        const figures = [...holder.querySelectorAll("figure.knotis-search-figure")];
        if (figures.length !== 3) fail(`expected 3 figures, got ${{figures.length}}`);
        if (!figures[0].classList.contains("knotis-search-figure--only-light")) fail("light image not marked");
        if (!figures[1].classList.contains("knotis-search-figure--only-dark")) fail("dark image not marked");
        if (figures[2].className !== "knotis-search-figure") fail(`plain image changed: ${{figures[2].className}}`);
        const width = (figure) => figure.querySelector("img").style.maxWidth;
        if (width(figures[0]) !== "150px" || width(figures[1]) !== "150px") fail(`width not kept: ${{width(figures[0])}}`);
        if (width(figures[2])) fail("image without a width got one");
        console.log("ok");
        """
        result = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        css = (ASSETS_DIR / "knotis-search.css").read_text(encoding="utf-8")
        self.assertIn('[data-md-color-scheme="slate"] .knotis-search .knotis-search-figure--only-light', css)
        self.assertIn('body:not([data-md-color-scheme="slate"]) .knotis-search .knotis-search-figure--only-dark', css)

    def test_pane_fence_counts_as_one_budget_line(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = f"""
        import {{ JSDOM }} from {str(jsdom)!r};
        import {{ readFileSync }} from "node:fs";

        const paneDom = new JSDOM("<!DOCTYPE html><html><body data-knotis-offline-preview='true'></body></html>", {{
          runScripts: "outside-only",
          url: "https://example.test/assets/knotis-wikilinks.js",
        }});
        paneDom.window.fetch = async () => ({{ ok: false, status: 404, json: async () => ({{}}) }});
        paneDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-core.js")!r}, "utf8"));
        paneDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-wikilinks.js")!r}, "utf8"));
        const renderer = paneDom.window.KnotisSectionRender;
        if (!renderer) {{ console.error("section renderer missing"); process.exit(1); }}

        const lines = [
          "## What scaffolding creates",
          "- intro bullet one",
          "- intro bullet two",
          "- After the command finishes, the folder contains:",
          "    - ```",
          "my-site-folder/",
          "├── docs/",
          "│   ├── index.md",
          "│   ├── section-1/",
          "│   │   └── page-1.md … page-5.md",
          "│   ├── section-2/",
          "│   │   └── page-6.md … page-10.md",
          "│   ├── explore/",
          "│   │   ├── site-graph.md",
          "│   │   ├── glossary.md",
          "│   │   └── content-tags.md",
          "│   └── assets/",
          "├── assets/",
          "├── overrides/",
          "├── site/",
          "├── zensical.toml",
          "    ```",
          "- **[[zensical.toml]]** is the site configuration file.",
          "    - It ships with default Knotis and Zensical settings.",
          "- **[[overrides]]** provides sample page templates.",
        ];
        const kwOffset = lines.findIndex((line) => line.includes("[[zensical.toml]]"));
        if (kwOffset < 0) {{ console.error("fixture missing zensical.toml bullet"); process.exit(1); }}
        const paneConfig = renderer.normalizePaneConfig({{
          initial_lines: 12,
          initial_list_items: 20,
          chunk_lines: 4,
          keyword_own_section: true,
        }});
        const window = renderer.resolveInitialWindow(lines, kwOffset, paneConfig);
        const childIndex = kwOffset + 1;
        if (window.end <= childIndex) {{
          console.error("pane budget should include the child bullet after zensical.toml, got end=" + window.end + " childIndex=" + childIndex);
          process.exit(1);
        }}
        const html = renderer.renderInitialWindow(lines, kwOffset, {{
          paneConfig,
          keyword: "zensical.toml",
        }});
        if (!html.includes("It ships with default Knotis and Zensical settings.")) {{
          console.error("pane render omitted nested zensical.toml child bullet: " + html);
          process.exit(1);
        }}
        console.log("ok");
        """
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_pane_numbered_code_preserves_page_scroll_geometry(self) -> None:
        css = (ASSETS_DIR / "knotis-pane.css").read_text(encoding="utf-8")
        self.assertNotIn(".wl-pane-code-line", css)
        self.assertIn("min-width: 100%", css)
        self.assertIn("width: max-content", css)
        self.assertIn("overflow-wrap: normal", css)
        self.assertIn("overflow: visible", css)
        self.assertIn("font-size: 0.75rem", css)
        self.assertIn("font-size: 0.64rem", css)
        self.assertIn("border-radius: 0 0.4rem 0.4rem 0", css)
        self.assertIn("padding: 0.525rem 0.8rem", css)
        self.assertIn("white-space: pre", css)
        self.assertIn("scrollbar-width: none", css)
        self.assertIn(".highlight::-webkit-scrollbar", css)
        self.assertIn(".linenodiv pre > .normal", css)
        self.assertIn("display: block", css)
        self.assertIn("--wl-rendered-code-line-height", css)
        self.assertIn("height: 1.5rem", css)
        self.assertIn("width: 1.5rem", css)
        self.assertIn("background: var(--md-code-bg-color", css)

    def test_pane_admonition_ordered_lists_use_local_depth(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = f"""
        import {{ JSDOM }} from {str(jsdom)!r};
        import {{ readFileSync }} from "node:fs";

        const dom = new JSDOM("<!DOCTYPE html><html><body data-knotis-offline-preview='true'></body></html>", {{
          runScripts: "outside-only",
          url: "https://example.test/assets/knotis-wikilinks.js",
        }});
        dom.window.fetch = async () => ({{ ok: false, status: 404, json: async () => ({{}}) }});
        dom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-core.js")!r}, "utf8"));
        dom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-wikilinks.js")!r}, "utf8"));

        const lines = [
          "- Grouped variables take on values that are labels.",
          "    - Variables are grouped when respondents choose from responses.",
          "- Values are NOT real numbers.",
          "    - In the response categories below, no is not triple of yes.",
          "        - !!! info \"Grouped variable\"",
          "            - **Do you like coffee?**  ",
          "                1. Yes  ",
          "                2. Not much  ",
          "                3. No  ",
        ];
        const holder = dom.window.document.createElement("div");
        holder.innerHTML = dom.window.KnotisSectionRender.renderLines(lines, "modules/example/", {{
          sourceLines: lines,
          baseLineIndex: 0,
        }});
        const admonition = holder.querySelector(".admonition");
        const orderedLists = admonition ? [...admonition.querySelectorAll("ol")] : [];
        if (orderedLists.length !== 1) {{
          console.error("callout should contain one local ordered list: " + holder.innerHTML);
          process.exit(1);
        }}
        if (admonition.querySelector(".knotis-nested-list-shell")) {{
          console.error("callout ordered list should not contain structural shells: " + admonition.innerHTML);
          process.exit(1);
        }}
        const labels = [...orderedLists[0].children].map((item) => item.textContent.trim());
        if (JSON.stringify(labels) !== JSON.stringify(["Yes", "Not much", "No"])) {{
          console.error("callout choices should be sibling ordered items: " + JSON.stringify(labels));
          process.exit(1);
        }}
        console.log("ok");
        """
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_edge_pane_url_param_is_short_and_reopens(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";

        const page = "https://example.test/modules/example/";
        const sectionLines = ["# Example", "## Pairs", "- [[Alpha]] goes with [[Beta]] here."];
        const entry = (keyword) => ({
          title: keyword, page_title: "Example", page_url: "modules/example/",
          context: sectionLines[2], child_items: [], occurrence_index: 0,
          heading_path: ["Example", "Pairs"], parent_chain: ["# Example", "## Pairs"],
          section_lines: sectionLines, section_lines_raw: sectionLines, section_kw_offset: 2, line_idx: 2,
        });
        const fakeWikilinks = { alpha: [entry("alpha")], beta: [entry("beta")] };
        const fakeGraph = {
          nodes: [
            { id: "kw:alpha", label: "alpha", type: "keyword" },
            { id: "kw:beta", label: "beta", type: "keyword" },
          ],
          edges: [{ source: "kw:alpha", target: "kw:beta", relation: "sibling", pages: ["modules/example/"] }],
          page_hierarchy_edges: [],
          meta: {},
        };
        const fullDetail = {
          sourceId: "kw:alpha", sourceLabel: "alpha", sourceType: "keyword", sourceUrl: null,
          targetId: "kw:beta", targetLabel: "beta", targetType: "keyword",
          relation: "sibling", pages: ["modules/example/"],
          preferCurrentPageScope: true, contextScope: "current_page_first",
        };
        const makeDom = (url) => {
          const dom = new JSDOM(`<!DOCTYPE html><html><body><main class="md-content__inner"><p>Example</p></main></body></html>`, {
            pretendToBeVisual: true, runScripts: "outside-only", url,
          });
          dom.window.requestAnimationFrame = (callback) => dom.window.setTimeout(callback, 0);
          dom.window.HTMLElement.prototype.scrollTo = function () {};
          dom.window.HTMLElement.prototype.scrollIntoView = function () {};
          dom.window.Knotis = { renderConceptGraphPreview: async () => {} };
          dom.window.fetch = async (href) => {
            const value = String(href);
            if (value.includes("wikilinks.json")) return { ok: true, json: async () => fakeWikilinks };
            if (value.includes("graph.json")) return { ok: true, json: async () => fakeGraph };
            if (value.includes("nav_order.json")) return { ok: true, json: async () => ({ "modules/example/": 1 }) };
            if (value.includes("references.json") || value.includes("content-tags.json")) return { ok: true, json: async () => ({}) };
            return { ok: false, status: 404, json: async () => ({}) };
          };
          dom.window.eval(readFileSync("__ASSETS__/knotis-core.js", "utf8"));
          dom.window.eval(readFileSync("__ASSETS__/knotis-wikilinks.js", "utf8"));
          dom.window.document.dispatchEvent(new dom.window.Event("DOMContentLoaded", { bubbles: true }));
          return dom;
        };
        const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
        const expectEdgePane = (dom, label) => {
          const pane = dom.window.document.getElementById("wikilink-pane");
          if (!pane || !pane.classList.contains("wikilink-pane--open") || pane.dataset.paneType !== "edge") {
            console.error(label + ": edge pane did not open");
            process.exit(1);
          }
          if (!pane.textContent.includes("alpha + beta") || !pane.querySelector(".wikilink-card")) {
            console.error(label + ": edge pane should show alpha + beta with a card: " + pane.textContent.slice(0, 300));
            process.exit(1);
          }
          const param = new URL(dom.window.location.href).searchParams.get("knotis-pane");
          if (param !== "edge:alpha~beta") {
            console.error(label + ": pane param should be the short form: " + param);
            process.exit(1);
          }
          if (!dom.window.location.href.includes("knotis-pane=edge:alpha~beta")) {
            console.error(label + ": address should keep ':' and '~' readable: " + dom.window.location.href);
            process.exit(1);
          }
        };

        const clicked = makeDom(page);
        await wait(50);
        clicked.window.document.dispatchEvent(new clicked.window.CustomEvent("wikilink:open-edge-pane", { detail: fullDetail }));
        await wait(200);
        expectEdgePane(clicked, "graph click");
        clicked.window.close();

        const short = makeDom(`${page}?knotis-pane=${encodeURIComponent("edge:alpha~beta")}`);
        await wait(250);
        expectEdgePane(short, "short link");
        short.window.close();

        const legacy = makeDom(`${page}?knotis-pane=${encodeURIComponent("edge:" + JSON.stringify(fullDetail))}`);
        await wait(250);
        expectEdgePane(legacy, "old JSON link");
        legacy.window.close();

        const reversed = makeDom(`${page}?knotis-pane=${encodeURIComponent("edge:beta~alpha")}`);
        await wait(250);
        const pane = reversed.window.document.getElementById("wikilink-pane");
        if (!pane || pane.dataset.paneType !== "edge" || !pane.querySelector(".wikilink-card")) {
          console.error("reversed short link should still find the edge");
          process.exit(1);
        }
        console.log("ok");
        process.exit(0);
        """.replace("__JSDOM__", str(jsdom)).replace("__ASSETS__", str(ASSETS_DIR))
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_pane_copy_link_points_to_site_home(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";

        const sectionLines = ["# Example", "## Second heading", "- An [[alpha]] idea."];
        const fakeWikilinks = {
          alpha: [{
            title: "alpha", page_title: "Example", page_url: "modules/example/",
            context: "- An [[alpha]] idea.", child_items: [], occurrence_index: 0,
            heading_path: ["Example", "Second heading"], parent_chain: ["# Example", "## Second heading"],
            section_lines: sectionLines, section_lines_raw: sectionLines, section_kw_offset: 2, line_idx: 2,
          }],
        };
        // The site is served under /course/, so "home" is /course/, not the origin root.
        const dom = new JSDOM(`<!DOCTYPE html><html><body><main class="md-content__inner">
          <h2 id="second-heading">Second heading</h2>
          <span id="alpha-link" class="wikilink" data-keyword="alpha" data-occurrence-index="0" data-focus-page-url="modules/example/" role="button" tabindex="0">alpha</span>
        </main></body></html>`, {
          pretendToBeVisual: true,
          runScripts: "outside-only",
          url: "https://example.test/course/modules/example/?keep=1#second-heading",
        });
        const win = dom.window;
        win.requestAnimationFrame = (callback) => win.setTimeout(callback, 0);
        win.HTMLElement.prototype.scrollTo = function () {};
        win.HTMLElement.prototype.scrollIntoView = function () {};
        win.Knotis = { renderConceptGraphPreview: async () => {} };
        const copied = [];
        Object.defineProperty(win, "isSecureContext", { value: true });
        Object.defineProperty(win.navigator, "clipboard", { value: { writeText: async (text) => { copied.push(text); } } });
        win.fetch = async (href) => {
          if (String(href).includes("wikilinks.json")) return { ok: true, json: async () => fakeWikilinks };
          if (String(href).includes("nav_order.json")) return { ok: true, json: async () => ({ "modules/example/": 1 }) };
          if (String(href).includes("references.json") || String(href).includes("content-tags.json")) return { ok: true, json: async () => ({}) };
          return { ok: false, status: 404, json: async () => ({}) };
        };
        Object.defineProperty(win.document, "currentScript", {
          configurable: true,
          value: { src: "https://example.test/course/assets/knotis/knotis-wikilinks.js" },
        });
        win.eval(readFileSync("__ASSETS__/knotis-core.js", "utf8"));
        win.eval(readFileSync("__ASSETS__/knotis-wikilinks.js", "utf8"));
        win.document.dispatchEvent(new win.Event("DOMContentLoaded", { bubbles: true }));
        const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
        await wait(50);
        win.document.getElementById("alpha-link").click();
        await wait(150);
        const button = win.document.querySelector(".wikilink-pane__copy-link");
        if (!button) {
          console.error("pane has no copy-link button");
          process.exit(1);
        }
        button.click();
        await wait(20);
        if (copied.length !== 1 || copied[0] !== "https://example.test/course/?knotis-pane=alpha") {
          console.error("copy link should be the site home with only the pane param: " + JSON.stringify(copied));
          process.exit(1);
        }
        console.log("ok");
        process.exit(0);
        """.replace("__JSDOM__", str(jsdom)).replace("__ASSETS__", str(ASSETS_DIR))
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_clicked_pane_drops_old_hash_but_restored_pane_keeps_it(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";

        const page = "https://example.test/modules/example/";
        const sectionLines = ["# Example", "## Second heading", "- An [[alpha]] idea."];
        const fakeWikilinks = {
          alpha: [{
            title: "alpha", page_title: "Example", page_url: "modules/example/",
            context: "- An [[alpha]] idea.", child_items: [], occurrence_index: 0,
            heading_path: ["Example", "Second heading"], parent_chain: ["# Example", "## Second heading"],
            section_lines: sectionLines, section_lines_raw: sectionLines, section_kw_offset: 2, line_idx: 2,
          }],
        };
        const makeDom = (url) => {
          const dom = new JSDOM(`<!DOCTYPE html><html><body><main class="md-content__inner">
            <h2 id="second-heading">Second heading</h2>
            <span id="alpha-link" class="wikilink" data-keyword="alpha" data-occurrence-index="0" data-focus-page-url="modules/example/" role="button" tabindex="0">alpha</span>
            <span id="wikilink-alpha-0"></span>
          </main></body></html>`, { pretendToBeVisual: true, runScripts: "outside-only", url });
          dom.window.requestAnimationFrame = (callback) => dom.window.setTimeout(callback, 0);
          dom.window.HTMLElement.prototype.scrollTo = function () {};
          dom.window.HTMLElement.prototype.scrollIntoView = function () {};
          dom.window.Knotis = { renderConceptGraphPreview: async () => {} };
          dom.window.fetch = async (href) => {
            if (String(href).includes("wikilinks.json")) return { ok: true, json: async () => fakeWikilinks };
            if (String(href).includes("nav_order.json")) return { ok: true, json: async () => ({ "modules/example/": 1 }) };
            if (String(href).includes("references.json") || String(href).includes("content-tags.json")) return { ok: true, json: async () => ({}) };
            return { ok: false, status: 404, json: async () => ({}) };
          };
          dom.window.eval(readFileSync("__ASSETS__/knotis-core.js", "utf8"));
          dom.window.eval(readFileSync("__ASSETS__/knotis-wikilinks.js", "utf8"));
          dom.window.document.dispatchEvent(new dom.window.Event("DOMContentLoaded", { bubbles: true }));
          return dom;
        };
        const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

        const clicked = makeDom(`${page}#second-heading`);
        await wait(50);
        clicked.window.document.getElementById("alpha-link").click();
        await wait(150);
        if (!clicked.window.document.querySelector(".wikilink-pane--open")) {
          console.error("pane did not open on click");
          process.exit(1);
        }
        if (clicked.window.location.href !== `${page}?knotis-pane=alpha`) {
          console.error("a clicked pane should drop the old hash: " + clicked.window.location.href);
          process.exit(1);
        }
        clicked.window.close();

        const restored = makeDom(`${page}?knotis-pane=alpha#wikilink-alpha-0`);
        await wait(200);
        if (!restored.window.document.querySelector(".wikilink-pane--open")) {
          console.error("pane did not reopen from the URL");
          process.exit(1);
        }
        if (restored.window.location.hash !== "#wikilink-alpha-0") {
          console.error("a pane restored from the URL should keep its hash: " + restored.window.location.href);
          process.exit(1);
        }
        console.log("ok");
        process.exit(0);
        """.replace("__JSDOM__", str(jsdom)).replace("__ASSETS__", str(ASSETS_DIR))
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_page_links_drop_consumed_navigation_params(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";

        const page = "https://example.test/modules/example/";
        const query = "?keep=1&knotis-target-text=Alpha+row&knotis-highlight=Alpha";
        // Instant navigation has already turned relative links into absolute ones that
        // carry the load-time query.
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <nav class="md-nav--secondary"><a id="toc" href="${page}${query}#second-heading">Second</a></nav>
          <article>
            <h2 id="second-heading">Second <a id="permalink" class="headerlink" href="${page}${query}#second-heading">#</a></h2>
            <a id="other" href="https://example.test/modules/other/${query}#x">Other page</a>
          </article>
        </body></html>`, {
          pretendToBeVisual: true,
          runScripts: "outside-only",
          url: `${page}${query}#second-heading`,
        });
        dom.window.requestAnimationFrame = (callback) => dom.window.setTimeout(callback, 0);
        dom.window.HTMLElement.prototype.scrollTo = function () {};
        dom.window.HTMLElement.prototype.scrollIntoView = function () {};
        dom.window.fetch = async () => ({ ok: false, status: 404, json: async () => ({}) });
        dom.window.eval(readFileSync("__ASSETS__/knotis-core.js", "utf8"));
        dom.window.eval(readFileSync("__ASSETS__/knotis-wikilinks.js", "utf8"));
        dom.window.document.dispatchEvent(new dom.window.Event("DOMContentLoaded", { bubbles: true }));
        await new Promise((resolve) => setTimeout(resolve, 200));

        const doc = dom.window.document;
        const clean = `${page}?keep=1#second-heading`;
        if (dom.window.location.href !== clean) {
          console.error("address should lose the navigation params: " + dom.window.location.href);
          process.exit(1);
        }
        for (const id of ["permalink", "toc"]) {
          const href = doc.getElementById(id).getAttribute("href");
          if (href !== clean) {
            console.error(id + " should lose the navigation params: " + href);
            process.exit(1);
          }
        }
        const other = doc.getElementById("other").getAttribute("href");
        if (other !== `https://example.test/modules/other/${query}#x`) {
          console.error("links to other pages must stay unchanged: " + other);
          process.exit(1);
        }
        console.log("ok");
        process.exit(0);
        """.replace("__JSDOM__", str(jsdom)).replace("__ASSETS__", str(ASSETS_DIR))
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_pane_bullet_nested_table_row_expands_to_whole_table(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";

        const dom = new JSDOM("<!DOCTYPE html><html><body data-knotis-offline-preview='true'></body></html>", {
          runScripts: "outside-only",
          url: "https://example.test/assets/knotis-wikilinks.js",
        });
        dom.window.fetch = async () => ({ ok: false, status: 404, json: async () => ({}) });
        dom.window.eval(readFileSync("__ASSETS__/knotis-core.js", "utf8"));
        dom.window.eval(readFileSync("__ASSETS__/knotis-wikilinks.js", "utf8"));
        const api = dom.window.KnotisSectionRender;

        const lines = [
          "## When *not* to pick a method",
          "- | Situation | Better option |",
          "  | :--- | :--- |",
          "  | First case | [[Alpha concept]] |",
          "  | **[[Manual saving|Save]] button** | Writes a new project file. |",
          "  | Third case | [[Beta concept]] |",
          "",
          "- A later bullet",
        ];
        for (const rowIndex of [3, 5]) {
          const range = api.normalizeSectionWindow(lines, rowIndex, rowIndex + 1);
          if (range.start !== 1 || range.end !== 6) {
            console.error("row " + rowIndex + " should expand to the whole table: " + JSON.stringify(range));
            process.exit(1);
          }
        }
        const holder = dom.window.document.createElement("div");
        holder.innerHTML = api.renderLines(lines.slice(1, 6), "modules/example/", {
          sourceLines: lines,
          baseLineIndex: 1,
        });
        const table = holder.querySelector("table");
        if (!table || table.querySelectorAll("th").length !== 2 || table.querySelectorAll("tbody tr").length !== 3) {
          console.error("bullet-nested table should render with header and three rows: " + holder.innerHTML);
          process.exit(1);
        }
        const cells = table.querySelectorAll("tbody tr")[1].cells;
        if (cells.length !== 2 || cells[0].textContent !== "Save button"
            || cells[1].textContent !== "Writes a new project file."
            || !cells[0].querySelector('strong [data-keyword="manual saving"]')) {
          throw new Error("Alias split or lost its target: " + table.outerHTML);
        }
        if (holder.querySelector(".wl-sec-row")) {
          console.error("table rows should not render as loose pipe rows: " + holder.innerHTML);
          process.exit(1);
        }
        console.log("ok");
        """.replace("__JSDOM__", str(jsdom)).replace("__ASSETS__", str(ASSETS_DIR))
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_pane_breadcrumb_preserves_heading_links(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";
        import assert from "node:assert/strict";

        const entry = {
          page_title: "What is Qualia?", page_url: "getting-started/what-is-qualia/",
          title: "Memobook", occurrence_index: 0,
          heading_path: ["[Data and coding tab](../tabs/data-and-coding-tab.md)", "Memobook"],
          section_lines_raw: ["## [[Memobook]]", "- Write analytic memos."], section_kw_offset: 0,
        };
        const { window: win } = new JSDOM(`<main class="md-content__inner">
          <button class="wikilink" data-keyword="memobook">Memobook</button>
        </main>`, { pretendToBeVisual: true, runScripts: "outside-only", url: "https://example.test/course/" });
        Object.defineProperty(win.document, "currentScript", {
          value: { src: "https://example.test/course/assets/knotis/knotis-wikilinks.js" },
        });
        win.fetch = async url => ({ ok: true, json: async () =>
          String(url).endsWith("wikilinks.json") ? { memobook: [entry] } : {} });
        win.HTMLElement.prototype.scrollTo = () => {};
        win.eval(readFileSync("__ASSETS__/knotis-core.js", "utf8"));
        win.eval(readFileSync("__ASSETS__/knotis-wikilinks.js", "utf8"));
        win.document.dispatchEvent(new win.Event("DOMContentLoaded"));
        await new Promise(resolve => setTimeout(resolve, 0));
        win.document.querySelector(".wikilink").click();
        await new Promise(resolve => setTimeout(resolve, 0));
        const crumb = win.document.querySelector(".wikilink-card__breadcrumb");
        const link = crumb.querySelector("a.wikilink-card__md-link");
        assert.equal(link?.textContent, "Data and coding tab");
        assert.equal(link.pathname, "/course/tabs/data-and-coding-tab/");
        assert.equal(crumb.getAttribute("aria-label"), "Data and coding tab > Memobook");
        assert.ok(crumb.querySelector('button[data-keyword="memobook"]'));
        assert.equal(crumb.closest("a"), null);
        assert.equal(crumb.querySelector("a button, a a"), null);

        const parts = ["Overview", "See [**Data**](tabs/data.md?x=1&y=2#data) or `[code](x.md)`"];
        const holder = win.document.createElement("div");
        holder.innerHTML = win.KnotisSectionRender.renderSectionBreadcrumb(parts, {
          keyword: "data", pageUrl: "./", cardHref: "/course/#wikilink-data-0",
        }).html;
        assert.deepEqual([...holder.querySelectorAll("a")].map(a => a.getAttribute("href")),
          ["/course/#wikilink-data-0", "/course/tabs/data/?x=1&y=2#data"]);
        assert.equal(holder.querySelector("strong mark").textContent, "Data");
        assert.equal(holder.querySelector("code").textContent, "[code](x.md)");
        holder.innerHTML = win.KnotisSectionRender.renderSectionBreadcrumb(parts, {
          keyword: "data", renderOpts: { renderMode: "search" },
        }).html;
        assert.equal(holder.querySelector("a"), null);
        assert.equal(holder.textContent, "Overview > See Data or [code](x.md)");
        win.close();
        """.replace("__JSDOM__", str(jsdom)).replace("__ASSETS__", str(ASSETS_DIR))
        result = subprocess.run(
            [node, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_pane_breadcrumb_renders_heading_emphasis(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";

        const dom = new JSDOM("<!DOCTYPE html><html><body data-knotis-offline-preview='true'></body></html>", {
          runScripts: "outside-only",
          url: "https://example.test/assets/knotis-wikilinks.js",
        });
        dom.window.fetch = async () => ({ ok: false, status: 404, json: async () => ({}) });
        dom.window.eval(readFileSync("__ASSETS__/knotis-core.js", "utf8"));
        dom.window.eval(readFileSync("__ASSETS__/knotis-wikilinks.js", "utf8"));
        const api = dom.window.KnotisSectionRender;

        const parts = ["Uses of **methods**", "When *not* to pick a method"];
        for (const keyword of ["", "alpha concept"]) {
          const crumb = api.renderSectionBreadcrumb(parts, { keyword });
          const holder = dom.window.document.createElement("div");
          holder.innerHTML = crumb.html;
          const em = holder.querySelector(".wikilink-card__breadcrumb-part--current em");
          const strong = holder.querySelector(".wikilink-card__breadcrumb-part strong");
          if (!em || em.textContent !== "not" || !strong || strong.textContent !== "methods") {
            console.error("breadcrumb emphasis should render (keyword=" + keyword + "): " + crumb.html);
            process.exit(1);
          }
          if (holder.textContent.includes("*")) {
            console.error("breadcrumb should not show emphasis markers: " + holder.textContent);
            process.exit(1);
          }
          const label = holder.firstElementChild.getAttribute("aria-label");
          if (label !== "Uses of methods > When not to pick a method") {
            console.error("breadcrumb aria-label should drop emphasis markers: " + label);
            process.exit(1);
          }
        }
        console.log("ok");
        """.replace("__JSDOM__", str(jsdom)).replace("__ASSETS__", str(ASSETS_DIR))
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_pane_ordered_lists_under_bullets_use_ordered_counter_depth(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = f"""
        import {{ JSDOM }} from {str(jsdom)!r};
        import {{ readFileSync }} from "node:fs";

        const paneDom = new JSDOM("<!DOCTYPE html><html><body data-knotis-offline-preview='true'></body></html>", {{
          runScripts: "outside-only",
          url: "https://example.test/assets/knotis-wikilinks.js",
        }});
        paneDom.window.fetch = async () => ({{ ok: false, status: 404, json: async () => ({{}}) }});
        paneDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-core.js")!r}, "utf8"));
        paneDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-wikilinks.js")!r}, "utf8"));
        const renderer = paneDom.window.KnotisSectionRender;

        const lines = [
          "# [[Graphs]]",
          "- There are three different graphs:",
          "    1. [[Site graph]]: The site graph shows the whole course at a glance.",
          "    2. [[Page graph]]: The page graph is for active page only.",
          "    3. [[Concept graph]]: The concept graph centers on one concept.",
          "- ![Pane showing details](pane.png)",
          "    1. This is the pane of \\"linear model\\" wikilink.",
          "        1. This part shows the number of mentions and pages including this concept.",
          "    2. Shows the [[concept graph]] of \\"linear model\\" wikilink.",
          "        1. Clicking on the graph preview expands the graph.",
          "    3. Return button: returns to that graph.",
          "        1. Site graph appears because the wikilink was clicked on the site graph.",
        ];
        const holder = paneDom.window.document.createElement("div");
        holder.innerHTML = renderer.renderLines(lines, "resources/site-guide/graphs/", {{ keyword: "concept graph" }});
        const topOrderedLists = [...holder.querySelectorAll("ul > li > ol")];
        if (topOrderedLists.length < 2) {{
          console.error("expected ordered children under bullet parents: " + holder.innerHTML);
          process.exit(1);
        }}
        for (const ol of topOrderedLists) {{
          if (!ol.getAttribute("style").includes("counter-reset:level1")) {{
            console.error("ordered child of bullet should reset level1: " + ol.outerHTML);
            process.exit(1);
          }}
        }}
        const nestedOrderedLists = [...holder.querySelectorAll("ul > li > ol > li > ol")];
        if (!nestedOrderedLists.length) {{
          console.error("expected nested ordered children under ordered pane items: " + holder.innerHTML);
          process.exit(1);
        }}
        for (const ol of nestedOrderedLists) {{
          if (!ol.getAttribute("style").includes("counter-reset:level2")) {{
            console.error("ordered child of ordered item should reset level2: " + ol.outerHTML);
            process.exit(1);
          }}
        }}

        const imageThenSteps = [
          "## [[Search]] view",
          "- ![Search view](search.png)",
          "1. Click on the Search bar in the header.",
          "    1. Use the keyboard shortcut.",
          "2. The search cards show the module name.",
        ];
        holder.innerHTML = renderer.renderLines(imageThenSteps, "resources/site-guide/search/", {{ keyword: "search" }});
        const topLists = [...holder.children].filter((node) => ["UL", "OL"].includes(node.tagName));
        if (topLists.length !== 2 || topLists[0].tagName !== "UL" || topLists[1].tagName !== "OL") {{
          console.error("top-level ordered steps after an image bullet should be a sibling ol: " + holder.innerHTML);
          process.exit(1);
        }}
        if (!topLists[1].textContent.includes("Click on the Search bar")) {{
          console.error("first ordered step moved out of the top-level ol: " + holder.innerHTML);
          process.exit(1);
        }}
        const nestedShortcutList = topLists[1].querySelector(":scope > li > ol");
        if (!nestedShortcutList || !nestedShortcutList.getAttribute("style").includes("counter-reset:level2")) {{
          console.error("nested shortcut step should remain an ordered child of step 1: " + holder.innerHTML);
          process.exit(1);
        }}

        const workflowLines = [
          "## [[How to work with snippets]]?",
          " - We never type the codes or variables inside the codes.",
          "    - **The workflow:**",
          "        1. Imagine we need a summary table.",
          "        2. Find the summary table model snippet.",
          "        3. Paste it under the work area.",
          "            1. Hit ++enter++ and add a blank line.",
        ];
        holder.innerHTML = renderer.renderLines(workflowLines, "modules/02.-working-with-data/", {{
          keyword: "search",
          sourceLines: workflowLines,
          baseLineIndex: 0,
        }});
        const workflowItem = holder.querySelector('[data-nav-text="the workflow:"]');
        const workflowSteps = workflowItem?.querySelector(":scope > ol");
        if (!workflowSteps || !workflowSteps.children[0]?.textContent.includes("Imagine we need")) {{
          console.error("nested workflow steps should render as an ordered child list: " + holder.innerHTML);
          process.exit(1);
        }}
        if (!workflowSteps.getAttribute("style").includes("counter-reset:level1")) {{
          console.error("workflow steps under bullets should use ordered counter level1: " + workflowSteps.outerHTML);
          process.exit(1);
        }}
        const workflowSubsteps = workflowSteps.querySelector(":scope > li > ol");
        if (!workflowSubsteps || !workflowSubsteps.getAttribute("style").includes("counter-reset:level2")) {{
          console.error("workflow substeps should use ordered counter level2: " + holder.innerHTML);
          process.exit(1);
        }}
        paneDom.window.close();
        console.log("ok");
        """
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_reference_pane_marks_reference_meta(self) -> None:
        js = (ASSETS_DIR / "knotis-wikilinks.js").read_text(encoding="utf-8")
        self.assertIn("const referenceMetaLabels = getKeywordNodeStats(graphData, keyword)", js)
        self.assertIn('referenceMetaLabels.push("Reference")', js)
        self.assertIn("buildPaneMetaRow(referenceMetaLabels)", js)
        self.assertIn("const hasReference = Array.isArray(references[keyword])", js)
        self.assertIn('if (!isContentTagPane && opts.hasReference) metaLabels.push("Reference")', js)
        self.assertIn("{ ...resolvedOpts, hasReference }", js)

    def test_slide_code_preserves_lines_and_uses_horizontal_scroll(self) -> None:
        css = (ASSETS_DIR / "knotis-slides.css").read_text(encoding="utf-8")
        js = (ASSETS_DIR / "knotis-slides.js").read_text(encoding="utf-8")
        self.assertIn(".knotis-slides__preview-body-inner", css)
        self.assertIn("display: block !important", css)
        self.assertIn("overflow-x: auto !important", css)
        self.assertIn("min-width: 100% !important", css)
        self.assertIn("overflow-wrap: normal", css)
        self.assertIn("white-space: pre", css)
        self.assertNotIn("white-space: pre-wrap", css)
        self.assertGreaterEqual(js.count('table, .highlight, pre"'), 2)
        self.assertIn("upgradeSlideCodeBlocks(body)", js)
        self.assertIn('highlight.querySelectorAll(".linenodiv pre")', js)
        self.assertIn('anchor.replaceWith(anchor.textContent || "")', js)
        self.assertIn("highlight.appendChild(nav)", js)
        self.assertIn('button.removeAttribute("data-clipboard-target")', js)
        self.assertIn('event.target.closest?.(".knotis-slides__code-copy")', js)
        self.assertIn(".highlight > .knotis-slides__code-nav", css)
        self.assertIn(".knotis-slides__code-copy::after", css)
        self.assertIn(".highlighttable .linenodiv pre > .normal", css)
        self.assertIn("flex: 0 0 1.5em", css)
        self.assertIn("justify-content: flex-end", css)
        self.assertIn('[data-knotis-slides-engine="webkit"] .highlighttable', css)

    def test_safari_code_markers_and_gutters_are_browser_scoped(self) -> None:
        content_css = (ASSETS_DIR / "knotis-content.css").read_text(encoding="utf-8")
        pane_css = (ASSETS_DIR / "knotis-pane.css").read_text(encoding="utf-8")
        slides_css = (ASSETS_DIR / "knotis-slides.css").read_text(encoding="utf-8")

        self.assertIn(':root[data-knotis-webkit-engine="true"]', content_css)
        self.assertIn("li > .highlight:first-child:not(:has(.highlighttable))", content_css)
        self.assertIn("list-style-position: outside !important", content_css)
        self.assertIn(
            ':root[data-knotis-webkit-engine="true"] .wl-pane-list-item > .wl-sec-code-block--rendered:first-child',
            pane_css,
        )
        self.assertIn(
            ':root[data-knotis-webkit-engine="true"] .wl-sec-code-block--rendered .wl-sec-code__rendered .highlighttable .linenodiv pre',
            pane_css,
        )
        self.assertIn(
            '.knotis-slides[data-knotis-slides-engine="webkit"] :is(.knotis-slides__card, .knotis-slides__measure, .knotis-slides__preview-body-inner) ul > li.knotis-slides__markerless-block > .highlight:first-child',
            slides_css,
        )
        self.assertIn("transform: none", slides_css)

    def test_iframe_media_support_assets(self) -> None:
        content_css = (ASSETS_DIR / "knotis-content.css").read_text(encoding="utf-8")
        media_css = (ASSETS_DIR / "knotis-media.css").read_text(encoding="utf-8")
        pane_css = (ASSETS_DIR / "knotis-pane.css").read_text(encoding="utf-8")
        slides_js = (ASSETS_DIR / "knotis-slides.js").read_text(encoding="utf-8")
        wikilinks_js = (ASSETS_DIR / "knotis-wikilinks.js").read_text(encoding="utf-8")

        self.assertIn(":is(img, iframe", content_css)
        self.assertIn("p:first-child > :is(img, iframe, .knotis-media-embed-fallback):only-child", content_css)
        self.assertIn("[data-knotis-slide-marker] + :is(img, iframe, .knotis-media-embed-fallback)", content_css)
        self.assertIn(".knotis-media-embed-fallback", media_css)
        self.assertIn('iframe[src*="youtube.com/embed"]', media_css)
        self.assertIn('iframe[src*="drive.google.com/file/d/"]', media_css)
        self.assertIn(".wl-sec-html-embed", pane_css)
        self.assertIn('node.matches?.("img, iframe', slides_js)
        self.assertIn('querySelector?.("img, iframe', slides_js)
        self.assertIn(".knotis-slides__card :is(img, iframe", slides_js)
        self.assertIn("function collectRawMediaBlock", wikilinks_js)
        self.assertIn("wl-sec-html-embed", wikilinks_js)

    def test_pane_renderer_preserves_multiline_iframe_blocks(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = f"""
        import {{ JSDOM }} from {str(jsdom)!r};
        import {{ readFileSync }} from "node:fs";

        const paneDom = new JSDOM("<!DOCTYPE html><html><body></body></html>", {{
          runScripts: "outside-only",
          url: "https://example.test/assets/knotis-wikilinks.js",
        }});
        paneDom.window.fetch = async () => ({{ ok: false, status: 404, json: async () => ({{}}) }});
        paneDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-core.js")!r}, "utf8"));
        paneDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-wikilinks.js")!r}, "utf8"));

        const lines = [
          '- <iframe id="ytplayer" type="text/html" width="640" height="360"',
          '  src="https://www.youtube.com/embed/M7lc1UVf-VE?autoplay=1&origin=http://example.com"',
          '  frameborder="0"></iframe>',
        ];
        const rendered = paneDom.window.KnotisSectionRender.renderLines(lines, "modules/example/");
        const holder = paneDom.window.document.createElement("div");
        holder.innerHTML = rendered;
        const wrapper = holder.querySelector(".wl-sec-html-embed");
        const iframe = wrapper?.querySelector("iframe");
        if (!wrapper || !iframe) {{
          console.error("pane iframe block did not render: " + rendered);
          process.exit(1);
        }}
        if (wrapper.textContent.trim().startsWith("- ")) {{
          console.error("pane iframe block should strip the source list marker: " + wrapper.innerHTML);
          process.exit(1);
        }}
        if (iframe.getAttribute("src") !== "https://www.youtube.com/embed/M7lc1UVf-VE") {{
          console.error("pane iframe src should remove YouTube autoplay/origin: " + wrapper.innerHTML);
          process.exit(1);
        }}
        if (holder.querySelector(".wl-sec-html-table")) {{
          console.error("iframe block should not use table wrapper: " + rendered);
          process.exit(1);
        }}
        paneDom.window.close();
        console.log("ok");
        """
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_pane_renderer_preserves_multiline_video_blocks(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = f"""
        import {{ JSDOM }} from {str(jsdom)!r};
        import {{ readFileSync }} from "node:fs";

        const paneDom = new JSDOM("<!DOCTYPE html><html><body></body></html>", {{
          runScripts: "outside-only",
          url: "https://example.test/assets/knotis-wikilinks.js",
        }});
        paneDom.window.fetch = async () => ({{ ok: false, status: 404, json: async () => ({{}}) }});
        paneDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-core.js")!r}, "utf8"));
        paneDom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-wikilinks.js")!r}, "utf8"));

        const lines = [
          '- <video width="640" height="360" controls>',
          '  <source src="/assets/attachments/analyzing-arguments.mp4" type="video/mp4">',
          '</video>',
        ];
        const rendered = paneDom.window.KnotisSectionRender.renderLines(lines, "features/video-controls-feature/");
        const holder = paneDom.window.document.createElement("div");
        holder.innerHTML = rendered;
        const wrapper = holder.querySelector(".wl-sec-html-embed");
        const video = wrapper?.querySelector("video");
        const source = video?.querySelector("source");
        if (!wrapper || !video || !source) {{
          console.error("pane video block did not render: " + rendered);
          process.exit(1);
        }}
        if (wrapper.textContent.trim().startsWith("- ")) {{
          console.error("pane video block should strip the source list marker: " + wrapper.innerHTML);
          process.exit(1);
        }}
        if (source.getAttribute("src") !== "/assets/attachments/analyzing-arguments.mp4") {{
          console.error("pane video source changed unexpectedly: " + wrapper.innerHTML);
          process.exit(1);
        }}
        if (holder.querySelector(".wl-sec-html-table")) {{
          console.error("video block should not use table wrapper: " + rendered);
          process.exit(1);
        }}
        paneDom.window.close();
        console.log("ok");
        """
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_content_css_exposes_heading_customization_tokens(self) -> None:
        css = (ASSETS_DIR / "knotis-content.css").read_text(encoding="utf-8")

        for token in (
            "--knotis-heading-level-1-size",
            "--knotis-heading-level-2-size",
            "--knotis-heading-level-3-size",
            "--knotis-heading-top-level-gap",
            "--knotis-heading-sibling-gap",
            "--knotis-heading-child-gap",
            "--knotis-heading-content-gap",
            "--knotis-heading-content-start-gap",
            "--knotis-heading-guide-offset",
            "--knotis-markerless-block-child-gap",
        ):
            self.assertIn(token, css)

        self.assertIn("margin-top: var(--knotis-heading-sibling-gap)", css)
        self.assertIn("margin-top: var(--knotis-heading-child-gap)", css)
        self.assertIn("margin-bottom: var(--knotis-heading-content-gap)", css)
        self.assertIn("margin-top: var(--knotis-markerless-block-child-gap)", css)
        self.assertIn(":first-child + :is(ul, ol)", css)
        self.assertIn("margin-bottom: 0 !important", css)
        self.assertIn("line-height: 0", css)
        self.assertIn("line-height: var(--knotis-list-bullet-line-height)", css)
        self.assertNotIn("list-style-position: inside !important", css)

    def test_code_line_number_links_do_not_change_line_height(self) -> None:
        css = (ASSETS_DIR / "knotis-content.css").read_text(encoding="utf-8")
        line_number_rule = css.split(".linenos a {", 1)[1].split("}", 1)[0]

        self.assertIn("display: inline-block", line_number_rule)
        self.assertIn("min-width: 24px", line_number_rule)
        self.assertIn("text-align: right", line_number_rule)
        self.assertNotIn("min-height", line_number_rule)
        self.assertNotIn("inline-flex", line_number_rule)

    def test_content_tag_css_owns_content_tag_tokens_and_rules(self) -> None:
        palette_css = (ASSETS_DIR / "knotis-palette.css").read_text(encoding="utf-8")
        content_tags_css = (ASSETS_DIR / "knotis-content-tags.css").read_text(encoding="utf-8")
        wikilinks_css = (ASSETS_DIR / "knotis-wikilinks.css").read_text(encoding="utf-8")

        self.assertIn("--content-tag-1", content_tags_css)
        self.assertIn("--knotis-content-tag-text", content_tags_css)
        self.assertIn(".content-tag {", content_tags_css)
        self.assertIn(".wikilink-content-tags-page", content_tags_css)
        self.assertIn("color-mix(in srgb, var(--knotis-content-tag-text, #b54708) 18%, transparent)", content_tags_css)
        self.assertIn("color-mix(in srgb, var(--knotis-content-tag-text, #b54708) 28%, transparent)", content_tags_css)
        self.assertNotIn("color-mix(in srgb, #f79009", content_tags_css)
        self.assertNotIn("--content-tag-1", palette_css)
        self.assertNotIn("--knotis-content-tag-text", palette_css)
        self.assertNotIn(".content-tag {", wikilinks_css)
        self.assertNotIn(".wikilink-content-tags-page", wikilinks_css)

    def test_content_tag_colors_and_order_use_graph_meta(self) -> None:
        js = (ASSETS_DIR / "knotis-wikilinks.js").read_text(encoding="utf-8")

        self.assertIn("const FALLBACK_CONTENT_TAG_ORDER", js)
        self.assertIn("function normalizeContentTagOrder", js)
        self.assertIn("order: normalizeContentTagOrder(raw.order)", js)
        self.assertIn("compareContentTagNames(a, b, cfg.order)", js)
        self.assertIn('contentTagColorScheme(contentTagColors, "default")', js)
        self.assertIn('contentTagColorScheme(contentTagColors, "slate")', js)
        self.assertIn('":root "', js)
        self.assertIn("'[data-md-color-scheme=\"slate\"] '", js)
        self.assertNotIn("NAV_TAG_PREFERRED_ORDER", js)

    def test_wikilink_css_owns_wikilink_tokens(self) -> None:
        palette_css = (ASSETS_DIR / "knotis-palette.css").read_text(encoding="utf-8")
        wikilinks_css = (ASSETS_DIR / "knotis-wikilinks.css").read_text(encoding="utf-8")
        js = (ASSETS_DIR / "knotis-wikilinks.js").read_text(encoding="utf-8")

        self.assertIn("--knotis-wikilink-color", wikilinks_css)
        self.assertIn("--knotis-wikilink-text", wikilinks_css)
        self.assertIn("--knotis-wikilink-hover-background", wikilinks_css)
        self.assertIn("--knotis-wikilink-flash-background", wikilinks_css)
        self.assertIn("--knotis-wikilink-flash-outline", wikilinks_css)
        self.assertNotIn("--knotis-concept-color:", palette_css)
        self.assertNotIn("--knotis-concept-text:", palette_css)
        self.assertNotIn("--knotis-concept", wikilinks_css)
        self.assertIn("color-mix(in srgb, var(--knotis-wikilink-color) 12%, transparent)", wikilinks_css)
        self.assertIn("color-mix(in srgb, var(--knotis-wikilink-color) 28%, transparent)", wikilinks_css)
        self.assertNotIn("color-mix(in srgb, #0197a7", wikilinks_css)
        self.assertIn('wikilink_text: "--knotis-wikilink-text"', js)
        self.assertIn("knotis-wikilink-color-overrides", js)

    def test_pane_card_actions_stay_right_aligned_without_title(self) -> None:
        css = (ASSETS_DIR / "knotis-pane.css").read_text(encoding="utf-8")
        js = (ASSETS_DIR / "knotis-wikilinks.js").read_text(encoding="utf-8")
        self.assertIn("wikilink-card--title-suppressed", js)
        self.assertIn(".wikilink-card__header-actions", css)
        self.assertIn("margin-left: auto", css)
        self.assertIn(".wikilink-card--title-suppressed > .wikilink-card__header", css)
        self.assertIn("float: right", css)
        self.assertIn(".wikilink-card--title-suppressed > .wikilink-card__header + .wikilink-card__body", css)
        self.assertIn("margin-top: 0", css)

    def test_heading_flow_keeps_trailing_footnotes_and_tags_outside_last_section(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = f"""
        import {{ JSDOM }} from {str(jsdom)!r};
        import {{ readFileSync }} from "node:fs";

        async function runCase(extraTrailingHtml) {{
          const dom = new JSDOM(`<!DOCTYPE html><html><body data-knotis-offline-preview="true">
            <article class="md-content__inner md-typeset">
              <h1 id="__skip">Slide mode Feature</h1>
              <h1 id="video2">video2</h1>
              <ul><li>here is a gif</li></ul>
              <h2 id="video-3">video 3</h2>
              <ul><li>dsadasdas</li></ul>
              ${{extraTrailingHtml}}
            </article>
          </body></html>`, {{
            pretendToBeVisual: true,
            runScripts: "outside-only",
            url: "https://example.test/features/slide-mode-feature/",
          }});
          dom.window.fetch = async (url) => {{
            const href = String(url);
            if (href.includes("graph.json")) {{
              return {{ ok: true, json: async () => ({{ meta: {{ knotis: {{}} }} }}) }};
            }}
            if (href.includes("content-tags.json")) {{
              return {{ ok: true, json: async () => ({{}}) }};
            }}
            return {{ ok: false, status: 404, json: async () => ({{}}) }};
          }};
          dom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-core.js")!r}, "utf8"));
          dom.window.eval(readFileSync({str(ASSETS_DIR / "knotis-wikilinks.js")!r}, "utf8"));
          dom.window.document.dispatchEvent(new dom.window.Event("DOMContentLoaded", {{ bubbles: true }}));
          await new Promise((resolve) => dom.window.setTimeout(resolve, 20));

          const article = dom.window.document.querySelector("article");
          const video3 = article.querySelector("#video-3")?.closest(".heading-flow");
          const body = video3?.querySelector(":scope > .heading-flow__content");
          if (!body || !body.textContent.includes("dsadasdas")) {{
            console.error("video 3 section did not keep its list: " + article.innerHTML);
            process.exit(1);
          }}
          if (body.querySelector(".footnote, .footnotes, .md-footnotes, .md-tags")) {{
            console.error("trailing page blocks should not be inside final heading guide section: " + body.innerHTML);
            process.exit(1);
          }}
          if (extraTrailingHtml.includes("footnote") && !article.querySelector(":scope > .footnote")) {{
            console.error("footnote should remain a page-level child: " + article.innerHTML);
            process.exit(1);
          }}
          if (!article.querySelector(":scope > .md-tags")) {{
            console.error("tags should remain a page-level child: " + article.innerHTML);
            process.exit(1);
          }}
          dom.window.close();
        }}

        await runCase(`<div class="footnote"><hr><ol><li id="fn:1">text</li></ol></div><nav class="md-tags"><span>Features</span></nav>`);
        await runCase(`<nav class="md-tags"><span>Features</span></nav>`);
        console.log("ok");
        """
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def _run_media_script(self, body: str) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = f"""
        import {{ JSDOM }} from {str(jsdom)!r};
        import {{ readFileSync }} from "node:fs";
        const MEDIA_JS = readFileSync({str(ASSETS_DIR / "knotis-media.js")!r}, "utf8");
        const MEDIA_CSS = readFileSync({str(ASSETS_DIR / "knotis-media.css")!r}, "utf8");
        {body}
        """
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_media_upgrades_pane_content_after_pane_event(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset">
            <p>No media on the main page.</p>
          </article>
          <aside id="wikilink-pane" class="wikilink-pane">
            <img src="/assets/pane-demo.mp4" alt="video" />
            <img src="/assets/pane-demo.gif" alt="gif" />
          </aside>
        </body></html>`, { runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js" });
        const win = dom.window;
        win.fetch = async (url, opts) => {
          const href = String(url);
          if (href.includes("graph.json")) {
            return { ok: true, json: async () => ({ meta: { knotis: { media: { enabled: true, captions: false } } } }) };
          }
          if (opts && opts.method === "HEAD" && href.endsWith("pane-demo.mp4")) {
            return { ok: true, status: 200, headers: { get: (name) => (String(name).toLowerCase() === "content-type" ? "video/mp4" : null) } };
          }
          if (opts && opts.headers && opts.headers.Range) {
            return { ok: true, status: 206, body: { cancel: async () => {} } };
          }
          return { ok: false, status: 404 };
        };
        win.eval(MEDIA_JS);
        win.document.dispatchEvent(new win.CustomEvent("wikilink:pane-content-updated", {
          detail: { pane: win.document.getElementById("wikilink-pane") },
        }));
        let figures = [];
        for (let attempt = 0; attempt < 40; attempt += 1) {
          await new Promise((resolve) => setTimeout(resolve, 25));
          figures = [...win.document.querySelectorAll("#wikilink-pane figure.knotis-media")];
          if (figures.length === 2) break;
        }
        if (figures.length !== 2) {
          console.error("expected pane mp4 and gif to upgrade, got " + figures.length + ": " + win.document.getElementById("wikilink-pane").innerHTML);
          process.exit(1);
        }
        const videos = [...win.document.querySelectorAll("#wikilink-pane video")];
        if (videos.length !== 2) {
          console.error("expected both pane media items to become videos, got " + videos.length);
          process.exit(1);
        }
        if (!videos.every((video) => video.controls && video.classList.contains("no-lightbox"))) {
          console.error("pane media videos missing controls/no-lightbox");
          process.exit(1);
        }
        console.log("ok");
        """)

    def test_media_upgrades_slide_content_after_slide_event(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset">
            <p>No media on the main page.</p>
          </article>
          <div id="slides" class="knotis-slides knotis-slides--active">
            <section class="knotis-slides__card md-typeset">
              <div class="knotis-slides__body">
                <img src="/assets/slide-clip.mp4" alt="video" width="1200" />
                <img src="/assets/slide-loop.gif" alt="gif" width="900" />
              </div>
            </section>
          </div>
        </body></html>`, { runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js" });
        const win = dom.window;
        win.ImageData = function ImageData(data, width, height) {
          this.data = data;
          this.width = width;
          this.height = height;
        };
        win.HTMLCanvasElement.prototype.getContext = function () {
          return {
            clearRect: () => {},
            putImageData: () => {},
            drawImage: () => {},
            getImageData: () => ({ data: new Uint8ClampedArray(16), width: 2, height: 2 }),
          };
        };
        win.GifuctJS = {
          parseGIF: () => ({ lsd: { width: 2, height: 2 } }),
          decompressFrames: () => ([{
            delay: 100,
            dims: { left: 0, top: 0, width: 2, height: 2 },
            patch: new Uint8ClampedArray(16),
            disposalType: 0,
          }]),
        };
        win.fetch = async (url, opts) => {
          const href = String(url);
          if (href.includes("graph.json")) {
            return { ok: true, json: async () => ({ meta: { knotis: { media: { enabled: true, captions: false } } } }) };
          }
          if (opts && opts.method === "HEAD" && href.endsWith("slide-loop.mp4")) {
            return { ok: false, status: 404 };
          }
          if (opts && opts.headers && opts.headers.Range) {
            return { ok: true, status: 206, body: { cancel: async () => {} } };
          }
          if (href.endsWith("slide-loop.gif")) {
            return { ok: true, status: 200, arrayBuffer: async () => new ArrayBuffer(1) };
          }
          return { ok: false, status: 404 };
        };
        win.eval(MEDIA_JS);
        win.document.dispatchEvent(new win.CustomEvent("knotis:slides-content-updated", {
          detail: { root: win.document.getElementById("slides") },
        }));
        let figures = [];
        for (let attempt = 0; attempt < 40; attempt += 1) {
          await new Promise((resolve) => setTimeout(resolve, 25));
          figures = [...win.document.querySelectorAll("#slides figure.knotis-media")];
          if (figures.length === 2 && win.document.querySelector("#slides .knotis-gif-player")) break;
        }
        if (figures.length !== 2) {
          console.error("expected slide mp4 and gif to upgrade, got " + figures.length + ": " + win.document.getElementById("slides").innerHTML);
          process.exit(1);
        }
        const video = win.document.querySelector("#slides video");
        if (!video || !video.controls || !video.classList.contains("no-lightbox")) {
          console.error("slide mp4 did not become controlled video");
          process.exit(1);
        }
        const videoFigure = video.closest("figure.knotis-media");
        if (videoFigure.style.width !== "1200px" || !videoFigure.classList.contains("knotis-media--sized")) {
          console.error("slide mp4 figure did not preserve width: " + videoFigure.outerHTML);
          process.exit(1);
        }
        const gifPlayer = win.document.querySelector("#slides .knotis-gif-player");
        if (!gifPlayer || !gifPlayer.querySelector(".knotis-gif-player__play") || !gifPlayer.querySelector("canvas")) {
          console.error("slide gif did not become controlled canvas player");
          process.exit(1);
        }
        const gifFigure = gifPlayer.closest("figure.knotis-media");
        if (gifFigure.style.width !== "900px" || !gifFigure.classList.contains("knotis-media--sized")) {
          console.error("slide gif figure did not preserve width: " + gifFigure.outerHTML);
          process.exit(1);
        }
        console.log("ok");
        """)

    def test_media_hides_gif_while_upgrade_is_pending(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset">
            <img id="demo" src="/assets/demo.gif" alt="demo" />
          </article>
        </body></html>`, { runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js" });
        const win = dom.window;
        win.fetch = async (url, opts) => {
          const href = String(url);
          if (href.includes("graph.json")) {
            return { ok: true, json: async () => ({ meta: { knotis: { media: { enabled: true, captions: false } } } }) };
          }
          if (opts && opts.method === "HEAD" && href.endsWith("demo.mp4")) {
            return new Promise(() => {});
          }
          return { ok: false, status: 404 };
        };
        win.eval(MEDIA_JS);
        const img = win.document.getElementById("demo");
        if (img.getAttribute("data-knotis-media-pending") !== "true") {
          console.error("gif should be hidden before async upgrade completes: " + img.outerHTML);
          process.exit(1);
        }
        if (!MEDIA_CSS.includes('img[data-knotis-media-pending="true"]') || !MEDIA_CSS.includes("visibility: hidden")) {
          console.error("pending gif CSS is missing");
          process.exit(1);
        }
        console.log("ok");
        """)

    def test_gif_player_uses_browser_cache_for_gif_bytes(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset">
            <img src="/assets/cache-test.gif" alt="gif" />
          </article>
        </body></html>`, { runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js" });
        const win = dom.window;
        win.ImageData = function ImageData(data, width, height) {
          this.data = data;
          this.width = width;
          this.height = height;
        };
        win.HTMLCanvasElement.prototype.getContext = function () {
          return {
            clearRect: () => {},
            putImageData: () => {},
            drawImage: () => {},
            getImageData: () => ({ data: new Uint8ClampedArray(16), width: 2, height: 2 }),
          };
        };
        win.GifuctJS = {
          parseGIF: () => ({ lsd: { width: 2, height: 2 } }),
          decompressFrames: () => ([{
            delay: 100,
            dims: { left: 0, top: 0, width: 2, height: 2 },
            patch: new Uint8ClampedArray(16),
            disposalType: 0,
          }]),
        };
        const requests = [];
        win.fetch = async (url, opts) => {
          const href = String(url);
          requests.push({ href, opts });
          if (href.includes("graph.json")) {
            return { ok: true, json: async () => ({ meta: { knotis: { media: { enabled: true, captions: false } } } }) };
          }
          if (opts && opts.method === "HEAD" && href.endsWith("cache-test.mp4")) {
            return { ok: false, status: 404 };
          }
          if (href.endsWith("cache-test.gif")) {
            return { ok: true, status: 200, arrayBuffer: async () => new ArrayBuffer(1) };
          }
          return { ok: false, status: 404 };
        };
        win.eval(MEDIA_JS);
        let player = null;
        for (let attempt = 0; attempt < 40; attempt += 1) {
          await new Promise((resolve) => setTimeout(resolve, 25));
          player = win.document.querySelector(".knotis-gif-player");
          if (player) break;
        }
        if (!player) {
          console.error("expected GIF player to be built");
          process.exit(1);
        }
        const gifRequest = requests.find((request) => request.href.endsWith("cache-test.gif"));
        if (!gifRequest) {
          console.error("expected a GIF byte fetch");
          process.exit(1);
        }
        if (gifRequest.opts && gifRequest.opts.cache === "no-store") {
          console.error("GIF byte fetch should use normal browser caching");
          process.exit(1);
        }
        console.log("ok");
        """)

    def test_media_upgrades_mp4_image_and_video(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = f"""
        import {{ JSDOM }} from {str(jsdom)!r};
        import {{ readFileSync }} from "node:fs";

        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset">
            <img src="/assets/demo.mp4" alt="clip" width="640" />
            <video src="/assets/other.mp4"></video>
          </article>
        </body></html>`, {{
          runScripts: "outside-only",
          url: "https://example.test/assets/knotis-media.js",
        }});
        const win = dom.window;
        win.fetch = async (url, opts) => {{
          const href = String(url);
          if (href.includes("graph.json")) {{
            return {{
              ok: true,
              json: async () => ({{ meta: {{ knotis: {{ media: {{ enabled: true, captions: false }} }} }} }}),
            }};
          }}
          if (opts && opts.method === "HEAD") {{
            return {{ ok: false, status: 404 }};
          }}
          return {{ ok: false, status: 404 }};
        }};
        win.eval(readFileSync({str(ASSETS_DIR / "knotis-media.js")!r}, "utf8"));
        let videos = [];
        for (let attempt = 0; attempt < 20; attempt += 1) {{
          await new Promise((resolve) => setTimeout(resolve, 50));
          videos = [...win.document.querySelectorAll("video")];
          if (videos.length === 2) break;
        }}
        if (videos.length !== 2) {{
          console.error("expected two video elements, got " + videos.length);
          process.exit(1);
        }}
        for (const video of videos) {{
          if (!video.controls) {{ console.error("missing controls"); process.exit(1); }}
          if (video.preload !== "metadata") {{ console.error("missing preload metadata"); process.exit(1); }}
          if (!video.classList.contains("no-lightbox")) {{ console.error("missing no-lightbox"); process.exit(1); }}
          if (!video.src.includes("#t=0.001")) {{ console.error("missing preview fragment: " + video.src); process.exit(1); }}
        }}
        const figure = win.document.querySelector("figure.knotis-media");
        if (!figure) {{ console.error("missing figure wrapper"); process.exit(1); }}
        console.log("ok");
        """
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_media_blob_fallback_when_range_unsupported(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset">
            <img src="/assets/demo.mp4" alt="clip" />
          </article>
        </body></html>`, { runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js" });
        const win = dom.window;
        const calls = { blobGets: 0 };
        win.URL.createObjectURL = () => "blob:knotis/1";
        win.URL.revokeObjectURL = () => {};
        win.fetch = async (url, opts) => {
          const href = String(url);
          if (href.includes("graph.json")) {
            return { ok: true, json: async () => ({ meta: { knotis: { media: { enabled: true, captions: false } } } }) };
          }
          if (opts && opts.headers && opts.headers.Range) {
            return { ok: true, status: 200, body: { cancel: async () => {} } };
          }
          if (opts && opts.method === "HEAD") {
            return { ok: true, status: 200, headers: { get: (k) => (k.toLowerCase() === "content-length" ? "1024" : null) } };
          }
          if (href.endsWith(".mp4")) {
            calls.blobGets += 1;
            return { ok: true, status: 200, blob: async () => ({}) };
          }
          return { ok: false, status: 404 };
        };
        win.eval(MEDIA_JS);
        let video = null;
        for (let attempt = 0; attempt < 40; attempt += 1) {
          await new Promise((resolve) => setTimeout(resolve, 25));
          video = win.document.querySelector("video");
          if (video && video.src.startsWith("blob:")) break;
        }
        if (!video) { console.error("video missing"); process.exit(1); }
        if (!video.src.startsWith("blob:")) { console.error("expected blob src, got " + video.src); process.exit(1); }
        if (!video.src.endsWith("#t=0.001")) { console.error("blob src lost preview fragment: " + video.src); process.exit(1); }
        if (calls.blobGets !== 1) { console.error("expected one blob GET, got " + calls.blobGets); process.exit(1); }
        console.log("ok");
        """)

    def test_media_native_src_when_range_supported(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset">
            <img src="/assets/demo.mp4" alt="clip" />
          </article>
        </body></html>`, { runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js" });
        const win = dom.window;
        const calls = { blobGets: 0 };
        win.URL.createObjectURL = () => "blob:knotis/1";
        win.URL.revokeObjectURL = () => {};
        win.fetch = async (url, opts) => {
          const href = String(url);
          if (href.includes("graph.json")) {
            return { ok: true, json: async () => ({ meta: { knotis: { media: { enabled: true, captions: false } } } }) };
          }
          if (opts && opts.headers && opts.headers.Range) {
            return { ok: true, status: 206, body: { cancel: async () => {} } };
          }
          if (opts && opts.method === "HEAD") {
            return { ok: true, status: 200, headers: { get: () => "1024" } };
          }
          if (href.endsWith(".mp4")) calls.blobGets += 1;
          return { ok: false, status: 404 };
        };
        win.eval(MEDIA_JS);
        await new Promise((resolve) => setTimeout(resolve, 400));
        const video = win.document.querySelector("video");
        if (!video) { console.error("video missing"); process.exit(1); }
        if (!video.src.includes("/assets/demo.mp4#t=0.001")) { console.error("native src lost: " + video.src); process.exit(1); }
        if (calls.blobGets !== 0) { console.error("unexpected blob GET on range-capable origin"); process.exit(1); }
        console.log("ok");
        """)

    def test_media_blob_fallback_respects_size_cap(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset">
            <img src="/assets/demo.mp4" alt="clip" />
          </article>
        </body></html>`, { runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js" });
        const win = dom.window;
        const calls = { blobGets: 0 };
        win.URL.createObjectURL = () => "blob:knotis/1";
        win.URL.revokeObjectURL = () => {};
        win.fetch = async (url, opts) => {
          const href = String(url);
          if (href.includes("graph.json")) {
            return { ok: true, json: async () => ({ meta: { knotis: { media: { enabled: true, captions: false } } } }) };
          }
          if (opts && opts.headers && opts.headers.Range) {
            return { ok: true, status: 200, body: { cancel: async () => {} } };
          }
          if (opts && opts.method === "HEAD") {
            return { ok: true, status: 200, headers: { get: () => String(600 * 1024 * 1024) } };
          }
          if (href.endsWith(".mp4")) calls.blobGets += 1;
          return { ok: false, status: 404 };
        };
        win.eval(MEDIA_JS);
        await new Promise((resolve) => setTimeout(resolve, 400));
        const video = win.document.querySelector("video");
        if (!video) { console.error("video missing"); process.exit(1); }
        if (!video.src.includes("/assets/demo.mp4#t=0.001")) { console.error("oversized file should keep native src: " + video.src); process.exit(1); }
        if (calls.blobGets !== 0) { console.error("oversized file must not be buffered"); process.exit(1); }
        console.log("ok");
        """)

    def test_media_caption_probe_uses_original_url_when_blobbed(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset">
            <img src="/assets/demo.mp4" alt="clip" />
          </article>
        </body></html>`, { runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js" });
        const win = dom.window;
        win.URL.createObjectURL = () => "blob:knotis/1";
        win.URL.revokeObjectURL = () => {};
        win.fetch = async (url, opts) => {
          const href = String(url);
          if (href.includes("graph.json")) {
            return { ok: true, json: async () => ({ meta: { knotis: { media: { enabled: true, captions: true } } } }) };
          }
          if (opts && opts.headers && opts.headers.Range) {
            return { ok: true, status: 200, body: { cancel: async () => {} } };
          }
          if (opts && opts.method === "HEAD") {
            return { ok: true, status: 200, headers: { get: (k) => (k.toLowerCase() === "content-length" ? "1024" : null) } };
          }
          if (href.endsWith(".mp4")) {
            return { ok: true, status: 200, blob: async () => ({}) };
          }
          return { ok: false, status: 404 };
        };
        win.eval(MEDIA_JS);
        let video = null;
        let track = null;
        for (let attempt = 0; attempt < 40; attempt += 1) {
          await new Promise((resolve) => setTimeout(resolve, 25));
          video = win.document.querySelector("video");
          track = win.document.querySelector("track");
          if (video && track && video.src.startsWith("blob:")) break;
        }
        if (!video || !video.src.startsWith("blob:")) { console.error("expected blob video src"); process.exit(1); }
        if (!track) { console.error("track missing"); process.exit(1); }
        const trackSrc = track.getAttribute("src");
        if (!trackSrc.includes("/assets/demo.vtt")) { console.error("track must probe original URL, got " + trackSrc); process.exit(1); }
        if (trackSrc.startsWith("blob:")) { console.error("track src must not be blobbed"); process.exit(1); }
        console.log("ok");
        """)

    def test_media_revokes_blob_urls_for_disconnected_videos(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset">
            <img src="/assets/demo.mp4" alt="clip" />
          </article>
        </body></html>`, { runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js" });
        const win = dom.window;
        const revoked = [];
        win.URL.createObjectURL = () => "blob:knotis/1";
        win.URL.revokeObjectURL = (url) => { revoked.push(url); };
        win.fetch = async (url, opts) => {
          const href = String(url);
          if (href.includes("graph.json")) {
            return { ok: true, json: async () => ({ meta: { knotis: { media: { enabled: true, captions: false } } } }) };
          }
          if (opts && opts.headers && opts.headers.Range) {
            return { ok: true, status: 200, body: { cancel: async () => {} } };
          }
          if (opts && opts.method === "HEAD") {
            return { ok: true, status: 200, headers: { get: (k) => (k.toLowerCase() === "content-length" ? "1024" : null) } };
          }
          if (href.endsWith(".mp4")) {
            return { ok: true, status: 200, blob: async () => ({}) };
          }
          return { ok: false, status: 404 };
        };
        win.eval(MEDIA_JS);
        let video = null;
        for (let attempt = 0; attempt < 40; attempt += 1) {
          await new Promise((resolve) => setTimeout(resolve, 25));
          video = win.document.querySelector("video");
          if (video && video.src.startsWith("blob:")) break;
        }
        if (!video || !video.src.startsWith("blob:")) { console.error("blob swap did not happen"); process.exit(1); }
        win.document.querySelector("figure.knotis-media").remove();
        win.document.dispatchEvent(new win.Event("wikilink:pane-content-updated"));
        for (let attempt = 0; attempt < 40; attempt += 1) {
          await new Promise((resolve) => setTimeout(resolve, 25));
          if (revoked.length) break;
        }
        if (!revoked.includes("blob:knotis/1")) { console.error("stale blob URL was not revoked: " + revoked.join(",")); process.exit(1); }
        console.log("ok");
        """)

    def test_media_ignores_html_fallback_probe_responses(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset">
            <img src="/assets/demo.mp4" alt="clip" />
          </article>
        </body></html>`, { runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js" });
        const win = dom.window;
        win.fetch = async (url, opts) => {
          const href = String(url);
          if (href.includes("graph.json")) {
            return { ok: true, json: async () => ({ meta: { knotis: { media: { enabled: true, captions: true } } } }) };
          }
          if (opts && opts.headers && opts.headers.Range) {
            return { ok: true, status: 206, body: { cancel: async () => {} } };
          }
          if (opts && opts.method === "HEAD") {
            // Dev servers can answer 200 + an HTML fallback page for missing
            // files; the probe must treat that as "absent".
            return { ok: true, status: 200, headers: { get: (k) => (k.toLowerCase() === "content-type" ? "text/html; charset=utf-8" : null) } };
          }
          return { ok: false, status: 404 };
        };
        win.eval(MEDIA_JS);
        await new Promise((resolve) => setTimeout(resolve, 400));
        const video = win.document.querySelector("video");
        if (!video) { console.error("video missing"); process.exit(1); }
        if (win.document.querySelector("track")) {
          console.error("HTML fallback response must not produce a caption track"); process.exit(1);
        }
        console.log("ok");
        """)

    def test_media_caption_candidates_support_video_and_gif_lang_variants(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM("<!DOCTYPE html><html><body></body></html>", {
          runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js",
        });
        const win = dom.window;
        win.fetch = async () => ({ ok: false, status: 404 });
        win.eval(MEDIA_JS);
        const internals = win.KnotisMediaInternals;
        if (typeof internals.captionCandidates !== "function") { console.error("captionCandidates missing"); process.exit(1); }
        function urls(list) { return list.map((c) => c.url).join(","); }
        const mp4Plain = internals.captionCandidates("/assets/demo.mp4");
        if (urls(mp4Plain) !== "/assets/demo.vtt") { console.error("mp4 plain candidates wrong: " + urls(mp4Plain)); process.exit(1); }
        const mp4Lang = internals.captionCandidates("/assets/demo.en.mp4");
        if (urls(mp4Lang) !== "/assets/demo.en.vtt,/assets/demo.vtt") { console.error("mp4 lang candidates wrong: " + urls(mp4Lang)); process.exit(1); }
        const gifPlain = internals.captionCandidates("/assets/demo.gif");
        if (urls(gifPlain) !== "/assets/demo.vtt") { console.error("gif plain candidates wrong: " + urls(gifPlain)); process.exit(1); }
        const gifLang = internals.captionCandidates("/assets/demo.en.gif");
        if (urls(gifLang) !== "/assets/demo.en.vtt,/assets/demo.vtt") { console.error("gif lang candidates wrong: " + urls(gifLang)); process.exit(1); }
        console.log("ok");
        """)

    def test_media_normalizes_remote_video_iframes(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset">
            <iframe id="ytplayer" type="text/html" width="640" height="360"
              src="https://www.youtube.com/embed/M7lc1UVf-VE?autoplay=1&origin=http://example.com"
              frameborder="0"></iframe>
            <iframe id="drive"
              src="https://drive.google.com/file/d/1aDezJtGTxYOySem3_7LIfvoMxg9g2z91/view"
              width="640"
              height="360"></iframe>
            <iframe id="other" src="https://example.com/embed/video"></iframe>
          </article>
        </body></html>`, {
          runScripts: "outside-only", url: "https://notes.example.test/assets/knotis-media.js",
        });
        const win = dom.window;
        win.fetch = async () => ({ ok: false, status: 404 });
        win.eval(MEDIA_JS);
        const youtube = win.document.getElementById("ytplayer");
        const drive = win.document.getElementById("drive");
        const other = win.document.getElementById("other");
        if (youtube.src !== "https://www.youtube.com/embed/M7lc1UVf-VE") {
          console.error("YouTube iframe origin/autoplay was not removed: " + youtube.src);
          process.exit(1);
        }
        if (!youtube.getAttribute("allow").includes("encrypted-media") || !youtube.hasAttribute("allowfullscreen")) {
          console.error("YouTube iframe missing player permissions: " + youtube.outerHTML);
          process.exit(1);
        }
        if (drive.src !== "https://drive.google.com/file/d/1aDezJtGTxYOySem3_7LIfvoMxg9g2z91/preview") {
          console.error("Drive iframe should use preview URL: " + drive.src);
          process.exit(1);
        }
        if (!drive.getAttribute("allow").includes("fullscreen") || !drive.classList.contains("no-lightbox")) {
          console.error("Drive iframe missing normalized attrs: " + drive.outerHTML);
          process.exit(1);
        }
        if (other.getAttribute("data-knotis-media-upgraded") === "true") {
          console.error("unrecognized iframe should not be upgraded");
          process.exit(1);
        }
        console.log("ok");
        """)

    def test_media_remote_iframe_internals(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM("<!DOCTYPE html><html><body></body></html>", {
          runScripts: "outside-only", url: "vscode-webview://preview.example.test/assets/knotis-media.js",
        });
        const win = dom.window;
        win.fetch = async () => ({ ok: false, status: 404 });
        win.eval(MEDIA_JS);
        const internals = win.KnotisMediaInternals;
        if (internals.remoteVideoIframeProvider("https://www.youtube.com/embed/M7lc1UVf-VE") !== "youtube") {
          console.error("YouTube embed provider not detected"); process.exit(1);
        }
        if (internals.remoteVideoIframeProvider("https://drive.google.com/file/d/abc123/view") !== "drive") {
          console.error("Drive view provider not detected"); process.exit(1);
        }
        if (internals.remoteVideoIframeProvider("https://www.youtube.com/watch?v=M7lc1UVf-VE") !== "") {
          console.error("raw YouTube watch URLs are not iframe embeds"); process.exit(1);
        }
        const normalized = internals.normalizeRemoteIframeSrc(
          "https://www.youtube.com/embed/M7lc1UVf-VE?autoplay=1&origin=http://example.com",
          "youtube",
        );
        if (normalized !== "https://www.youtube-nocookie.com/embed/M7lc1UVf-VE") {
          console.error("VS Code YouTube iframe should use nocookie and remove origin/autoplay: " + normalized);
          process.exit(1);
        }
        console.log("ok");
        """)

    def test_media_replaces_provider_iframes_with_fallback_on_non_http_origin(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body data-knotis-offline-preview="true">
          <article class="md-content__inner md-typeset">
            <iframe id="ytplayer" type="text/html" width="640" height="360"
              src="https://www.youtube-nocookie.com/embed/M7lc1UVf-VE"
              frameborder="0"></iframe>
            <iframe id="drive"
              src="https://drive.google.com/file/d/1aDezJtGTxYOySem3_7LIfvoMxg9g2z91/preview"
              width="640"
              height="360"></iframe>
            <iframe id="other" src="https://example.com/embed/video"></iframe>
          </article>
        </body></html>`, {
          runScripts: "outside-only", url: "vscode-webview://preview.example.test/index.html",
        });
        const win = dom.window;
        win.fetch = async () => ({ ok: false, status: 404 });
        win.eval(MEDIA_JS);
        await new Promise((resolve) => setTimeout(resolve, 200));
        if (win.document.getElementById("ytplayer") || win.document.getElementById("drive")) {
          console.error("provider iframes must not survive on a non-http origin (no Referer -> YouTube Error 153)");
          process.exit(1);
        }
        const fallbacks = [...win.document.querySelectorAll("a.knotis-media-embed-fallback")];
        if (fallbacks.length !== 2) {
          console.error("expected two fallback cards, got " + fallbacks.length);
          process.exit(1);
        }
        const youtube = fallbacks.find((a) => a.href.includes("youtube.com/watch"));
        if (!youtube || youtube.href !== "https://www.youtube.com/watch?v=M7lc1UVf-VE") {
          console.error("YouTube fallback should link to the watch page: " + (youtube && youtube.href));
          process.exit(1);
        }
        const thumb = youtube.querySelector("img");
        if (!thumb || thumb.src !== "https://img.youtube.com/vi/M7lc1UVf-VE/hqdefault.jpg") {
          console.error("YouTube fallback should show the video thumbnail: " + (thumb && thumb.src));
          process.exit(1);
        }
        if (!youtube.textContent.includes("Watch on YouTube")) {
          console.error("YouTube fallback missing label: " + youtube.textContent);
          process.exit(1);
        }
        if (youtube.target !== "_blank" || !(youtube.rel || "").includes("noopener")) {
          console.error("fallback links must open externally: target=" + youtube.target + " rel=" + youtube.rel);
          process.exit(1);
        }
        const drive = fallbacks.find((a) => a.href.includes("drive.google.com"));
        if (!drive || drive.href !== "https://drive.google.com/file/d/1aDezJtGTxYOySem3_7LIfvoMxg9g2z91/view") {
          console.error("Drive fallback should link to the shareable view page: " + (drive && drive.href));
          process.exit(1);
        }
        if (!drive.textContent.includes("Open in Google Drive")) {
          console.error("Drive fallback missing label: " + drive.textContent);
          process.exit(1);
        }
        const other = win.document.getElementById("other");
        if (!other || other.getAttribute("data-knotis-media-upgraded") === "true") {
          console.error("unrelated iframe must stay untouched");
          process.exit(1);
        }
        console.log("ok");
        """)

    def test_media_parse_vtt_cues_extracts_timestamps_and_text(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM("<!DOCTYPE html><html><body></body></html>", {
          runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js",
        });
        const win = dom.window;
        win.fetch = async () => ({ ok: false, status: 404 });
        win.eval(MEDIA_JS);
        const internals = win.KnotisMediaInternals;
        if (typeof internals.parseVttCues !== "function") { console.error("parseVttCues missing"); process.exit(1); }
        const vtt = [
          "WEBVTT",
          "",
          "1",
          "00:00:02.960 --> 00:00:09.519",
          "viewpoints work together to better",
          "understand an issue. So when we compare",
          "",
          "2",
          "00:00:07.200 --> 00:00:16.800 line:90%",
          "sense, an argument is a cooperative",
          "effort in which people with different",
          "",
        ].join("\\n");
        const cues = internals.parseVttCues(vtt);
        if (cues.length !== 2) { console.error("expected 2 cues, got " + cues.length); process.exit(1); }
        if (cues[0].startTime !== 2.96 || cues[0].endTime !== 9.519) {
          console.error("cue 0 timing wrong: " + JSON.stringify(cues[0])); process.exit(1);
        }
        if (cues[0].text !== "viewpoints work together to better\\nunderstand an issue. So when we compare") {
          console.error("cue 0 text wrong: " + cues[0].text); process.exit(1);
        }
        if (cues[1].startTime !== 7.2 || cues[1].endTime !== 16.8) {
          console.error("cue 1 timing (with cue settings after end time) wrong: " + JSON.stringify(cues[1])); process.exit(1);
        }
        console.log("ok");
        """)

    def test_media_active_cue_text_uses_clamped_overlap(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM("<!DOCTYPE html><html><body></body></html>", {
          runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js",
        });
        const win = dom.window;
        win.fetch = async () => ({ ok: false, status: 404 });
        win.eval(MEDIA_JS);
        const internals = win.KnotisMediaInternals;
        if (typeof internals.activeCueText !== "function") { console.error("activeCueText missing"); process.exit(1); }
        const cues = internals.clampCueList([
          { startTime: 2.96, endTime: 9.519, text: "first" },
          { startTime: 7.2, endTime: 16.8, text: "second" },
        ]);
        if (internals.activeCueText(cues, 5) !== "first") { console.error("expected first cue active at t=5"); process.exit(1); }
        if (internals.activeCueText(cues, 8) !== "second") {
          console.error("clamp should hand t=8 to the second cue: " + internals.activeCueText(cues, 8)); process.exit(1);
        }
        if (internals.activeCueText(cues, 20) !== "") { console.error("expected no active cue after the last cue ends"); process.exit(1); }
        if (internals.activeCueText(null, 5) !== "") { console.error("null cues should yield empty string"); process.exit(1); }
        console.log("ok");
        """)

    def test_media_clamp_cue_list_prevents_overlap(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM("<!DOCTYPE html><html><body></body></html>", {
          runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js",
        });
        const win = dom.window;
        win.fetch = async () => ({ ok: false, status: 404 });
        win.eval(MEDIA_JS);
        const internals = win.KnotisMediaInternals;
        if (!internals || typeof internals.clampCueList !== "function") {
          console.error("KnotisMediaInternals.clampCueList missing"); process.exit(1);
        }
        // Rolling ASR cues from analyzing-arguments.vtt: each starts before the previous ends.
        const rolling = [
          { startTime: 2.96, endTime: 9.519 },
          { startTime: 7.2, endTime: 16.8 },
          { startTime: 14.16, endTime: 23.119 },
        ];
        internals.clampCueList(rolling);
        if (rolling[0].endTime !== 7.2) { console.error("cue 0 not clamped: " + rolling[0].endTime); process.exit(1); }
        if (rolling[1].endTime !== 14.16) { console.error("cue 1 not clamped: " + rolling[1].endTime); process.exit(1); }
        if (rolling[2].endTime !== 23.119) { console.error("last cue must be untouched"); process.exit(1); }
        const unsorted = [
          { startTime: 7.2, endTime: 16.8 },
          { startTime: 2.96, endTime: 9.519 },
        ];
        internals.clampCueList(unsorted);
        if (unsorted[1].endTime !== 7.2) { console.error("unsorted input not clamped by time order"); process.exit(1); }
        const contained = [
          { startTime: 5, endTime: 20 },
          { startTime: 5, endTime: 7 },
        ];
        internals.clampCueList(contained);
        for (const cue of contained) {
          if (cue.endTime <= cue.startTime) { console.error("clamp produced non-positive cue duration"); process.exit(1); }
        }
        console.log("ok");
        """)

    def test_media_hoists_solo_paragraph_media_in_list_item(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset"><ul>
            <li><p><img src="/assets/one.mp4" alt="a"></p></li>
            <li><p><a href="/assets/two.mp4"><img src="/assets/two.mp4" alt="b"></a></p></li>
            <li><p>Watch <img src="/assets/three.mp4" alt="c"> now</p></li>
          </ul></article>
        </body></html>`, { runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js" });
        const win = dom.window;
        win.fetch = async (url, opts) => {
          const href = String(url);
          if (href.includes("graph.json")) {
            return { ok: true, json: async () => ({ meta: { knotis: { media: { enabled: true, captions: false } } } }) };
          }
          if (opts && opts.headers && opts.headers.Range) {
            return { ok: true, status: 206, body: { cancel: async () => {} } };
          }
          return { ok: false, status: 404 };
        };
        win.eval(MEDIA_JS);
        let items = [];
        for (let attempt = 0; attempt < 40; attempt += 1) {
          await new Promise((resolve) => setTimeout(resolve, 25));
          items = [...win.document.querySelectorAll("li")];
          if (win.document.querySelectorAll("figure.knotis-media").length === 3) break;
        }
        if (win.document.querySelectorAll("figure.knotis-media").length !== 3) {
          console.error("expected 3 upgraded figures"); process.exit(1);
        }
        for (const index of [0, 1]) {
          const li = items[index];
          if (!li.querySelector(":scope > figure.knotis-media:first-child")) {
            console.error("li " + index + " missing hoisted figure: " + li.innerHTML); process.exit(1);
          }
          if (li.querySelector("p") || li.querySelector("a")) {
            console.error("li " + index + " kept solo wrapper: " + li.innerHTML); process.exit(1);
          }
        }
        const mixed = items[2];
        if (!mixed.querySelector(":scope > p figure.knotis-media")) {
          console.error("non-solo paragraph must keep figure inline: " + mixed.innerHTML); process.exit(1);
        }
        if (!mixed.textContent.includes("Watch") || !mixed.textContent.includes("now")) {
          console.error("non-solo paragraph lost surrounding text"); process.exit(1);
        }
        console.log("ok");
        """)

    def test_media_rebuilds_cloned_players_in_slides(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset"><p>page</p></article>
          <div id="slides" class="knotis-slides">
            <section class="md-typeset">
              <figure class="knotis-media">
                <div class="knotis-gif-player knotis-media__element" tabindex="0"
                     data-knotis-media-upgraded="true"
                     data-knotis-gif-src="/assets/anim.gif"
                     data-knotis-gif-alt="clip"></div>
              </figure>
              <figure class="knotis-media">
                <video data-knotis-media-upgraded="true" src="/assets/clip.mp4#t=0.001" controls></video>
                <button class="knotis-media__rate" type="button">1×</button>
              </figure>
            </section>
          </div>
        </body></html>`, { runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js" });
        const win = dom.window;
        win.ImageData = function ImageData(data, width, height) {
          this.data = data; this.width = width; this.height = height;
        };
        win.HTMLCanvasElement.prototype.getContext = function () {
          return {
            clearRect: () => {},
            putImageData: () => {},
            drawImage: () => {},
            getImageData: () => ({ data: new Uint8ClampedArray(16), width: 2, height: 2 }),
          };
        };
        win.GifuctJS = {
          parseGIF: () => ({ lsd: { width: 2, height: 2 } }),
          decompressFrames: () => ([{
            delay: 100,
            dims: { left: 0, top: 0, width: 2, height: 2 },
            patch: new Uint8ClampedArray(16),
            disposalType: 0,
          }]),
        };
        win.fetch = async (url, opts) => {
          const href = String(url);
          if (href.includes("graph.json")) {
            return { ok: true, json: async () => ({ meta: { knotis: { media: { enabled: true, captions: false } } } }) };
          }
          if (opts && opts.method === "HEAD") {
            return { ok: false, status: 404 };
          }
          if (opts && opts.headers && opts.headers.Range) {
            return { ok: true, status: 206, body: { cancel: async () => {} } };
          }
          if (href.endsWith("anim.gif")) {
            return { ok: true, status: 200, arrayBuffer: async () => new ArrayBuffer(1) };
          }
          return { ok: false, status: 404 };
        };
        win.eval(MEDIA_JS);
        win.document.dispatchEvent(new win.Event("wikilink:pane-content-updated"));
        let rebuilt = null;
        for (let attempt = 0; attempt < 40; attempt += 1) {
          await new Promise((resolve) => setTimeout(resolve, 25));
          rebuilt = win.document.querySelector("#slides .knotis-gif-player canvas");
          if (rebuilt) break;
        }
        if (!rebuilt) {
          console.error("cloned gif player was not rebuilt: " + win.document.getElementById("slides").innerHTML);
          process.exit(1);
        }
        const player = rebuilt.closest(".knotis-gif-player");
        if (!player.querySelector(".knotis-gif-player__play")) {
          console.error("rebuilt player missing controls"); process.exit(1);
        }
        if (player.getAttribute("data-knotis-gif-src") !== "/assets/anim.gif") {
          console.error("rebuilt player must re-stamp its gif src for the next clone cycle"); process.exit(1);
        }
        if (win.document.querySelectorAll("#slides figure.knotis-media").length !== 2) {
          console.error("figure count changed during rebuild"); process.exit(1);
        }
        // Cloned video: dead rate button must be replaced with a live one.
        const video = win.document.querySelector("#slides video");
        const rate = video.closest("figure.knotis-media").querySelector(".knotis-media__rate");
        if (!rate) { console.error("video rate button missing after rewire"); process.exit(1); }
        rate.click();
        if (video.playbackRate !== 1.5) {
          console.error("rewired rate button is not live: playbackRate=" + video.playbackRate); process.exit(1);
        }
        console.log("ok");
        """)

    def test_media_gif_menu_item_structure(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM("<!DOCTYPE html><html><body></body></html>", {
          runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js",
        });
        const win = dom.window;
        win.fetch = async () => ({ ok: false, status: 404 });
        win.eval(MEDIA_JS);
        const internals = win.KnotisMediaInternals;
        if (typeof internals.createGifMenuItem !== "function") {
          console.error("createGifMenuItem missing"); process.exit(1);
        }
        const withSub = internals.createGifMenuItem("<svg></svg>", "Captions", "English");
        if (!withSub.button.classList.contains("knotis-gif-player__menu-item")) {
          console.error("menu item class missing"); process.exit(1);
        }
        if (!withSub.button.querySelector(".knotis-gif-player__menu-icon svg")) {
          console.error("menu item icon missing"); process.exit(1);
        }
        if (!withSub.button.textContent.includes("Captions") || !withSub.button.textContent.includes("English")) {
          console.error("menu item labels wrong: " + withSub.button.textContent); process.exit(1);
        }
        if (!withSub.sub || !withSub.sub.classList.contains("knotis-gif-player__menu-sub")) {
          console.error("sublabel handle missing"); process.exit(1);
        }
        withSub.sub.textContent = "Off";
        if (!withSub.button.textContent.includes("Off")) {
          console.error("sublabel not live"); process.exit(1);
        }
        const noSub = internals.createGifMenuItem("<svg></svg>", "Download");
        if (noSub.sub !== null) { console.error("sub should be null without subText"); process.exit(1); }
        if (noSub.button.querySelector(".knotis-gif-player__menu-sub")) {
          console.error("sublabel element should not exist without subText"); process.exit(1);
        }
        console.log("ok");
        """)

    def test_media_gif_player_keyboard_controls(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM("<!DOCTYPE html><html><body><div id='player' tabindex='0'><input type='range'></div></body></html>", {
          runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js",
        });
        const win = dom.window;
        win.fetch = async () => ({ ok: false, status: 404 });
        win.eval(MEDIA_JS);
        const internals = win.KnotisMediaInternals;
        if (!internals || typeof internals.attachGifKeyboardControls !== "function") {
          console.error("KnotisMediaInternals.attachGifKeyboardControls missing"); process.exit(1);
        }
        const container = win.document.getElementById("player");
        const calls = [];
        internals.attachGifKeyboardControls(container, {
          togglePlay: () => calls.push("toggle"),
          stepFrame: (delta) => calls.push("step:" + delta),
          goToStart: () => calls.push("home"),
        });
        function press(key, target) {
          const event = new win.KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
          (target || container).dispatchEvent(event);
          return event;
        }
        const space = press(" ");
        press("Enter");
        press("ArrowRight");
        press("ArrowLeft");
        press("Home");
        const ignored = press("a");
        if (calls.join(",") !== "toggle,toggle,step:1,step:-1,home") {
          console.error("keyboard wiring wrong: " + calls.join(",")); process.exit(1);
        }
        if (!space.defaultPrevented) { console.error("handled keys must preventDefault"); process.exit(1); }
        if (ignored.defaultPrevented) { console.error("unhandled keys must not preventDefault"); process.exit(1); }
        const before = calls.length;
        press(" ", container.querySelector("input"));
        if (calls.length !== before) {
          console.error("keys targeting child controls must be ignored"); process.exit(1);
        }
        console.log("ok");
        """)

    def test_media_video_rate_button_cycles_playback_rate(self) -> None:
        self._run_media_script("""
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <article class="md-content__inner md-typeset">
            <img src="/assets/demo.mp4" alt="clip" />
          </article>
        </body></html>`, { runScripts: "outside-only", url: "https://example.test/assets/knotis-media.js" });
        const win = dom.window;
        win.fetch = async (url, opts) => {
          const href = String(url);
          if (href.includes("graph.json")) {
            return { ok: true, json: async () => ({ meta: { knotis: { media: { enabled: true, captions: false } } } }) };
          }
          if (opts && opts.headers && opts.headers.Range) {
            return { ok: true, status: 206, body: { cancel: async () => {} } };
          }
          return { ok: false, status: 404 };
        };
        win.eval(MEDIA_JS);
        let button = null;
        for (let attempt = 0; attempt < 40; attempt += 1) {
          await new Promise((resolve) => setTimeout(resolve, 25));
          button = win.document.querySelector("figure.knotis-media .knotis-media__rate");
          if (button) break;
        }
        if (!button) { console.error("rate button missing"); process.exit(1); }
        const video = win.document.querySelector("video");
        if (button.textContent !== "1\\u00d7") { console.error("rate button should start at 1x: " + button.textContent); process.exit(1); }
        button.click();
        if (video.playbackRate !== 1.5 || button.textContent !== "1.5\\u00d7") {
          console.error("first click should reach 1.5x: rate=" + video.playbackRate + " label=" + button.textContent); process.exit(1);
        }
        button.click();
        if (video.playbackRate !== 2) { console.error("second click should reach 2x"); process.exit(1); }
        button.click();
        if (video.playbackRate !== 0.5) { console.error("third click should reach 0.5x"); process.exit(1); }
        button.click();
        if (video.playbackRate !== 1) { console.error("fourth click should wrap to 1x"); process.exit(1); }
        if (win.document.querySelector("figure.knotis-media .knotis-media__video-menu")) {
          console.error("mp4 should not add a duplicate custom options menu");
          process.exit(1);
        }
        if (video.hasAttribute("controlsList")) {
          console.error("mp4 should keep the native browser menu items: " + video.getAttribute("controlsList"));
          process.exit(1);
        }
        console.log("ok");
        """)


    def test_sticky_table_headers_follow_resolved_config_across_navigation(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";

        const SOURCE = readFileSync("__ASSET__", "utf8");
        const PAGE = (rows) => `<header class="md-header"></header><article class="md-content__inner md-typeset">
          <table id="data"><thead><tr><th>Name</th><th>Value</th></tr></thead><tbody>${rows}</tbody></table>
          <table id="code" class="highlighttable"><tbody><tr><td class="linenos">1</td><td class="code">x</td></tr></tbody></table>
        </article>`;
        const fail = (message) => { console.error(message); process.exit(1); };
        const tick = () => new Promise((resolve) => setTimeout(resolve, 60));

        async function boot(sticky, path) {
          const dom = new JSDOM(`<!DOCTYPE html><html><body>${PAGE("<tr><td>a</td><td>1</td></tr>")}</body></html>`, {
            runScripts: "outside-only",
            pretendToBeVisual: true,
            url: `https://example.test/course/${path}`,
          });
          const subscribers = [];
          dom.window.document$ = { subscribe(fn) { subscribers.push(fn); fn(); } };
          const meta = sticky === undefined ? {} : { table: { sticky_headers: sticky } };
          dom.window.fetch = async () => ({ ok: true, status: 200, json: async () => ({ meta: { knotis: meta } }) });
          dom.window.eval(SOURCE);
          await tick();
          const navigate = async (nextPath) => {
            dom.window.history.pushState({}, "", `https://example.test/course/${nextPath}`);
            dom.window.document.body.innerHTML = PAGE("<tr><td>b</td><td>2</td></tr>");
            subscribers.forEach((fn) => fn());
            await tick();
          };
          return { dom, navigate };
        }

        const state = (dom) => {
          const doc = dom.window.document;
          return {
            root: doc.documentElement.getAttribute("data-knotis-sticky-table-headers"),
            data: doc.getElementById("data").hasAttribute("data-sticky-head"),
            code: doc.getElementById("code").hasAttribute("data-sticky-head"),
          };
        };
        const expectState = (dom, expected, label) => {
          const actual = state(dom);
          if (JSON.stringify(actual) !== JSON.stringify(expected)) {
            fail(`${label}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
          }
        };
        const ON = { root: "true", data: true, code: false };
        const OFF = { root: null, data: false, code: false };
        const scoped = { enabled: true, include_all: false, include_urls: ["guide/a/"], exclude_urls: ["guide/b/"] };

        for (const [label, sticky] of [["absent config", undefined], ["disabled config", { enabled: false, include_all: true, include_urls: [], exclude_urls: [] }]]) {
          const { dom } = await boot(sticky, "guide/a/");
          expectState(dom, OFF, label);
        }

        const { dom, navigate } = await boot(scoped, "guide/a/");
        expectState(dom, ON, "included page");
        const oldTable = dom.window.document.getElementById("data");
        await navigate("guide/b/");
        expectState(dom, OFF, "instant navigation to excluded page");
        if (oldTable.hasAttribute("data-sticky-head") || oldTable.getAttribute("style")) {
          fail("previous page table kept sticky state: " + oldTable.outerHTML);
        }
        await navigate("notes/c/");
        expectState(dom, OFF, "page outside include_paths");
        await navigate("guide/a/");
        expectState(dom, ON, "instant navigation back to included page");

        const all = await boot({ enabled: true, include_all: true, include_urls: [], exclude_urls: ["guide/b/"] }, "notes/c/");
        expectState(all.dom, ON, "include_all page");
        await all.navigate("guide/b/");
        expectState(all.dom, OFF, "exclude_paths wins over include_all");
        console.log("ok");
        process.exit(0);
        """.replace("__JSDOM__", str(jsdom)).replace("__ASSET__", str(ASSETS_DIR / "knotis-sticky-table-headers.js"))
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_glossary_pane_pins_folders_and_pages_without_reordering_path(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";
        import assert from "node:assert/strict";

        const nav = ["tabs/evidence/", "panes-old/a/", "guide/start/", "panes/wh/", "panes/nested/memobook/"];
        const entries = nav.map(page_url => ({
          title: "analytic memos", page_url, page_title: page_url,
          context: "See [[analytic memos]].", occurrence_index: 0,
        }));
        const pane = { order: ["panes", "start.md"] };
        const data = {
          "wikilinks.json": { "analytic memos": entries.reverse() },
          "nav_order.json": Object.fromEntries(nav.map((url, i) => [url, i])),
          "graph.json": { meta: { knotis: { defaults: { pane } } } },
        };
        const { window: win } = new JSDOM(`<main class="md-content__inner">
          <button class="wikilink" data-keyword="analytic memos">analytic memos</button>
        </main>`, { pretendToBeVisual: true, runScripts: "outside-only", url: "https://example.test/explore/glossary/" });
        win.fetch = async url => ({ ok: true, json: async () => data[String(url).split("/").pop()] || {} });
        win.HTMLElement.prototype.scrollTo = () => {};
        win.eval(readFileSync("__ASSETS__/knotis-core.js", "utf8"));
        win.eval(readFileSync("__ASSETS__/knotis-wikilinks.js", "utf8"));
        win.document.dispatchEvent(new win.Event("DOMContentLoaded"));
        await new Promise(resolve => setTimeout(resolve, 0));
        win.document.querySelector(".wikilink").click();
        await new Promise(resolve => setTimeout(resolve, 0));
        const urls = selector => [...win.document.querySelectorAll(selector)].map(el => el.dataset.pageUrl);
        assert.deepEqual(urls(".wikilink-module"), [nav[3], nav[4], nav[2], nav[0], nav[1]]);
        assert.deepEqual(urls(".learning-path__item"), nav);
        win.close();
        """.replace("__JSDOM__", str(jsdom)).replace("__ASSETS__", str(ASSETS_DIR))
        result = subprocess.run(
            [node, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_pane_learning_panel_carries_configured_graph_path_size(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";

        const CORE = readFileSync("__CORE__", "utf8");
        const WIKILINKS = readFileSync("__WIKILINKS__", "utf8");
        const fail = (message) => { console.error(message); process.exit(1); };
        const entry = (pageUrl, title) => ({
          title: "example", page_title: title, page_url: pageUrl,
          context: "- An [[example]] concept.", child_items: [], occurrence_index: 0,
          heading_path: [title], parent_chain: [`# ${title}`],
          section_lines: [`# ${title}`, "- An [[example]] concept."],
          section_lines_raw: [`# ${title}`, "- An [[example]] concept."],
          section_kw_offset: 1, line_idx: 1,
        });

        async function openWithPane(pane) {
          const dom = new JSDOM(`<!DOCTYPE html><html><body><main class="md-content__inner">
            <span id="link" class="wikilink" data-keyword="example" data-occurrence-index="0" role="button" tabindex="0">example</span>
          </main></body></html>`, { pretendToBeVisual: true, runScripts: "outside-only", url: "https://example.test/guide/a/" });
          dom.window.requestAnimationFrame = (callback) => dom.window.setTimeout(callback, 0);
          dom.window.HTMLElement.prototype.scrollTo = function () {};
          dom.window.Knotis = { renderConceptGraphPreview: async () => {} };
          const wikilinks = { example: [entry("guide/a/", "Guide A"), entry("guide/b/", "Guide B")] };
          const meta = pane === undefined ? {} : { defaults: { pane } };
          dom.window.fetch = async (url) => {
            const href = String(url);
            if (href.includes("wikilinks.json")) return { ok: true, json: async () => wikilinks };
            if (href.includes("nav_order.json")) return { ok: true, json: async () => ({ "guide/a/": 1, "guide/b/": 2 }) };
            if (href.includes("graph.json")) return { ok: true, json: async () => ({ meta: { knotis: meta } }) };
            return { ok: true, json: async () => ({}) };
          };
          dom.window.eval(CORE);
          dom.window.eval(WIKILINKS);
          dom.window.document.dispatchEvent(new dom.window.Event("DOMContentLoaded", { bubbles: true }));
          await new Promise((resolve) => setTimeout(resolve, 20));
          dom.window.document.getElementById("link").click();
          await new Promise((resolve) => setTimeout(resolve, 80));
          const panel = dom.window.document.querySelector("#wikilink-pane .wikilink-pane__learning-panel");
          if (!panel) fail("learning panel did not render for " + JSON.stringify(pane));
          return panel;
        }

        const cases = [
          ["absent config", undefined, "3"],
          ["size 1", { graph_path_size: 1 }, "1"],
          ["size 2", { graph_path_size: 2 }, "2"],
          ["size 3", { graph_path_size: 3 }, "3"],
          ["size 4", { graph_path_size: 4 }, "4"],
          ["out of range", { graph_path_size: 7 }, "3"],
          ["string", { graph_path_size: "2" }, "3"],
          ["fraction", { graph_path_size: 1.5 }, "3"],
        ];
        for (const [label, pane, expected] of cases) {
          const panel = await openWithPane(pane);
          if (panel.dataset.graphPathSize !== expected) {
            fail(`${label}: expected data-graph-path-size=${expected}, got ${panel.dataset.graphPathSize}`);
          }
          if (panel.querySelectorAll(".learning-path__item").length !== 2) {
            fail(`${label}: Path rows changed: ${panel.innerHTML}`);
          }
        }
        console.log("ok");
        process.exit(0);
        """
        script = (
            script.replace("__JSDOM__", str(jsdom))
            .replace("__CORE__", str(ASSETS_DIR / "knotis-core.js"))
            .replace("__WIKILINKS__", str(ASSETS_DIR / "knotis-wikilinks.js"))
        )
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_graph_path_size_presets_only_change_pane_heights(self) -> None:
        css = (ASSETS_DIR / "knotis-pane.css").read_text(encoding="utf-8")
        graph_js = (ASSETS_DIR / "knotis-graph.js").read_text(encoding="utf-8")
        for size in ("1", "2", "4"):
            self.assertIn(f'.wikilink-pane__learning-panel[data-graph-path-size="{size}"]', css)
        start = css.index(".wikilink-pane__learning-panel{")
        base = css[start:css.index("}", start)]
        # Size 3 keeps the pre-preset geometry: 4:3 graph clamped to 200-300px, 280px Path list.
        for declaration in (
            "--knotis-graph-path-min: 200px",
            "--knotis-graph-path-ratio: 4 / 3",
            "--knotis-graph-path-max: 300px",
            "--knotis-path-list-max: 280px",
        ):
            self.assertIn(declaration, base)
        self.assertIn("max-height: var(--knotis-path-list-max, 280px)", css)
        self.assertIn("aspect-ratio: var(--knotis-graph-path-ratio, 4 / 3)", css)
        self.assertNotIn("--knotis-graph-path-max", css[:start])
        preset_css = css[css.index('[data-graph-path-size="1"]') - 40:]
        preset_css = preset_css[:preset_css.index(".wikilink-pane__graph-section")]
        self.assertNotIn("scale(", preset_css)
        self.assertNotIn("zoom", preset_css)
        self.assertIn("--knotis-graph-path-fit-floor", graph_js)

    def test_generated_custom_and_octicon_shortcodes_render_outside_code(self) -> None:
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";

        const fail = (message) => { console.error(message); process.exit(1); };
        const ICON_MAP = {
          "octicons-vscode-24": { label: "vscode 24", svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" class="octicons-vscode-24" aria-hidden="true" focusable="false"><path d="M1 1h22"/></svg>' },
          "knotis-mark": { label: "Knotis", svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" fill="none" class="knotis-mark" aria-hidden="true" focusable="false"><g stroke="currentColor"><circle cx="28" cy="49" r="11" stroke-width="6"/></g></svg>' },
        };
        const boot = (asset, url) => {
          const dom = new JSDOM("<!DOCTYPE html><html><body data-knotis-offline-preview='true'></body></html>", { runScripts: "outside-only", url });
          dom.window.fetch = async () => ({ ok: false, status: 404, json: async () => ({}) });
          dom.window.KNOTIS_ICON_MAP = ICON_MAP;
          if (asset === "search") dom.window.__KNOTIS_SEARCH_TEST__ = true;
          dom.window.eval(readFileSync("__CORE__", "utf8"));
          dom.window.eval(readFileSync(asset === "search" ? "__SEARCH__" : "__WIKILINKS__", "utf8"));
          return dom;
        };
        const iconCount = (root, cls) => root.querySelectorAll(`svg.${cls}`).length;

        const pane = boot("pane", "https://example.test/assets/knotis-wikilinks.js");
        const api = pane.window.KnotisWikilinks;
        const mark = api.renderIconToken("knotis-mark");
        if (!mark || !mark.includes('aria-label="Knotis"') || !mark.includes('viewBox="0 0 100 100"')) fail("custom icon did not render: " + mark);
        if (api.renderIconToken("octicons-not-real-24") !== null) fail("unknown octicon must not get a fallback icon");
        if (api.renderIconToken("smile") !== null) fail("ordinary emoji names must stay literal");
        if (!api.renderIconToken("lucide-not-in-map")) fail("existing family fallback changed");

        const expanded = api.expandIconShortcodesInHtml('Use :octicons-vscode-24: and :knotis-mark:, write <code>:knotis-mark:</code>, keep :smile: and 10:30:45 <a href="x:knotis-mark:y">link</a>');
        const holder = pane.window.document.createElement("div");
        holder.innerHTML = expanded;
        if (iconCount(holder, "knotis-mark") !== 1 || iconCount(holder, "octicons-vscode-24") !== 1) fail("inline expansion missed icons: " + expanded);
        if (holder.querySelector("code").textContent !== ":knotis-mark:") fail("inline code example was expanded: " + expanded);
        if (!holder.textContent.includes(":smile:") || !holder.textContent.includes("10:30:45")) fail("ordinary colon text changed: " + expanded);
        if (holder.querySelector("a").getAttribute("href") !== "x:knotis-mark:y") fail("attribute text was expanded: " + expanded);

        const slideLike = pane.window.document.createElement("div");
        slideLike.innerHTML = '<p id="prose">Open :octicons-vscode-24: then :knotis-mark:</p><p id="code"><code>:knotis-mark:</code></p><pre><code>:octicons-vscode-24:</code></pre>';
        const untouched = slideLike.querySelector("#code");
        api.expandIconShortcodesInRoot(slideLike);
        if (iconCount(slideLike.querySelector("#prose"), "knotis-mark") !== 1 || iconCount(slideLike.querySelector("#prose"), "octicons-vscode-24") !== 1) fail("root expansion missed icons: " + slideLike.innerHTML);
        if (slideLike.querySelector("#code") !== untouched || slideLike.querySelector("pre").textContent !== ":octicons-vscode-24:") fail("root expansion touched code: " + slideLike.innerHTML);

        const lines = [
          "- **Recommended:** :octicons-vscode-24: [VS Code](https://code.visualstudio.com/) with",
          "    - :knotis-mark: [Knotis VS Code extension](https://example.test/ext)",
          "- Literal: `:knotis-mark:`",
        ];
        const paneHtml = pane.window.document.createElement("div");
        paneHtml.innerHTML = pane.window.KnotisSectionRender.renderLines(lines, "getting-started/install/");
        if (iconCount(paneHtml, "knotis-mark") !== 1 || iconCount(paneHtml, "octicons-vscode-24") !== 1) fail("pane renderer missed icons: " + paneHtml.innerHTML);
        if (![...paneHtml.querySelectorAll("code")].some((code) => code.textContent === ":knotis-mark:")) fail("pane renderer expanded inline code: " + paneHtml.innerHTML);

        const search = boot("search", "https://example.test/assets/knotis-search.js");
        const searchHtml = search.window.document.createElement("div");
        searchHtml.innerHTML = search.window.__KnotisSearchTest.renderSnippetLines(lines, "", "getting-started/install/", []);
        if (iconCount(searchHtml, "knotis-mark") !== 1 || iconCount(searchHtml, "octicons-vscode-24") !== 1) fail("search snippet missed icons: " + searchHtml.innerHTML);
        if (![...searchHtml.querySelectorAll("code")].some((code) => code.textContent === ":knotis-mark:")) fail("search snippet expanded inline code: " + searchHtml.innerHTML);
        console.log("ok");
        process.exit(0);
        """
        script = (
            script.replace("__JSDOM__", str(jsdom))
            .replace("__CORE__", str(ASSETS_DIR / "knotis-core.js"))
            .replace("__WIKILINKS__", str(ASSETS_DIR / "knotis-wikilinks.js"))
            .replace("__SEARCH__", str(ASSETS_DIR / "knotis-search.js"))
        )
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_pane_mermaid_keeps_its_own_source_during_recovery(self) -> None:
        # Recovery fills a sourceless diagram from the page's diagrams by position within the
        # pane card, not within the page. A pane card whose diagram text is present but not yet
        # captured used to be overwritten with the page's first diagram.
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";

        const fail = (message) => { console.error(message); process.exit(1); };
        const FIRST = "flowchart TD\\n    A[\\"First\\"] --> B[\\"Second\\"]";
        const OTHER = "flowchart LR\\n    C[\\"Other\\"] --> D[\\"Diagram\\"]";
        const pageHtml = `<!DOCTYPE html><html><body><article class="md-content__inner">
          <pre class="mermaid"><code>${FIRST}</code></pre>
          <pre class="mermaid"><code>${OTHER}</code></pre>
        </article></body></html>`;
        const dom = new JSDOM(`<!DOCTYPE html><html><body>
          <main class="md-content"><article class="md-content__inner md-typeset"></article></main>
          <div id="card"><div class="wl-sec-mermaid"><div class="mermaid"></div></div></div>
          <div id="empty-card"><div class="wl-sec-mermaid"><div class="mermaid"></div></div></div>
        </body></html>`, { pretendToBeVisual: true, runScripts: "outside-only", url: "https://example.test/guide/a/" });
        const win = dom.window;
        win.requestAnimationFrame = (callback) => win.setTimeout(callback, 0);
        win.HTMLElement.prototype.scrollTo = function () {};
        win.matchMedia = win.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
        win.fetch = async (url) => String(url).includes("/guide/a/")
          ? { ok: true, status: 200, text: async () => pageHtml, json: async () => ({}) }
          : { ok: true, status: 200, text: async () => "", json: async () => ({}) };
        win.console.warn = () => {};
        win.eval(readFileSync("__CORE__", "utf8"));
        win.eval(readFileSync("__WIKILINKS__", "utf8"));
        const api = win.KnotisMermaid;
        if (!api?.recover) fail("KnotisMermaid.recover missing");

        const cardNode = win.document.querySelector("#card .mermaid");
        cardNode.textContent = OTHER;
        await api.recover(win.document.getElementById("card"));
        const kept = api.normalize(api.source(win.document.querySelector("#card .mermaid")));
        if (kept !== api.normalize(OTHER)) fail("pane diagram was replaced with: " + kept);

        await api.recover(win.document.getElementById("empty-card"));
        const filled = api.normalize(api.source(win.document.querySelector("#empty-card .mermaid")));
        if (filled !== api.normalize(FIRST)) fail("empty diagram was not recovered: " + filled);
        console.log("ok");
        process.exit(0);
        """
        script = (
            script.replace("__JSDOM__", str(jsdom))
            .replace("__CORE__", str(ASSETS_DIR / "knotis-core.js"))
            .replace("__WIKILINKS__", str(ASSETS_DIR / "knotis-wikilinks.js"))
        )
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_page_graph_modal_column_layout(self) -> None:
        # The page-graph modal lays concepts out in columns by level, like the concept graph,
        # instead of rings around the page node, where crowded levels overlapped.
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";

        const fail = (message) => { console.error(message); process.exit(1); };
        const dom = new JSDOM("<!DOCTYPE html><html><body><main class='md-content'></main></body></html>", {
          pretendToBeVisual: true, runScripts: "outside-only", url: "https://example.test/guide/a/",
        });
        const win = dom.window;
        win.requestAnimationFrame = (callback) => win.setTimeout(callback, 0);
        win.fetch = async () => ({ ok: true, status: 200, json: async () => ({}), text: async () => "" });
        win.matchMedia = win.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
        win.console.warn = () => {};
        win.eval(readFileSync("__CORE__", "utf8"));
        win.eval(readFileSync("__GRAPH__", "utf8"));
        const layout = win.Knotis?.layouts?.pageColumns;
        if (typeof layout !== "function") fail("Knotis.layouts.pageColumns missing");

        const PAGE = "guide/a/";
        const FONT = 14;
        const RADIUS = 18;
        // Build a page whose concept tree has `shape[i]` concepts at level i + 1.
        function buildPage(shape, extraLabelWords = 2) {
          const nodes = [{ id: `page:${PAGE}`, type: "page", label: "Guide A" }];
          const edges = [];
          const levelIds = [];
          shape.forEach((count, levelIndex) => {
            const ids = [];
            for (let i = 0; i < count; i += 1) {
              const id = `kw:l${levelIndex + 1}-${String(i).padStart(2, "0")}`;
              const words = Array.from({ length: extraLabelWords }, (_, w) => `word${w}`).join(" ");
              nodes.push({ id, type: "keyword", label: `item ${levelIndex + 1} ${i} ${words}` });
              ids.push(id);
              if (levelIndex === 0) {
                edges.push({ source: `page:${PAGE}`, target: id, relation: "page" });
              } else {
                const parents = levelIds[levelIndex - 1];
                const parent = parents[Math.floor((i * parents.length) / count)];
                edges.push({ source: parent, target: id, relation: "hierarchy", hierarchy_sources: { [PAGE]: { list: 1 } } });
              }
            }
            levelIds.push(ids);
          });
          return { nodes, edges, levelIds };
        }
        const options = (visibleIds) => ({
          visibleIds,
          radiusFor: (node) => (node.type === "page" ? 30 : RADIUS),
          fontSizeFor: () => FONT,
          wrapCharsFor: () => 26,
          maxLines: 3,
        });

        // Leaf runs may wrap into several curved columns, so the checks are geometric: every
        // visible node has its own box, each child sits further out than its parent, and on
        // each side the top-to-bottom order follows the parents' order.
        const labelBox = (result, n) => {
          const a = result.anchors.get(n.id);
          const r = n.type === "page" ? 30 : RADIUS;
          const w = Math.max(2 * r, String(n.label).length * FONT * 0.5);
          return { left: a.x - w / 2, right: a.x + w / 2, top: a.y - r, bottom: a.y + r + 4 + FONT * 1.1 };
        };
        function checkNoOverlap(result, nodes, label) {
          const boxes = nodes.map((n) => ({ id: n.id, box: labelBox(result, n) }));
          for (let i = 0; i < boxes.length; i += 1) {
            for (let j = i + 1; j < boxes.length; j += 1) {
              const a = boxes[i].box;
              const b = boxes[j].box;
              if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) {
                fail(`${label}: ${boxes[i].id} overlaps ${boxes[j].id}`);
              }
            }
          }
        }
        const sideOf = (result, id) => Math.sign(result.anchors.get(id).x - result.anchors.get(`page:${PAGE}`).x) || 1;
        const distOf = (result, id) => {
          const a = result.anchors.get(id);
          const p = result.anchors.get(`page:${PAGE}`);
          return Math.hypot(a.x - p.x, a.y - p.y);
        };

        function checkColumns(result, nodes, levelIds, label) {
          nodes.forEach((n) => {
            const a = result.anchors.get(n.id);
            if (!a || !Number.isFinite(a.x) || !Number.isFinite(a.y)) fail(`${label}: no anchor for ${n.id}`);
          });
          levelIds.forEach((ids, levelIndex) => {
            ids.forEach((id) => {
              if (result.levels.get(id) !== levelIndex + 1) fail(`${label}: ${id} level ${result.levels.get(id)} != ${levelIndex + 1}`);
              if (levelIndex === 0 && distOf(result, id) < 120) fail(`${label}: ${id} too close to the page node`);
            });
          });
          checkNoOverlap(result, nodes, label);
        }

        // Children follow their parents' order (top to bottom on each side), so tree edges do not
        // cross, and every child sits further from the page node than its parent.
        function checkOrder(result, edges, label) {
          const at = (id) => result.anchors.get(id);
          const parentOf = new Map(edges.filter((e) => e.relation === "hierarchy").map((e) => [e.target, e.source]));
          const byParentLevel = new Map();
          parentOf.forEach((parent, child) => {
            const outward = (id) => Math.abs(at(id).x - at(`page:${PAGE}`).x);
            if (outward(child) <= outward(parent)) fail(`${label}: ${child} is not further out than its parent`);
            const key = `${result.levels.get(child)}|${sideOf(result, child)}`;
            if (!byParentLevel.has(key)) byParentLevel.set(key, []);
            byParentLevel.get(key).push({ child, parent });
          });
          byParentLevel.forEach((pairs) => {
            pairs.sort((a, b) => at(a.child).y - at(b.child).y);
            for (let i = 1; i < pairs.length; i += 1) {
              if (at(pairs[i].parent).y < at(pairs[i - 1].parent).y - 0.5) {
                fail(`${label}: ${pairs[i].child} sits below ${pairs[i - 1].child} but its parent is above`);
              }
            }
          });
        }

        // A page like a typical module: 4 · 9 · 8, plus two nodes shown only on hover.
        const small = buildPage([4, 9, 8]);
        small.nodes.push({ id: "kw:hidden", type: "keyword", label: "hidden item" });
        small.nodes.push({ id: "page:guide/b/", type: "page", label: "Guide B" });
        small.edges.push({ source: small.levelIds[1][0], target: "kw:hidden", relation: "sibling" });
        small.edges.push({ source: "page:guide/b/", target: "kw:hidden", relation: "page" });
        const visibleSmall = new Set(small.nodes.map((n) => n.id).filter((id) => id !== "kw:hidden" && id !== "page:guide/b/"));
        const smallResult = layout(small.nodes, small.edges, 948, 594, PAGE, options(visibleSmall));
        checkColumns(smallResult, small.nodes.filter((n) => visibleSmall.has(n.id)), small.levelIds, "small");
        checkOrder(smallResult, small.edges, "small");
        const smallPage = smallResult.anchors.get(`page:${PAGE}`);
        const smallKeywords = small.nodes.filter((n) => visibleSmall.has(n.id) && n.type === "keyword");
        if (!smallKeywords.every((n) => smallResult.anchors.get(n.id).x > smallPage.x)) {
          fail("small page should read left to right from the page node");
        }
        if (smallResult.levels.has("kw:hidden")) fail("hidden node took a column slot");
        if (!smallResult.anchors.get("kw:hidden")) fail("hidden node has no parking place");

        // The small sidebar preview lays the page out exactly as the modal would (same box,
        // spacing, fonts and node sizes) and only shrinks it, so the two look alike. The modal's
        // graph area is estimated from the viewport; these sizes were measured in a browser.
        const modalBox = win.Knotis.layouts.pageModalBox;
        if (typeof modalBox !== "function") fail("Knotis.layouts.pageModalBox missing");
        [[1280, 1180, 1185, 961], [1760, 1000, 1640, 794]].forEach(([vw, vh, gw, gh]) => {
          const box = modalBox(vw, vh);
          if (Math.abs(box.width - gw) > 0.03 * gw || Math.abs(box.height - gh) > 0.03 * gh) {
            fail(`modal box for ${vw}x${vh} should be about ${gw}x${gh}, got ${box.width}x${box.height}`);
          }
        });
        if (win.Knotis.layouts.pagePreviewSpacing) fail("the preview should use the modal's spacing, not its own");
        // The renderer measures drawn label widths; the per-character guess is wider than most
        // text, so measured columns sit closer and the page fits larger. A measurer that gives
        // no number falls back to the guess.
        const measureText = (text) => String(text).length * FONT * 0.5;
        // A tall box, so width is what limits the fit.
        const guessedTall = layout(small.nodes, small.edges, 700, 1400, PAGE, options(visibleSmall));
        const measuredResult = layout(small.nodes, small.edges, 700, 1400, PAGE, { ...options(visibleSmall), measureText });
        checkNoOverlap(measuredResult, small.nodes.filter((n) => visibleSmall.has(n.id)), "measured");
        checkOrder(measuredResult, small.edges.filter((e) => visibleSmall.has(e.source) && visibleSmall.has(e.target)), "measured");
        if (!(measuredResult.fitScale > 1.05 * guessedTall.fitScale)) {
          fail(`measured labels should fit larger: ${measuredResult.fitScale} vs ${guessedTall.fitScale}`);
        }
        // When width limits the fit, rows spread into the spare height (never closer together),
        // so the graph fills the window instead of a band across its middle.
        const ySpan = (result) => {
          const ys = small.nodes.filter((n) => visibleSmall.has(n.id)).map((n) => result.anchors.get(n.id).y);
          return Math.max(...ys) - Math.min(...ys);
        };
        const unstretched = layout(small.nodes, small.edges, 700, 1400, PAGE, { ...options(visibleSmall), measureText, maxStretchY: 1 });
        if (!(ySpan(measuredResult) > 1.2 * ySpan(unstretched))) {
          fail(`spare height should spread the rows: ${ySpan(measuredResult)} vs ${ySpan(unstretched)}`);
        }
        if (Math.abs(measuredResult.fitScale - unstretched.fitScale) > 1e-9) fail("spreading rows must not change the fit");
        const brokenMeasure = layout(small.nodes, small.edges, 700, 1400, PAGE, { ...options(visibleSmall), measureText: () => NaN });
        if (Math.abs(brokenMeasure.fitScale - guessedTall.fitScale) > 1e-9) {
          fail(`a measurer without numbers should fall back to the guess: ${brokenMeasure.fitScale} vs ${guessedTall.fitScale}`);
        }

        // A large page: 9 · 20 · 33 · 15 · 4 is too tall for one side, so it splits left and right.
        const large = buildPage([9, 20, 33, 15, 4]);
        const largeResult = layout(large.nodes, large.edges, 948, 594, PAGE, options(null));
        checkColumns(largeResult, large.nodes, large.levelIds, "large");
        checkOrder(largeResult, large.edges, "large");
        const rootSides = large.levelIds[0].map((id) => sideOf(largeResult, id));
        if (!rootSides.includes(-1) || !rootSides.includes(1)) fail("large page should use both sides: " + rootSides);
        const counts = [-1, 1].map((side) => large.nodes.filter((n) => n.type === "keyword" && sideOf(largeResult, n.id) === side).length);
        if (Math.max(...counts) > 2 * Math.min(...counts)) fail(`large sides unbalanced: ${counts}`);

        // A bushy page, shaped like a long reference page: many concepts with a few leaves each,
        // and one deep branch. Straight columns are far too tall; leaf runs wrap into short
        // curved columns in the empty space of the deeper columns, so the page shows larger.
        const bushy = { nodes: [{ id: `page:${PAGE}`, type: "page", label: "Guide A" }], edges: [] };
        const hier = (source, target) => bushy.edges.push({ source, target, relation: "hierarchy", hierarchy_sources: { [PAGE]: { list: 1 } } });
        for (let r = 0; r < 10; r += 1) {
          const root = `kw:root ${String(r).padStart(2, "0")}`;
          bushy.nodes.push({ id: root, type: "keyword", label: `root ${r} word0 word1` });
          bushy.edges.push({ source: `page:${PAGE}`, target: root, relation: "page" });
          for (let c = 0; c < 5; c += 1) {
            const leaf = `kw:leaf ${r}-${c}`;
            bushy.nodes.push({ id: leaf, type: "keyword", label: `leaf ${r} ${c} word0 word1` });
            hier(root, leaf);
          }
        }
        let chainParent = "kw:root 00";
        for (let d = 0; d < 4; d += 1) {
          const id = `kw:deep ${d}`;
          bushy.nodes.push({ id, type: "keyword", label: `deep ${d} word0 word1` });
          hier(chainParent, id);
          chainParent = id;
        }
        const bushyResult = layout(bushy.nodes, bushy.edges, 1690, 820, PAGE, options(null));
        const bushyStraight = layout(bushy.nodes, bushy.edges, 1690, 820, PAGE, { ...options(null), packLeaves: false });
        checkColumns(bushyResult, bushy.nodes, [], "bushy");
        checkOrder(bushyResult, bushy.edges, "bushy");
        if (!bushyResult.packed) fail("bushy page should wrap its leaf runs");
        if (bushyStraight.packed) fail("packLeaves: false should keep one column per level");
        if (!(bushyResult.fitScale > 1.4 * bushyStraight.fitScale)) {
          fail(`wrapping leaf runs should let the bushy page fit much larger: ${bushyResult.fitScale} vs ${bushyStraight.fitScale}`);
        }

        // A run of leaves curves round its parent: the leaves furthest above and below it sit
        // nearer the page node than the leaf level with it.
        const fan = { nodes: [{ id: `page:${PAGE}`, type: "page", label: "Guide A" }, { id: "kw:hub", type: "keyword", label: "hub" }], edges: [] };
        fan.edges.push({ source: `page:${PAGE}`, target: "kw:hub", relation: "page" });
        for (let c = 0; c < 7; c += 1) {
          fan.nodes.push({ id: `kw:spoke ${c}`, type: "keyword", label: `spoke ${c}` });
          fan.edges.push({ source: "kw:hub", target: `kw:spoke ${c}`, relation: "hierarchy", hierarchy_sources: { [PAGE]: { list: 1 } } });
        }
        const fanResult = layout(fan.nodes, fan.edges, 1400, 900, PAGE, options(null));
        checkColumns(fanResult, fan.nodes, [], "fan");
        checkOrder(fanResult, fan.edges, "fan");
        const fanX = (id) => fanResult.anchors.get(id).x - fanResult.anchors.get(`page:${PAGE}`).x;
        if (!(fanX("kw:spoke 0") < fanX("kw:spoke 3") - 4 && fanX("kw:spoke 6") < fanX("kw:spoke 3") - 4)) {
          fail(`leaf run should curve round its parent: ${[0, 3, 6].map((c) => fanX(`kw:spoke ${c}`).toFixed(1))}`);
        }
        if (fanResult.packed) fail("a page that fits easily should not wrap its leaf runs");

        // Survey modes has a deep branch and three short siblings elsewhere. Packing those
        // siblings into a near-horizontal row makes them look like a chain.
        const survey = buildPage([2, 2, 2, 2]);
        const branch = survey.levelIds[0][1];
        const leaves = ["response rate", "unit nonresponse", "item nonresponse"].map(label => "kw:" + label);
        leaves.forEach(id => {
          survey.nodes.push({ id, type: "keyword", label: id.slice(3) });
          survey.edges.push({ source: branch, target: id, relation: "hierarchy", hierarchy_sources: { [PAGE]: { list: 1 } } });
        });
        const readable = layout(survey.nodes, survey.edges, 1380, 300, PAGE, options(null));
        const point = id => readable.anchors.get(id);
        const start = point(branch);
        for (const child of leaves) {
          const dx = point(child).x - start.x, dy = point(child).y - start.y;
          for (const other of leaves.filter(id => id !== child)) {
            const x = point(other).x - start.x, y = point(other).y - start.y;
            const t = Math.max(0, Math.min(1, (dx*x + dy*y) / (dx*dx + dy*dy)));
            if (Math.hypot(x - t*dx, y - t*dy) < RADIUS + 2) fail(child + " crosses " + other);
          }
        }
        // A second parent can connect two nodes in one column. Leave a clear path
        // past the intervening circle without changing the reading order.
        const multi = buildPage([1, 3, 3]);
        const [first, middle, last] = multi.levelIds[1];
        multi.edges.push({ source: first, target: last, relation: "hierarchy", hierarchy_sources: { [PAGE]: { list: 1 } } });
        const multiResult = layout(multi.nodes, multi.edges, 1200, 660, PAGE, options(null));
        const pos = id => multiResult.anchors.get(id);
        if (Math.abs(pos(middle).x - pos(first).x) < RADIUS + 2) fail("extra parent crosses the middle child");
        if (!(pos(first).y < pos(middle).y && pos(middle).y < pos(last).y)) fail("sibling order changed");
        checkNoOverlap(multiResult, multi.nodes, "secondary parent");

        // A leaf with one parent on each side sits below the page node, between its parents,
        // instead of next to one parent with a line across the whole graph to the other.
        const shared = buildPage([9, 20, 33, 15, 4]);
        const sharedId = "kw:shared leaf";
        shared.nodes.push({ id: sharedId, type: "keyword", label: "shared leaf" });
        const firstRoot = shared.levelIds[0][0];
        const lastRoot = shared.levelIds[0][shared.levelIds[0].length - 1];
        shared.edges.push({ source: firstRoot, target: sharedId, relation: "hierarchy", hierarchy_sources: { [PAGE]: { list: 1 } } });
        shared.edges.push({ source: lastRoot, target: sharedId, relation: "hierarchy", hierarchy_sources: { [PAGE]: { list: 1 } } });
        const sharedResult = layout(shared.nodes, shared.edges, 948, 594, PAGE, options(null));
        const at = (id) => sharedResult.anchors.get(id);
        const sharedPage = at(`page:${PAGE}`);
        if (sideOf(sharedResult, firstRoot) === sideOf(sharedResult, lastRoot)) {
          fail("shared test needs its two parents on opposite sides");
        }
        if (Math.abs(at(sharedId).x - sharedPage.x) > 1) fail(`shared leaf not centred under the page: ${at(sharedId).x} vs ${sharedPage.x}`);
        if (at(sharedId).y - sharedPage.y < 30 + 2 * RADIUS) fail(`shared leaf overlaps the page node: ${at(sharedId).y - sharedPage.y}`);
        checkColumns(sharedResult, shared.nodes, shared.levelIds, "shared");
        checkOrder(sharedResult, shared.edges.filter((e) => e.target !== sharedId), "shared");

        // Page order beats alphabetical order, and a concept with two parents on one side goes
        // under the parent that comes first on the page.
        const ordered = {
          nodes: [
            { id: `page:${PAGE}`, type: "page", label: "Guide A" },
            { id: "kw:zulu root", type: "keyword", label: "zulu root" },
            { id: "kw:alpha root", type: "keyword", label: "alpha root" },
            { id: "kw:zulu child", type: "keyword", label: "zulu child" },
            { id: "kw:alpha child", type: "keyword", label: "alpha child" },
            { id: "kw:common", type: "keyword", label: "common" },
          ],
          edges: [
            { source: `page:${PAGE}`, target: "kw:zulu root", relation: "page" },
            { source: `page:${PAGE}`, target: "kw:alpha root", relation: "page" },
            ...[["kw:zulu root", "kw:zulu child"], ["kw:alpha root", "kw:alpha child"],
              ["kw:alpha root", "kw:common"], ["kw:zulu root", "kw:common"]]
              .map(([source, target]) => ({ source, target, relation: "hierarchy", hierarchy_sources: { [PAGE]: { list: 1 } } })),
          ],
        };
        const pageOrder = new Map(["kw:zulu root", "kw:common", "kw:zulu child", "kw:alpha root", "kw:alpha child"]
          .map((id, index) => [id, index]));
        const orderedResult = layout(ordered.nodes, ordered.edges, 1400, 900, PAGE, { ...options(null), orderFor: pageOrder });
        const oy = (id) => orderedResult.anchors.get(id).y;
        if (orderedResult.twoSided) fail("ordered test expects one side");
        if (orderedResult.packed) fail("a page that fits easily should not wrap its leaf runs");
        if (!(oy("kw:zulu root") < oy("kw:alpha root"))) fail("roots not in page order");
        if (!(oy("kw:common") < oy("kw:zulu child"))) fail("children not in page order");
        if (!(oy("kw:common") < oy("kw:alpha child") && oy("kw:common") < oy("kw:alpha root"))) {
          fail("shared concept should sit under the parent that comes first on the page");
        }

        console.log("ok");
        process.exit(0);
        """
        script = (
            script.replace("__JSDOM__", str(jsdom))
            .replace("__CORE__", str(ASSETS_DIR / "knotis-core.js"))
            .replace("__GRAPH__", str(ASSETS_DIR / "knotis-graph.js"))
        )
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_graph_edges_share_the_light_and_dark_theme_colors(self) -> None:
        css = (ASSETS_DIR / "knotis-graph.css").read_text(encoding="utf-8")
        colors = [line.split(":", 1)[1].strip().rstrip(";") for line in css.splitlines()
                  if line.strip().startswith("--graph-edge-color:")]
        self.assertEqual(colors, ["rgba(0, 0, 0, 0.15)", "rgba(255, 255, 255, 0.15)"])

    def test_page_graph_square_labeled_preview_and_anchored_modal_labels(self) -> None:
        node, jsdom = _node(), _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import assert from "node:assert/strict";
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";
        const { window: win } = new JSDOM("<main class='md-content'></main>", {
          url: "https://example.test/guide/", runScripts: "outside-only", pretendToBeVisual: true,
        });
        const page = "guide/";
        const names = ["parent", "one", "two", "other"];
        const data = {
          nodes: [{ id: "page:guide/", type: "page", url: page, label: "Guide" },
            ...names.map(label => ({ id: "kw:" + label, type: "keyword", label, page_count: 1, occurrence_count: 1 }))],
          edges: [
            ["page:guide/", "kw:parent", "page"], ["page:guide/", "kw:other", "page"],
            ["kw:parent", "kw:one", "hierarchy"], ["kw:parent", "kw:two", "hierarchy"],
            ["kw:other", "kw:two", "hierarchy"],
            ["kw:one", "kw:two", "sibling"],
          ].map(([source, target, relation]) => ({ source, target, relation, weight: 1, pages: [page] })),
          meta: { knotis: { page_graph: { relations: { include: ["page", "hierarchy", "sibling"] } } } },
        };
        // The same hierarchy can be authored here and also appear in site-wide context.
        data.edges[2].pages = ["another/"];
        data.page_hierarchy_edges = [{ page, source: "kw:parent", target: "kw:one" }];
        win.fetch = async () => ({ ok: true, json: async () => win.JSON.parse(JSON.stringify(data)) });
        win.matchMedia = () => ({ matches: false, addEventListener() {} });
        Object.defineProperty(win.SVGSVGElement.prototype, "viewBox", {
          configurable: true, get: () => ({ baseVal: { x: 0, y: 0, width: 800, height: 600 } }),
        });
        win.SVGElement.prototype.getBBox = () => ({ x: -15, y: -15, width: 30, height: 30 });
        for (const file of ["d3.min.js", "knotis-core.js", "knotis-graph.js"]) {
          win.eval(readFileSync("__ASSETS__/" + file, "utf8"));
        }
        await new Promise(resolve => win.addEventListener("load", resolve, { once: true }));
        const style = win.document.createElement("style");
        style.textContent = readFileSync("__ASSETS__/knotis-graph.css", "utf8");
        win.document.head.append(style);
        const preview = win.document.createElement("div");
        preview.id = "page-graph-container";
        preview.className = "page-graph-container";
        Object.defineProperties(preview, { clientWidth: { value: 120 }, clientHeight: { value: 120 } });
        win.document.body.append(preview);
        await win.Knotis.initPageGraph();
        """ + PREVIEW_FIT_CHECK + """
        const previewLabels = [...preview.querySelectorAll(".graph-label")];
        assert.equal(previewLabels.length, data.nodes.length);
        for (const label of previewLabels) {
          assert.notEqual(label.getAttribute("opacity"), "0", "small preview labels must stay visible");
        }
        assert.equal(win.getComputedStyle(preview).aspectRatio, "1 / 1");

        const drawing = el => ({
          nodes: [...el.querySelectorAll(".graph-node")].map(n => [
            n.__data__.id, n.querySelector(".graph-node__circle").outerHTML,
            n.querySelector(".graph-label").outerHTML, n.querySelector(".graph-node-halo")?.outerHTML,
          ]),
          links: [...el.querySelectorAll(".graph-link")].map(link => [
            link.__data__.source.id, link.__data__.target.id, link.getAttribute("stroke-width"),
          ]),
        });
        const expected = drawing(preview);
        assert.equal(expected.links.length, data.edges.length);
        win.innerWidth = 1550;
        preview.dispatchEvent(new win.KeyboardEvent("keydown", { key: "Enter" }));
        const get = selector => win.document.querySelector("#graph-modal " + selector);
        const sibling = selector => [...get(".graph-modal__graph").querySelectorAll(selector)]
          .find(e => e.__data__.relation === "sibling");
        const wait = () => new Promise(resolve => win.setTimeout(resolve, 250));
        await wait();
        assert.equal(get(".graph-modal__graph").querySelectorAll(".graph-link").length,
          data.edges.length, "each page relationship must be drawn only once");
        checkCompactPreview(get(".graph-modal__graph"));
        assert.deepEqual(drawing(get(".graph-modal__graph")), expected, "keep labels and relationships after resize");
        const expandedPositions = () => [...get(".graph-modal__graph").querySelectorAll(".graph-node")]
          .map(n => n.getAttribute("transform"));
        const expanded = expandedPositions();
        win.document.dispatchEvent(new win.CustomEvent("knotis:close-graph-modal"));
        await win.Knotis.openPageGraph(page);
        assert.deepEqual(expandedPositions(), expanded, "the page tab restores the same expanded layout");
        const canvas = get(".graph-modal__graph > svg");
        const labels = [...canvas.querySelectorAll(".graph-label")];
        const placement = () => labels.map(label => [
          label.getAttribute("x"), label.getAttribute("y"), label.getAttribute("transform"),
          label.getAttribute("opacity"), label.getAttribute("display"),
        ]);
        assert.equal(labels.length, 5);
        const initial = placement();
        for (const direction of ["out", "in"]) {
          const previous = canvas.firstElementChild.getAttribute("transform");
          get(".graph-control-btn--zoom-" + direction).click();
          await wait();
          assert.notEqual(canvas.firstElementChild.getAttribute("transform"), previous);
          assert.deepEqual(placement(), initial, "zoom must only transform the canvas");
        }
        assert.equal(get(".graph-modal__header select"), null);
        assert.equal(get(".graph-modal__header input"), null);
        assert.equal(canvas.querySelectorAll(".graph-link[stroke-dasharray]").length, 0);
        assert.equal(sibling(".graph-link").style.visibility, "visible");
        assert.equal(sibling(".graph-link-hit").getAttribute("pointer-events"), "all");
        get(".graph-text-control").click();
        win.document.dispatchEvent(new win.KeyboardEvent("keydown", { key: "Escape" }));
        assert.ok(get(".graph-modal__graph"));
        assert.ok(!win.document.querySelector("#graph-text-modal"));
        win.close();
        """
        script = script.replace("__JSDOM__", str(jsdom)).replace("__ASSETS__", str(ASSETS_DIR))
        result = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])

    def test_concept_graph_layout_keeps_children_beside_their_parent(self) -> None:
        # Each concept-graph column is ordered by where its parents sit, so a concept's children
        # stay together beside it. Alphabetical order interleaved two parents' children, crossed
        # their lines, and the forces then pushed labels onto each other.
        node = _node()
        jsdom = _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";

        const fail = (message) => { console.error(message); process.exit(1); };
        const dom = new JSDOM("<!DOCTYPE html><html><body></body></html>", {
          pretendToBeVisual: true, runScripts: "outside-only", url: "https://example.test/guide/a/",
        });
        const win = dom.window;
        win.requestAnimationFrame = (callback) => win.setTimeout(callback, 0);
        win.fetch = async () => ({ ok: true, status: 200, json: async () => ({}), text: async () => "" });
        win.matchMedia = win.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
        win.console.warn = () => {};
        win.eval(readFileSync("__CORE__", "utf8"));
        win.eval(readFileSync("__GRAPH__", "utf8"));
        const layout = win.Knotis?.layouts?.conceptColumns;
        if (typeof layout !== "function") fail("Knotis.layouts.conceptColumns missing");

        // target → alpha, beta; alpha → a-zulu, b-yankee; beta → a-xray, b-whiskey. Alphabetical
        // order would interleave: a-xray, a-zulu, b-whiskey, b-yankee.
        const kw = (label) => ({ id: `kw:${label}`, type: "keyword", label });
        const nodes = [
          { id: "cat:lectures", type: "category", label: "Lectures" },
          { id: "page:guide/a/", type: "page", label: "Guide A" },
          kw("target"), kw("alpha"), kw("beta"), kw("a-zulu"), kw("b-yankee"), kw("a-xray"), kw("b-whiskey"),
        ];
        const hier = (source, target) => ({ source: `kw:${source}`, target: `kw:${target}`, relation: "hierarchy" });
        const edges = [
          { source: "cat:lectures", target: "page:guide/a/", relation: "nav" },
          { source: "page:guide/a/", target: "kw:target", relation: "page" },
          hier("target", "alpha"), hier("target", "beta"),
          hier("alpha", "a-zulu"), hier("alpha", "b-yankee"),
          hier("beta", "a-xray"), hier("beta", "b-whiskey"),
        ];
        const result = layout(nodes, edges, 1400, 900, "target");
        const y = (label) => result.anchors.get(`kw:${label}`).y;
        if (!(y("alpha") < y("beta"))) fail("parents should keep alphabetical order");
        const alphaKids = [y("a-zulu"), y("b-yankee")];
        const betaKids = [y("a-xray"), y("b-whiskey")];
        if (!(Math.max(...alphaKids) < Math.min(...betaKids))) {
          fail(`children should sit beside their own parent: alpha ${alphaKids}, beta ${betaKids}`);
        }
        // Within one parent, siblings stay alphabetical.
        if (!(y("a-zulu") < y("b-yankee") && y("a-xray") < y("b-whiskey"))) fail("siblings should stay alphabetical");
        console.log("ok");
        process.exit(0);
        """
        script = (
            script.replace("__JSDOM__", str(jsdom))
            .replace("__CORE__", str(ASSETS_DIR / "knotis-core.js"))
            .replace("__GRAPH__", str(ASSETS_DIR / "knotis-graph.js"))
        )
        result = subprocess.run(
            [node, "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_concept_graph_preview_compacts_the_expanded_layout(self) -> None:
        node, jsdom = _node(), _jsdom_entry()
        if node is None or jsdom is None:
            self.skipTest("node/jsdom runtime is unavailable")
        script = """
        import assert from "node:assert/strict";
        import { JSDOM } from "__JSDOM__";
        import { readFileSync } from "node:fs";
        const { window: win } = new JSDOM("<main></main><div id='preview'></div>", {
          pretendToBeVisual: true, runScripts: "outside-only", url: "https://example.test/guide/",
        });
        const names = ["target", "alpha", "beta", "a", "b", "c", "d", "e", "f", "g"];
        const data = {
          nodes: [{ id: "page:guide/", type: "page", url: "guide/", label: "Guide" },
            ...names.map(label => ({ id: "kw:" + label, type: "keyword", label, page_count: 1 }))],
          edges: [["page:guide/", "kw:target", "page"],
            ...names.slice(1).map((label, i) => [
              "kw:" + (i < 2 ? "target" : i % 2 ? "alpha" : "beta"), "kw:" + label, "hierarchy",
            ])].map(([source, target, relation]) => ({ source, target, relation, pages: ["guide/"], weight: 1 })),
        };
        win.fetch = async () => ({ ok: true, json: async () => win.JSON.parse(JSON.stringify(data)) });
        win.matchMedia = () => ({ matches: false, addEventListener() {} });
        Object.defineProperty(win.SVGSVGElement.prototype, "viewBox", {
          get: () => ({ baseVal: { x: 0, y: 0, width: 800, height: 600 } }),
        });
        win.SVGElement.prototype.getBBox = function () {
          return { x: -60, y: Number(this.getAttribute("y")), width: 120, height: 40 };
        };
        for (const file of ["d3.min.js", "knotis-core.js", "knotis-graph.js"]) {
          win.eval(readFileSync("__ASSETS__/" + file, "utf8"));
        }
        const preview = win.document.getElementById("preview");
        Object.defineProperties(preview, { clientWidth: { value: 300 }, clientHeight: { value: 160 } });
        await win.Knotis.renderConceptGraphPreview(preview, "target");
        """ + PREVIEW_FIT_CHECK + """
        const drawing = el => ({
          nodes: [...el.querySelectorAll(".graph-node")].map(n => [
            n.__data__.id, n.querySelector(".graph-node__circle").getAttribute("r"),
            n.querySelector(".graph-label").outerHTML, n.querySelector(".graph-node-halo")?.outerHTML,
          ]),
          edges: [...el.querySelectorAll(".graph-link")].map(e => [e.__data__.source.id, e.__data__.target.id]),
        });
        const initial = drawing(preview);
        assert.equal(initial.nodes.length, data.nodes.length);
        assert.equal(initial.edges.length, data.edges.length);
        // Opening after a window resize must still use the arrangement the user clicked.
        win.innerWidth = 1550;
        preview.dispatchEvent(new win.KeyboardEvent("keydown", { key: "Enter" }));
        const modal = win.document.querySelector("#graph-modal .graph-modal__graph");
        checkCompactPreview(modal);
        assert.deepEqual(drawing(modal), initial);
        const positions = el => [...el.querySelectorAll(".graph-node")].map(n => n.getAttribute("transform"));
        const expanded = positions(modal);
        win.document.dispatchEvent(new win.CustomEvent("knotis:close-graph-modal"));
        win.document.dispatchEvent(new win.CustomEvent("knotis:open-concept-graph", {
          detail: { keyword: "target", preview },
        }));
        await new Promise(resolve => win.setTimeout(resolve, 20));
        assert.deepEqual(positions(win.document.querySelector("#graph-modal .graph-modal__graph")), expanded,
          "the pane button restores the same expanded layout");
        win.close();
        """
        script = script.replace("__JSDOM__", str(jsdom)).replace("__ASSETS__", str(ASSETS_DIR))
        result = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr[:1800])

    def test_sticky_table_header_styles_are_gated_by_root_attribute(self) -> None:
        css = (ASSETS_DIR / "knotis-content.css").read_text(encoding="utf-8")
        start = css.index("knotis-sticky-table-headers.js")
        sticky_css = css[start:css.index("@keyframes knotis-sticky-head-shift", start)]
        selectors = [line for line in sticky_css.splitlines() if "table[data-sticky-head]" in line]
        self.assertTrue(selectors)
        for selector in selectors:
            self.assertIn(':root[data-knotis-sticky-table-headers="true"] .md-content__inner', selector)


if __name__ == "__main__":
    unittest.main()
