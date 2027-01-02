// Translation. English is written in the code; another language is a file in languages/ with the
// English text as key ({} = a value). Texts are swapped as they appear on the page; what has no
// entry stays English. Device names and other data are not in the files, so they stay as they are.
"use strict";

// every language there is a file for: its own name and its flag (static/flags/<code>.svg)
const LANGUAGE_NAMES = { en: ["English", "gb"], de: ["Deutsch", "de"], es: ["Español", "es"], it: ["Italiano", "it"],
  "pt-BR": ["Português (Brasil)", "br"], "pt-PT": ["Português (Portugal)", "pt"], "zh-CN": ["简体中文", "cn"],
  fr: ["Français", "fr"], vi: ["Tiếng Việt", "vn"], nl: ["Nederlands", "nl"], pl: ["Polski", "pl"], ja: ["日本語", "jp"], ko: ["한국어", "kr"] };
const LANGUAGES = Object.keys(LANGUAGE_NAMES);
const LANG = (() => {
  try { const l = localStorage.getItem("lang"); return LANGUAGES.includes(l) ? l : "en"; } catch { return "en"; }
})();
// dates and times follow the chosen language; in English the browser's own habits stay
const DATE_LOCALE = LANG === "en" ? [] : LANG;

// a text with a name in it ("Fold {}"): the name may be anything, so the page cannot tell it from a text
const said = (template, name) => ((typeof window !== "undefined" && window.translated) || String)(template).replace("{}", () => name);

// -> function(text) giving the translation, or the text itself
function translator(entries) {
  const exact = new Map(), patterns = [];
  const letters = (s) => (s.match(/\p{L}/gu) || []).length;
  for (const [english, other] of Object.entries(entries)) {
    if (english === other) continue;
    exact.set(english, other);                                  // also a text with {} asked for as it is, see said()
    if (!english.includes("{}")) continue;
    const parts = english.split("{}");
    const weight = letters(parts.join(""));
    if (!weight) continue;
    const match = new RegExp(`^${parts.map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("([\\s\\S]*?)")}$`);
    patterns.push({ match, other, weight, head: parts[0] });
  }
  patterns.sort((a, b) => b.weight - a.weight);                 // the most specific one wins
  const look = (text, depth) => {
    const known = exact.get(text);
    if (known !== undefined) return known;
    if (depth > 2 || text.length > 600) return null;
    for (const p of patterns) {
      if (!text.startsWith(p.head)) continue;
      const found = p.match.exec(text);
      if (!found) continue;
      const values = found.slice(1);
      // a pattern with hardly any words must not catch names: its values need a number or be texts themselves
      if (p.weight < 6 && !values.every((v) => !v || /\d/.test(v) || exact.has(v))) continue;
      let i = 0;
      return p.other.replace(/\{\}/g, () => {
        const [, lead, value] = /^(\s*)([\s\S]*)$/.exec(values[i++] || "");
        return lead + (look(value, depth + 1) ?? value);
      });
    }
    return null;
  };
  const seen = new Map();             // tables repeat the same words over and over
  return (text) => {
    const [, lead, body, tail] = /^(\s*)([\s\S]*?)(\s*)$/.exec(text);
    if (!body) return text;
    let found = seen.get(body);
    if (found === undefined) {
      found = look(body.replace(/\s+/g, " "), 0);
      if (seen.size > 5000) seen.clear();
      seen.set(body, found);
    }
    return found === null ? text : `${lead}${found}${tail}`;
  };
}

if (LANG !== "en" && typeof document !== "undefined") {
  document.documentElement.lang = LANG;
  const version = (/\?.*$/.exec(document.currentScript?.src || "") || [""])[0];
  fetch(`static/languages/${LANG}.json${version}`).then((r) => (r.ok ? r.json() : {})).then((entries) => {
    const tr = translator(entries);
    window.translated = tr;                                   // for a text built out of parts
    for (const name of ["alert", "confirm", "prompt"]) {      // the browser's own windows are not part of the page
      const plain = window[name].bind(window);
      window[name] = (message, ...rest) => {             // the whole message if it is known, else line by line
        const text = String(message), whole = tr(text);
        const shown = whole !== text ? whole : text.split("\n").map(tr).join("\n");
        return plain(shown, ...rest);
      };
    }
    const ATTRS = ["title", "placeholder", "aria-label"];
    const kept = (node) => !!node.closest?.("[translate=no], script, style, textarea");
    const text = (node) => {
      if (!node.parentElement || kept(node.parentElement)) return;
      const next = tr(node.nodeValue);
      if (next !== node.nodeValue) node.nodeValue = next;
    };
    const attribute = (el, name) => {
      const value = el.getAttribute(name);
      if (value === null || kept(el)) return;
      const next = tr(value);
      if (next !== value) el.setAttribute(name, next);
    };
    const walk = (node) => {
      if (node.nodeType === Node.TEXT_NODE) { text(node); return; }
      if (node.nodeType !== Node.ELEMENT_NODE) return;
      for (const name of ATTRS) if (node.hasAttribute(name)) attribute(node, name);
      node.childNodes.forEach(walk);
    };
    new MutationObserver((records) => {
      for (const r of records) {
        if (r.type === "childList") r.addedNodes.forEach(walk);
        else if (r.type === "characterData") text(r.target);
        else attribute(r.target, r.attributeName);
      }
    }).observe(document.documentElement, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
    walk(document.body);
  }).catch(() => {});                                           // no file: English
}

if (typeof module !== "undefined") module.exports = { translator };      // for the tests
