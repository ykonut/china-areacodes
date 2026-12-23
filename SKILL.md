---
name: china-areacodes
description: Query and crosswalk China's historical county-and-above administrative division codes (GB/T 2260, 1981-2025) using the yescallop/areacodes dataset. Use whenever the user asks to look up 6-digit Chinese area codes, trace historical county/prefecture merges, splits, or renames, convert old administrative codes to new codes (or vice versa), match panel/census datasets across years, or verify historical Chinese place hierarchies.
license: MIT
compatibility: Requires Python 3.9+ with standard library only. The dataset auto-downloads from GitHub on first run.
---

# China Area Codes (`yescallop/areacodes`)

Query, trace, and crosswalk PRC county-and-above administrative division codes (1981-2025) from the CC0-licensed `yescallop/areacodes` dataset via a zero-dependency local Python CLI.

## When to Use

- Looking up a 6-digit Chinese administrative division code (current or historical) and its province/prefecture hierarchy
- Searching historical or active county/district/prefecture names across 1981-2025
- Tracing forward successors (后继) or backward predecessors (前身) across boundary changes, merges (撤县设区/撤县设市/合并), splits (析置), and code reassignments
- Building year-to-year county crosswalks (`from-year` -> `to-year`) for empirical panel data, census microdata, or historical gazetteer records
- Listing subordinate counties/districts under a province or prefecture in a specific year

## Setup

The CLI is bundled at `scripts/areacodes_cli.py` relative to this skill's directory. On first run, the script automatically downloads `result.csv` from `yescallop/areacodes` into `<skill_dir>/data/result.csv`.

If you already have `yescallop/areacodes` cloned locally, pass `--data-dir /path/to/areacodes` or set `AREACODES_DATA_DIR=/path/to/areacodes`.

To refresh the local dataset:

```bash
python3 scripts/areacodes_cli.py update
```

All commands below assume you run them from this skill's directory; otherwise prefix `scripts/areacodes_cli.py` with the skill directory path.

## Core Commands

Always prefer `--json` when chaining results into code or further analysis.

### 1. Look up a 6-digit code

```bash
python3 scripts/areacodes_cli.py lookup 110103
python3 scripts/areacodes_cli.py lookup 110103 --year 2005 --json
```

### 2. Search by name or hierarchy

```bash
python3 scripts/areacodes_cli.py search 巢湖 --level 地级
python3 scripts/areacodes_cli.py search 崇文 --year 2000
python3 scripts/areacodes_cli.py search 县 --province 江苏省 --year 1990 --limit 50
```

### 3. Trace historical lineage (forward successors & backward predecessors)

```bash
python3 scripts/areacodes_cli.py trace 341402 --direction forward
python3 scripts/areacodes_cli.py trace 110101 --direction backward
python3 scripts/areacodes_cli.py trace 110103 --direction both --json
```

### 4. Build a year-to-year crosswalk (single codes or batch CSV)

Map specific codes from one benchmark year to another:

```bash
python3 scripts/areacodes_cli.py crosswalk --from-year 1990 --to-year 2020 --codes 110103,320107,342601
```

Batch-crosswalk an entire CSV dataset (e.g., census or panel table):

```bash
python3 scripts/areacodes_cli.py crosswalk \
  --from-year 2000 --to-year 2020 \
  --input counties_2000.csv --col gbcode \
  --output counties_2000_to_2020.csv
```

### 5. List children of a province or prefecture

```bash
python3 scripts/areacodes_cli.py children 320100 --year 2000
python3 scripts/areacodes_cli.py children 460000 --year 1990 --json
```

### 6. Direct Python import for large pipelines

For Stata/Parquet/Pandas pipelines, import `AreaCodesDB` instead of spawning a subprocess per row:

```python
import sys
from pathlib import Path

skill_dir = Path("<skill_dir>")
sys.path.insert(0, str(skill_dir / "scripts"))
from areacodes_cli import ensure_db

db = ensure_db(skill_dir / "data")          # auto-downloads result.csv if missing
rows = db.crosswalk_code("110103", 1990, 2020)
children = db.children("320100", year=2000)
```

## Data Semantics & Gotchas

- **Half-open active interval**: Each record is active for `启用时间 <= year < 变更/弃用时间` (as of December 31 of each year). If `变更/弃用时间` is empty, the record is active through the latest dataset year.
- **Same code reused over time**: A 6-digit code can appear in multiple rows with different names, parent prefectures, or active periods. Always pass `--year` when matching a specific historical dataset.
- **Active records with successor codes (`状态 == 在用` and non-empty `新代码`)**: This indicates a partial boundary split (析置/划出) where the original code remained active while part of its territory moved to the listed new code(s) in the bracketed year (e.g., `[2010]`). The `crosswalk` command keeps the original code AND flags any split-off targets so you can decide whether to treat the match as 1-to-1 or split in empirical work.
- **Abolished prefectures may have no successor listed**: Some prefecture-level rows (e.g., `341400` 巢湖市, active 1999-2011) have an empty `新代码` because their subordinate counties were reassigned individually. If `crosswalk` returns `unmatched_target` for such a code, run `children <code> --year <from_year>` and crosswalk the county codes instead.
- **Many-to-many historical changes**: Multi-step merges and splits (e.g., 巢湖市 2011 年三分, 重庆 1997 年直辖) can produce 1-to-N or N-to-1 mappings. Inspect the `relation` field (`unchanged`, `renamed_same_code`, `1-to-1`, `split`, `boundary_split`, `merged_from_multiple`, `unmatched_source`, `unmatched_target`) before aggregating county-level statistics.
