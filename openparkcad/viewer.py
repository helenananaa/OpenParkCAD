"""Offline HTML/SVG/JS viewer for review-bundle-1. Does not execute bundle strings."""

from __future__ import annotations

import json
from html import escape
from pathlib import Path
from typing import Any

ASSETS_DIR = Path(__file__).resolve().parent / "viewer_assets"


def write_review_html(bundle: dict[str, Any], path: str | Path) -> None:
    if bundle.get("version") != "review-bundle-1":
        raise ValueError("review bundle version must be review-bundle-1")
    target = Path(path)
    js_name = "review.js"
    css_name = "review.css"
    for asset_name in (js_name, css_name):
        asset_target = target.parent / asset_name
        if (target.name.casefold() == asset_name or target.resolve() == asset_target.resolve()
                or (target.exists() and asset_target.exists() and target.samefile(asset_target))):
            raise ValueError(f"review HTML output conflicts with viewer asset {asset_name}")
    js_source = ASSETS_DIR / js_name
    css_source = ASSETS_DIR / css_name
    if not js_source.is_file() or not css_source.is_file():
        raise FileNotFoundError("viewer assets are missing from the installed package")
    encoded = json.dumps(bundle, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c").replace(">", "\\u003e")
    title = escape(str((bundle.get("site") or {}).get("name") or "OpenParkCAD review"))
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>{title}</title>
  <link rel="stylesheet" href="{escape(css_name)}"/>
</head>
<body>
  <header>
    <h1>{title}</h1>
    <p id="status-line"></p>
    <p id="skeleton-line"></p>
  </header>
  <div id="toolbar">
    <label>Candidate <select id="candidate-select"></select></label>
    <label><input type="checkbox" id="layer-aisles" checked/> aisles</label>
    <label><input type="checkbox" id="layer-stalls" checked/> stalls</label>
    <label id="graph-label" hidden><input type="checkbox" id="layer-graph" checked/> road graph</label>
    <label id="change-label" hidden><input type="checkbox" id="layer-changes" checked/> compare parent</label>
    <label id="space-label" hidden><input type="checkbox" id="layer-space"/> unassigned area</label>
    <label><input type="checkbox" id="layer-journeys" checked/> journeys</label>
    <label><input type="checkbox" id="layer-failures" checked/> failures</label>
    <button type="button" id="play-journey">Play stall journey</button>
  </div>
  <div id="graph-summary" aria-live="polite" hidden></div>
  <div id="layout">
    <svg id="scene" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"></svg>
    <aside id="details">
      <section id="inspection" hidden>
        <p id="object-label"></p>
        <h2 id="object-title"></h2>
        <div id="object-info"></div>
        <p id="object-hint"></p>
      </section>
      <details id="raw-details" open>
        <summary>Details</summary>
        <pre id="detail-text"></pre>
      </details>
    </aside>
  </div>
  <script type="application/json" id="review-bundle">{encoded}</script>
  <script src="{escape(js_name)}"></script>
</body>
</html>
"""
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")
    (target.parent / js_name).write_text(js_source.read_text(encoding="utf-8"), encoding="utf-8")
    (target.parent / css_name).write_text(css_source.read_text(encoding="utf-8"), encoding="utf-8")
