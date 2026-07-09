# 🔗 Sym-Visualizer

![Sym-Visualizer interactive symlink graph with live filtering and folder preset chips](images/Symlink-Visualizer-14s.gif)

Symlinks are a black box. They scatter across your machine. They're created by apps,
package managers, dotfile setups, and your past self, and nothing tells you
where they point or which ones have gone stale. **Sym-Visualizer** walks a
directory tree, finds every symbolic link, and turns it into three artifacts:

| Artifact | What it gives you |
|----------|-------------------|
| `symlinks.md` | Readable report: counts, a **broken-links** section, every link grouped by location |
| `symlinks.csv` | Flat table for sorting/filtering in a spreadsheet |
| `symlinks.html` | **Self-contained interactive graph** — drag, zoom, filter; no internet needed |

In the graph: **blue** = a folder containing symlinks, **green** = an existing
target, **red** = a broken/missing target. Node size = number of links.

**Filtering:** type in the search box to narrow the graph to matching paths, or
click a preset chip — **Broken**, **External** (points outside the scanned root),
or any top-level folder. The folder chips are discovered from your own scan, so
they reflect *your* machine's layout, not a fixed list.

## Quick start (standalone)

No dependencies beyond Python 3 (standard library only):

```bash
python3 scripts/sym_visualizer.py --root ~ --out ./sym-report
open ./sym-report/symlinks.html      # macOS
```

### Flags

| Flag | Purpose | Default |
|------|---------|---------|
| `--root PATH` | Directory to scan | `~` |
| `--out DIR` | Output directory for the 3 artifacts | `./sym-report` |
| `--exclude GLOB` | Extra path glob to skip (repeatable) | — |
| `--include-noise` | Scan everything, no default excludes | off |
| `--max-graph N` | Cap symlinks fed into the HTML graph | 4000 |
| `--quiet` | Suppress progress output | off |

By default the scan prunes machine-generated symlink farms (`node_modules`,
`Library/Containers`, package-manager caches, language version managers, …) so
you see *your* links, not system plumbing. Use `--include-noise` for everything.

> ⚠️ Scanning the whole disk (`--root /`) surfaces tens of thousands of system
> symlinks. Start with `~`.

## Use as a Claude Code plugin

This repo is also a Claude Code plugin + single-plugin marketplace.

```
/plugin marketplace add reurgency/marketplace
/plugin install sym-visualizer@reurgency
```

(Local dev: `/plugin marketplace add ./Sym-Visualizer` → `/plugin install sym-visualizer@sym-visualizer` — the repo's own `marketplace.json` is a standalone fallback.)

Then either:

- Ask naturally — *"show me all my symlinks and where they point"* — and the
  **`sym-visualizer` skill** fires, or
- Run the slash command: **`/sym-visualize`** (optionally `/sym-visualize /some/path`).

## Layout

```
.claude-plugin/
  plugin.json          # plugin manifest
  marketplace.json     # single-plugin marketplace
commands/
  sym-visualize.md     # /sym-visualize slash command
skills/
  sym-visualizer/
    SKILL.md           # model-invoked skill
scripts/
  sym_visualizer.py    # the scanner/generator (stdlib only)
```

## License

MIT © reUrgency.ai
