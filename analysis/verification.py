"""Human verification of the drafted knowledge graph by two raters (Section 4.1 of the paper).

Run from the project folder:
  python analysis/verification.py make              writes the rater workbooks into verification/
  python analysis/verification.py kappa             agreement between rater A and rater B on the sample
  python analysis/verification.py report            shares of accepted / changed / rejected links
  python analysis/verification.py apply             dry run: what would change in data/knowledge_graph.xlsx
  python analysis/verification.py apply --write     writes it (a backup is made first)

Rater A verifies every link and evidence record in verification/link_verification.xlsx.
Rater B independently verifies a stratified random sample in verification/rater_B_sample.xlsx.
Compute kappa before disagreements are resolved; then record the consensus in rater A's workbook.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import random
import re
import shutil
import sys
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from kg.model import KnowledgeBase, is_blank, split_list  # noqa: E402

DATA = os.path.join(ROOT, "data", "knowledge_graph.xlsx")
OUT = os.path.join(ROOT, "verification")
FILES = {"main": "link_verification.xlsx", "rater_b": "rater_B_sample.xlsx", "sample": "sample.json",
         "kappa": "kappa_results.json", "report": "verification_report.json"}

DECISIONS = ("accept", "change", "reject")
SIGNS = ("+", "-", "optimum", "category", "?", "none")
LEVELS = (1, 2, 3, 4)
CHECKS = ("correct", "corrected", "wrong")
SUPPORTS = ("supports", "contradicts", "mixed")

LINK_DRAFT = [("id", 8), ("type", 11), ("source", 28), ("source category", 16), ("target", 28),
              ("target category", 16), ("sign", 7), ("strength", 9), ("confidence", 11),
              ("conditions", 24), ("moderators", 24), ("direct", 7), ("rationale", 48), ("evidence", 60)]
LINK_CHECK = [("decision", 11), ("corrected sign", 10), ("corrected strength", 10),
              ("corrected confidence", 11), ("corrected conditions", 24), ("comment", 44),
              ("verifier", 9), ("date", 11)]
EV_DRAFT = [("id", 8), ("link", 8), ("relation", 40), ("citation", 48), ("year", 7), ("url", 30),
            ("source type", 11), ("finding", 60), ("sign reported", 9), ("supports", 11),
            ("study conditions", 24), ("added by", 20)]
EV_CHECK = [("check", 11), ("corrected finding", 48), ("corrected sign", 10), ("corrected supports", 12),
            ("doi", 24), ("comment", 36), ("verifier", 9), ("date", 11)]
DRAFT_FILL, CHECK_FILL, CHECK_CELL = "D9E2F3", "FFE699", "FFF9E5"


# ---------------------------------------------------------------- agreement statistics
def confusion(a: Sequence, b: Sequence, cats: Sequence) -> np.ndarray:
    idx = {c: i for i, c in enumerate(cats)}
    m = np.zeros((len(cats), len(cats)))
    for x, y in zip(a, b):
        m[idx[x], idx[y]] += 1
    return m


def cohen_kappa(a: Sequence, b: Sequence, cats: Sequence, weights: Optional[str] = None) -> float:
    """Cohen's kappa; weights=None (nominal), 'linear' or 'quadratic' (ordered categories)."""
    m = confusion(a, b, cats)
    n, k = m.sum(), len(cats)
    if n == 0:
        return float("nan")
    if weights is None:
        w = np.eye(k)
    else:
        i, j = np.indices((k, k))
        d = np.abs(i - j) / (k - 1)
        w = 1 - d if weights == "linear" else 1 - d ** 2
    p = m / n
    po = float((w * p).sum())
    pe = float((w * np.outer(p.sum(1), p.sum(0))).sum())
    return float("nan") if math.isclose(pe, 1.0) else (po - pe) / (1 - pe)


def gwet_ac1(a: Sequence, b: Sequence, cats: Sequence) -> float:
    """Gwet's AC1: robust when most items fall into one category (kappa paradox)."""
    m = confusion(a, b, cats)
    n, q = m.sum(), len(cats)
    if n == 0:
        return float("nan")
    po = np.trace(m) / n
    pi = (m.sum(1) + m.sum(0)) / (2 * n)
    pe = float((pi * (1 - pi)).sum()) / (q - 1)
    return float((po - pe) / (1 - pe))


def bootstrap_ci(a: Sequence, b: Sequence, stat, reps: int = 2000, seed: int = 1,
                 level: float = 0.95) -> Tuple[float, float]:
    rng = np.random.default_rng(seed)
    a, b = np.asarray(a, dtype=object), np.asarray(b, dtype=object)
    vals = []
    for _ in range(reps):
        idx = rng.integers(0, len(a), len(a))
        v = stat(a[idx], b[idx])
        if not math.isnan(v):
            vals.append(v)
    if not vals:
        return float("nan"), float("nan")
    lo, hi = np.percentile(vals, [(1 - level) / 2 * 100, (1 + level) / 2 * 100])
    return float(lo), float(hi)


# ---------------------------------------------------------------- sampling
def strata_of(kb: KnowledgeBase) -> Dict[str, Tuple[int, bool]]:
    """Stratum of each link: drafted confidence level and whether it has evidence records."""
    with_ev = set(kb.evidence["link_id"])
    return {lid: (int(r["detail_level"] or 4), lid in with_ev) for lid, r in kb.links.iterrows()}


def draw_sample(kb: KnowledgeBase, n: int, seed: int, minimum: int = 2
                ) -> Tuple[List[str], Dict[str, List[int]]]:
    """Stratified random sample with proportional allocation and a minimum per stratum."""
    groups: Dict[Tuple[int, bool], List[str]] = {}
    for lid, s in strata_of(kb).items():
        groups.setdefault(s, []).append(lid)
    total = sum(len(v) for v in groups.values())
    n = min(n, total)
    raw = {s: n * len(v) / total for s, v in groups.items()}
    floor = {s: min(len(v), minimum) for s, v in groups.items()}
    alloc = {s: max(floor[s], min(len(groups[s]), math.floor(raw[s]))) for s in groups}
    diff = n - sum(alloc.values())
    while diff != 0:
        if diff > 0:
            cand = [s for s in groups if alloc[s] < len(groups[s])]
            s = max(cand, key=lambda s: raw[s] - alloc[s])
            alloc[s] += 1
            diff -= 1
        else:
            cand = [s for s in groups if alloc[s] > floor[s]]
            if not cand:
                break
            s = max(cand, key=lambda s: alloc[s] - raw[s])
            alloc[s] -= 1
            diff += 1
    rng = random.Random(seed)
    ids: List[str] = []
    for s in sorted(groups):
        ids += rng.sample(sorted(groups[s]), alloc[s])
    strata = {f"confidence {s[0]}, {'with' if s[1] else 'no'} evidence": [len(groups[s]), alloc[s]]
              for s in sorted(groups)}
    return sorted(ids), strata


# ---------------------------------------------------------------- workbooks
def _guide(role: str, n_sample: int, seed: int) -> List[str]:
    who = ([
        "# Your role: rater A (first author)",
        "Verify every link in the sheet 'links' and every record in the sheet 'evidence'.",
        f"A second rater independently verifies a stratified random sample of {n_sample} links (seed {seed}) in "
        "rater_B_sample.xlsx. Do not discuss individual links with rater B before both of you are finished.",
        "When both are finished, run: python analysis/verification.py kappa  (before resolving any disagreement). "
        "Then discuss the disagreements and record the consensus decision here.",
    ] if role == "A" else [
        "# Your role: rater B (second rater)",
        f"Verify the {n_sample} links in the sheet 'links' independently. Do not open link_verification.xlsx and "
        "do not discuss these links with rater A before both of you are finished.",
        "The evidence sheet lists the sources of these links for reference; checking it is optional for you.",
    ])
    return [
        "# Verification of the drafted knowledge graph",
        "Every link and evidence record in data/knowledge_graph.xlsx "
        "has the status 'draft'. This workbook records the human verification. Fill in only the yellow "
        "columns; the blue columns show the draft and are not read back.",
        *who,
        "# Link decision (column 'decision')",
        "accept: the relation exists as drafted; type, sign, strength, confidence and conditions are right.",
        "change: the relation exists, but sign, strength, confidence or conditions must differ. Enter only the "
        "corrected values in the 'corrected ...' columns (empty = unchanged). Other corrections (source or "
        "target, type, direct flag, moderators) go into 'comment'; the apply step lists them for manual editing.",
        "reject: the relation does not belong in the graph (no such effect, reversed causality, duplicate of "
        "another link, or not defensible). The apply step switches the link off (enabled = FALSE) and keeps it "
        "for the record.",
        "# Values",
        "sign: + target rises when the source rises; - target falls; optimum non-monotonic; category depends "
        "on the option; ? effect reported but direction unclear; none studied and no effect found.",
        "strength: 1 low, 2 medium, 3 high (effect on the target within the usual parameter range).",
        "confidence: 1 established physical or geometric relation (no source needed); 2 several independent "
        "studies or own tests; 3 single study; 4 expert judgement only. It must follow from the verified evidence.",
        "conditions: same syntax as the workbook, e.g. material.polymer_class == semi-crystalline; several "
        "conditions separated by ';'.",
        "# Evidence check (sheet 'evidence', column 'check')",
        "Open the source (URL) and compare the drafted finding and reported sign with the full text, not only "
        "with the abstract. Add the DOI of every record you check.",
        "correct: the source reports the finding as paraphrased. corrected: the source is right, but the finding, "
        "sign or support needs a correction (fill the corrected columns). wrong: the source does not report this "
        "finding; the apply step moves the record to the sheet 'evidence_rejected'.",
        "# Practical notes",
        "Sort or filter by target or by mechanism so that related links are judged together. Fill 'verifier' "
        "(initials) and 'date'. Partial progress is fine: kappa, report and apply only use rows with a decision.",
        "Typing + or - is safe: the yellow sign columns are formatted as text.",
    ]


def _write_guide(ws, lines: List[str]) -> None:
    ws.column_dimensions["A"].width = 125
    for line in lines:
        head = line.startswith("# ")
        ws.append([line[2:] if head else line])
        c = ws.cell(row=ws.max_row, column=1)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        if head:
            c.font = Font(bold=True, size=12 if ws.max_row == 1 else 11)


def _write_table(ws, draft: List[Tuple[str, int]], check: List[Tuple[str, int]], rows: List[list],
                 lists: Dict[str, Sequence], text_cols: Sequence[str], freeze: str) -> None:
    cols = draft + check
    headers = [h for h, _ in cols]
    ws.append(headers)
    for i, (h, w) in enumerate(cols, start=1):
        c = ws.cell(row=1, column=i)
        c.font = Font(bold=True)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        c.fill = PatternFill("solid", fgColor=DRAFT_FILL if i <= len(draft) else CHECK_FILL)
        ws.column_dimensions[get_column_letter(i)].width = w
    for r in rows:
        ws.append(list(r) + [None] * len(check))
    last = len(rows) + 1
    top = Alignment(wrap_text=True, vertical="top")
    cell_fill = PatternFill("solid", fgColor=CHECK_CELL)
    for row in ws.iter_rows(min_row=2, max_row=last):
        for c in row:
            c.alignment = top
            if c.column > len(draft):
                c.fill = cell_fill
    for h in text_cols:
        ci = headers.index(h) + 1
        for r in range(2, last + 1):
            ws.cell(row=r, column=ci).number_format = "@"
    for h, options in lists.items():
        col = get_column_letter(headers.index(h) + 1)
        dv = DataValidation(type="list", formula1='"' + ",".join(str(o) for o in options) + '"', allow_blank=True)
        dv.error, dv.errorTitle, dv.showErrorMessage = "Choose a value from the list.", "Invalid value", True
        ws.add_data_validation(dv)
        dv.add(f"{col}2:{col}{max(last, 2)}")
    ws.freeze_panes = freeze
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{max(last, 2)}"


def _short_citation(citation: str) -> str:
    """'Vieweger et al. (2024). Title ...' -> 'Vieweger et al. (2024)'."""
    m = re.match(r"^(.*?\(\d{4}[a-z]?\))", citation)
    return m.group(1) if m else citation[:60]


def _link_rows(kb: KnowledgeBase, ids: Sequence[str]) -> List[list]:
    lab, cat = kb.nodes["label"].to_dict(), kb.nodes["category"].to_dict()
    rows = []
    for lid in ids:
        r = kb.links.loc[lid]
        ev = kb.evidence_for(lid)
        ev_txt = "; ".join(f"{eid}: {_short_citation(e['citation'])} [{e['sign_reported'] or 'no sign'}, "
                           f"{e['supports'] or '?'}]" for eid, e in ev.iterrows())
        mods = "; ".join(f"{lab.get(m, m)} ({m})" for m in split_list(r["moderators"]))
        rows.append([lid, r["type"], lab.get(r["source"], r["source"]), cat.get(r["source"], ""),
                     lab.get(r["target"], r["target"]), cat.get(r["target"], ""), r["sign"],
                     None if is_blank(r["strength"]) else int(r["strength"]),
                     None if is_blank(r["detail_level"]) else int(r["detail_level"]),
                     r["conditions"], mods, "yes" if r["direct"] else "no", r["rationale"], ev_txt])
    return rows


def _evidence_rows(kb: KnowledgeBase, link_ids: Optional[set] = None) -> List[list]:
    lab = kb.nodes["label"].to_dict()
    rows = []
    for eid, e in kb.evidence.iterrows():
        lid = e["link_id"]
        if link_ids is not None and lid not in link_ids:
            continue
        rel = "(link not found)"
        if lid in kb.links.index:
            l = kb.links.loc[lid]
            rel = f"{lab.get(l['source'], l['source'])} → {lab.get(l['target'], l['target'])}"
        year = e["year"]
        rows.append([eid, lid, rel, e["citation"], None if is_blank(year) else str(year).split(".")[0],
                     e["url"], e["source_type"], e["finding"], e["sign_reported"], e["supports"],
                     e["study_conditions"], e["added_by"]])
    return rows


def _write_workbook(path: str, kb: KnowledgeBase, link_ids: Sequence[str], role: str,
                    n_sample: int, seed: int) -> None:
    wb = Workbook()
    _write_guide(wb.active, _guide(role, n_sample, seed))
    wb.active.title = "guide"
    _write_table(wb.create_sheet("links"), LINK_DRAFT, LINK_CHECK, _link_rows(kb, link_ids),
                 {"decision": DECISIONS, "corrected sign": SIGNS, "corrected strength": (1, 2, 3),
                  "corrected confidence": LEVELS}, ("corrected sign",), "C2")
    _write_table(wb.create_sheet("evidence"), EV_DRAFT, EV_CHECK,
                 _evidence_rows(kb, None if role == "A" else set(link_ids)),
                 {"check": CHECKS, "corrected sign": SIGNS, "corrected supports": SUPPORTS},
                 ("corrected sign",), "C2")
    wb.save(path)


def make_workbooks(kb: KnowledgeBase, out_dir: str, n: int = 100, seed: int = 20261128,
                   force: bool = False) -> Dict[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    paths = {k: os.path.join(out_dir, FILES[k]) for k in ("main", "rater_b", "sample")}
    existing = [p for p in paths.values() if os.path.exists(p)]
    if existing and not force:
        raise FileExistsError("Refusing to overwrite (it may hold decisions): " + ", ".join(existing)
                              + ". Use --force only if you really want to start again.")
    ids, strata = draw_sample(kb, n, seed)
    _write_workbook(paths["main"], kb, list(kb.links.index), "A", len(ids), seed)
    _write_workbook(paths["rater_b"], kb, ids, "B", len(ids), seed)
    with open(paths["sample"], "w", encoding="utf-8") as f:
        json.dump({"created": dt.datetime.now().isoformat(timespec="seconds"), "seed": seed, "n": len(ids),
                   "links_total": int(len(kb.links)), "strata (size, sampled)": strata, "ids": ids},
                  f, indent=1, ensure_ascii=False)
    return paths


# ---------------------------------------------------------------- reading decisions back
def _clean(v: Any) -> str:
    return "" if is_blank(v) else str(v).strip()


def _sign(v: Any) -> str:
    s = _clean(v).lower().replace("−", "-").replace("–", "-")
    return s if s in SIGNS else ""


def _level(v: Any, allowed: Sequence[int]) -> Optional[int]:
    try:
        x = int(float(_clean(v)))
    except ValueError:
        return None
    return x if x in allowed else None


def read_table(path: str, sheet: str) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name=sheet, dtype=object)
    df.columns = [str(c).strip() for c in df.columns]
    df = df[~df["id"].map(is_blank)].copy()
    df["id"] = df["id"].map(lambda v: str(v).strip())
    return df.set_index("id", drop=False)


def decision(row: pd.Series) -> str:
    return _clean(row.get("decision")).lower()


def final_values(row: pd.Series) -> Dict[str, Any]:
    """Values of a link after verification (corrections count only for decision = change)."""
    d = decision(row)
    out = {"sign": _sign(row["sign"]), "strength": _level(row["strength"], (1, 2, 3)),
           "confidence": _level(row["confidence"], LEVELS)}
    if d == "change":
        out["sign"] = _sign(row["corrected sign"]) or out["sign"]
        out["strength"] = _level(row["corrected strength"], (1, 2, 3)) or out["strength"]
        out["confidence"] = _level(row["corrected confidence"], LEVELS) or out["confidence"]
    return out


def _pct(x: float) -> str:
    return f"{100 * x:.0f} %"


# ---------------------------------------------------------------- kappa
def kappa(main: str, rater_b: str, sample: str, out_path: Optional[str] = None,
          reps: int = 2000) -> Dict[str, Any]:
    s = json.load(open(sample, encoding="utf-8"))
    A, B = read_table(main, "links"), read_table(rater_b, "links")
    pairs, open_ids = [], []
    for lid in s["ids"]:
        if lid not in A.index or lid not in B.index:
            open_ids.append(lid)
            continue
        da, db = decision(A.loc[lid]), decision(B.loc[lid])
        if da not in DECISIONS or db not in DECISIONS:
            open_ids.append(lid)
            continue
        fa, fb = final_values(A.loc[lid]), final_values(B.loc[lid])
        pairs.append({"id": lid, "A": da, "B": db, "A_sign": fa["sign"], "B_sign": fb["sign"],
                      "A_confidence": fa["confidence"], "B_confidence": fb["confidence"],
                      "A_comment": _clean(A.loc[lid].get("comment")), "B_comment": _clean(B.loc[lid].get("comment"))})
    res: Dict[str, Any] = {"computed": dt.datetime.now().isoformat(timespec="seconds"), "sample_size": s["n"],
                           "seed": s["seed"], "n": len(pairs), "not_yet_rated": open_ids}
    if len(pairs) >= 2:
        a, b = [p["A"] for p in pairs], [p["B"] for p in pairs]
        k = cohen_kappa(a, b, DECISIONS)
        lo, hi = bootstrap_ci(a, b, lambda x, y: cohen_kappa(x, y, DECISIONS), reps)
        ac1 = gwet_ac1(a, b, DECISIONS)
        ac1_lo, ac1_hi = bootstrap_ci(a, b, lambda x, y: gwet_ac1(x, y, DECISIONS), reps)
        cm = confusion(a, b, DECISIONS).astype(int)
        res.update(agreement=sum(x == y for x, y in zip(a, b)) / len(a), kappa=k, kappa_ci95=[lo, hi],
                   ac1=ac1, ac1_ci95=[ac1_lo, ac1_hi],
                   confusion={"rows = rater A, columns = rater B": list(DECISIONS),
                              **{d: cm[i].tolist() for i, d in enumerate(DECISIONS)}},
                   marginals={"A": dict(Counter(a)), "B": dict(Counter(b))})
        kept = [p for p in pairs if p["A"] != "reject" and p["B"] != "reject"
                and p["A_sign"] and p["B_sign"] and p["A_confidence"] and p["B_confidence"]]
        if len(kept) >= 2:
            res["secondary (links kept by both raters)"] = {
                "n": len(kept),
                "sign_agreement": sum(p["A_sign"] == p["B_sign"] for p in kept) / len(kept),
                "sign_kappa": cohen_kappa([p["A_sign"] for p in kept], [p["B_sign"] for p in kept], SIGNS),
                "confidence_weighted_kappa_linear": cohen_kappa([p["A_confidence"] for p in kept],
                                                               [p["B_confidence"] for p in kept], LEVELS, "linear")}
        res["disagreements"] = [p for p in pairs if p["A"] != p["B"]]
        res["sentence"] = (f"Two raters independently verified a stratified random sample of {len(pairs)} links; "
                           f"they agreed on {_pct(res['agreement'])} of the decisions (Cohen's κ = {k:.2f}, "
                           f"95 % CI {lo:.2f}–{hi:.2f}; Gwet's AC1 = {ac1:.2f}).")
    res["pairs"] = pairs
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1, ensure_ascii=False)
    return res


# ---------------------------------------------------------------- report
def report(main: str, out_path: Optional[str] = None) -> Dict[str, Any]:
    L, E = read_table(main, "links"), read_table(main, "evidence")
    dec = L.apply(decision, axis=1)
    decided = dec[dec.isin(DECISIONS)]
    counts = Counter(decided)
    n = len(decided)
    shares = {d: (counts[d] / n if n else float("nan")) for d in DECISIONS}
    changed_attr: Counter = Counter()
    issues = []
    for lid, r in L.iterrows():
        d = dec[lid]
        if d and d not in DECISIONS:
            issues.append(f"{lid}: unknown decision '{r['decision']}'")
        corr = {c: _clean(r[c]) for c in ("corrected sign", "corrected strength", "corrected confidence",
                                          "corrected conditions")}
        if d == "change":
            for c, v in corr.items():
                if v:
                    changed_attr[c.replace("corrected ", "")] += 1
            if not any(corr.values()) and not _clean(r.get("comment")):
                issues.append(f"{lid}: 'change' without corrected values or comment")
        elif d in ("accept", "reject") and any(corr.values()):
            issues.append(f"{lid}: corrected values are ignored because the decision is '{d}'")
    by_conf: Dict[str, Dict[str, int]] = {}
    for lvl in LEVELS:
        sub = decided[L.loc[decided.index, "confidence"].map(lambda v: _level(v, LEVELS)) == lvl]
        by_conf[f"confidence {lvl}"] = dict(Counter(sub))
    chk = E["check"].map(lambda v: _clean(v).lower()) if "check" in E else pd.Series(dtype=object)
    checked = chk[chk.isin(CHECKS)]
    res = {"computed": dt.datetime.now().isoformat(timespec="seconds"),
           "links": {"total": int(len(L)), "decided": n, "counts": {d: counts[d] for d in DECISIONS},
                     "shares": shares, "changed attributes": dict(changed_attr),
                     "by drafted confidence": by_conf},
           "evidence": {"total": int(len(E)), "checked": int(len(checked)), "counts": dict(Counter(checked)),
                        "checked without doi": int(sum(1 for i in checked.index if not _clean(E.loc[i, 'doi'])))},
           "issues": issues}
    if n:
        part = "" if n == len(L) else f" (so far {n} of {len(L)} links)"
        res["sentence"] = (f"Of the {n} verified links{part}, {_pct(shares['accept'])} were accepted unchanged, "
                           f"{_pct(shares['change'])} were changed and {_pct(shares['reject'])} were rejected.")
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1, ensure_ascii=False)
    return res


# ---------------------------------------------------------------- write-back
def apply(main: str, data: str = DATA, write: bool = False, backup_dir: Optional[str] = None,
          today: Optional[str] = None) -> Dict[str, Any]:
    """Plan (and with write=True apply) the verified decisions to the knowledge-graph workbook."""
    today = today or dt.date.today().isoformat()
    kb = KnowledgeBase.load(data)
    L, E = read_table(main, "links"), read_table(main, "evidence")
    plan: List[Tuple[str, str, str, Any, Any]] = []   # (sheet, id, column, old, new)
    manual: List[str] = []
    moves: Dict[str, str] = {}
    for lid, r in L.iterrows():
        d = decision(r)
        if d not in DECISIONS:
            continue
        if lid not in kb.links.index:
            manual.append(f"{lid}: not in the workbook any more")
            continue
        cur = kb.links.loc[lid]
        drafted = (_sign(r["sign"]), _level(r["strength"], (1, 2, 3)), _level(r["confidence"], LEVELS))
        now = (cur["sign"], None if is_blank(cur["strength"]) else int(cur["strength"]),
               None if is_blank(cur["detail_level"]) else int(cur["detail_level"]))
        if drafted != now:
            manual.append(f"{lid}: the workbook changed since the sheet was made ({drafted} -> {now}); not applied")
            continue
        comment = _clean(r.get("comment"))
        if cur["status"] != "verified":
            plan.append(("links", lid, "status", cur["status"], "verified"))
        if d == "change":
            new = {"sign": _sign(r["corrected sign"]), "strength": _level(r["corrected strength"], (1, 2, 3)),
                   "detail_level": _level(r["corrected confidence"], LEVELS),
                   "conditions": _clean(r["corrected conditions"])}
            for col, v in new.items():
                if v not in ("", None) and v != cur[col]:
                    plan.append(("links", lid, col, cur[col], v))
            bad = [c for c in ("corrected sign", "corrected strength", "corrected confidence")
                   if _clean(r[c]) and new[{"corrected sign": "sign", "corrected strength": "strength",
                                            "corrected confidence": "detail_level"}[c]] in ("", None)]
            if bad:
                manual.append(f"{lid}: invalid value in {', '.join(bad)}")
            if comment:
                manual.append(f"{lid}: check the comment for edits outside sign/strength/confidence/conditions: {comment}")
        if d == "reject" and cur["enabled"]:
            plan.append(("links", lid, "enabled", True, False))
        if d != "accept" or comment:
            note = f"[verification {today}: {d}{': ' + comment if comment else ''}]"
            plan.append(("links", lid, "notes", cur["notes"], (cur["notes"] + " " + note).strip()))
    for eid, r in E.iterrows():
        c = _clean(r.get("check")).lower()
        if c not in CHECKS:
            continue
        if eid not in kb.evidence.index:
            manual.append(f"{eid}: evidence record not in the workbook any more")
            continue
        cur = kb.evidence.loc[eid]
        if c == "wrong":
            moves[eid] = _clean(r.get("comment"))
            continue
        plan.append(("evidence", eid, "verified", cur["verified"], True))
        doi = _clean(r.get("doi"))
        if doi and doi != cur["doi"]:
            plan.append(("evidence", eid, "doi", cur["doi"], doi))
        if c == "corrected":
            for src, col in (("corrected finding", "finding"), ("corrected sign", "sign_reported"),
                             ("corrected supports", "supports")):
                v = _clean(r.get(src))
                if src == "corrected sign":
                    v = _sign(v)
                elif src == "corrected supports":
                    v = v.lower() if v.lower() in SUPPORTS else ""
                if v and v != cur[col]:
                    plan.append(("evidence", eid, col, cur[col], v))
    summary = {"changes": len(plan), "links touched": len({p[1] for p in plan if p[0] == "links"}),
               "evidence touched": len({p[1] for p in plan if p[0] == "evidence"}),
               "evidence moved to evidence_rejected": sorted(moves), "manual follow-up": manual,
               "plan": plan, "written": False}
    if not write or not (plan or moves):
        return summary

    errors_before = len(kb.errors)
    backup_dir = backup_dir or os.path.join(os.path.dirname(data), "backups")
    os.makedirs(backup_dir, exist_ok=True)
    backup = os.path.join(backup_dir, f"knowledge_graph_{dt.datetime.now():%Y%m%d-%H%M%S}.xlsx")
    shutil.copy2(data, backup)
    wb = load_workbook(data)
    rows = {}
    for sheet in ("links", "evidence"):
        ws = wb[sheet]
        hdr = {str(c.value).strip(): c.column for c in ws[1] if c.value is not None}
        ids = {str(ws.cell(row=i, column=hdr["id"]).value).strip(): i for i in range(2, ws.max_row + 1)
               if not is_blank(ws.cell(row=i, column=hdr["id"]).value)}
        rows[sheet] = (ws, hdr, ids)
    for sheet, rid, col, _old, new in plan:
        ws, hdr, ids = rows[sheet]
        ws.cell(row=ids[rid], column=hdr[col]).value = new
    if moves:
        ws, hdr, ids = rows["evidence"]
        if "evidence_rejected" not in wb.sheetnames:
            wr = wb.create_sheet("evidence_rejected")
            wr.append([c.value for c in ws[1]] + ["rejected on", "comment"])
        wr = wb["evidence_rejected"]
        for eid, comment in moves.items():
            i = ids[eid]
            wr.append([ws.cell(row=i, column=c).value for c in range(1, ws.max_column + 1)] + [today, comment])
            for c in range(1, ws.max_column + 1):
                ws.cell(row=i, column=c).value = None
    wb.save(data)
    try:
        after = KnowledgeBase.load(data)
        new_errors = len(after.errors) - errors_before
    except Exception as ex:  # restore the workbook if it can no longer be read
        shutil.copy2(backup, data)
        raise RuntimeError(f"the updated workbook could not be loaded ({ex}); the backup was restored") from ex
    if new_errors > 0:
        shutil.copy2(backup, data)
        raise RuntimeError(f"the update introduced {new_errors} validation error(s); the backup was restored")
    summary.update(written=True, backup=backup)
    return summary


# ---------------------------------------------------------------- command line
def _print_kappa(res: Dict[str, Any]) -> None:
    print(f"Sample: {res['sample_size']} links (seed {res['seed']}); rated by both raters: {res['n']}")
    if res["not_yet_rated"]:
        print(f"Not yet rated by both: {len(res['not_yet_rated'])} link(s)")
    if "kappa" not in res:
        print("Nothing to compute yet.")
        return
    print(f"Agreement {_pct(res['agreement'])}, Cohen's kappa {res['kappa']:.3f} "
          f"(95 % CI {res['kappa_ci95'][0]:.3f} to {res['kappa_ci95'][1]:.3f}), Gwet's AC1 {res['ac1']:.3f}")
    print("Confusion (rows rater A, columns rater B: accept, change, reject):")
    for d in DECISIONS:
        print(f"  {d:<7} {res['confusion'][d]}")
    sec = res.get("secondary (links kept by both raters)")
    if sec:
        print(f"Links kept by both: {sec['n']}; sign agreement {_pct(sec['sign_agreement'])}, "
              f"sign kappa {sec['sign_kappa']:.3f}, confidence weighted kappa {sec['confidence_weighted_kappa_linear']:.3f}")
    print(f"Disagreements to discuss: {len(res['disagreements'])} (listed in the JSON file)")
    print("\nFor the paper:\n" + res["sentence"])


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make", help="write the rater workbooks")
    m.add_argument("--n", type=int, default=100, help="sample size for rater B (default 100)")
    m.add_argument("--seed", type=int, default=20261128)
    m.add_argument("--force", action="store_true", help="overwrite existing workbooks")
    sub.add_parser("kappa", help="agreement between the raters on the sample")
    sub.add_parser("report", help="shares of accepted, changed and rejected links")
    a = sub.add_parser("apply", help="write verified decisions to data/knowledge_graph.xlsx")
    a.add_argument("--write", action="store_true", help="really write (default: dry run)")
    args = ap.parse_args()
    paths = {k: os.path.join(OUT, v) for k, v in FILES.items()}

    if args.cmd == "make":
        kb = KnowledgeBase.load(DATA)
        made = make_workbooks(kb, OUT, args.n, args.seed, args.force)
        s = json.load(open(made["sample"], encoding="utf-8"))
        print(f"Rater A workbook: {made['main']}  ({len(kb.links)} links, {len(kb.evidence)} evidence records)")
        print(f"Rater B workbook: {made['rater_b']}  ({s['n']} links, seed {s['seed']})")
        print("Strata (links in stratum, sampled):")
        for k, (size, n) in s["strata (size, sampled)"].items():
            print(f"  {k:<36} {size:>4} {n:>4}")
    elif args.cmd == "kappa":
        _print_kappa(kappa(paths["main"], paths["rater_b"], paths["sample"], paths["kappa"]))
        print(f"\nDetails: {paths['kappa']}")
    elif args.cmd == "report":
        res = report(paths["main"], paths["report"])
        lk = res["links"]
        print(f"Links decided: {lk['decided']} of {lk['total']}  " + ", ".join(f"{d} {lk['counts'][d]}" for d in DECISIONS))
        ev = res["evidence"]
        print(f"Evidence checked: {ev['checked']} of {ev['total']}  {ev['counts']}; without DOI: {ev['checked without doi']}")
        for i in res["issues"]:
            print("  check:", i)
        if "sentence" in res:
            print("\nFor the paper:\n" + res["sentence"])
        print(f"\nDetails: {paths['report']}")
    elif args.cmd == "apply":
        res = apply(paths["main"], DATA, write=args.write)
        for sheet, rid, col, old, new in res["plan"]:
            print(f"  {sheet:<8} {rid:<6} {col:<13} {old!r} -> {new!r}")
        for eid in res["evidence moved to evidence_rejected"]:
            print(f"  evidence {eid:<6} moved to evidence_rejected")
        for msg in res["manual follow-up"]:
            print("  manual:", msg)
        print(f"{res['changes']} change(s) to {res['links touched']} link(s) and {res['evidence touched']} evidence record(s).")
        print(f"Written; backup: {res['backup']}" if res["written"] else
              "Dry run: nothing written. Add --write to apply.")


if __name__ == "__main__":
    main()
