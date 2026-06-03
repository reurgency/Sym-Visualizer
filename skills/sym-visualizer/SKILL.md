---
name: sym-visualizer
description: Find every symlink under a folder and report where each one points. Use when the user wants to audit, list, map, or visualize symbolic links on their machine — e.g. "show me all my symlinks", "what symlinks do I have", "find broken symlinks", "map where my links point". Produces a Markdown report, a CSV table, and a self-contained interactive HTML graph.
---

# Sym-Visualizer

Symlinks are a black box — they scatter across a machine and nothing surfaces
where they point or which ones are broken. This skill runs a scanner that walks a
directory tree, records every symbolic link, and emits three artifacts.

## When to use

Trigger on requests like: list/audit/map/visualize symlinks, find broken or
dangling links, "where do my symlinks point", or cleaning up after moving
folders/apps.

## How to run

The scanner is a dependency-free Python 3 script (uses only the standard library).

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/sym_visualizer.py" --root ~ --out ./sym-report
```

Key flags:

| Flag | Purpose | Default |
|------|---------|---------|
| `--root PATH` | Directory to scan | `~` (home) |
| `--out DIR` | Where to write the 3 artifacts | `./sym-report` |
| `--exclude GLOB` | Extra path glob to skip (repeatable) | — |
| `--include-noise` | Disable default noise excludes (scan everything) | off |
| `--max-graph N` | Cap symlinks fed into the HTML graph | 4000 |
| `--quiet` | Suppress progress | off |

### Scope guidance (important)

A whole-disk scan (`--root /`) surfaces **tens of thousands** of machine-generated
system symlinks — overwhelming and rarely what the user wants. Defaults scan the
**home folder** and prune known noise farms: `node_modules`, `.git`,
`Library/Containers`, `Library/Caches`, package-manager caches (`.bun/install`,
`.cache`, `uv`), and language version managers (`.nvm`, `.pyenv`, `.volta`).

- Confirm scope with the user before scanning beyond `~` (offer: home only /
  home + `/usr/local` + `/opt` / specific folders / entire drive).
- To genuinely see *everything*, pass `--include-noise`, and warn it will be large.

## Outputs (written to `--out`)

- **`symlinks.md`** — summary stats, a dedicated **broken links** section, then
  every link grouped by top-level location in collapsible tables.
- **`symlinks.csv`** — flat table (`path`, `target`, `status`, `type`, `scope`, …)
  for sorting/filtering in a spreadsheet.
- **`symlinks.html`** — self-contained interactive force-directed graph (no
  internet, no external libraries). Blue = folder containing symlinks, green =
  existing target, red = broken/missing. Node size = number of links. Scroll to
  zoom, drag nodes, search box filters by path.

## Presenting results

1. Lead with the headline counts: total symlinks, broken count, links pointing
   outside the scanned root.
2. Call out the broken links explicitly — those are the actionable items.
3. Tell the user the file paths of all three artifacts and that the `.html` opens
   in any browser. `file://` may be blocked in some embedded browsers; if so,
   suggest `python3 -m http.server` in the output dir, or just open it in Safari/Chrome.
