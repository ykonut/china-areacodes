# china-areacodes

An [Agent Skill](https://agentskills.io) for querying, tracing, and crosswalking China's historical county-and-above administrative division codes (GB/T 2260, 1981-2025), powered by the CC0-licensed [`yescallop/areacodes`](https://github.com/yescallop/areacodes) dataset.

The skill bundles a zero-dependency Python CLI (`scripts/areacodes_cli.py`) that downloads `result.csv` on first run and exposes lookup, search, lineage tracing, year-to-year crosswalk (single code or batch CSV), and child-division listing.

## What It Can Do

| Command | Purpose |
| --- | --- |
| `lookup` | Look up a 6-digit code, optionally as of a specific year |
| `search` | Search place names by level, province, year, or status (在用/变更/弃用) |
| `trace` | Trace forward successors (后继) and/or backward predecessors (前身) |
| `crosswalk` | Map codes between two years, one-by-one or across a CSV column |
| `children` | List subordinate divisions of a province or prefecture in a given year |
| `update` | Refresh the local dataset from `yescallop/areacodes` |

## Install as an Agent Skill

This repository is a single skill folder: `SKILL.md` sits at the root and all bundled files live beside it. Clone it into your agent's skills directory using the skill name `china-areacodes`:

```bash
# Generic Agent Skills location (Codex, Pi, and other Agent Skills clients)
git clone https://github.com/ykonut/china-areacodes ~/.agents/skills/china-areacodes

# Claude Code
git clone https://github.com/ykonut/china-areacodes ~/.claude/skills/china-areacodes

# Codex
git clone https://github.com/ykonut/china-areacodes ~/.codex/skills/china-areacodes
```

For project-scoped use, clone into `<project>/.agents/skills/china-areacodes` (or your client's project skills directory). The agent discovers the skill from its `SKILL.md` frontmatter and loads it when a task involves Chinese administrative division codes or historical place-name changes.

## Quick Start (Standalone CLI)

```bash
python3 scripts/areacodes_cli.py lookup 110103 --year 2005 --json
python3 scripts/areacodes_cli.py search 巢湖 --level 地级 --year 2000
python3 scripts/areacodes_cli.py trace 110103 --direction both
python3 scripts/areacodes_cli.py crosswalk --from-year 1990 --to-year 2020 --codes 110103,320107,342601
python3 scripts/areacodes_cli.py children 320100 --year 2000 --json
```

Batch-crosswalk a CSV column:

```bash
python3 scripts/areacodes_cli.py crosswalk \
  --from-year 2000 --to-year 2020 \
  --input counties_2000.csv --col gbcode \
  --output counties_2000_to_2020.csv
```

The output CSV preserves all input columns and appends:

- `cw_<to_year>_codes` — semicolon-separated target codes
- `cw_<to_year>_names` — semicolon-separated target names
- `cw_<to_year>_relation` — `unchanged`, `renamed_same_code`, `1-to-1`, `split`, `boundary_split`, `merged_from_multiple`, `unmatched_source`, or `unmatched_target`

See [`SKILL.md`](./SKILL.md) for the full command reference, data semantics, and gotchas.

## Data & Environment

- **Runtime**: Python 3.9+ (standard library only, no `pip install` needed).
- **Dataset**: Auto-downloaded to `data/result.csv` on first run (about 460 KB, 6,800+ records). Override the location with `--data-dir <dir>` or `AREACODES_DATA_DIR`; disable auto-download with `--no-download`. Refresh with `python3 scripts/areacodes_cli.py update`.
- **Data source**: [`yescallop/areacodes`](https://github.com/yescallop/areacodes), licensed CC0 1.0.
- **Code license**: MIT (see [`LICENSE`](./LICENSE)).
