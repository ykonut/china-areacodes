#!/usr/bin/env python3
"""
Zero-dependency CLI & Python library for yescallop/areacodes (1981-2025).
Dataset license: CC0 1.0 (https://github.com/yescallop/areacodes)

Usage:
    python3 areacodes_cli.py update
    python3 areacodes_cli.py lookup 110103 [--year 2005] [--json]
    python3 areacodes_cli.py search 巢湖 [--level 地级] [--year 2000] [--json]
    python3 areacodes_cli.py trace 341400 [--direction both|forward|backward] [--json]
    python3 areacodes_cli.py crosswalk --from-year 1990 --to-year 2020 --codes 110103,341400
    python3 areacodes_cli.py crosswalk --from-year 2000 --to-year 2020 --input in.csv --col code --output out.csv
    python3 areacodes_cli.py children 320100 [--year 2000] [--json]
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

DEFAULT_RAW_BASE = "https://raw.githubusercontent.com/yescallop/areacodes/master"
SUCCESSOR_RE = re.compile(r"^(\d{6})(?:\[(\d{4})\])?$")


@dataclass(frozen=True)
class SuccessorLink:
    target_code: str
    change_year: Optional[int]
    from_active_split: bool  # True when source record status is 在用 (partial boundary split)


@dataclass(frozen=True)
class AreaRecord:
    code: str
    province: str
    prefecture: str
    name: str
    level: str
    status: str
    start_year: Optional[int]
    end_year: Optional[int]
    raw_new_codes: str
    successors: Tuple[SuccessorLink, ...]

    def active_in(self, year: int) -> bool:
        if self.start_year is not None and year < self.start_year:
            return False
        if self.end_year is not None and year >= self.end_year:
            return False
        return True

    def period_str(self) -> str:
        s = str(self.start_year) if self.start_year is not None else "?"
        e = str(self.end_year) if self.end_year is not None else "present"
        return f"{s}-{e}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["period"] = self.period_str()
        return d


def _parse_int(val: str) -> Optional[int]:
    val = (val or "").strip()
    if not val:
        return None
    try:
        return int(val)
    except ValueError:
        return None


def _parse_successors(raw: str, end_year: Optional[int], is_active: bool) -> Tuple[SuccessorLink, ...]:
    raw = (raw or "").strip()
    if not raw:
        return ()
    links: List[SuccessorLink] = []
    for part in raw.split(";"):
        token = part.strip()
        if not token:
            continue
        m = SUCCESSOR_RE.match(token)
        if not m:
            continue
        code = m.group(1)
        year = int(m.group(2)) if m.group(2) else end_year
        links.append(SuccessorLink(target_code=code, change_year=year, from_active_split=is_active))
    return tuple(links)


def default_data_dir() -> Path:
    env_dir = os.environ.get("AREACODES_DATA_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return Path(__file__).resolve().parent.parent / "data"


def download_dataset(data_dir: Path, base_url: str = DEFAULT_RAW_BASE) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    target = data_dir / "result.csv"
    url = f"{base_url.rstrip('/')}/result.csv"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "china-areacodes-skill/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            content = resp.read()
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to download {url}: {exc}") from exc
    target.write_bytes(content)
    return target


class AreaCodesDB:
    def __init__(self, csv_path: Path) -> None:
        self.csv_path = csv_path
        self.records: List[AreaRecord] = []
        self.by_code: Dict[str, List[AreaRecord]] = defaultdict(list)
        self.reverse_edges: Dict[str, List[Tuple[AreaRecord, SuccessorLink]]] = defaultdict(list)
        self._load()

    def _load(self) -> None:
        with self.csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                raise ValueError(f"Empty CSV file: {self.csv_path}")
            code_col = "代码" if "代码" in reader.fieldnames else reader.fieldnames[0]
            for row in reader:
                code = (row.get(code_col) or "").strip()
                if not code:
                    continue
                status = (row.get("状态") or "").strip()
                start_year = _parse_int(row.get("启用时间") or "")
                end_year = _parse_int(row.get("变更/弃用时间") or "")
                raw_new = (row.get("新代码") or "").strip()
                rec = AreaRecord(
                    code=code,
                    province=(row.get("一级行政区") or "").strip(),
                    prefecture=(row.get("二级行政区") or "").strip(),
                    name=(row.get("名称") or "").strip(),
                    level=(row.get("级别") or "").strip(),
                    status=status,
                    start_year=start_year,
                    end_year=end_year,
                    raw_new_codes=raw_new,
                    successors=_parse_successors(raw_new, end_year, is_active=(status == "在用")),
                )
                self.records.append(rec)
                self.by_code[code].append(rec)
                for link in rec.successors:
                    self.reverse_edges[link.target_code].append((rec, link))

    def lookup(self, code: str, year: Optional[int] = None) -> List[AreaRecord]:
        recs = self.by_code.get(code.strip(), [])
        if year is not None:
            return [r for r in recs if r.active_in(year)]
        return list(recs)

    def search(
        self,
        keyword: str,
        level: Optional[str] = None,
        province: Optional[str] = None,
        year: Optional[int] = None,
        status: Optional[str] = None,
        limit: int = 50,
    ) -> List[AreaRecord]:
        kw = keyword.strip()
        results: List[AreaRecord] = []
        for r in self.records:
            if kw and kw not in r.name and kw not in r.prefecture and kw not in r.province and kw != r.code:
                continue
            if level and r.level != level:
                continue
            if province and province not in r.province:
                continue
            if status and r.status != status:
                continue
            if year is not None and not r.active_in(year):
                continue
            results.append(r)
            if len(results) >= limit:
                break
        return results

    def children(self, parent_code: str, year: Optional[int] = None) -> List[AreaRecord]:
        p = parent_code.strip()
        if len(p) != 6 or not p.isdigit():
            return []
        if p.endswith("0000"):
            prefix = p[:2]
            target_levels = {"地级", "县级"}
        elif p.endswith("00"):
            prefix = p[:4]
            target_levels = {"县级"}
        else:
            return []

        out: List[AreaRecord] = []
        for r in self.records:
            if r.code == p or not r.code.startswith(prefix):
                continue
            if r.level and r.level not in target_levels:
                continue
            if year is not None and not r.active_in(year):
                continue
            out.append(r)
        return out

    def trace_forward(self, code: str, max_depth: int = 20) -> List[dict]:
        edges: List[dict] = []
        visited: Set[Tuple[str, Optional[int], str, Optional[int]]] = set()
        queue: deque[Tuple[str, int]] = deque([(code.strip(), 0)])
        seen_nodes: Set[str] = {code.strip()}

        while queue:
            cur_code, depth = queue.popleft()
            if depth >= max_depth:
                continue
            for rec in self.by_code.get(cur_code, []):
                for link in rec.successors:
                    edge_key = (rec.code, rec.start_year, link.target_code, link.change_year)
                    if edge_key in visited:
                        continue
                    visited.add(edge_key)
                    target_recs = self.lookup(link.target_code, link.change_year) or self.by_code.get(link.target_code, [])
                    target_name = target_recs[0].name if target_recs else ""
                    edges.append(
                        {
                            "depth": depth + 1,
                            "from_code": rec.code,
                            "from_name": rec.name,
                            "from_period": rec.period_str(),
                            "to_code": link.target_code,
                            "to_name": target_name,
                            "change_year": link.change_year,
                            "change_type": "partial_split" if link.from_active_split else "replace_or_merge",
                        }
                    )
                    if link.target_code not in seen_nodes:
                        seen_nodes.add(link.target_code)
                        queue.append((link.target_code, depth + 1))
        return edges

    def trace_backward(self, code: str, max_depth: int = 20) -> List[dict]:
        edges: List[dict] = []
        visited: Set[Tuple[str, Optional[int], str, Optional[int]]] = set()
        queue: deque[Tuple[str, int]] = deque([(code.strip(), 0)])
        seen_nodes: Set[str] = {code.strip()}

        while queue:
            cur_code, depth = queue.popleft()
            if depth >= max_depth:
                continue
            for prev_rec, link in self.reverse_edges.get(cur_code, []):
                edge_key = (prev_rec.code, prev_rec.start_year, cur_code, link.change_year)
                if edge_key in visited:
                    continue
                visited.add(edge_key)
                cur_recs = self.lookup(cur_code, link.change_year) or self.by_code.get(cur_code, [])
                cur_name = cur_recs[0].name if cur_recs else ""
                edges.append(
                    {
                        "depth": depth + 1,
                        "from_code": prev_rec.code,
                        "from_name": prev_rec.name,
                        "from_period": prev_rec.period_str(),
                        "to_code": cur_code,
                        "to_name": cur_name,
                        "change_year": link.change_year,
                        "change_type": "partial_split" if link.from_active_split else "replace_or_merge",
                    }
                )
                if prev_rec.code not in seen_nodes:
                    seen_nodes.add(prev_rec.code)
                    queue.append((prev_rec.code, depth + 1))
        return edges

    def crosswalk_code(self, code: str, from_year: int, to_year: int) -> dict:
        code = code.strip()
        src_recs = self.lookup(code, from_year)
        if not src_recs:
            return {
                "from_code": code,
                "from_year": from_year,
                "from_name": "",
                "to_year": to_year,
                "to_codes": [],
                "to_names": [],
                "relation": "unmatched_source",
                "notes": f"Code {code} was not active in {from_year}",
            }

        src = src_recs[0]
        if from_year == to_year:
            return {
                "from_code": code,
                "from_year": from_year,
                "from_name": src.name,
                "to_year": to_year,
                "to_codes": [code],
                "to_names": [src.name],
                "relation": "unchanged",
                "notes": "",
            }

        if to_year > from_year:
            return self._crosswalk_forward(src, from_year, to_year)
        return self._crosswalk_backward(src, from_year, to_year)

    def _crosswalk_forward(self, src: AreaRecord, from_year: int, to_year: int) -> dict:
        # BFS over (AreaRecord, current_year) until active in to_year
        queue: deque[Tuple[AreaRecord, int]] = deque([(src, from_year)])
        visited: Set[Tuple[str, Optional[int], int]] = {(src.code, src.start_year, from_year)}
        targets: Dict[str, AreaRecord] = {}
        saw_partial_split = False

        while queue:
            rec, cur_y = queue.popleft()

            # Check partial splits that happened within (cur_y, to_year] while rec stayed active
            for link in rec.successors:
                if link.from_active_split and link.change_year is not None:
                    if cur_y < link.change_year <= to_year:
                        saw_partial_split = True
                        for next_rec in self.lookup(link.target_code, link.change_year):
                            state = (next_rec.code, next_rec.start_year, link.change_year)
                            if state not in visited:
                                visited.add(state)
                                queue.append((next_rec, link.change_year))

            if rec.active_in(to_year):
                targets[rec.code] = rec
                continue

            # Record ended before or at to_year; follow transitions
            end_y = rec.end_year
            if end_y is None or end_y > to_year:
                continue

            followed = False
            # 1) Follow explicit successor links
            for link in rec.successors:
                if not link.from_active_split:
                    step_y = link.change_year or end_y
                    if step_y <= to_year:
                        next_recs = self.lookup(link.target_code, step_y) or self.by_code.get(link.target_code, [])
                        for next_rec in next_recs:
                            state = (next_rec.code, next_rec.start_year, step_y)
                            if state not in visited:
                                visited.add(state)
                                queue.append((next_rec, step_y))
                                followed = True

            # 2) If code itself was renewed/renamed in-place at end_y (same 6-digit code, new row)
            if not followed:
                for next_rec in self.lookup(rec.code, end_y):
                    if next_rec != rec:
                        state = (next_rec.code, next_rec.start_year, end_y)
                        if state not in visited:
                            visited.add(state)
                            queue.append((next_rec, end_y))

        ordered = sorted(targets.values(), key=lambda r: r.code)
        to_codes = [r.code for r in ordered]
        to_names = [r.name for r in ordered]

        if not to_codes:
            relation = "unmatched_target"
        elif len(to_codes) == 1 and to_codes[0] == src.code:
            relation = "unchanged" if to_names[0] == src.name else "renamed_same_code"
        elif len(to_codes) == 1:
            relation = "1-to-1"
        elif saw_partial_split:
            relation = "boundary_split"
        else:
            relation = "split"

        return {
            "from_code": src.code,
            "from_year": from_year,
            "from_name": src.name,
            "to_year": to_year,
            "to_codes": to_codes,
            "to_names": to_names,
            "relation": relation,
            "notes": "",
        }

    def _crosswalk_backward(self, src: AreaRecord, from_year: int, to_year: int) -> dict:
        # Reverse BFS from from_year back to to_year
        queue: deque[Tuple[AreaRecord, int]] = deque([(src, from_year)])
        visited: Set[Tuple[str, Optional[int], int]] = {(src.code, src.start_year, from_year)}
        targets: Dict[str, AreaRecord] = {}

        while queue:
            rec, cur_y = queue.popleft()
            if rec.active_in(to_year):
                targets[rec.code] = rec
                continue

            start_y = rec.start_year
            if start_y is None or start_y <= to_year:
                continue

            followed = False
            for prev_rec, link in self.reverse_edges.get(rec.code, []):
                step_y = (link.change_year or start_y) - 1
                if step_y >= to_year and prev_rec.active_in(step_y):
                    state = (prev_rec.code, prev_rec.start_year, step_y)
                    if state not in visited:
                        visited.add(state)
                        queue.append((prev_rec, step_y))
                        followed = True

            if not followed:
                prev_y = start_y - 1
                for prev_rec in self.lookup(rec.code, prev_y):
                    if prev_rec != rec:
                        state = (prev_rec.code, prev_rec.start_year, prev_y)
                        if state not in visited:
                            visited.add(state)
                            queue.append((prev_rec, prev_y))

        ordered = sorted(targets.values(), key=lambda r: r.code)
        to_codes = [r.code for r in ordered]
        to_names = [r.name for r in ordered]

        if not to_codes:
            relation = "unmatched_target"
        elif len(to_codes) == 1 and to_codes[0] == src.code:
            relation = "unchanged" if to_names[0] == src.name else "renamed_same_code"
        elif len(to_codes) == 1:
            relation = "1-to-1"
        else:
            relation = "merged_from_multiple"

        return {
            "from_code": src.code,
            "from_year": from_year,
            "from_name": src.name,
            "to_year": to_year,
            "to_codes": to_codes,
            "to_names": to_names,
            "relation": relation,
            "notes": "",
        }


def ensure_db(data_dir: Path, no_download: bool = False) -> AreaCodesDB:
    csv_path = data_dir / "result.csv"
    if not csv_path.exists():
        if no_download:
            raise FileNotFoundError(
                f"Dataset not found at {csv_path}. Run 'update' or pass --data-dir pointing to yescallop/areacodes."
            )
        print(f"[china-areacodes] Downloading result.csv to {csv_path}...", file=sys.stderr)
        download_dataset(data_dir)
    return AreaCodesDB(csv_path)


def _print_records(records: Iterable[AreaRecord], as_json: bool) -> None:
    recs = list(records)
    if as_json:
        print(json.dumps([r.to_dict() for r in recs], ensure_ascii=False, indent=2))
        return
    if not recs:
        print("No matching records found.")
        return
    print(f"{'代码':<8} {'级别':<4} {'状态':<4} {'在用时间':<12} {'一级行政区':<10} {'二级行政区':<10} {'名称':<12} 新代码")
    print("-" * 88)
    for r in recs:
        print(
            f"{r.code:<8} {r.level:<4} {r.status:<4} {r.period_str():<12} "
            f"{r.province:<10} {r.prefecture:<10} {r.name:<12} {r.raw_new_codes}"
        )


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="CLI for yescallop/areacodes (China 1981-2025 area codes)")
    parser.add_argument("--data-dir", type=Path, default=default_data_dir(), help="Directory containing result.csv")
    parser.add_argument("--no-download", action="store_true", help="Disable auto-download if result.csv is missing")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_upd = sub.add_parser("update", help="Download latest result.csv from yescallop/areacodes")
    p_upd.add_argument("--base-url", default=DEFAULT_RAW_BASE)

    p_lkp = sub.add_parser("lookup", help="Look up a 6-digit code")
    p_lkp.add_argument("code")
    p_lkp.add_argument("--year", type=int)
    p_lkp.add_argument("--json", action="store_true")

    p_sch = sub.add_parser("search", help="Search by place name")
    p_sch.add_argument("keyword")
    p_sch.add_argument("--level", choices=["省级", "地级", "县级"])
    p_sch.add_argument("--province")
    p_sch.add_argument("--year", type=int)
    p_sch.add_argument("--status", choices=["在用", "变更", "弃用"])
    p_sch.add_argument("--limit", type=int, default=50)
    p_sch.add_argument("--json", action="store_true")

    p_trc = sub.add_parser("trace", help="Trace historical successors and/or predecessors")
    p_trc.add_argument("code")
    p_trc.add_argument("--direction", choices=["forward", "backward", "both"], default="both")
    p_trc.add_argument("--max-depth", type=int, default=20)
    p_trc.add_argument("--json", action="store_true")

    p_cw = sub.add_parser("crosswalk", help="Crosswalk codes between two years (CLI or batch CSV)")
    p_cw.add_argument("--from-year", type=int, required=True)
    p_cw.add_argument("--to-year", type=int, required=True)
    p_cw.add_argument("--codes", help="Comma-separated 6-digit codes")
    p_cw.add_argument("--input", type=Path, help="Input CSV file for batch crosswalk")
    p_cw.add_argument("--col", help="Column name containing 6-digit codes in input CSV")
    p_cw.add_argument("--output", type=Path, help="Output CSV path for batch crosswalk")
    p_cw.add_argument("--json", action="store_true")

    p_ch = sub.add_parser("children", help="List subordinate divisions of a province or prefecture")
    p_ch.add_argument("code")
    p_ch.add_argument("--year", type=int)
    p_ch.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)

    if args.cmd == "update":
        path = download_dataset(args.data_dir, args.base_url)
        print(f"Updated dataset: {path}")
        return 0

    db = ensure_db(args.data_dir, no_download=args.no_download)

    if args.cmd == "lookup":
        _print_records(db.lookup(args.code, args.year), args.json)
        return 0

    if args.cmd == "search":
        _print_records(
            db.search(args.keyword, args.level, args.province, args.year, args.status, args.limit),
            args.json,
        )
        return 0

    if args.cmd == "children":
        _print_records(db.children(args.code, args.year), args.json)
        return 0

    if args.cmd == "trace":
        payload = {"code": args.code, "records": [r.to_dict() for r in db.lookup(args.code)]}
        if args.direction in ("forward", "both"):
            payload["forward"] = db.trace_forward(args.code, args.max_depth)
        if args.direction in ("backward", "both"):
            payload["backward"] = db.trace_backward(args.code, args.max_depth)
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            _print_records(db.lookup(args.code), False)
            if "forward" in payload:
                print("\n[Forward / 后继]")
                for e in payload["forward"] or []:
                    print(
                        f"  d={e['depth']} {e['from_code']}({e['from_name']}) "
                        f"-[{e['change_year'] or '?'}, {e['change_type']}]-> {e['to_code']}({e['to_name']})"
                    )
            if "backward" in payload:
                print("\n[Backward / 前身]")
                for e in payload["backward"] or []:
                    print(
                        f"  d={e['depth']} {e['from_code']}({e['from_name']}) "
                        f"-[{e['change_year'] or '?'}, {e['change_type']}]-> {e['to_code']}({e['to_name']})"
                    )
        return 0

    if args.cmd == "crosswalk":
        if args.input:
            if not args.col:
                parser.error("--col is required when using --input")
            out_path = args.output or args.input.with_name(
                f"{args.input.stem}_cw_{args.from_year}_to_{args.to_year}.csv"
            )
            with args.input.open("r", encoding="utf-8-sig", newline="") as fin:
                reader = csv.DictReader(fin)
                fieldnames = list(reader.fieldnames or []) + [
                    f"cw_{args.to_year}_codes",
                    f"cw_{args.to_year}_names",
                    f"cw_{args.to_year}_relation",
                ]
                rows_out = []
                for row in reader:
                    c = (row.get(args.col) or "").strip()
                    res = db.crosswalk_code(c, args.from_year, args.to_year)
                    row[f"cw_{args.to_year}_codes"] = ";".join(res["to_codes"])
                    row[f"cw_{args.to_year}_names"] = ";".join(res["to_names"])
                    row[f"cw_{args.to_year}_relation"] = res["relation"]
                    rows_out.append(row)
            with out_path.open("w", encoding="utf-8-sig", newline="") as fout:
                writer = csv.DictWriter(fout, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(rows_out)
            print(f"Wrote {len(rows_out)} rows to {out_path}")
            return 0

        if not args.codes:
            parser.error("Provide either --codes or --input")
        results = [db.crosswalk_code(c, args.from_year, args.to_year) for c in args.codes.split(",") if c.strip()]
        if args.json:
            print(json.dumps(results, ensure_ascii=False, indent=2))
        else:
            for r in results:
                targets = ", ".join(f"{c}({n})" for c, n in zip(r["to_codes"], r["to_names"])) or "NONE"
                print(
                    f"{r['from_code']}({r['from_name']}, {r['from_year']}) -> "
                    f"[{r['relation']}] -> {targets} ({r['to_year']})"
                )
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())