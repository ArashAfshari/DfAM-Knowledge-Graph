"""Reasoning engine: applies a scenario to the knowledge base and answers
questions on the part of the graph that is switched on.

A scenario = selected machine and material + the user's on/off choices.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

import networkx as nx

from .model import (KnowledgeBase, as_ordinal, check_conditions, is_blank,
                    parse_conditions, split_list)

DIRECT_MODES = ["auto", "always", "never"]


@dataclass
class Scenario:
    name: str = "Unsaved scenario"
    process: Optional[str] = None       # AM technology tag, e.g. MEX
    machine: Optional[str] = None
    material: Optional[str] = None
    category_states: Dict[str, str] = field(default_factory=dict)
    node_states: Dict[str, str] = field(default_factory=dict)
    link_states: Dict[str, bool] = field(default_factory=dict)
    objectives: List[str] = field(default_factory=list)
    include_drafts: bool = True
    max_detail: int = 4                 # include links up to this level
    direct_links: str = "auto"
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Scenario":
        d = dict(d or {})
        for old in ("min_confidence", "min_detail"):   # scale used before Nov 2026
            if old in d:                               # (4 = best); now 1 = best
                d.setdefault("max_detail", 5 - int(d.pop(old) or 1))
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def save(self, folder: str) -> str:
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, scenario_filename(self.name))
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)
        return path

    @classmethod
    def load(cls, path: str) -> "Scenario":
        with open(path, "r", encoding="utf-8") as f:
            return cls.from_dict(json.load(f))


def scenario_filename(name: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9 _.-]+", "", name).strip().replace(" ", "_")
    return (safe or "scenario") + ".json"


def list_scenarios(folder: str) -> List[str]:
    if not os.path.isdir(folder):
        return []
    return sorted(f for f in os.listdir(folder) if f.lower().endswith(".json"))


# ---- sign algebra ----------------------------------------------------------
def link_sign(sign: str) -> str:
    """'+', '-' or '?' (optimum / depends on category)."""
    return sign if sign in ("+", "-") else "?"


def mul(a: str, b: str) -> str:
    if "?" in (a, b):
        return "?"
    return "+" if a == b else "-"


def net_sign(signs: Set[str]) -> str:
    """Summary of the signs of all paths: '+', '-', 'mixed' or 'depends'."""
    definite = signs & {"+", "-"}
    if definite == {"+"}:
        return "+"
    if definite == {"-"}:
        return "-"
    if len(definite) == 2:
        return "mixed"
    return "depends"


SIGN_TEXT = {"+": "raises", "-": "lowers", "mixed": "mixed",
             "depends": "depends"}


class Engine:
    def __init__(self, kb: KnowledgeBase, scenario: Scenario):
        self.kb = kb
        self.sc = scenario
        self.context = kb.catalogue_context(scenario.machine, scenario.material,
                                            scenario.process)
        self.process: str = self.context.get("process", "")
        self.node_state: Dict[str, Tuple[str, str]] = {}
        self.link_state: Dict[str, Tuple[bool, str]] = {}
        self.cycle_breaks: List[str] = []
        self._reach_cache: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self._resolve_nodes()
        self._resolve_links()
        self._build_graph()

    # ---- which nodes and links are switched on -------------------------
    def _resolve_nodes(self) -> None:
        sc = self.sc
        for nid, r in self.kb.nodes.iterrows():
            if not r["enabled"]:
                self.node_state[nid] = ("disabled", "switched off in the workbook")
                continue
            try:
                ok, why = check_conditions(parse_conditions(r["conditions"]),
                                           self.context)
            except ValueError:
                ok, why = True, ""
            if not ok:
                self.node_state[nid] = ("na", "not applicable: " + why)
                continue
            tags = [t.upper() for t in split_list(r["process_tags"])]
            proc = self.process
            if tags and "ALL" not in tags and proc and proc not in tags:
                self.node_state[nid] = (
                    "na", f"not applicable: technology is "
                          f"{self.kb.process_name(proc)}")
                continue
            cat = sc.category_states.get(r["category"], "active")
            own = sc.node_states.get(nid)
            if cat == "disabled":
                self.node_state[nid] = ("disabled", "category is switched off")
            elif own == "disabled":
                self.node_state[nid] = ("disabled", "switched off")
            elif r["layer"] == "input" and (
                    own == "fixed" or (cat == "fixed" and own is None)):
                why = "fixed" if own == "fixed" else "category is fixed"
                self.node_state[nid] = ("fixed", why)
            else:
                self.node_state[nid] = ("active", "")

    def transmits(self, nid: str) -> bool:
        return self.node_state[nid][0] in ("active", "fixed")

    def _resolve_links(self) -> None:
        sc, labels = self.sc, self.kb.nodes["label"]
        for lid, r in self.kb.links.iterrows():
            state: Tuple[bool, str] = (True, "")
            if not r["enabled"]:
                state = (False, "switched off in the workbook")
            elif sc.link_states.get(lid) is False:
                state = (False, "switched off")
            else:
                for end in (r["source"], r["target"]):
                    if end in self.node_state and not self.transmits(end):
                        kind = self.node_state[end][0]
                        word = ("not applicable" if kind == "na"
                                else "switched off")
                        state = (False, f"'{labels[end]}' is {word}")
                        break
            if state[0]:
                try:
                    ok, why = check_conditions(
                        parse_conditions(r["conditions"]), self.context)
                except ValueError:
                    ok, why = True, ""
                if not ok:
                    state = (False, "not applicable: " + why)
                elif r["type"] == "influences" and r["sign"] == "none":
                    state = (False, "studied: no effect found")
                elif r["status"] == "draft" and not sc.include_drafts:
                    state = (False, "draft link (drafts are excluded)")
                elif (r["detail_level"] or 4) > sc.max_detail:
                    state = (False, "detail level coarser than the filter")
            self.link_state[lid] = state

    def _build_graph(self) -> None:
        links = self.kb.links
        g = nx.DiGraph()
        g.add_nodes_from(n for n in self.kb.nodes.index if self.transmits(n))
        direct: List[str] = []
        for lid, r in links.iterrows():
            if not self.link_state[lid][0] or r["type"] != "influences":
                continue
            if r["direct"]:
                direct.append(lid)
            else:
                self._add_edge(g, lid, r)
        mode = self.sc.direct_links
        for lid in direct:
            r = links.loc[lid]
            if mode == "never":
                self.link_state[lid] = (False, "direct links are hidden")
            elif mode == "auto" and nx.has_path(g, r["source"], r["target"]):
                self.link_state[lid] = (
                    False, "covered by a path through the mechanisms")
        for lid in direct:
            if self.link_state[lid][0]:
                self._add_edge(g, lid, links.loc[lid])
        while not nx.is_directed_acyclic_graph(g):
            cycle = nx.find_cycle(g)
            u, v = min(((a, b) for a, b in cycle),
                       key=lambda e: (g.edges[e]["strength"],
                                      -g.edges[e]["detail"]))
            lid = g.edges[u, v]["id"]
            g.remove_edge(u, v)
            self.cycle_breaks.append(lid)
            self.link_state[lid] = (False, "ignored: it closes a loop")
        self.graph = g

    @staticmethod
    def _add_edge(g: nx.DiGraph, lid: str, r: Any) -> None:
        s, t = r["source"], r["target"]
        new = dict(id=lid, sign=link_sign(r["sign"]),
                   strength=int(r["strength"] or 1),
                   detail=int(r["detail_level"] or 4))
        # detail level: 1 = established relation ... 4 = expert judgement
        if g.has_edge(s, t) and (g.edges[s, t]["strength"],
                                 -g.edges[s, t]["detail"]) >= (
                                     new["strength"], -new["detail"]):
            return
        g.add_edge(s, t, **new)

    # ---- propagation towards one target --------------------------------
    def reach(self, target: str) -> Dict[str, Dict[str, Any]]:
        """For every node with a path to `target`: signs of all paths, the
        strongest path (weakest-link rule), and the number of paths."""
        if target in self._reach_cache:
            return self._reach_cache[target]
        g = self.graph
        out: Dict[str, Dict[str, Any]] = {}
        if target not in g:
            self._reach_cache[target] = out
            return out
        sub = nx.ancestors(g, target) | {target}
        order = list(nx.topological_sort(g.subgraph(sub)))
        info: Dict[str, Dict[str, Any]] = {
            target: dict(signs={"+"}, key=(4, 0, 0), n=1, nxt=None)}
        # key = (weakest strength, -(coarsest detail level), -length):
        # larger is better, so the best path is the max key.
        for v in reversed(order):
            if v == target:
                continue
            signs: Set[str] = set()
            best, nxt, n = None, None, 0
            for w in g.successors(v):
                if w not in info:
                    continue
                e, iw = g.edges[v, w], info[w]
                signs |= {mul(e["sign"], s) for s in iw["signs"]}
                key = (min(e["strength"], iw["key"][0]),
                       -max(e["detail"], -iw["key"][1]),
                       iw["key"][2] - 1)
                if best is None or key > best:
                    best, nxt = key, w
                n += iw["n"]
            info[v] = dict(signs=signs, key=best, n=n, nxt=nxt)
        for v, i in info.items():
            if v == target:
                continue
            path, sign, cur = [v], "+", v
            while info[cur]["nxt"] is not None:
                nx_ = info[cur]["nxt"]
                sign = mul(sign, g.edges[cur, nx_]["sign"])
                path.append(nx_)
                cur = nx_
            out[v] = dict(
                node=v, sign=net_sign(i["signs"]), best_sign=sign,
                nonmonotonic="?" in i["signs"] and bool(i["signs"] - {"?"}),
                strength=i["key"][0], detail=-i["key"][1],
                length=-i["key"][2], n_paths=i["n"], path=path)
        self._reach_cache[target] = out
        return out

    def _row(self, r: Dict[str, Any], node: str, target: str) -> Dict[str, Any]:
        n = self.kb.nodes.loc[node]
        row = dict(r)
        row.update(label=n["label"], category=n["category"], layer=n["layer"],
                   kind=n["kind"], state=self.node_state[node][0],
                   target=target, direct=self.direct_evidence(node, target))
        return row

    def direct_evidence(self, source: str, target: str) -> Dict[str, Any]:
        """Empirical (black-box) studies on source -> target, if any."""
        l = self.kb.links
        hit = l[(l["source"] == source) & (l["target"] == target) & l["direct"]]
        if not len(hit):
            return {"n": 0, "signs": [], "conflict": False, "link": None}
        lid = hit.index[0]
        s = self.kb.evidence_summary(lid)
        s["link"] = lid
        return s

    @staticmethod
    def _rank(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return sorted(rows, key=lambda r: (r["state"] != "active",
                                           -r["strength"], r["detail"],
                                           -r["n_paths"], r["label"]))

    # ---- questions ------------------------------------------------------
    def backward(self, objective: str) -> Dict[str, List[Dict[str, Any]]]:
        """What affects this objective? Inputs ranked, plus the mechanisms
        and intermediate states the effects pass through."""
        levers, via = [], []
        for node, r in self.reach(objective).items():
            row = self._row(r, node, objective)
            (levers if row["layer"] == "input" else via).append(row)
        return {"levers": self._rank(levers), "via": self._rank(via)}

    def forward(self, node: str) -> List[Dict[str, Any]]:
        """What does this node affect?"""
        if node not in self.graph:
            return []
        rows = []
        for t in nx.descendants(self.graph, node):
            r = self.reach(t).get(node)
            if r:
                n = self.kb.nodes.loc[t]
                row = dict(r)
                row.update(node=t, label=n["label"], category=n["category"],
                           layer=n["layer"], state=self.node_state[t][0],
                           source=node, direction=n["direction"],
                           direct=self.direct_evidence(node, t))
                rows.append(row)
        return sorted(rows, key=lambda r: (r["layer"] != "output",
                                           -r["strength"], r["detail"],
                                           r["label"]))

    def paths(self, source: str, target: str, k: int = 5,
              cutoff: int = 7, cap: int = 4000) -> List[Dict[str, Any]]:
        g = self.graph
        if source not in g or target not in g:
            return []
        found = []
        for i, p in enumerate(nx.all_simple_paths(g, source, target,
                                                  cutoff=cutoff)):
            if i >= cap:
                break
            edges = [g.edges[a, b] for a, b in zip(p, p[1:])]
            sign = "+"
            for e in edges:
                sign = mul(sign, e["sign"])
            found.append(dict(
                nodes=p, links=[e["id"] for e in edges], sign=sign,
                strength=min(e["strength"] for e in edges),
                detail=max(e["detail"] for e in edges)))
        found.sort(key=lambda d: (-d["strength"], d["detail"],
                                  len(d["nodes"])))
        return found[:k]

    def tradeoffs(self, objectives: List[str]) -> List[Dict[str, Any]]:
        """Inputs that push two objectives in opposite (or the same)
        desirable directions."""
        want = {"max": 1, "min": -1}
        rows = []
        objs = [o for o in objectives if o in self.graph]
        for i, a in enumerate(objs):
            for b in objs[i + 1:]:
                ra, rb = self.reach(a), self.reach(b)
                da = want.get(self.kb.nodes.loc[a, "direction"], 0)
                db = want.get(self.kb.nodes.loc[b, "direction"], 0)
                for node in set(ra) & set(rb):
                    n = self.kb.nodes.loc[node]
                    if n["layer"] != "input":
                        continue
                    sa, sb = ra[node]["sign"], rb[node]["sign"]
                    if sa in "+-" and sb in "+-" and da and db:
                        ea = (1 if sa == "+" else -1) * da
                        eb = (1 if sb == "+" else -1) * db
                        kind = "conflict" if ea * eb < 0 else "synergy"
                    elif not (da and db):
                        kind = "no target direction"
                    else:
                        kind = "possible conflict"
                    rows.append(dict(
                        node=node, label=n["label"], category=n["category"],
                        state=self.node_state[node][0], a=a, b=b,
                        sign_a=sa, sign_b=sb, kind=kind,
                        strength=min(ra[node]["strength"],
                                     rb[node]["strength"]),
                        detail=max(ra[node]["detail"],
                                   rb[node]["detail"])))
        order = {"conflict": 0, "possible conflict": 1, "synergy": 2,
                 "no target direction": 3}
        rows.sort(key=lambda r: (order[r["kind"]], r["state"] != "active",
                                 -r["strength"], r["detail"], r["label"]))
        return rows

    def compare(self, other: "Engine", objectives: List[str]) -> Dict[str, Any]:
        """Differences between this scenario (A) and another one (B)."""
        kb = self.kb
        a_on = {l for l, s in self.link_state.items() if s[0]}
        b_on = {l for l, s in other.link_state.items() if s[0]}
        a_nodes = {n for n in kb.nodes.index if self.transmits(n)}
        b_nodes = {n for n in kb.nodes.index if other.transmits(n)}
        attrs = []
        want = {"max": 1, "min": -1}
        for nid, n in kb.nodes.iterrows():
            f = n["catalogue_field"]
            if not f:
                continue
            va, vb = self.context.get(f), other.context.get(f)
            if is_blank(va) and is_blank(vb):
                continue
            if str(va) == str(vb):
                continue
            oa, ob = as_ordinal(va), as_ordinal(vb)
            delta = 0 if oa is None or ob is None else (ob > oa) - (ob < oa)
            effects = []
            for o in objectives:
                r = self.reach(o).get(nid) or other.reach(o).get(nid)
                if not r:
                    continue
                d = want.get(kb.nodes.loc[o, "direction"], 0)
                if delta and d and r["sign"] in "+-":
                    e = delta * (1 if r["sign"] == "+" else -1) * d
                    verdict = "B better" if e > 0 else "A better"
                else:
                    verdict = "not decidable"
                effects.append(dict(objective=o, sign=r["sign"],
                                    strength=r["strength"], verdict=verdict))
            attrs.append(dict(node=nid, label=n["label"],
                              category=n["category"], a=va, b=vb,
                              unit=n["unit"], effects=effects))
        levers = {}
        for o in objectives:
            ra = {r["node"]: r for r in self.backward(o)["levers"]}
            rb = {r["node"]: r for r in other.backward(o)["levers"]}
            rows = []
            for node in list(ra) + [n for n in rb if n not in ra]:
                x, y = ra.get(node), rb.get(node)
                if x and y and (x["sign"], x["strength"], x["state"]) == (
                        y["sign"], y["strength"], y["state"]):
                    continue
                rows.append(dict(node=node,
                                 label=kb.nodes.loc[node, "label"],
                                 category=kb.nodes.loc[node, "category"],
                                 a=x, b=y))
            levers[o] = rows
        return dict(links_only_a=sorted(a_on - b_on),
                    links_only_b=sorted(b_on - a_on),
                    nodes_only_a=sorted(a_nodes - b_nodes),
                    nodes_only_b=sorted(b_nodes - a_nodes),
                    attributes=attrs, levers=levers)

    def constraints(self, node: str) -> List[Dict[str, Any]]:
        l = self.kb.links
        hit = l[(l["type"] == "constrains") &
                ((l["source"] == node) | (l["target"] == node))]
        return [dict(id=lid, source=r["source"], target=r["target"],
                     rationale=r["rationale"], active=self.link_state[lid][0],
                     reason=self.link_state[lid][1])
                for lid, r in hit.iterrows()]

    def catalogue_value(self, node: str) -> Optional[Any]:
        f = self.kb.nodes.loc[node, "catalogue_field"]
        v = self.context.get(f) if f else None
        return None if is_blank(v) else v

    def moderators(self, link_id: str) -> List[str]:
        return split_list(self.kb.links.loc[link_id, "moderators"])

    def summary(self) -> Dict[str, int]:
        ns = [s[0] for s in self.node_state.values()]
        infl = self.kb.links["type"] == "influences"
        on = sum(1 for l, s in self.link_state.items() if s[0])
        return dict(
            nodes=len(ns), active=ns.count("active"), fixed=ns.count("fixed"),
            disabled=ns.count("disabled"), na=ns.count("na"),
            links=len(self.link_state), links_on=on,
            links_off=len(self.link_state) - on,
            influence_edges=self.graph.number_of_edges(),
            influence_links=int(infl.sum()))
