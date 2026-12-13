"""Data model: loads the knowledge-graph workbook and checks it.

The workbook (data/knowledge_graph.xlsx) is the single source of truth.
Sheets: nodes, links, evidence, machine_catalogue, material_catalogue.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

LAYERS = ["input", "mechanism", "output"]
NODE_STATES = ["active", "fixed", "disabled"]
SIGNS = ["+", "-", "optimum", "category", "?", "none"]
LINK_TYPES = ["influences", "constrains"]
STATUSES = ["draft", "verified"]
DIRECTIONS = ["max", "min", ""]

STRENGTH_LABEL = {1: "low", 2: "medium", 3: "high"}
DETAIL_LABEL = {                      # 1 = best established, 4 = coarsest
    1: "established physical or geometric relation",
    2: "several studies / own tests",
    3: "single study",
    4: "expert judgement",
}

REQUIRED_COLUMNS = {
    "nodes": ["id", "label", "layer", "category", "subgroup", "kind", "unit",
              "catalogue_field", "process_tags", "conditions", "phase",
              "direction", "enabled", "description"],
    "links": ["id", "source", "target", "type", "sign", "strength",
              "detail_level", "moderators", "conditions", "direct", "status",
              "enabled", "category_ranking", "rationale", "model", "notes"],
    "evidence": ["id", "link_id", "source_type", "citation", "year", "url",
                 "doi", "finding", "sign_reported", "supports",
                 "study_conditions", "added_by", "verified"],
    "machine_catalogue": ["id", "name", "process"],
    "material_catalogue": ["id", "name", "process"],
}

PROCESS_COLUMNS = ["tag", "name", "detailed", "note"]

_ORDINAL = {
    "none": 0, "no": 0, "very low": 0, "low": 1, "medium": 2, "moderate": 2,
    "high": 3, "very high": 4, "yes": 1,
}


def is_blank(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    return str(v).strip() == ""


def as_bool(v: Any, default: bool = True) -> bool:
    if is_blank(v):
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("true", "1", "yes", "y", "on", "wahr")


def as_number(v: Any) -> Optional[float]:
    """Number if the value is numeric (or a numeric string), else None."""
    if is_blank(v) or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def as_ordinal(v: Any) -> Optional[float]:
    """Comparable value for numbers and for words like low/medium/high."""
    n = as_number(v)
    if n is not None:
        return n
    if is_blank(v):
        return None
    return _ORDINAL.get(str(v).strip().lower())


def split_list(v: Any) -> List[str]:
    if is_blank(v):
        return []
    return [p.strip() for p in str(v).split(";") if p.strip()]


# --------------------------------------------------------------------------
# Conditions:  "material.polymer_class == semi-crystalline; machine.axes >= 5"
# All parts must hold (AND). Keys are <catalogue>.<column>.
# --------------------------------------------------------------------------
_COND_RE = re.compile(r"^\s*([A-Za-z_][\w.]*)\s*(==|!=|>=|<=|>|<)\s*(.+?)\s*$")


@dataclass
class Condition:
    key: str
    op: str
    value: str

    def text(self) -> str:
        return f"{self.key} {self.op} {self.value}"

    def evaluate(self, context: Dict[str, Any]) -> Optional[bool]:
        """True / False, or None when the scenario has no value for the key."""
        actual = context.get(self.key)
        if is_blank(actual):
            return None
        a_num, v_num = as_number(actual), as_number(self.value)
        if a_num is not None and v_num is not None:
            a, v = a_num, v_num
        else:
            a, v = str(actual).strip().lower(), self.value.strip().lower()
            if self.op in (">=", "<=", ">", "<"):
                ao, vo = as_ordinal(actual), as_ordinal(self.value)
                if ao is None or vo is None:
                    return None
                a, v = ao, vo
        return {
            "==": a == v, "!=": a != v, ">=": a >= v, "<=": a <= v,
            ">": a > v, "<": a < v,
        }[self.op]


def parse_conditions(text: Any) -> List[Condition]:
    out = []
    for part in split_list(text):
        m = _COND_RE.match(part)
        if not m:
            raise ValueError(f"cannot read condition '{part}'")
        out.append(Condition(m.group(1), m.group(2), m.group(3)))
    return out


def check_conditions(conds: List[Condition], context: Dict[str, Any]
                     ) -> Tuple[bool, str]:
    """(holds, reason). Unknown values do not switch anything off."""
    for c in conds:
        r = c.evaluate(context)
        if r is False:
            return False, f"needs {c.text()}"
    return True, ""


@dataclass
class Issue:
    level: str      # "error" or "warning"
    sheet: str
    item: str
    message: str

    def text(self) -> str:
        return f"[{self.level}] {self.sheet} / {self.item}: {self.message}"


@dataclass
class KnowledgeBase:
    path: str
    nodes: pd.DataFrame
    links: pd.DataFrame
    evidence: pd.DataFrame
    machines: pd.DataFrame
    materials: pd.DataFrame
    processes: pd.DataFrame
    mtime: float = 0.0
    issues: List[Issue] = field(default_factory=list)

    # ---- loading -------------------------------------------------------
    @classmethod
    def load(cls, path: str) -> "KnowledgeBase":
        sheets = pd.read_excel(path, sheet_name=None, dtype=object)
        missing = [s for s in list(REQUIRED_COLUMNS) + ["process_families"]
                   if s not in sheets]
        if missing:
            raise ValueError(f"workbook is missing sheet(s): {', '.join(missing)}")
        frames = {}
        for name, cols in REQUIRED_COLUMNS.items():
            df = sheets[name].copy()
            df.columns = [str(c).strip() for c in df.columns]
            lacking = [c for c in cols if c not in df.columns]
            if lacking:
                raise ValueError(
                    f"sheet '{name}' is missing column(s): {', '.join(lacking)}")
            df = df[~df["id"].map(is_blank)].copy()
            df["id"] = df["id"].map(lambda v: str(v).strip())
            frames[name] = df
        proc = sheets["process_families"].copy()
        proc.columns = [str(c).strip() for c in proc.columns]
        lacking = [c for c in PROCESS_COLUMNS[:2] if c not in proc.columns]
        if lacking:
            raise ValueError("sheet 'process_families' is missing column(s): "
                             + ", ".join(lacking))
        for c in PROCESS_COLUMNS:
            if c not in proc.columns:
                proc[c] = ""
        proc = proc[~proc["tag"].map(is_blank)].copy()
        proc["tag"] = proc["tag"].map(lambda v: str(v).strip().upper())
        kb = cls(
            path=path,
            nodes=frames["nodes"].set_index("id", drop=False),
            links=frames["links"].set_index("id", drop=False),
            evidence=frames["evidence"].set_index("id", drop=False),
            machines=frames["machine_catalogue"].set_index("id", drop=False),
            materials=frames["material_catalogue"].set_index("id", drop=False),
            processes=proc.set_index("tag", drop=False),
            mtime=os.path.getmtime(path),
        )
        kb._normalise()
        kb.issues = kb.validate()
        return kb

    def _normalise(self) -> None:
        n, l, e = self.nodes, self.links, self.evidence
        for col in ("label", "layer", "category", "subgroup", "kind", "unit",
                    "catalogue_field", "process_tags", "conditions", "phase",
                    "direction", "description"):
            n[col] = n[col].map(lambda v: "" if is_blank(v) else str(v).strip())
        n["layer"] = n["layer"].str.lower()
        n["direction"] = n["direction"].str.lower()
        n["enabled"] = n["enabled"].map(as_bool)
        for col in ("source", "target", "type", "sign", "moderators",
                    "conditions", "status", "category_ranking", "rationale",
                    "model", "notes"):
            l[col] = l[col].map(lambda v: "" if is_blank(v) else str(v).strip())
        l["sign"] = l["sign"].str.lower().replace({"−": "-", "–": "-"})
        l["type"] = l["type"].str.lower()
        l["status"] = l["status"].str.lower()
        l["enabled"] = l["enabled"].map(as_bool)
        l["direct"] = l["direct"].map(lambda v: as_bool(v, default=False))
        l["strength"] = l["strength"].map(lambda v: _level(v, STRENGTH_LABEL))
        l["detail_level"] = l["detail_level"].map(as_number)
        for col in ("link_id", "source_type", "citation", "url", "doi",
                    "finding", "sign_reported", "supports", "study_conditions",
                    "added_by"):
            e[col] = e[col].map(lambda v: "" if is_blank(v) else str(v).strip())
        e["sign_reported"] = e["sign_reported"].str.lower().replace(
            {"−": "-", "–": "-"})
        e["verified"] = e["verified"].map(lambda v: as_bool(v, default=False))
        for t in (self.machines, self.materials):
            t["process"] = t["process"].map(
                lambda v: "; ".join(x.upper() for x in split_list(v)))
        p = self.processes
        for col in ("name", "note"):
            p[col] = p[col].map(lambda v: "" if is_blank(v) else str(v).strip())
        p["detailed"] = p["detailed"].map(lambda v: as_bool(v, default=False))

    # ---- helpers -------------------------------------------------------
    @staticmethod
    def _in_process(cell: str, tag: str) -> bool:
        """Does a catalogue row's 'process' (one tag or several separated by
        ';') cover `tag`? An empty cell covers every family."""
        return not cell or tag in split_list(cell)

    def _of_process(self, table: pd.DataFrame, process: Optional[str]
                    ) -> pd.DataFrame:
        if is_blank(process):
            return table
        tag = str(process).strip().upper()
        return table[table["process"].map(lambda c: self._in_process(c, tag))]

    def machines_for(self, process: Optional[str]) -> pd.DataFrame:
        return self._of_process(self.machines, process)

    def materials_for(self, process: Optional[str]) -> pd.DataFrame:
        return self._of_process(self.materials, process)

    def process_name(self, process: Optional[str]) -> str:
        tag = "" if is_blank(process) else str(process).strip().upper()
        if tag in self.processes.index:
            return self.processes.loc[tag, "name"] or tag
        return tag

    @property
    def categories(self) -> List[str]:
        """Categories in the order they first appear in the nodes sheet."""
        seen: List[str] = []
        for c in self.nodes["category"]:
            if c not in seen:
                seen.append(c)
        return seen

    def category_layer(self, category: str) -> str:
        rows = self.nodes[self.nodes["category"] == category]
        return rows["layer"].iloc[0] if len(rows) else ""

    def evidence_for(self, link_id: str) -> pd.DataFrame:
        return self.evidence[self.evidence["link_id"] == link_id]

    def evidence_summary(self, link_id: str) -> Dict[str, Any]:
        ev = self.evidence_for(link_id)
        signs = set(s for s in ev["sign_reported"] if s in ("+", "-"))
        return {
            "n": int(len(ev)),
            "signs": sorted(signs),
            "conflict": len(signs) > 1 or "contradicts" in set(ev["supports"]),
        }

    def catalogue_context(self, machine: Optional[str], material: Optional[str],
                          process: Optional[str] = None) -> Dict[str, Any]:
        """Values that conditions and process_tags are checked against.

        'process' is the AM technology of the scenario. When it is not given it
        is taken from the machine. A machine or material of another technology
        than the scenario's is ignored, as if none were selected."""
        ctx: Dict[str, Any] = {}
        tag = "" if is_blank(process) else str(process).strip().upper()
        for prefix, table, key in (("machine", self.machines, machine),
                                   ("material", self.materials, material)):
            if key and key in table.index:
                if tag and not self._in_process(table.loc[key, "process"], tag):
                    continue
                for col, val in table.loc[key].items():
                    ctx[f"{prefix}.{col}"] = val
        if not tag:
            tag = ctx.get("machine.process", "") or ""
        ctx["process"] = tag
        return ctx

    # ---- checks --------------------------------------------------------
    def validate(self) -> List[Issue]:
        out: List[Issue] = []

        def err(sheet, item, msg):
            out.append(Issue("error", sheet, str(item), msg))

        def warn(sheet, item, msg):
            out.append(Issue("warning", sheet, str(item), msg))

        for name, df in (("nodes", self.nodes), ("links", self.links),
                         ("evidence", self.evidence),
                         ("machine_catalogue", self.machines),
                         ("material_catalogue", self.materials)):
            dup = df.index[df.index.duplicated()].unique()
            for d in dup:
                err(name, d, "id is used more than once")

        tags = set(self.processes.index)
        for name, df in (("machine_catalogue", self.machines),
                         ("material_catalogue", self.materials)):
            for rid, r in df.iterrows():
                for t in split_list(r["process"]):
                    if t not in tags:
                        warn(name, rid, f"process '{t}' is not a tag in "
                                        "process_families")
        for tag, r in self.processes.iterrows():
            if r["detailed"] and not (
                    len(self.machines_for(tag)) or len(self.materials_for(tag))):
                warn("process_families", tag,
                     "marked as detailed but has no machine or material")

        cat_cols = {"machine": set(self.machines.columns),
                    "material": set(self.materials.columns)}

        def check_conds(sheet, item, text):
            try:
                for c in parse_conditions(text):
                    prefix, _, col = c.key.partition(".")
                    if prefix not in cat_cols or col not in cat_cols[prefix]:
                        warn(sheet, item,
                             f"condition key '{c.key}' is not a catalogue column")
            except ValueError as ex:
                err(sheet, item, str(ex))

        for nid, r in self.nodes.iterrows():
            if r["layer"] not in LAYERS:
                err("nodes", nid, f"layer '{r['layer']}' is not one of {LAYERS}")
            if r["direction"] not in DIRECTIONS:
                err("nodes", nid, "direction must be max, min or empty")
            if r["catalogue_field"]:
                prefix, _, col = r["catalogue_field"].partition(".")
                if prefix not in cat_cols or col not in cat_cols[prefix]:
                    err("nodes", nid,
                        f"catalogue_field '{r['catalogue_field']}' not found")
            check_conds("nodes", nid, r["conditions"])
            for t in split_list(r["process_tags"]):
                if t.lower() != "all" and t.upper() not in tags:
                    warn("nodes", nid, f"process tag '{t}' is not a tag in "
                                       "process_families")

        ids = set(self.nodes.index)
        for lid, r in self.links.iterrows():
            for end in ("source", "target"):
                if r[end] not in ids:
                    err("links", lid, f"{end} '{r[end]}' is not a node id")
            if r["source"] == r["target"]:
                err("links", lid, "source and target are the same node")
            if r["type"] not in LINK_TYPES:
                err("links", lid, f"type must be one of {LINK_TYPES}")
            if r["sign"] not in SIGNS and r["type"] == "influences":
                err("links", lid, f"sign must be one of {SIGNS}")
            if r["strength"] not in (1, 2, 3):
                err("links", lid, "strength must be 1-3 or low/medium/high")
            if r["detail_level"] not in (1, 2, 3, 4):
                err("links", lid, "detail_level must be 1-4")
            if r["status"] not in STATUSES:
                err("links", lid, f"status must be one of {STATUSES}")
            for m in split_list(r["moderators"]):
                if m not in ids:
                    err("links", lid, f"moderator '{m}' is not a node id")
            check_conds("links", lid, r["conditions"])

        pairs = self.links[self.links["type"] == "influences"].groupby(
            ["source", "target"]).size()
        for (s, t), n in pairs.items():
            if n > 1:
                warn("links", f"{s} -> {t}", f"{n} links describe the same relation")

        lids = set(self.links.index)
        for eid, r in self.evidence.iterrows():
            if r["link_id"] not in lids:
                err("evidence", eid, f"link_id '{r['link_id']}' is not a link id")
            if r["sign_reported"] not in SIGNS + [""]:
                warn("evidence", eid,
                     f"sign_reported is not one of {SIGNS} or empty")

        linked = set(self.links["source"]) | set(self.links["target"])
        for nid in self.nodes.index:
            if nid not in linked:
                warn("nodes", nid, "node has no links yet")
        return out

    @property
    def errors(self) -> List[Issue]:
        return [i for i in self.issues if i.level == "error"]

    @property
    def warnings(self) -> List[Issue]:
        return [i for i in self.issues if i.level == "warning"]


def _level(v: Any, labels: Dict[int, str]) -> Optional[int]:
    n = as_number(v)
    if n is not None:
        return int(n)
    if is_blank(v):
        return None
    inv = {name: k for k, name in labels.items()}
    return inv.get(str(v).strip().lower())
