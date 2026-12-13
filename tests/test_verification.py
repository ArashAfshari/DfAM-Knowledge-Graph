"""Checks of analysis/verification.py. Run:  python -m pytest tests
The end-to-end test works on a temporary copy; the real workbooks are never touched."""
import json
import os
import shutil
import sys

import pytest
from openpyxl import load_workbook

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "analysis"))
import verification as v  # noqa: E402
from kg import KnowledgeBase  # noqa: E402

DATA = os.path.join(ROOT, "data", "knowledge_graph.xlsx")

# 2 x 2 textbook table: both yes 20, A yes / B no 5, A no / B yes 10, both no 15
A_TXT = ["yes"] * 25 + ["no"] * 25
B_TXT = ["yes"] * 20 + ["no"] * 5 + ["yes"] * 10 + ["no"] * 15


def test_cohen_kappa_textbook():
    assert v.cohen_kappa(A_TXT, B_TXT, ["yes", "no"]) == pytest.approx(0.4)


def test_gwet_ac1_textbook():
    # pi = (0.55, 0.45): pe = 2 * 0.55 * 0.45 = 0.495; AC1 = (0.70 - 0.495) / 0.505
    assert v.gwet_ac1(A_TXT, B_TXT, ["yes", "no"]) == pytest.approx(0.205 / 0.505)


def test_weighted_kappa():
    same = [1, 2, 3, 4] * 5
    assert v.cohen_kappa(same, same, v.LEVELS, "linear") == pytest.approx(1.0)
    # po(w) = 5/6, pe(w) = 3/4 (worked out by hand) -> kappa_w = 1/3
    assert v.cohen_kappa([1, 1, 2, 2], [1, 2, 2, 3], v.LEVELS, "linear") == pytest.approx(1 / 3)


def test_bootstrap_ci_contains_estimate():
    lo, hi = v.bootstrap_ci(A_TXT, B_TXT, lambda x, y: v.cohen_kappa(x, y, ["yes", "no"]), reps=500)
    assert lo < 0.4 < hi


def test_sample_is_reproducible_and_stratified():
    kb = KnowledgeBase.load(DATA)
    ids1, strata = v.draw_sample(kb, 100, 7)
    ids2, _ = v.draw_sample(kb, 100, 7)
    assert ids1 == ids2 and len(set(ids1)) == 100
    assert set(ids1) <= set(kb.links.index)
    assert all(n >= min(size, 2) for size, n in strata.values())
    assert sum(n for _, n in strata.values()) == 100


def _fill(path, sheet, values):
    """values: {row id: {column: value}}"""
    wb = load_workbook(path)
    ws = wb[sheet]
    hdr = {c.value: c.column for c in ws[1]}
    for r in range(2, ws.max_row + 1):
        rid = ws.cell(row=r, column=hdr["id"]).value
        for col, val in values.get(rid, {}).items():
            ws.cell(row=r, column=hdr[col]).value = val
    wb.save(path)


def test_workflow_on_a_copy(tmp_path):
    data = str(tmp_path / "knowledge_graph.xlsx")
    shutil.copy(DATA, data)
    kb = KnowledgeBase.load(data)
    paths = v.make_workbooks(kb, str(tmp_path / "verification"), n=20, seed=3)
    with pytest.raises(FileExistsError):                       # never overwrite filled workbooks
        v.make_workbooks(kb, str(tmp_path / "verification"), n=20, seed=3)
    ids = json.load(open(paths["sample"], encoding="utf-8"))["ids"]
    flip = {"+": "-", "-": "+"}
    changed = next(i for i in ids if kb.links.loc[i, "sign"] in flip)
    rejected = next(i for i in ids if i != changed)
    disputed = next(i for i in ids if i not in (changed, rejected))
    new_sign = flip[kb.links.loc[changed, "sign"]]

    a = {i: {"decision": "accept"} for i in ids}
    a[changed] = {"decision": "change", "corrected sign": new_sign, "comment": "sign reversed"}
    a[rejected] = {"decision": "reject", "comment": "duplicate"}
    b = {i: dict(d) for i, d in a.items()}
    b[disputed] = {"decision": "change", "comment": "strength too high"}
    _fill(paths["main"], "links", a)
    _fill(paths["rater_b"], "links", b)
    ev_id = kb.evidence.index[0]
    _fill(paths["main"], "evidence", {ev_id: {"check": "correct", "doi": "10.0000/test"}})

    k = v.kappa(paths["main"], paths["rater_b"], paths["sample"], str(tmp_path / "kappa.json"), reps=200)
    assert k["n"] == 20 and k["agreement"] == pytest.approx(19 / 20)
    assert -1 <= k["kappa"] <= 1 and [d["id"] for d in k["disagreements"]] == [disputed]
    assert "κ" in k["sentence"]

    rep = v.report(paths["main"], str(tmp_path / "report.json"))
    assert rep["links"]["decided"] == 20
    assert rep["links"]["counts"] == {"accept": 18, "change": 1, "reject": 1}
    assert rep["evidence"]["checked"] == 1

    mtime = os.path.getmtime(data)
    dry = v.apply(paths["main"], data, write=False)
    assert dry["written"] is False and os.path.getmtime(data) == mtime and dry["changes"] > 0

    done = v.apply(paths["main"], data, write=True, backup_dir=str(tmp_path / "backups"), today="2026-12-01")
    assert done["written"] and os.path.exists(done["backup"])
    kb2 = KnowledgeBase.load(data)
    assert kb2.errors == []
    assert kb2.links.loc[changed, "sign"] == new_sign
    assert set(kb2.links.loc[ids, "status"]) == {"verified"}
    assert not kb2.links.loc[rejected, "enabled"] and "duplicate" in kb2.links.loc[rejected, "notes"]
    assert kb2.evidence.loc[ev_id, "verified"] and kb2.evidence.loc[ev_id, "doi"] == "10.0000/test"
    others = [i for i in kb2.links.index if i not in ids]
    assert set(kb2.links.loc[others, "status"]) == {"draft"}
