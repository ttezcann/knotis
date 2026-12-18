(function () {
  "use strict";

  // A Knotis script that fails to load (dropped connection, cut-off transfer) would stay
  // missing for the whole visit: instant navigation swaps page content without re-running
  // scripts. Load it again under a new URL, so a bad cached copy is not reused either: once
  // at once, and once more on the next page if that also fails.
  const SCRIPT_RETRY_PARAM = "knotis-retry";
  const MAX_SCRIPT_RETRIES = 2;
  const CORE_SCRIPT_SRC =
    document.currentScript?.src || document.querySelector('script[src*="knotis-core.js"]')?.src || "";
  const scriptRetriesUsed = new Map();
  const scriptRetriesForNextPage = new Set();

  function scriptRetryBase(src) {
    const url = new URL(src, location.href);
    url.searchParams.delete(SCRIPT_RETRY_PARAM);
    return url.href;
  }

  // Only scripts in core's own folder: in legacy sites that folder is `assets/`, whose
  // subfolders hold Zensical's own bundle.
  function isKnotisAssetScript(src) {
    if (!CORE_SCRIPT_SRC || !src) return false;
    try {
      return new URL(".", scriptRetryBase(src)).href === new URL(".", CORE_SCRIPT_SRC).href;
    } catch (err) {
      console.warn("[knotis] could not compare script URL", src, err);
      return false;
    }
  }

  function scriptName(base) {
    return base.split("?")[0].split("/").pop();
  }

  function retryKnotisScript(base) {
    const used = scriptRetriesUsed.get(base) || 0;
    const name = scriptName(base);
    scriptRetriesUsed.set(base, used + 1);
    const url = new URL(base);
    url.searchParams.set(SCRIPT_RETRY_PARAM, String(used + 1));
    console.warn(`[knotis] ${name} failed to load; loading it again (${used + 1}/${MAX_SCRIPT_RETRIES})`);
    const script = document.createElement("script");
    script.src = url.href;
    // Retried scripts run in the order they failed, like the original tags.
    script.async = false;
    document.head.appendChild(script);
  }

  function onScriptLoadError(event) {
    const script = event.target;
    if (script?.tagName !== "SCRIPT" || !isKnotisAssetScript(script.src)) return;
    const base = scriptRetryBase(script.src);
    const used = scriptRetriesUsed.get(base) || 0;
    if (used === 0) retryKnotisScript(base);
    else if (used >= MAX_SCRIPT_RETRIES) {
      console.error(`[knotis] ${scriptName(base)} could not be loaded after ${used} retries`);
    } else scriptRetriesForNextPage.add(base);
  }

  function retryFailedScriptsForNewPage() {
    const pending = Array.from(scriptRetriesForNextPage);
    scriptRetriesForNextPage.clear();
    pending.forEach(retryKnotisScript);
  }

  // Load errors do not bubble, so listen in the capture phase.
  window.addEventListener("error", onScriptLoadError, true);

  function isPlainObject(value) {
    return Boolean(value) && typeof value === "object" && !Array.isArray(value);
  }

  function deepClone(value) {
    if (Array.isArray(value)) return value.map((item) => deepClone(item));
    if (isPlainObject(value)) {
      return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, deepClone(item)]));
    }
    return value;
  }

  function deepMerge(base, ...overrides) {
    const result = deepClone(base);
    overrides.forEach((override) => {
      if (!isPlainObject(override)) return;
      Object.entries(override).forEach(([key, value]) => {
        if (isPlainObject(value) && isPlainObject(result[key])) result[key] = deepMerge(result[key], value);
        else result[key] = deepClone(value);
      });
    });
    return result;
  }

  function fetchJsonNoStore(url) {
    return fetch(url, { cache: "no-store" });
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  const KEY_CHORD_LABELS = {
    ctrl: "Ctrl",
    control: "Ctrl",
    cmd: "Cmd",
    command: "Cmd",
    alt: "Alt",
    option: "Option",
    shift: "Shift",
    enter: "Enter",
    return: "Return",
    tab: "Tab",
    esc: "Esc",
    escape: "Esc",
    space: "Space",
  };

  
  function renderKeyChordHtml(content) {
    const parts = String(content || "").split("+").map((part) => part.trim()).filter(Boolean);
    if (!parts.length) return "";
    const rendered = parts.map((part) => {
      const lower = part.toLowerCase();
      const label = KEY_CHORD_LABELS[lower] || (part.length === 1 ? part.toUpperCase() : part);
      return `<kbd class="key-${lower.replace(/[^a-z0-9]+/g, "-")}">${escapeHtml(label)}</kbd>`;
    }).join('<span class="wl-key-sep">+</span>');
    return `<span class="keys">${rendered}</span>`;
  }

  const MOC_NAV_STATE_PREFIX = "knotis:moc-nav:";

  function mocNavStorageKey(input) {
    const key = String(input?.dataset?.knotisMocNavKey || "").trim();
    return key ? `${MOC_NAV_STATE_PREFIX}${key}` : "";
  }

  function syncMocNavExpandedState(input) {
    if (!input) return;
    const nav = input.closest(".md-nav__item")?.querySelector(":scope > nav.md-nav");
    if (nav) nav.setAttribute("aria-expanded", input.checked ? "true" : "false");
  }

  function initMocNavPersistence(root = document) {
    const inputs = root.querySelectorAll?.("input.md-nav__toggle[data-knotis-moc-nav-key]") || [];
    inputs.forEach((input) => {
      const storageKey = mocNavStorageKey(input);
      if (!storageKey) return;
      try {
        const saved = localStorage.getItem(storageKey);
        if (saved === "expanded") input.checked = true;
        else if (saved === "collapsed") input.checked = false;
      } catch (_err) {
        
      }
      syncMocNavExpandedState(input);
      if (input.dataset.knotisMocNavBound === "true") return;
      input.dataset.knotisMocNavBound = "true";
      input.addEventListener("change", () => {
        try {
          localStorage.setItem(storageKey, input.checked ? "expanded" : "collapsed");
        } catch (_err) {
          
        }
        syncMocNavExpandedState(input);
      });
    });
  }

  function initGeneratedAccessibility(root = document) {
    root.querySelectorAll?.('.md-progress[data-md-component="progress"]').forEach((progress) => {
      if (!progress.hasAttribute("aria-label") && !progress.hasAttribute("aria-labelledby")) {
        progress.setAttribute("aria-label", "Reading progress");
      }
    });
    root.querySelectorAll?.(".md-overlay[for]").forEach((overlay) => {
      overlay.removeAttribute("aria-label");
      overlay.removeAttribute("role");
    });
    root.querySelectorAll?.('label.md-header__button[for][aria-label]').forEach((control) => {
      control.setAttribute("role", "button");
    });
    root.querySelectorAll?.('a[id^="__codelineno-"]').forEach((anchor) => {
      if (!anchor.hasAttribute("href")) {
        anchor.removeAttribute("aria-label");
        return;
      }
      if (anchor.textContent.trim() || anchor.hasAttribute("aria-label") || anchor.hasAttribute("aria-labelledby")) return;
      const line = anchor.id.match(/-(\d+)$/)?.[1];
      if (line) anchor.setAttribute("aria-label", `Code line ${line}`);
    });
  }

  function initKnotisCorePageEnhancements() {
    initMocNavPersistence(document);
    initGeneratedAccessibility(document);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initKnotisCorePageEnhancements);
  } else {
    initKnotisCorePageEnhancements();
  }

  if (window.document$ && typeof window.document$.subscribe === "function") {
    let first = true;
    window.document$.subscribe(() => {
      if (first) { first = false; return; }
      initKnotisCorePageEnhancements();
      retryFailedScriptsForNewPage();
    });
  }

  // Pane and search previews read Markdown directly, before the page renderer
  // has protected pipes inside wikilinks, escaped text and code spans.
  function splitTableCells(line) {
    const row = line.trim().replace(/^\||\|$/g, "");
    const cells = [];
    let start = 0;
    for (const token of row.matchAll(/(`+).*?\1|\[\[[^\]]+\]\]|\\\||\|/g)) {
      if (token[0] !== "|") continue;
      cells.push(row.slice(start, token.index).trim());
      start = token.index + 1;
    }
    cells.push(row.slice(start).trim());
    return cells;
  }

  window.KnotisCore = {
    splitTableCells,
    isPlainObject,
    deepClone,
    deepMerge,
    fetchJsonNoStore,
    escapeHtml,
    renderKeyChordHtml,
    initMocNavPersistence,
    initGeneratedAccessibility,
  };
  // Scripts that ran while core was missing wait for this to start.
  window.dispatchEvent(new Event("knotis:core-ready"));
})();
