#!/usr/bin/env python3
"""
Sym-Visualizer — find every symlink under a root and report where they point.

Produces three artifacts in the output directory:
  - symlinks.md    : human-readable report grouped by location, broken links flagged
  - symlinks.csv   : flat table (path, target, status, ...) for spreadsheets
  - symlinks.html  : self-contained interactive force-directed graph (no internet needed)

Usage:
  python3 sym_visualizer.py [--root PATH] [--out DIR] [--exclude GLOB ...]
                            [--include-noise] [--max-graph N] [--quiet]

Defaults: scans $HOME, excludes machine-generated noise (caches, sandboxes,
package-manager internals) using an OS-appropriate exclude set chosen at
runtime, writes to ./sym-report. Runs on macOS, Linux, and Windows.
"""
from __future__ import annotations

import argparse
import csv
import fnmatch
import html
import json
import os
import sys
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

# Directories that are almost always machine-generated symlink farms, not
# something a human created or cares to audit. Patterns are matched against the
# full path with forward slashes (see is_excluded), so they work on every OS.
# The set is split into cross-platform noise plus per-OS additions, picked at
# runtime by default_excludes() — nothing here is specific to the dev's machine.
_COMMON_EXCLUDES = [
    "*/node_modules/*",
    "*/.git/*",
    "*/.cache/*",
    "*/.npm/_*",
    "*/.bun/install/*",
    "*/uv/*",
    "*/.nvm/versions/*",
    "*/.pyenv/versions/*",
    "*/.volta/tools/*",
    "*/plugin-runtime-deps/*",
]
_MACOS_EXCLUDES = [
    "*/.Trash/*",
    "*/Library/Containers/*",
    "*/Library/Caches/*",
    "*/Library/Group Containers/*",
    "*/.lmstudio/*",
    "*/.hermes/*",
    "*/.langflow/*",
]
_LINUX_EXCLUDES = [
    "*/.local/share/Trash/*",
    "*/.var/app/*",      # flatpak per-app data
    "*/snap/*",          # snap revisions
]
_WINDOWS_EXCLUDES = [
    "*/AppData/Local/Temp/*",
    "*/AppData/Local/Packages/*",
    "*/AppData/Local/Microsoft/*",
    "*/AppData/Roaming/npm-cache/*",
    "*/[$]Recycle.Bin/*",
]


def default_excludes(plat: str | None = None) -> list[str]:
    """Cross-platform noise excludes plus the additions for the current OS."""
    plat = plat if plat is not None else sys.platform
    ex = list(_COMMON_EXCLUDES)
    if plat == "darwin":
        ex += _MACOS_EXCLUDES
    elif plat.startswith("win"):
        ex += _WINDOWS_EXCLUDES
    else:  # linux, *bsd, and other unixes
        ex += _LINUX_EXCLUDES
    return ex


def prune_basenames(plat: str | None = None) -> set[str]:
    """Directory basenames pruned outright (walk never descends into them)."""
    plat = plat if plat is not None else sys.platform
    base = {"node_modules", ".git"}
    if plat == "darwin":
        base.add(".Trash")
    elif plat.startswith("win"):
        base.add("$Recycle.Bin")
    return base


def is_excluded(path: str, excludes: list[str]) -> bool:
    # Normalize Windows backslashes so the forward-slash glob patterns match.
    p = path.replace("\\", "/")
    return any(fnmatch.fnmatch(p, pat) for pat in excludes)


def scan(root: str, excludes: list[str], quiet: bool) -> list[dict]:
    root = os.path.abspath(os.path.expanduser(root))
    pruned = prune_basenames()
    found: list[dict] = []
    seen = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        # Prune noisy directories in place so os.walk never descends into them.
        dirnames[:] = [
            d for d in dirnames
            if d not in pruned
            and not is_excluded(os.path.join(dirpath, d), excludes)
        ]
        # A symlink can be reported as either a "dir" or "file" by walk; check both.
        for name in list(dirnames) + filenames:
            full = os.path.join(dirpath, name)
            if not os.path.islink(full):
                continue
            if is_excluded(full, excludes):
                continue
            seen += 1
            if not quiet and seen % 500 == 0:
                print(f"  ...{seen} symlinks", file=sys.stderr)
            found.append(describe_link(full, root))
    found.sort(key=lambda r: r["path"].lower())
    return found


def describe_link(full: str, root: str) -> dict:
    try:
        raw = os.readlink(full)
    except OSError:
        raw = ""
    # Resolve the target relative to the link's own directory if it is relative.
    if raw and not os.path.isabs(raw):
        resolved = os.path.normpath(os.path.join(os.path.dirname(full), raw))
    else:
        resolved = os.path.normpath(raw) if raw else ""
    exists = os.path.exists(full)  # follows the link; False => broken
    if not exists:
        target_type = "broken"
    elif os.path.isdir(full):
        target_type = "dir"
    else:
        target_type = "file"
    home = os.path.expanduser("~")
    rel = os.path.relpath(full, root)
    group = rel.split(os.sep)[0] if os.sep in rel else "(root)"
    internal = bool(resolved) and (resolved == root or resolved.startswith(root + os.sep))
    return {
        "path": full,
        "path_display": full.replace(home, "~"),
        "rel": rel,
        "group": group,
        "target_raw": raw,
        "target_resolved": resolved,
        "target_display": resolved.replace(home, "~"),
        "status": "ok" if exists else "broken",
        "target_type": target_type,
        "scope": "internal" if internal else "external",
    }


def write_csv(rows: list[dict], path: str) -> None:
    cols = ["path_display", "target_display", "status", "target_type",
            "scope", "group", "target_raw", "path", "target_resolved"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})


def write_markdown(rows: list[dict], path: str, root: str, ts: str,
                   excludes: list[str]) -> None:
    total = len(rows)
    broken = [r for r in rows if r["status"] == "broken"]
    external = [r for r in rows if r["scope"] == "external"]
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(r["group"], []).append(r)

    lines = []
    lines.append("# Symlink Map\n")
    lines.append(f"- **Root scanned:** `{root}`")
    lines.append(f"- **Generated:** {ts}")
    lines.append(f"- **Total symlinks:** {total}")
    lines.append(f"- **Broken:** {len(broken)}")
    lines.append(f"- **Point outside root:** {len(external)}")
    lines.append(f"- **Top-level locations:** {len(groups)}\n")

    if broken:
        lines.append("## ⚠️ Broken symlinks (target missing)\n")
        lines.append("| Symlink | Points to (missing) |")
        lines.append("|---|---|")
        for r in broken:
            lines.append(f"| `{r['path_display']}` | `{r['target_display'] or r['target_raw']}` |")
        lines.append("")

    lines.append("## By location\n")
    for g in sorted(groups, key=lambda k: (-len(groups[k]), k.lower())):
        grp = groups[g]
        nbroken = sum(1 for r in grp if r["status"] == "broken")
        flag = f" — ⚠️ {nbroken} broken" if nbroken else ""
        lines.append(f"<details><summary><strong>{html.escape(g)}</strong> "
                     f"({len(grp)} links{flag})</summary>\n")
        lines.append("| Symlink | → Target | Status | Type |")
        lines.append("|---|---|---|---|")
        for r in sorted(grp, key=lambda x: x["path_display"].lower()):
            status = "🔴 broken" if r["status"] == "broken" else "🟢 ok"
            lines.append(f"| `{r['path_display']}` | `{r['target_display'] or r['target_raw']}` "
                         f"| {status} | {r['target_type']} |")
        lines.append("\n</details>\n")

    lines.append("## Scan settings\n")
    lines.append("Excluded patterns (machine-generated noise):\n")
    for e in excludes:
        lines.append(f"- `{e}`")
    lines.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def build_graph(rows: list[dict], root: str, max_graph: int) -> dict:
    """Build a node/link graph. To stay legible and fast we group symlinks and
    their targets by *directory*, sizing nodes by how many links touch them."""
    capped = rows[:max_graph] if max_graph and len(rows) > max_graph else rows
    nodes: dict[str, dict] = {}
    links: list[dict] = []
    home = os.path.expanduser("~")
    group_counts: dict[str, int] = {}

    def disp(p):
        return p.replace(home, "~")

    def node_for(path: str, kind: str, broken: bool = False, group: str = "") -> str:
        nid = f"{kind}:{path}"
        n = nodes.get(nid)
        if n is None:
            label = os.path.basename(path.rstrip("/")) or path
            nodes[nid] = {
                "id": nid, "label": label, "full": disp(path),
                "kind": kind, "broken": broken, "count": 1, "group": group,
            }
        else:
            n["count"] += 1
            if broken:
                n["broken"] = True
            if group and not n.get("group"):
                n["group"] = group
        return nid

    for r in capped:
        src_dir = os.path.dirname(r["path"])
        rel = os.path.relpath(src_dir, root)
        grp = "(root)" if rel == "." or rel.startswith("..") else rel.split(os.sep)[0]
        s = node_for(src_dir, "source", group=grp)
        if r["target_resolved"]:
            tdir = r["target_resolved"] if r["target_type"] == "dir" else os.path.dirname(r["target_resolved"])
            t = node_for(tdir or r["target_resolved"], "target", broken=(r["status"] == "broken"))
        else:
            t = node_for("(unresolved)", "target", broken=True)
        links.append({"source": s, "target": t,
                      "broken": r["status"] == "broken",
                      "scope": r["scope"],
                      "name": os.path.basename(r["path"])})
        group_counts[grp] = group_counts.get(grp, 0) + 1

    groups = sorted(
        ({"name": k, "count": v} for k, v in group_counts.items()),
        key=lambda d: (-d["count"], d["name"].lower()),
    )
    return {"nodes": list(nodes.values()), "links": links, "groups": groups,
            "capped": len(capped) < len(rows), "shown": len(capped), "total": len(rows)}


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Symlink Map — __ROOT__</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
         background:#0f1419; color:#e6e6e6; overflow:hidden; }
  #bar { position:fixed; top:0; left:0; right:0; height:54px; display:flex; gap:14px;
         align-items:center; padding:0 16px; background:#161b22; border-bottom:1px solid #2a3038;
         z-index:10; }
  #bar h1 { font-size:15px; margin:0; font-weight:600; white-space:nowrap; }
  #bar .stat { font-size:12px; color:#9aa4b2; }
  #bar .stat b { color:#e6e6e6; }
  #search { margin-left:auto; background:#0f1419; border:1px solid #2a3038; color:#e6e6e6;
            padding:6px 10px; border-radius:6px; width:240px; font-size:13px; }
  #presets { position:fixed; top:54px; left:0; right:0; display:flex; gap:6px; flex-wrap:wrap;
             align-items:center; padding:8px 16px; background:#12171ee6; border-bottom:1px solid #2a3038;
             z-index:9; }
  #presets .lbl { font-size:11px; color:#6b7280; margin-right:2px; text-transform:uppercase; letter-spacing:.04em; }
  .chip { font-size:12px; padding:4px 10px; border-radius:999px; cursor:pointer; user-select:none;
          background:#0f1419; border:1px solid #2a3038; color:#9aa4b2; white-space:nowrap; }
  .chip:hover { border-color:#3d6fb0; color:#e6e6e6; }
  .chip.active { background:#1f6feb; border-color:#1f6feb; color:#fff; }
  .chip .c { opacity:.6; margin-left:4px; }
  #legend { position:fixed; bottom:12px; left:12px; background:#161b22cc; border:1px solid #2a3038;
            border-radius:8px; padding:10px 12px; font-size:12px; z-index:10; }
  #legend div { display:flex; align-items:center; gap:8px; margin:3px 0; }
  .dot { width:11px; height:11px; border-radius:50%; display:inline-block; }
  #tip { position:fixed; pointer-events:none; background:#000d; border:1px solid #2a3038;
         padding:6px 9px; border-radius:6px; font-size:12px; max-width:420px; z-index:20;
         display:none; word-break:break-all; }
  svg { width:100vw; height:100vh; display:block; cursor:grab; }
  .hint { position:fixed; bottom:12px; right:12px; font-size:11px; color:#6b7280; z-index:10; }
</style></head>
<body>
<div id="bar">
  <h1>🔗 Symlink Map</h1>
  <span class="stat"><b>__TOTAL__</b> links</span>
  <span class="stat"><b id="brokenCount">0</b> broken</span>
  <span class="stat" id="capNote"></span>
  <span class="stat"><b id="filterCount"></b></span>
  <input id="search" placeholder="Filter nodes by name or path…">
</div>
<div id="presets"></div>
<div id="legend">
  <div><span class="dot" style="background:#4ea1ff"></span> folder containing symlinks</div>
  <div><span class="dot" style="background:#7ee787"></span> link target (exists)</div>
  <div><span class="dot" style="background:#f85149"></span> broken / missing target</div>
  <div style="margin-top:6px;color:#9aa4b2">node size = number of links · scroll to zoom · drag nodes</div>
  <div style="margin-top:6px;color:#6b7280">Self-contained · works offline</div>
</div>
<div id="tip"></div>
<div class="hint">created by reUrgency.ai</div>
<svg id="g"></svg>
<script>
const DATA = __DATA__;
// ---- minimal self-contained force-directed layout (no external libs) ----
const svg = document.getElementById('g');
const tip = document.getElementById('tip');
let W = innerWidth, H = innerHeight;
const nodes = DATA.nodes.map(n => ({...n, x: W/2 + (Math.random()-.5)*600, y: H/2 + (Math.random()-.5)*600, vx:0, vy:0}));
const byId = Object.fromEntries(nodes.map(n => [n.id, n]));
const links = DATA.links.map(l => ({...l, s: byId[l.source], t: byId[l.target]})).filter(l => l.s && l.t);
document.getElementById('brokenCount').textContent = DATA.links.filter(l=>l.broken).length;
if (DATA.capped) document.getElementById('capNote').innerHTML =
   '<b style="color:#f0b72f">showing '+DATA.shown+' of '+DATA.total+'</b>';

const NS='http://www.w3.org/2000/svg';
const root = document.createElementNS(NS,'g'); svg.appendChild(root);
const linkG = document.createElementNS(NS,'g'); root.appendChild(linkG);
const nodeG = document.createElementNS(NS,'g'); root.appendChild(nodeG);

function rad(n){ return Math.min(26, 4 + Math.sqrt(n.count)*2.2); }
function color(n){ return n.broken ? '#f85149' : (n.kind==='source' ? '#4ea1ff' : '#7ee787'); }

const lEls = links.map(l => { const e=document.createElementNS(NS,'line');
  e.setAttribute('stroke', l.broken ? '#f8514966' : '#3a4350'); e.setAttribute('stroke-width', l.broken?1.4:0.8);
  linkG.appendChild(e); return e; });
const nEls = nodes.map(n => { const c=document.createElementNS(NS,'circle');
  c.setAttribute('r', rad(n)); c.setAttribute('fill', color(n)); c.setAttribute('stroke','#0f1419');
  c.setAttribute('stroke-width','1.2'); c.style.cursor='pointer'; nodeG.appendChild(c);
  c.addEventListener('mouseenter', e => { tip.style.display='block';
    tip.innerHTML='<b>'+n.full+'</b><br>'+n.count+' link(s) · '+(n.kind==='source'?'source folder':'target')+(n.broken?' · <span style=color:#f85149>broken</span>':''); });
  c.addEventListener('mousemove', e => { tip.style.left=(e.clientX+14)+'px'; tip.style.top=(e.clientY+14)+'px'; });
  c.addEventListener('mouseleave', () => tip.style.display='none');
  c.addEventListener('mousedown', e => { drag=n; n.fixed=true; e.stopPropagation(); });
  return c; });

// physics
let drag=null;
function tick(){
  // repulsion (capped neighborhood via simple O(n^2), fine for a few thousand)
  for (let i=0;i<nodes.length;i++){ const a=nodes[i];
    for (let j=i+1;j<nodes.length;j++){ const b=nodes[j];
      let dx=a.x-b.x, dy=a.y-b.y, d2=dx*dx+dy*dy+0.01; if(d2>90000) continue;
      let f=900/d2; let d=Math.sqrt(d2); dx/=d; dy/=d; a.vx+=dx*f; a.vy+=dy*f; b.vx-=dx*f; b.vy-=dy*f; } }
  for (const l of links){ const dx=l.t.x-l.s.x, dy=l.t.y-l.s.y; const d=Math.sqrt(dx*dx+dy*dy)||1;
    const f=(d-70)*0.015; const ux=dx/d, uy=dy/d;
    l.s.vx+=ux*f; l.s.vy+=uy*f; l.t.vx-=ux*f; l.t.vy-=uy*f; }
  for (const n of nodes){ n.vx+=(W/2-n.x)*0.0012; n.vy+=(H/2-n.y)*0.0012;
    if(n!==drag){ n.x+=n.vx*0.85; n.y+=n.vy*0.85; } n.vx*=0.82; n.vy*=0.82; }
  for (let i=0;i<nodes.length;i++){ nEls[i].setAttribute('cx',nodes[i].x); nEls[i].setAttribute('cy',nodes[i].y); }
  for (let i=0;i<links.length;i++){ const l=links[i];
    lEls[i].setAttribute('x1',l.s.x); lEls[i].setAttribute('y1',l.s.y);
    lEls[i].setAttribute('x2',l.t.x); lEls[i].setAttribute('y2',l.t.y); }
}
let ticks=0; const timer=setInterval(()=>{ tick(); if(++ticks>600 && !drag) {} }, 16);

// pan + zoom
let scale=1, ox=0, oy=0, panning=false, px, py;
function apply(){ root.setAttribute('transform', `translate(${ox},${oy}) scale(${scale})`); }
svg.addEventListener('wheel', e=>{ e.preventDefault(); const k=e.deltaY<0?1.1:0.9;
  const mx=e.clientX, my=e.clientY; ox=mx-(mx-ox)*k; oy=my-(my-oy)*k; scale*=k; apply(); }, {passive:false});
svg.addEventListener('mousedown', e=>{ if(drag) return; panning=true; px=e.clientX; py=e.clientY; svg.style.cursor='grabbing'; });
addEventListener('mousemove', e=>{ if(drag){ drag.x=(e.clientX-ox)/scale; drag.y=(e.clientY-oy)/scale; }
  else if(panning){ ox+=e.clientX-px; oy+=e.clientY-py; px=e.clientX; py=e.clientY; apply(); } });
addEventListener('mouseup', ()=>{ if(drag){drag.fixed=false; drag=null;} panning=false; svg.style.cursor='grab'; });

// ---- filtering: free-text query + preset chips (hides non-matching nodes & their links) ----
const searchEl = document.getElementById('search');
const filterCountEl = document.getElementById('filterCount');
const presetsEl = document.getElementById('presets');
let activePreset = 'all';
let query = '';

function presetPassLink(l){
  if (activePreset === 'all') return true;
  if (activePreset === 'broken') return l.broken;
  if (activePreset === 'external') return l.scope === 'external';
  if (activePreset.slice(0,6) === 'group:') return l.s.group === activePreset.slice(6);
  return true;
}
function textPassLink(l){
  if (!query) return true;
  return l.s.full.toLowerCase().includes(query) || l.t.full.toLowerCase().includes(query)
      || (l.name||'').toLowerCase().includes(query)
      || l.s.label.toLowerCase().includes(query) || l.t.label.toLowerCase().includes(query);
}
function applyFilter(){
  const vis = new Set();
  for (let i=0;i<links.length;i++){
    const show = presetPassLink(links[i]) && textPassLink(links[i]);
    lEls[i].style.display = show ? '' : 'none';
    if (show){ vis.add(links[i].s.id); vis.add(links[i].t.id); }
  }
  for (let i=0;i<nodes.length;i++){ nEls[i].style.display = vis.has(nodes[i].id) ? '' : 'none'; }
  filterCountEl.textContent = vis.size===nodes.length ? '' : (vis.size+' / '+nodes.length+' nodes');
}

// build preset chips: fixed filters first, then top-level folders by link count
function makeChip(label, key, count){
  const c = document.createElement('span');
  c.className = 'chip' + (key===activePreset ? ' active' : '');
  c.dataset.key = key;
  c.innerHTML = label + (count!=null ? ' <span class="c">'+count+'</span>' : '');
  c.addEventListener('click', () => {
    activePreset = (activePreset === key && key !== 'all') ? 'all' : key;
    presetsEl.querySelectorAll('.chip').forEach(x => x.classList.toggle('active', x.dataset.key === activePreset));
    applyFilter();
  });
  presetsEl.appendChild(c);
}
const lbl = document.createElement('span'); lbl.className='lbl'; lbl.textContent='Filter:'; presetsEl.appendChild(lbl);
makeChip('All', 'all');
const nBroken = links.filter(l=>l.broken).length;
if (nBroken) makeChip('⚠ Broken', 'broken', nBroken);
const nExt = links.filter(l=>l.scope==='external').length;
if (nExt) makeChip('↗ External', 'external', nExt);
(DATA.groups||[]).slice(0,12).forEach(g => makeChip('📁 '+g.name, 'group:'+g.name, g.count));

searchEl.addEventListener('input', e => { query = e.target.value.toLowerCase().trim(); applyFilter(); });
applyFilter();
addEventListener('resize', ()=>{ W=innerWidth; H=innerHeight; });
</script></body></html>"""


def write_html(graph: dict, path: str, root: str) -> None:
    out = (HTML_TEMPLATE
           .replace("__DATA__", json.dumps(graph))
           .replace("__ROOT__", html.escape(root))
           .replace("__TOTAL__", str(graph["total"])))
    with open(path, "w", encoding="utf-8") as f:
        f.write(out)


def _force_utf8_streams() -> None:
    """Write console output as UTF-8 regardless of the platform code page.

    The summary uses non-ASCII glyphs (✓, →). On a legacy Windows console the
    default CP1252 stdout can't encode those and print() raises
    UnicodeEncodeError. Reconfiguring to UTF-8 with errors="replace" keeps the
    glyphs on capable terminals and degrades gracefully elsewhere instead of
    crashing — the same effect as setting PYTHONUTF8=1, but automatic.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)  # Python 3.7+
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def open_in_browser(path: str) -> bool:
    """Open a local file in the default browser on any OS.

    webbrowser.open works on Windows, macOS, and Linux, so we don't have to
    shell out to the platform-specific opener (`open` on macOS, `start` on
    Windows, `xdg-open` on Linux). A file:// URI built via Path.as_uri()
    handles spaces and Windows drive letters correctly. Returns False if no
    browser could be launched so the caller can fall back to a printed path.
    """
    try:
        uri = Path(path).resolve().as_uri()
        return webbrowser.open(uri)
    except (OSError, ValueError):
        return False


def main(argv=None):
    _force_utf8_streams()
    p = argparse.ArgumentParser(description="Find and visualize symlinks under a root.")
    p.add_argument("--root", default="~", help="Directory to scan (default: $HOME)")
    p.add_argument("--out", default="./sym-report", help="Output directory")
    p.add_argument("--exclude", action="append", default=[], help="Extra glob to exclude (repeatable)")
    p.add_argument("--include-noise", action="store_true",
                   help="Disable the default noise excludes (scan everything)")
    p.add_argument("--max-graph", type=int, default=4000,
                   help="Max symlinks fed into the HTML graph (default 4000)")
    p.add_argument("--open", dest="open_html", action="store_true",
                   help="Open the HTML graph in the default browser when done")
    p.add_argument("--quiet", action="store_true")
    a = p.parse_args(argv)

    root = os.path.abspath(os.path.expanduser(a.root))
    excludes = list(a.exclude) + ([] if a.include_noise else default_excludes())
    ts = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M %Z")

    if not a.quiet:
        print(f"Scanning {root} …", file=sys.stderr)
    rows = scan(root, excludes, a.quiet)

    os.makedirs(os.path.expanduser(a.out), exist_ok=True)
    out = os.path.expanduser(a.out)
    write_csv(rows, os.path.join(out, "symlinks.csv"))
    write_markdown(rows, os.path.join(out, "symlinks.md"), root, ts, excludes)
    write_html(build_graph(rows, root, a.max_graph), os.path.join(out, "symlinks.html"), root)

    broken = sum(1 for r in rows if r["status"] == "broken")
    html_path = os.path.join(out, "symlinks.html")
    print(f"\n✓ {len(rows)} symlinks ({broken} broken) → {out}")
    print(f"  • {os.path.join(out, 'symlinks.md')}")
    print(f"  • {os.path.join(out, 'symlinks.csv')}")
    print(f"  • {html_path}  (open in a browser)")

    if a.open_html:
        if open_in_browser(html_path):
            print(f"\n  ↗ opened {html_path} in your browser")
        else:
            print(f"\n  (couldn't auto-open a browser — open {html_path} manually)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
