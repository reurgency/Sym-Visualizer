---
description: Scan a folder for symlinks and build a Markdown report, CSV, and interactive HTML graph.
argument-hint: "[root path] (default: ~)"
---

Scan for symbolic links and visualize where they point.

Run the Sym-Visualizer scanner. Use the argument as the `--root` if provided,
otherwise default to the home folder. Write artifacts to `./sym-report`.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/sym_visualizer.py" --root "${1:-~}" --out ./sym-report
```

After it runs:
1. Report total symlinks, broken count, and links pointing outside the root.
2. List the broken symlinks explicitly (they are the actionable items).
3. Point the user at `./sym-report/symlinks.html` (interactive graph),
   `symlinks.md` (report), and `symlinks.csv` (spreadsheet).

If the user asked to scan beyond the home folder, confirm scope first — a
whole-disk scan surfaces tens of thousands of system symlinks. See the
`sym-visualizer` skill for flags (`--exclude`, `--include-noise`, `--max-graph`).
