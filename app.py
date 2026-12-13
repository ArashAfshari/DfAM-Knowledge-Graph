"""Local app for the AM detailed-design knowledge graph.

Start:   python app.py      then open http://127.0.0.1:8050
Data:    data/knowledge_graph.xlsx  (edit in Excel, then press 'Reload data')
"""
from __future__ import annotations

import json
import os
import itertools
from typing import Any, Dict, List, Optional

import dash
import dash_cytoscape as cyto
from dash import ALL, Input, Output, State, ctx, dcc, html, no_update

from kg import Engine, KnowledgeBase, Scenario, list_scenarios
from kg.model import DETAIL_LABEL, STRENGTH_LABEL, is_blank, split_list

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data", "knowledge_graph.xlsx")
SCEN = os.path.join(ROOT, "scenarios")

_KB: Dict[str, Any] = {"kb": None, "error": ""}


def kb(force: bool = False) -> Optional[KnowledgeBase]:
    """The workbook, reloaded when the file changed or on request."""
    try:
        m = os.path.getmtime(DATA)
        if force or _KB["kb"] is None or _KB["kb"].mtime != m:
            _KB["kb"] = KnowledgeBase.load(DATA)
            _KB["error"] = ""
            _ENGINES.clear()
    except PermissionError:
        _KB["error"] = ("The workbook is locked (probably open in Excel while "
                        "saving). Showing the last version that was read.")
    except Exception as ex:  # shown in the app instead of crashing it
        _KB["error"] = f"The workbook could not be read: {ex}"
    return _KB["kb"]


_ENGINES: Dict[str, Engine] = {}
_UID = itertools.count()


def pick_id(lid: str) -> Dict[str, Any]:
    return {"type": "pick", "id": lid, "n": next(_UID)}


def row_id(src: str, dst: str) -> Dict[str, Any]:
    return {"type": "row", "key": f"{src}|{dst}", "n": next(_UID)}


def engine(sc: Scenario) -> Engine:
    key = json.dumps(sc.to_dict(), sort_keys=True)
    if key not in _ENGINES:
        if len(_ENGINES) > 40:
            _ENGINES.clear()
        _ENGINES[key] = Engine(kb(), sc)
    return _ENGINES[key]


# ---------------------------------------------------------------- appearance
SIGN_WORD = {"+": "raises", "-": "lowers", "mixed": "mixed", "depends": "depends"}
LINK_SIGN_TEXT = {
    "+": "raises it (+)", "-": "lowers it (−)",
    "optimum": "has an optimum (non-monotonic)",
    "category": "depends on the option chosen",
    "?": "effect reported, direction not established",
    "none": "no effect found", "": "",
}
SYMBOL = {"+": "+", "-": "−", "optimum": "∩", "category": "≠", "?": "?",
          "none": "0", "": ""}
MODES = [("explore", "Explore the graph"),
         ("backward", "What affects my objectives?"),
         ("forward", "What does an input affect?"),
         ("tradeoff", "Trade-offs between objectives"),
         ("compare", "Compare with a saved scenario")]

LAYOUT_COLUMNS = [
    ["Machine", "Material (feedstock)", "Environment"],
    ["Process parameters", "Path", "Geometry", "Build setup",
     "Post-processing"],
    ["Mechanisms", "Material (as printed)"],
    ["Geometric accuracy", "Surface quality", "Mechanical properties",
     "Part performance", "Production", "Manufacturability", "Mass"],
]
NODE_W, NODE_H, COL_STEP, ROW_STEP = 172, 40, 186, 52

STYLESHEET = [
    {"selector": "node", "style": {
        "shape": "round-rectangle", "width": NODE_W, "height": NODE_H,
        "label": "data(label)", "text-wrap": "wrap", "text-max-width": NODE_W - 14,
        "font-size": 13, "text-valign": "center", "text-halign": "center",
        "color": "#0b0b0b", "border-width": 1.5,
        "font-family": "Segoe UI, system-ui, sans-serif"}},
    {"selector": ".layer-input", "style": {
        "background-color": "#f0eefc", "border-color": "#6250d6"}},
    {"selector": ".layer-mechanism", "style": {
        "background-color": "#e1f4ed", "border-color": "#1baf7a"}},
    {"selector": ".layer-output", "style": {
        "background-color": "#fdf1d2", "border-color": "#eda100"}},
    {"selector": ".cat", "style": {
        "shape": "round-rectangle", "background-color": "#ffffff",
        "background-opacity": 0.6, "border-width": 1, "border-color": "#cfcec8",
        "label": "data(label)", "text-valign": "top", "text-halign": "center",
        "font-size": 19, "font-weight": 600, "color": "#52514e",
        "text-margin-y": -6, "padding": 14, "text-wrap": "none",
        "text-events": "yes",
        "text-max-width": 600}},
    {"selector": ".cat-off", "style": {"border-style": "dashed", "color": "#a3a29c"}},
    {"selector": ".fixed", "style": {"border-style": "dashed", "border-width": 2.5}},
    {"selector": ".disabled", "style": {
        "background-color": "#efeeea", "border-color": "#b9b8b1",
        "border-style": "dotted", "color": "#8a8984"}},
    {"selector": ".na", "style": {
        "background-color": "#f6f5f2", "border-color": "#cfcec8",
        "border-style": "dotted", "color": "#a3a29c"}},
    {"selector": ".lever-pos", "style": {
        "background-color": "#cde2fb", "border-color": "#2a78d6", "border-width": 3}},
    {"selector": ".lever-neg", "style": {
        "background-color": "#f8d3d2", "border-color": "#e34948", "border-width": 3}},
    {"selector": ".lever-mix", "style": {
        "background-color": "#e6e5e0", "border-color": "#52514e", "border-width": 3}},
    {"selector": ".objective", "style": {
        "border-color": "#0b0b0b", "border-width": 4, "font-weight": 700}},
    {"selector": ".faded", "style": {"opacity": 0.16}},
    {"selector": ".sel", "style": {
        "border-color": "#0b0b0b", "border-width": 4,
        "underlay-color": "#0b0b0b", "underlay-opacity": 0.12,
        "underlay-padding": 5}},
    {"selector": "edge", "style": {
        "curve-style": "bezier", "width": "data(w)", "opacity": 0.2,
        "line-color": "#8a8984", "target-arrow-color": "#8a8984",
        "target-arrow-shape": "triangle", "arrow-scale": 0.9}},
    {"selector": ".pos", "style": {
        "line-color": "#2a78d6", "target-arrow-color": "#2a78d6",
        "target-arrow-shape": "triangle"}},
    {"selector": ".neg", "style": {
        "line-color": "#e34948", "target-arrow-color": "#e34948",
        "target-arrow-shape": "tee"}},
    {"selector": ".unk", "style": {
        "line-color": "#8a8984", "target-arrow-color": "#8a8984",
        "target-arrow-shape": "diamond"}},
    {"selector": ".direct", "style": {"line-style": "dashed"}},
    {"selector": ".constraint", "style": {
        "line-style": "dotted", "line-color": "#52514e",
        "target-arrow-color": "#52514e", "target-arrow-shape": "square"}},
    {"selector": ".off", "style": {
        "line-style": "dotted", "line-color": "#b9b8b1",
        "target-arrow-color": "#b9b8b1", "opacity": 0.45}},
    {"selector": ".hl", "style": {
        "opacity": 1, "label": "data(sym)", "font-size": 13, "font-weight": 700,
        "color": "#0b0b0b", "text-background-color": "#ffffff",
        "text-background-opacity": 1, "text-background-padding": 2,
        "text-background-shape": "round-rectangle", "z-index": 20}},
    {"selector": "edge.faded", "style": {"opacity": 0.05}},
    {"selector": "edge.sel", "style": {
        "opacity": 1, "width": 5, "underlay-color": "#0b0b0b",
        "underlay-opacity": 0.15, "underlay-padding": 4}},
]


# ------------------------------------------------------------------- helpers
def label(nid: str) -> str:
    return kb().nodes.loc[nid, "label"]


def scenario_from(process, machine, material, objectives, opts, minconf, direct,
                  cat_values, cat_ids, overrides, name="Unsaved scenario"
                  ) -> Scenario:
    cats = {i["cat"]: v for i, v in zip(cat_ids or [], cat_values or [])
            if v and v != "active"}
    ov = overrides or {}
    return Scenario(
        name=name or "Unsaved scenario", process=process or None,
        machine=machine, material=material,
        category_states=cats, node_states=dict(ov.get("nodes", {})),
        link_states={k: False for k, v in ov.get("links", {}).items()
                     if v is False},
        objectives=list(objectives or []),
        include_drafts="drafts" in (opts or []),
        max_detail=int(minconf or 4), direct_links=direct or "auto")


def positions(k: KnowledgeBase, visible: List[str]) -> Dict[str, Dict[str, float]]:
    """Layered layout: one block per category, packed for the visible nodes."""
    vis = set(visible)
    by_cat: Dict[str, List[str]] = {}
    for nid, c in k.nodes["category"].items():
        if nid in vis:
            by_cat.setdefault(c, []).append(nid)
    columns = [[c for c in col if c in by_cat] for col in LAYOUT_COLUMNS]
    placed = {c for col in columns for c in col}
    layer_col = {"input": 1, "mechanism": 2, "output": 3}
    for c in by_cat:
        if c not in placed:
            columns[layer_col.get(k.category_layer(c), 3)].append(c)
    pos: Dict[str, Dict[str, float]] = {}
    x0 = 0.0
    for col in columns:
        if not col:
            continue
        ncols_max, y = 1, 0.0
        for c in col:
            ids = by_cat[c]
            ncols = 2 if len(ids) > 2 else 1
            ncols_max = max(ncols_max, ncols)
            for i, nid in enumerate(ids):
                pos[nid] = {"x": x0 + (i % ncols) * COL_STEP,
                            "y": y + (i // ncols) * ROW_STEP}
            rows = (len(ids) + ncols - 1) // ncols
            y += rows * ROW_STEP + 84
        x0 += ncols_max * COL_STEP + 190
    return pos


def chip(text: str, kind: str = "") -> html.Span:
    return html.Span(text, className=f"chip {kind}".strip())


def effect_chip(sign: str, best: str = "", nonmono: bool = False) -> html.Span:
    if sign == "+":
        return chip("raises ↑" + (" *" if nonmono else ""), "pos")
    if sign == "-":
        return chip("lowers ↓" + (" *" if nonmono else ""), "neg")
    if sign == "mixed":
        hint = {"+": ", mainly ↑", "-": ", mainly ↓"}.get(best, "")
        return chip("mixed" + hint, "mix")
    return chip("no single direction", "mix")


def dots(n: Optional[int], top: int) -> html.Span:
    n = int(n or 0)
    return html.Span([html.Span("●" * n, className="dot-on"),
                      html.Span("○" * (top - n), className="dot-off")],
                     className="dots", title=f"{n} of {top}")


def detail_chip(level: Optional[int]) -> html.Span:
    """Detail level of a relation or path: 1 = established ... 4 = expert
    judgement (the coarsest link on the path sets the level)."""
    n = int(level or 4)
    return html.Span(f"L{n}", className=f"chip lvl lvl-{n}",
                     title=f"detail level {n}: {DETAIL_LABEL.get(n, '')}")


def studies(d: Dict[str, Any]) -> Any:
    if not d or not d.get("n"):
        return html.Span("–", className="muted")
    txt = f"{d['n']}"
    if d.get("conflict"):
        return html.Span([txt, " ", chip("conflict", "warn")])
    return txt


def table(head: List[str], rows: List[Any], cls: str = "") -> html.Table:
    return html.Table([html.Thead(html.Tr([html.Th(h) for h in head])),
                       html.Tbody(rows)], className=f"tbl {cls}".strip())


# ------------------------------------------------------------- graph elements
def build_elements(e: Engine, mode: str, objectives: List[str], fwd: str,
                   sel: Dict[str, Any], view: List[str]) -> List[Dict[str, Any]]:
    k = e.kb
    show_off = "off" in view
    focus = "focus" in view and mode in ("backward", "forward", "tradeoff")
    show_cons = "cons" in view

    lever_sign: Dict[str, str] = {}
    relevant_nodes: set = set()
    relevant_edges: set = set()
    targets: List[str] = []
    if mode in ("backward", "tradeoff"):
        targets = [o for o in objectives if o in e.graph]
        for t in targets:
            r = e.reach(t)
            relevant_nodes |= set(r) | {t}
            for nid, info in r.items():
                if k.nodes.loc[nid, "layer"] == "input":
                    s = info["sign"] if info["sign"] in "+-" else "mix"
                    lever_sign[nid] = (s if lever_sign.get(nid, s) == s
                                       else "mix")
        if mode == "tradeoff" and len(targets) > 1:
            lever_sign = {}
            for row in e.tradeoffs(targets):
                if row["kind"] == "conflict":
                    lever_sign[row["node"]] = "-"
                elif row["kind"] == "possible conflict":
                    lever_sign.setdefault(row["node"], "mix")
                elif row["kind"] == "synergy":
                    lever_sign.setdefault(row["node"], "+")
    elif mode == "forward" and fwd in e.graph:
        import networkx as nx
        desc = nx.descendants(e.graph, fwd)
        relevant_nodes = desc | {fwd}
        for t in desc:
            if k.nodes.loc[t, "layer"] == "output":
                s = e.reach(t)[fwd]["sign"]
                lever_sign[t] = s if s in "+-" else "mix"
    if relevant_nodes:
        relevant_edges = {d["id"] for u, v, d in e.graph.edges(data=True)
                          if u in relevant_nodes and v in relevant_nodes}

    # selection highlights
    sel = sel or {}
    sel_nodes: set = set()
    sel_edges: set = set()
    if sel.get("kind") == "node" and sel.get("id") in k.nodes.index:
        sel_nodes = {sel["id"]}
        l = k.links
        sel_edges = set(l[(l["source"] == sel["id"]) |
                          (l["target"] == sel["id"])].index)
    elif sel.get("kind") == "link" and sel.get("id") in k.links.index:
        r = k.links.loc[sel["id"]]
        sel_edges = {sel["id"]}
        sel_nodes = {r["source"], r["target"]}
    elif sel.get("kind") == "path":
        for p in e.paths(sel.get("src"), sel.get("dst"), k=3):
            sel_edges |= set(p["links"])
            sel_nodes |= set(p["nodes"])

    visible = []
    for nid in k.nodes.index:
        st = e.node_state[nid][0]
        if st in ("disabled", "na") and not show_off:
            continue
        if focus and relevant_nodes and nid not in relevant_nodes \
                and nid not in sel_nodes:
            continue
        visible.append(nid)
    pos = positions(k, visible)
    vis = set(visible)

    els: List[Dict[str, Any]] = []
    for c in k.categories:
        if not any(k.nodes.loc[n, "category"] == c for n in visible):
            continue
        text = c
        if c == "Machine" and e.sc.machine in k.machines.index:
            text = f"Machine · {k.machines.loc[e.sc.machine, 'name']}"
        if c == "Material (feedstock)" and e.sc.material in k.materials.index:
            text = f"Material (feedstock) · {k.materials.loc[e.sc.material, 'name']}"
        state = e.sc.category_states.get(c, "active")
        if state == "fixed":
            text += "  [fixed]"
        if state == "disabled":
            text += "  [off]"
        els.append({"data": {"id": f"cat::{c}", "label": text, "kind": "cat",
                             "cat": c},
                    "classes": "cat" + (" cat-off" if state == "disabled" else ""),
                    "selectable": False, "grabbable": False})

    dim_others = bool(relevant_nodes) or bool(sel_edges)
    for nid in visible:
        n = k.nodes.loc[nid]
        st = e.node_state[nid][0]
        cls = [f"layer-{n['layer']}"]
        if st != "active":
            cls.append(st)
        if nid in targets or (mode == "forward" and nid == fwd):
            cls.append("objective")
        if nid in lever_sign and st in ("active", "fixed"):
            cls.append({"+": "lever-pos", "-": "lever-neg"}.get(
                lever_sign[nid], "lever-mix"))
        if nid in sel_nodes:
            cls.append("sel")
        elif dim_others and relevant_nodes and nid not in relevant_nodes:
            cls.append("faded")
        text = n["label"] + ("  ⚓" if st == "fixed" else "")
        els.append({"data": {"id": nid, "label": text, "kind": "node",
                             "parent": f"cat::{n['category']}"},
                    "position": pos[nid], "classes": " ".join(cls)})

    for lid, r in k.links.iterrows():
        if r["source"] not in vis or r["target"] not in vis:
            continue
        on, why = e.link_state[lid]
        cons = r["type"] == "constrains"
        picked = lid in sel_edges
        if cons and not (show_cons or picked):
            continue
        if not on and not (show_off or lid == sel.get("id")):
            continue
        cls = []
        if cons:
            cls.append("constraint")
        else:
            cls.append({"+": "pos", "-": "neg"}.get(r["sign"], "unk"))
            if r["direct"]:
                cls.append("direct")
        if not on:
            cls.append("off")
        if picked and (on or lid == sel.get("id")):
            cls.append("hl")
        elif on and relevant_edges and lid in relevant_edges and not sel_edges:
            cls.append("hl")
        elif relevant_edges and lid in relevant_edges:
            pass
        elif dim_others:
            cls.append("faded")
        if lid == sel.get("id"):
            cls.append("sel")
        els.append({"data": {"id": lid, "source": r["source"],
                             "target": r["target"], "kind": "link",
                             "w": {1: 1.2, 2: 2.2, 3: 3.4}.get(r["strength"], 1.2),
                             "sym": "limits" if cons else SYMBOL.get(r["sign"], "")},
                    "classes": " ".join(cls)})
    return els


# -------------------------------------------------------------------- results
def lever_rows(rows: List[Dict[str, Any]], target: str, sel: Dict[str, Any]
               ) -> List[html.Tr]:
    out = []
    for r in rows:
        picked = (sel or {}).get("kind") == "path" and \
            sel.get("src") == r["node"] and sel.get("dst") == target
        name = [r["label"]]
        if r["state"] == "fixed":
            name.append(chip("fixed", "plain"))
        out.append(html.Tr([
            html.Td([html.Div(name), html.Div(r["category"], className="sub")]),
            html.Td(effect_chip(r["sign"], r["best_sign"], r["nonmonotonic"])),
            html.Td(dots(r["strength"], 3)), html.Td(detail_chip(r["detail"])),
            html.Td(r["n_paths"], className="num"),
            html.Td(studies(r["direct"]), className="num"),
        ], id=row_id(r['node'], target),
            className="click" + (" picked" if picked else ""), n_clicks=0))
    return out


LEVER_HEAD = ["Input", "Effect when raised", "Strength", "Detail", "Paths",
              "Studies"]
RANK_NOTE = ("Ranked by the strongest path (a path is as strong as its weakest "
             "link), then by detail level. Click a row to see the paths. "
             "'Studies' counts experiments on the direct input-output relation.")


def results_view(e: Engine, mode: str, objectives: List[str], fwd: str,
                 compare_file: str, sel: Dict[str, Any]) -> Any:
    k = e.kb
    s = e.summary()
    if mode == "explore":
        issues = k.errors + k.warnings
        return html.Div([
            html.H3("Active graph"),
            html.Div(className="tiles", children=[
                html.Div([html.B(s["active"] + s["fixed"]), html.Span("nodes in use")]),
                html.Div([html.B(s["influence_edges"]), html.Span("influence links in use")]),
                html.Div([html.B(s["disabled"]), html.Span("nodes switched off")]),
                html.Div([html.B(s["na"]), html.Span("not applicable here")]),
            ]),
            html.P("Click a node or a link to read it and switch it. Pick a "
                   "question on the left to trace effects.", className="muted"),
            html.H3("Checks of the workbook"),
            html.P(f"{len(k.errors)} errors, {len(k.warnings)} warnings."
                   if issues else "No errors or warnings.", className="muted"),
            html.Ul([html.Li(i.text()) for i in issues[:60]], className="small"),
            html.Div([html.P("Links ignored because they close a loop: " +
                             ", ".join(e.cycle_breaks), className="small")]
                     if e.cycle_breaks else []),
        ])

    if mode == "backward":
        objs = [o for o in objectives if o in k.nodes.index]
        if not objs:
            return html.P("Select one or more objectives on the left.",
                          className="muted")
        blocks = []
        for o in objs:
            if o not in e.graph:
                blocks.append(html.Div([
                    html.H3(label(o)),
                    html.P("This objective is switched off or not applicable "
                           "in this scenario: " + e.node_state[o][1],
                           className="muted")]))
                continue
            res = e.backward(o)
            active = [r for r in res["levers"] if r["state"] == "active"]
            fixed = [r for r in res["levers"] if r["state"] == "fixed"]
            blocks.append(html.Div([
                html.H3(["What affects ", html.Em(label(o)), "?"]),
                html.P(f"{len(active)} inputs you can change, "
                       f"{len(fixed)} fixed, through {len(res['via'])} "
                       "mechanisms and intermediate states.", className="muted"),
                table(LEVER_HEAD, lever_rows(active, o, sel)) if active else
                html.P("No active input reaches this objective.", className="muted"),
                html.Div([html.H4("Fixed inputs (still acting, not offered as levers)"),
                          table(LEVER_HEAD, lever_rows(fixed, o, sel))]
                         if fixed else []),
                html.Details([
                    html.Summary(f"Mechanisms on the way ({len(res['via'])})"),
                    table(["Mechanism / state", "Effect on objective", "Strength",
                           "Detail"],
                          [html.Tr([html.Td(r["label"]),
                                    html.Td(effect_chip(r["sign"], r["best_sign"],
                                                        r["nonmonotonic"])),
                                    html.Td(dots(r["strength"], 3)),
                                    html.Td(detail_chip(r["detail"]))],
                                   id=row_id(r['node'], o),
                                   className="click", n_clicks=0)
                           for r in res["via"]])]),
            ], className="block"))
        blocks.append(html.P(RANK_NOTE + " * = some paths are non-monotonic.",
                             className="note"))
        return html.Div(blocks)

    if mode == "forward":
        if not fwd or fwd not in k.nodes.index:
            return html.P("Select an input on the left, or click a node and "
                          "choose 'What does this affect?'.", className="muted")
        if fwd not in e.graph:
            return html.P(f"'{label(fwd)}' is switched off or not applicable: "
                          + e.node_state[fwd][1], className="muted")
        rows = e.forward(fwd)
        outs = [r for r in rows if r["layer"] == "output"]
        mech = [r for r in rows if r["layer"] != "output"]

        def trs(items):
            return [html.Tr([
                html.Td([html.Div(r["label"]), html.Div(r["category"], className="sub")]),
                html.Td(effect_chip(r["sign"], r["best_sign"], r["nonmonotonic"])),
                html.Td(dots(r["strength"], 3)), html.Td(detail_chip(r["detail"])),
                html.Td(r["n_paths"], className="num"),
                html.Td(studies(r["direct"]), className="num")],
                id=row_id(fwd, r['node']),
                className="click", n_clicks=0) for r in items]
        head = ["Affected", "Effect when raised", "Strength", "Detail",
                "Paths", "Studies"]
        return html.Div([
            html.H3(["What does ", html.Em(label(fwd)), " affect?"]),
            html.P(f"{len(outs)} design outputs through {len(mech)} mechanisms "
                   "and intermediate states.", className="muted"),
            table(head, trs(outs)),
            html.Details([html.Summary(f"Mechanisms and inputs reached ({len(mech)})"),
                          table(head, trs(mech))]),
            html.P(RANK_NOTE, className="note")])

    if mode == "tradeoff":
        objs = [o for o in objectives if o in e.graph]
        if len(objs) < 2:
            return html.P("Select at least two objectives on the left.",
                          className="muted")
        rows = e.tradeoffs(objs)
        want = {"max": "higher is better", "min": "lower is better", "": "no target direction"}
        kinds = {"conflict": ("conflict", "neg"), "possible conflict":
                 ("possible conflict", "mix"), "synergy": ("synergy", "pos"),
                 "no target direction": ("no target direction", "plain")}
        blocks = [html.H3("Trade-offs"),
                  html.P("An input is a conflict when raising it improves one "
                         "objective and worsens the other. In the graph: red = "
                         "conflict, grey = possible conflict, blue = synergy.",
                         className="muted"),
                  html.Ul([html.Li([html.B(label(o)), ": ",
                                    want[k.nodes.loc[o, "direction"]]])
                           for o in objs], className="small")]
        for i, a in enumerate(objs):
            for b in objs[i + 1:]:
                pair = [r for r in rows if r["a"] == a and r["b"] == b]
                n_conf = sum(r["kind"] == "conflict" for r in pair)
                body = []
                for r in pair:
                    t, cls = kinds[r["kind"]]
                    nm = [r["label"]] + ([chip("fixed", "plain")]
                                         if r["state"] == "fixed" else [])
                    body.append(html.Tr([
                        html.Td(nm), html.Td(effect_chip(r["sign_a"])),
                        html.Td(effect_chip(r["sign_b"])), html.Td(chip(t, cls)),
                        html.Td(dots(r["strength"], 3))],
                        id=row_id(r['node'], a),
                        className="click", n_clicks=0))
                blocks.append(html.Div([
                    html.H4(f"A: {label(a)}   vs   B: {label(b)}"),
                    html.P(f"{n_conf} conflicts among {len(pair)} shared inputs.",
                           className="muted"),
                    table(["Input", "Effect on A", "Effect on B", "Result",
                           "Strength"],
                          body)], className="block"))
        return html.Div(blocks)

    if mode == "compare":
        if not compare_file:
            return html.P("Save a scenario first, then pick it under 'Compare "
                          "with'. The current settings are scenario A.",
                          className="muted")
        try:
            other_sc = Scenario.load(os.path.join(SCEN, compare_file))
        except Exception as ex:
            return html.P(f"Could not read the scenario: {ex}", className="muted")
        other = engine(other_sc)
        objs = [o for o in objectives if o in k.nodes.index]
        c = e.compare(other, objs)

        def nm(table_, key):
            return table_.loc[key, "name"] if key in table_.index else "–"
        head = html.Div([
            html.H3("Scenario comparison"),
            table(["", "A (current)", f"B ({other_sc.name})"], [
                html.Tr([html.Td("Machine"), html.Td(nm(k.machines, e.sc.machine)),
                         html.Td(nm(k.machines, other_sc.machine))]),
                html.Tr([html.Td("Material"), html.Td(nm(k.materials, e.sc.material)),
                         html.Td(nm(k.materials, other_sc.material))]),
                html.Tr([html.Td("Links in use"), html.Td(e.summary()["links_on"]),
                         html.Td(other.summary()["links_on"])]),
            ])])
        attr_rows = []
        for a in c["attributes"]:
            eff = []
            for x in a["effects"]:
                cls = {"A better": "pos", "B better": "pos"}.get(x["verdict"], "plain")
                eff.append(html.Div([label(x["objective"]), ": ",
                                     chip(x["verdict"], cls)]))
            attr_rows.append(html.Tr([
                html.Td(a["label"]), html.Td(str(a["a"]) if not is_blank(a["a"]) else "–"),
                html.Td(str(a["b"]) if not is_blank(a["b"]) else "–"),
                html.Td(eff or html.Span("–", className="muted"))]))
        blocks = [head, html.Div([
            html.H4("Catalogue values that differ"),
            html.P("Verdicts hold all else equal and only where both values "
                   "can be ordered and the effect has one direction.",
                   className="muted"),
            table(["Attribute", "A", "B", "Effect on the objectives"], attr_rows)
            if attr_rows else html.P("Machine and material values are the same.",
                                     className="muted")], className="block")]

        def names(ids, n=14):
            lab = [label(i) for i in ids[:n]]
            return ", ".join(lab) + (f" … (+{len(ids) - n})" if len(ids) > n else "")

        def link_names(ids, n=10):
            l = k.links
            lab = [f"{label(l.loc[i, 'source'])} → {label(l.loc[i, 'target'])}"
                   for i in ids[:n]]
            return html.Ul([html.Li(x) for x in lab] +
                           ([html.Li(f"… and {len(ids) - n} more")]
                            if len(ids) > n else []), className="small")
        blocks.append(html.Div([
            html.H4("Parts of the graph in use in only one scenario"),
            html.P([html.B("Nodes only in A: "), names(c["nodes_only_a"]) or "none"]),
            html.P([html.B("Nodes only in B: "), names(c["nodes_only_b"]) or "none"]),
            html.P(html.B(f"Links only in A ({len(c['links_only_a'])})")),
            link_names(c["links_only_a"]),
            html.P(html.B(f"Links only in B ({len(c['links_only_b'])})")),
            link_names(c["links_only_b"])], className="block"))
        for o in objs:
            rows = []
            for r in c["levers"][o]:
                def cell(x):
                    if not x:
                        return html.Span("not connected", className="muted")
                    return [effect_chip(x["sign"], x["best_sign"]), " ",
                            dots(x["strength"], 3),
                            chip("fixed", "plain") if x["state"] == "fixed" else ""]
                rows.append(html.Tr([html.Td(r["label"]), html.Td(cell(r["a"])),
                                     html.Td(cell(r["b"]))]))
            blocks.append(html.Div([
                html.H4(["Inputs that act differently on ", html.Em(label(o))]),
                table(["Input", "A", "B"], rows) if rows else
                html.P("Same inputs, same direction and strength in both "
                       "scenarios.", className="muted")], className="block"))
        if not objs:
            blocks.append(html.P("Select objectives on the left to compare how "
                                 "inputs act on them.", className="muted"))
        return html.Div(blocks)
    return html.Div()


# -------------------------------------------------------------------- details
def link_line(e: Engine, lid: str, other: str, arrow: str) -> html.Div:
    r = e.kb.links.loc[lid]
    on, why = e.link_state[lid]
    sym = "limits" if r["type"] == "constrains" else SYMBOL.get(r["sign"], "")
    cls = {"+": "pos", "-": "neg"}.get(r["sign"], "mix")
    return html.Div([
        chip(sym, cls), html.Span(f" {arrow} {label(other)} "),
        dots(r["strength"], 3),
        html.Span("" if on else f"  off: {why}", className="muted"),
    ], id=pick_id(lid), n_clicks=0,
        className="linkline click" + ("" if on else " isoff"))


def details_view(e: Engine, sel: Dict[str, Any]) -> Any:
    k = e.kb
    sel = sel or {}
    kind = sel.get("kind")
    if kind == "node" and sel.get("id") in k.nodes.index:
        nid = sel["id"]
        n = k.nodes.loc[nid]
        state, why = e.node_state[nid]
        own = e.sc.node_states.get(nid, "active")
        opts = [{"label": "On", "value": "active"}]
        if n["layer"] == "input":
            opts.append({"label": "Fixed (already decided)", "value": "fixed"})
        opts.append({"label": "Off (do not evaluate)", "value": "disabled"})
        val = e.catalogue_value(nid)
        l = k.links
        infl = l["type"] == "influences"
        incoming = l[(l["target"] == nid) & infl]
        outgoing = l[(l["source"] == nid) & infl]
        cons = e.constraints(nid)
        status = {"active": chip("in use", "pos"), "fixed": chip("fixed", "plain"),
                  "disabled": chip("off", "warn"), "na": chip("not applicable", "warn")}[state]
        return html.Div([
            html.Div([chip(n["layer"], f"l-{n['layer']}"), " ",
                      html.Span(n["category"] + (f" · {n['subgroup']}" if n["subgroup"] else ""),
                                className="muted")]),
            html.H3(n["label"]),
            html.P(n["description"]) if n["description"] else "",
            html.Div(className="kv", children=[
                html.Div(["Unit", html.B(n["unit"] or "–")]),
                html.Div(["Kind", html.B(n["kind"])]),
                html.Div(["Processes", html.B(n["process_tags"] or "–")]),
                html.Div(["Target", html.B({"max": "maximise", "min": "minimise"}.get(n["direction"], "–"))]),
            ]),
            html.Div([html.Span("Value in this scenario: ", className="muted"),
                      html.B(f"{val} {n['unit']}".strip() if val is not None
                             else "not in the catalogue")], className="catval")
            if n["catalogue_field"] else "",
            html.Div([status, html.Span(" " + why, className="muted")], className="state"),
            html.Div([html.Span("Applies when: ", className="muted"), n["conditions"]])
            if n["conditions"] else "",
            dcc.RadioItems(id={"type": "node-state", "id": nid}, options=opts,
                           value=own, className="radio"),
            html.Div([
                html.Button("What affects this?", id={"type": "ask", "dir": "back", "id": nid},
                            n_clicks=0, className="btn"),
                html.Button("What does this affect?", id={"type": "ask", "dir": "fwd", "id": nid},
                            n_clicks=0, className="btn"),
            ], className="btnrow"),
            html.H4(f"Affected by ({len(incoming)})"),
            html.Div([link_line(e, lid, r["source"], "←") for lid, r in incoming.iterrows()]
                     or html.Span("nothing in the graph", className="muted")),
            html.H4(f"Affects ({len(outgoing)})"),
            html.Div([link_line(e, lid, r["target"], "→") for lid, r in outgoing.iterrows()]
                     or html.Span("nothing in the graph", className="muted")),
            html.Div([html.H4(f"Limits ({len(cons)})"),
                      html.Div([html.Div([
                          html.B(label(c["source"])), " limits ", html.B(label(c["target"])),
                          html.Div(c["rationale"], className="muted")],
                          id=pick_id(c["id"]), n_clicks=0,
                          className="linkline click") for c in cons])]) if cons else "",
        ])

    if kind == "link" and sel.get("id") in k.links.index:
        lid = sel["id"]
        r = k.links.loc[lid]
        on, why = e.link_state[lid]
        ev = k.evidence_for(lid)
        summ = k.evidence_summary(lid)
        cons = r["type"] == "constrains"
        user_on = e.sc.link_states.get(lid, True)
        mods = [label(m) for m in e.moderators(lid) if m in k.nodes.index]
        ev_items = []
        for _, x in ev.iterrows():
            ev_items.append(html.Div([
                html.Div([chip(x["source_type"], "plain"), " ",
                          chip({"supports": "supports", "contradicts": "contradicts",
                                "mixed": "mixed"}.get(x["supports"], x["supports"]),
                               {"supports": "pos", "contradicts": "neg"}.get(x["supports"], "mix")),
                          " ", chip("reported: " + SYMBOL.get(x["sign_reported"], x["sign_reported"]), "plain")
                          if x["sign_reported"] else ""]),
                html.Div(x["finding"]),
                html.Div([html.A(x["citation"], href=x["url"], target="_blank")
                          if x["url"] else x["citation"]], className="cite"),
                html.Div(["Study conditions: ", x["study_conditions"]], className="muted")
                if x["study_conditions"] else "",
            ], className="evidence"))
        return html.Div([
            html.Div([chip("limit" if cons else ("direct, empirical" if r["direct"] else "influence"), "plain"),
                      " ", chip(r["status"], "plain"), " ",
                      html.Span(lid, className="muted")]),
            html.H3([label(r["source"]), "  →  ", label(r["target"])]),
            html.P(r["rationale"]),
            html.Div(className="kv", children=[
                html.Div(["Effect", html.B("limits the feasible range" if cons else
                                           LINK_SIGN_TEXT.get(r["sign"], r["sign"]))]),
                html.Div(["Strength", html.B(STRENGTH_LABEL.get(r["strength"], "–"))]),
                html.Div(["Detail level", html.B(f"{int(r['detail_level'] or 0)} · "
                                                 f"{DETAIL_LABEL.get(r['detail_level'], '–')}")]),
                html.Div(["Changed by", html.B(", ".join(mods) or "–")]),
            ]),
            html.Div([html.Span("Options ranked: ", className="muted"), r["category_ranking"]])
            if r["category_ranking"] else "",
            html.Div([html.Span("Applies when: ", className="muted"), r["conditions"]])
            if r["conditions"] else "",
            html.Div([chip("in use", "pos") if on else chip("not in use", "warn"),
                      html.Span(" " + why, className="muted")], className="state"),
            dcc.Checklist(id={"type": "link-on", "id": lid},
                          options=[{"label": " Use this link", "value": "on"}],
                          value=["on"] if user_on else [], className="radio"),
            html.H4([f"Evidence ({summ['n']})",
                     chip("sources disagree", "warn") if summ["conflict"] else ""]),
            html.Div(ev_items or html.P(
                "No source yet. This link is expert judgement and needs to be "
                "checked.", className="muted")),
        ])

    if kind == "cat":
        c = sel.get("id")
        table_, key = None, None
        if c == "Machine":
            table_, key = k.machines, e.sc.machine
        elif c == "Material (feedstock)":
            table_, key = k.materials, e.sc.material
        if table_ is None or key not in table_.index:
            return html.Div([html.H3(c), html.P(
                "Use the category switches on the left to fix or switch off "
                "this whole category.", className="muted")])
        row = table_.loc[key]
        rows = []
        for col, v in row.items():
            if col in ("id", "name", "notes", "source_url") or is_blank(v):
                continue
            rows.append(html.Tr([html.Td(col.replace("_", " ")), html.Td(str(v))]))
        missing = [col.replace("_", " ") for col, v in row.items() if is_blank(v)]
        return html.Div([
            html.Div(chip("catalogue", "plain")),
            html.H3(row["name"]),
            table(["Attribute", "Value"], rows),
            html.P(["Not in the catalogue yet: ", ", ".join(missing)], className="muted")
            if missing else "",
            html.P(row.get("notes", ""), className="small"),
            html.P(html.A("Source", href=row["source_url"], target="_blank"))
            if not is_blank(row.get("source_url")) else "",
        ])

    if kind == "path":
        src, dst = sel.get("src"), sel.get("dst")
        if src not in k.nodes.index or dst not in k.nodes.index:
            return html.Div()
        paths = e.paths(src, dst, k=5)
        info = e.reach(dst).get(src)
        blocks = [html.H3([label(src), "  →  ", label(dst)])]
        if info:
            blocks.append(html.P([effect_chip(info["sign"], info["best_sign"],
                                              info["nonmonotonic"]),
                                  f"  {info['n_paths']} paths in total; the "
                                  "strongest are shown and highlighted."]))
        d = e.direct_evidence(src, dst)
        if d["link"]:
            blocks.append(html.Div([
                html.B("Experiments on this relation: "), f"{d['n']} sources",
                chip("sources disagree", "warn") if d["conflict"] else "",
                html.Span("  open the direct link", id=pick_id(d["link"]),
                          n_clicks=0, className="click linkish")], className="state"))
        for i, p in enumerate(paths, 1):
            steps = []
            for a, b, lid in zip(p["nodes"], p["nodes"][1:], p["links"]):
                r = k.links.loc[lid]
                steps.append(html.Div([
                    chip(SYMBOL.get(r["sign"], ""), {"+": "pos", "-": "neg"}.get(r["sign"], "mix")),
                    html.Span(f" {label(a)} → {label(b)} "), dots(r["strength"], 3),
                    html.Div(r["rationale"], className="muted")],
                    id=pick_id(lid), n_clicks=0, className="linkline click"))
            blocks.append(html.Div([
                html.H4([f"Path {i}  ", effect_chip(p["sign"] if p["sign"] in "+-" else "depends"),
                         "  strength ", dots(p["strength"], 3),
                         "  detail ", detail_chip(p["detail"])]),
                html.Div(steps)], className="block"))
        if not paths:
            blocks.append(html.P("No path in the active graph.", className="muted"))
        return html.Div(blocks)

    return html.P("Click a node, a link or a category box in the graph.",
                  className="muted")


def process_options(k: KnowledgeBase) -> List[Dict[str, Any]]:
    """One entry per ISO/ASTM 52900 process family, detailed families first.
    A family without any machine or material cannot be chosen."""
    out = []
    for tag, r in k.processes.iterrows():
        has = len(k.machines_for(tag)) or len(k.materials_for(tag))
        name = r["name"] or tag
        if has:
            out.append({"label": f"{name} ({tag})", "value": tag,
                        "detailed": bool(r["detailed"])})
        else:
            out.append({"label": f"{name} ({tag}) · nothing listed yet",
                        "value": tag, "disabled": True, "detailed": False})
    out.sort(key=lambda o: (o.get("disabled", False), not o["detailed"]))
    for o in out:
        o.pop("detailed")
    return out


def catalogue_options(k: KnowledgeBase, process: Optional[str]):
    machines = [{"label": r["name"], "value": i}
                for i, r in k.machines_for(process).iterrows()]
    materials = [{"label": r["name"], "value": i}
                 for i, r in k.materials_for(process).iterrows()]
    return machines, materials


# --------------------------------------------------------------------- layout
def serve_layout():
    k = kb(force=True)
    if k is None:
        return html.Div([html.H2("The knowledge graph could not be loaded"),
                         html.Pre(_KB["error"]),
                         html.P(f"Expected workbook: {DATA}")], className="fatal")
    nodes = k.nodes
    obj_opts = [{"label": f"{r['label']}  ·  {r['category']}", "value": nid}
                for nid, r in nodes.sort_values(
                    by="layer", key=lambda s: s.map({"output": 0, "mechanism": 1, "input": 2})).iterrows()]
    fwd_opts = [{"label": f"{r['label']}  ·  {r['category']}", "value": nid}
                for nid, r in nodes[nodes["layer"] != "output"].iterrows()]
    processes = process_options(k)
    detailed = [p["value"] for p in processes if not p.get("disabled")]
    process0 = detailed[0] if detailed else (processes[0]["value"] if processes else None)
    machines, materials = catalogue_options(k, process0)
    cats = []
    for c in k.categories:
        layer = k.category_layer(c)
        opts = [{"label": "On", "value": "active"}]
        if layer == "input":
            opts.append({"label": "Fixed", "value": "fixed"})
        opts.append({"label": "Off", "value": "disabled"})
        cats.append(html.Div([
            html.Span(c, className=f"catname l-{layer}"),
            dcc.RadioItems(id={"type": "cat-state", "cat": c}, options=opts,
                           value="active", inline=True, className="catradio")],
            className="catrow"))
    saved = [{"label": f[:-5].replace("_", " "), "value": f} for f in list_scenarios(SCEN)]

    side = html.Div(className="side", children=[
        html.Div(className="panel", children=[
            html.H4("Scenario"),
            html.Label("AM technology"),
            dcc.Dropdown(id="process", options=processes, clearable=False,
                         value=process0),
            html.Label("Machine"),
            dcc.Dropdown(id="machine", options=machines, clearable=False,
                         value=machines[0]["value"] if machines else None),
            html.Label("Material"),
            dcc.Dropdown(id="material", options=materials, clearable=False,
                         value=materials[0]["value"] if materials else None),
            html.Div(className="row", children=[
                dcc.Input(id="scen-name", type="text", placeholder="Scenario name",
                          className="input"),
                html.Button("Save", id="scen-save", n_clicks=0, className="btn")]),
            html.Div(className="row", children=[
                dcc.Dropdown(id="scen-load", options=saved, placeholder="Saved scenarios",
                             className="grow"),
                html.Button("Load", id="scen-load-btn", n_clicks=0, className="btn")]),
            html.Div(id="scen-msg", className="msg"),
        ]),
        html.Div(className="panel", children=[
            html.H4("Question"),
            dcc.RadioItems(id="mode", options=[{"label": t, "value": v} for v, t in MODES],
                           value="explore", className="radio"),
            html.Div(id="box-obj", children=[
                html.Label("Design objectives"),
                dcc.Dropdown(id="objectives", options=obj_opts, multi=True,
                             placeholder="e.g. Tensile strength")]),
            html.Div(id="box-fwd", children=[
                html.Label("Input or mechanism"),
                dcc.Dropdown(id="fwd", options=fwd_opts, placeholder="e.g. Layer height")]),
            html.Div(id="box-cmp", children=[
                html.Label("Compare with (scenario B)"),
                dcc.Dropdown(id="compare", options=saved, placeholder="Saved scenario")]),
        ]),
        html.Div(className="panel", children=[
            html.H4("Evidence filter"),
            dcc.Checklist(id="opts", options=[{"label": " Include draft links", "value": "drafts"}],
                          value=["drafts"], className="radio"),
            html.Label("Detail level up to"),
            dcc.Slider(id="minconf", min=1, max=4, step=1, value=4,
                       marks={1: "1", 2: "2", 3: "3", 4: "4"}),
            html.Div("1 established relation · 2 several studies · "
                     "3 single study · 4 expert judgement", className="msg"),
            html.Label("Direct (empirical) links"),
            dcc.RadioItems(id="direct", inline=True, className="catradio", value="auto",
                           options=[{"label": "Auto", "value": "auto"},
                                    {"label": "Always", "value": "always"},
                                    {"label": "Never", "value": "never"}]),
        ]),
        html.Div(className="panel", children=[
            html.Div(className="row", children=[
                html.H4("Categories", className="grow"),
                html.Button("Reset all switches", id="reset", n_clicks=0, className="btn small")]),
            html.Div(cats),
        ]),
        html.Div(className="panel", children=[
            html.H4("View"),
            dcc.Checklist(id="view", className="radio", value=["focus"], options=[
                {"label": " Show only what a question involves", "value": "focus"},
                {"label": " Show switched-off and not-applicable items", "value": "off"},
                {"label": " Show limits (constraints)", "value": "cons"}]),
        ]),
    ])

    legend = html.Div(className="legend", children=[
        html.Span([html.I(className="sw l-input"), "input"]),
        html.Span([html.I(className="sw l-mechanism"), "mechanism"]),
        html.Span([html.I(className="sw l-output"), "design output"]),
        html.Span([html.I(className="ln pos"), "raises (+)"]),
        html.Span([html.I(className="ln neg"), "lowers (−)"]),
        html.Span([html.I(className="ln unk"), "optimum / depends (∩ ≠ ?)"]),
        html.Span([html.I(className="ln dash"), "direct, empirical"]),
        html.Span("line width = strength"),
        html.Span("⚓ = fixed"),
        html.Span("in a trace: blue fill = raises, red = lowers, grey = no single direction"),
    ])

    return html.Div(className="app", children=[
        dcc.Store(id="overrides", data={"nodes": {}, "links": {}}),
        dcc.Store(id="selection", data={}),
        dcc.Store(id="reload-tick", data=0),
        html.Div(className="top", children=[
            html.Div([html.H1("AM design knowledge graph"),
                      html.Span("Detailed design", className="muted")]),
            html.Div(id="status", className="status"),
            html.Button("Reload data", id="reload", n_clicks=0, className="btn"),
        ]),
        html.Div(className="main", children=[
            side,
            html.Div(className="center", children=[
                cyto.Cytoscape(id="cy", elements=[], stylesheet=STYLESHEET,
                               layout={"name": "preset", "fit": True, "padding": 24},
                               style={"width": "100%", "height": "100%"},
                               minZoom=0.15, maxZoom=2.5, wheelSensitivity=0.25,
                               boxSelectionEnabled=False),
                legend]),
            html.Div(className="right", children=[
                dcc.Tabs(id="tabs", value="results", className="tabs", children=[
                    dcc.Tab(label="Results", value="results", children=html.Div(id="results", className="pane")),
                    dcc.Tab(label="Details", value="details", children=html.Div(id="details", className="pane")),
                ])]),
        ]),
    ])


app = dash.Dash(__name__, title="AM design knowledge graph",
                suppress_callback_exceptions=True)
app.layout = serve_layout


# ------------------------------------------------------------------ callbacks
@app.callback(Output("box-obj", "style"), Output("box-fwd", "style"),
              Output("box-cmp", "style"), Input("mode", "value"))
def show_boxes(mode):
    on, off = {"display": "block"}, {"display": "none"}
    return (on if mode in ("backward", "tradeoff", "compare") else off,
            on if mode == "forward" else off,
            on if mode == "compare" else off)


@app.callback(Output("reload-tick", "data"), Input("reload", "n_clicks"),
              State("reload-tick", "data"), prevent_initial_call=True)
def reload_data(_, tick):
    kb(force=True)
    return (tick or 0) + 1


@app.callback(
    Output("machine", "options"), Output("machine", "value"),
    Output("material", "options"), Output("material", "value"),
    Input("process", "value"), Input("reload-tick", "data"),
    State("machine", "value"), State("material", "value"))
def pick_process(process, _tick, machine, material):
    """Offer only the machines and materials of the chosen AM technology.
    The current choice is kept when it belongs to that technology."""
    k = kb()
    if k is None:
        return [], None, [], None
    machines, materials = catalogue_options(k, process)
    mids = [m["value"] for m in machines]
    tids = [m["value"] for m in materials]
    return (machines, machine if machine in mids else (mids[0] if mids else None),
            materials, material if material in tids else (tids[0] if tids else None))


@app.callback(
    Output("cy", "elements"), Output("results", "children"),
    Output("details", "children"), Output("status", "children"),
    Input("process", "value"),
    Input("machine", "value"), Input("material", "value"), Input("mode", "value"),
    Input("objectives", "value"), Input("fwd", "value"), Input("compare", "value"),
    Input("opts", "value"), Input("minconf", "value"), Input("direct", "value"),
    Input({"type": "cat-state", "cat": ALL}, "value"),
    Input("overrides", "data"), Input("selection", "data"), Input("view", "value"),
    Input("reload-tick", "data"),
    State({"type": "cat-state", "cat": ALL}, "id"))
def render(process, machine, material, mode, objectives, fwd, compare, opts,
           minconf, direct, cat_values, overrides, sel, view, _tick, cat_ids):
    k = kb()
    if k is None:
        return [], html.Pre(_KB["error"]), "", "Workbook not loaded"
    objectives = objectives or []
    sc = scenario_from(process, machine, material, objectives, opts, minconf,
                       direct, cat_values, cat_ids, overrides)
    e = engine(sc)
    els = build_elements(e, mode, objectives, fwd, sel or {}, view or [])
    s = e.summary()
    drafts = int((k.links["status"] == "draft").sum())
    status = [html.Span(f"{k.process_name(e.process) or 'any technology'} · ",
                        className="muted"),
              html.Span(f"{s['active'] + s['fixed']} of {s['nodes']} nodes · "
                        f"{s['influence_edges']} of {s['influence_links']} influence links in use"),
              html.Span(f" · {drafts} of {len(k.links)} links are drafts", className="muted")]
    if _KB["error"]:
        status.append(html.Span("  " + _KB["error"], className="err"))
    if k.errors:
        status.append(html.Span(f"  {len(k.errors)} errors in the workbook", className="err"))
    return (els, results_view(e, mode, objectives, fwd, compare, sel or {}),
            details_view(e, sel or {}), status)


@app.callback(
    Output("selection", "data"), Output("tabs", "value"),
    Input("cy", "tapNode"), Input("cy", "tapEdge"),
    Input({"type": "pick", "id": ALL, "n": ALL}, "n_clicks"),
    Input({"type": "row", "key": ALL, "n": ALL}, "n_clicks"),
    prevent_initial_call=True)
def select(tap_node, tap_edge, _picks, _rows):
    trig = ctx.triggered_id
    if trig == "cy":
        prop = ctx.triggered[0]["prop_id"].split(".")[1]
        if prop == "tapNode" and tap_node:
            d = tap_node.get("data", {})
            if d.get("kind") == "cat":
                return {"kind": "cat", "id": d.get("cat")}, "details"
            return {"kind": "node", "id": d.get("id")}, "details"
        if prop == "tapEdge" and tap_edge:
            return {"kind": "link", "id": tap_edge.get("data", {}).get("id")}, "details"
        return no_update, no_update
    if isinstance(trig, dict) and ctx.triggered[0]["value"]:
        if trig["type"] == "pick":
            return {"kind": "link", "id": trig["id"]}, "details"
        if trig["type"] == "row":
            src, dst = trig["key"].split("|")
            return {"kind": "path", "src": src, "dst": dst}, "details"
    return no_update, no_update


@app.callback(
    Output("overrides", "data"),
    Input({"type": "node-state", "id": ALL}, "value"),
    Input({"type": "link-on", "id": ALL}, "value"),
    State({"type": "node-state", "id": ALL}, "id"),
    State({"type": "link-on", "id": ALL}, "id"),
    State("overrides", "data"), prevent_initial_call=True)
def switch(node_vals, link_vals, node_ids, link_ids, ov):
    ov = {"nodes": dict((ov or {}).get("nodes", {})),
          "links": dict((ov or {}).get("links", {}))}
    before = json.dumps(ov, sort_keys=True)
    for i, v in zip(node_ids, node_vals):
        if v in (None, "active"):
            ov["nodes"].pop(i["id"], None)
        else:
            ov["nodes"][i["id"]] = v
    for i, v in zip(link_ids, link_vals):
        if v is None or "on" in v:
            ov["links"].pop(i["id"], None)
        else:
            ov["links"][i["id"]] = False
    return ov if json.dumps(ov, sort_keys=True) != before else no_update


@app.callback(
    Output("mode", "value"), Output("objectives", "value"), Output("fwd", "value"),
    Input({"type": "ask", "dir": ALL, "id": ALL}, "n_clicks"),
    State("objectives", "value"), prevent_initial_call=True)
def ask(_clicks, objectives):
    trig = ctx.triggered_id
    if not isinstance(trig, dict) or not ctx.triggered[0]["value"]:
        return no_update, no_update, no_update
    if trig["dir"] == "back":
        return "backward", [trig["id"]], no_update
    return "forward", no_update, trig["id"]


@app.callback(
    Output("scen-msg", "children"), Output("scen-load", "options"),
    Output("compare", "options"),
    Input("scen-save", "n_clicks"),
    State("scen-name", "value"), State("process", "value"),
    State("machine", "value"), State("material", "value"),
    State("objectives", "value"), State("opts", "value"), State("minconf", "value"),
    State("direct", "value"), State({"type": "cat-state", "cat": ALL}, "value"),
    State({"type": "cat-state", "cat": ALL}, "id"), State("overrides", "data"),
    prevent_initial_call=True)
def save_scenario(_, name, process, machine, material, objectives, opts, minconf,
                  direct, cat_values, cat_ids, overrides):
    if not (name or "").strip():
        return "Give the scenario a name first.", no_update, no_update
    sc = scenario_from(process, machine, material, objectives, opts, minconf,
                       direct, cat_values, cat_ids, overrides, name=name.strip())
    try:
        path = sc.save(SCEN)
    except OSError as ex:
        return f"Could not save: {ex}", no_update, no_update
    saved = [{"label": f[:-5].replace("_", " "), "value": f} for f in list_scenarios(SCEN)]
    return f"Saved as scenarios/{os.path.basename(path)}", saved, saved


@app.callback(
    Output("process", "value"),
    Output("machine", "value", allow_duplicate=True),
    Output("material", "value", allow_duplicate=True),
    Output("objectives", "value", allow_duplicate=True),
    Output("opts", "value"), Output("minconf", "value"), Output("direct", "value"),
    Output({"type": "cat-state", "cat": ALL}, "value"),
    Output("overrides", "data", allow_duplicate=True),
    Output("scen-name", "value"), Output("scen-msg", "children", allow_duplicate=True),
    Input("scen-load-btn", "n_clicks"), Input("reset", "n_clicks"),
    State("scen-load", "value"), State({"type": "cat-state", "cat": ALL}, "id"),
    prevent_initial_call=True)
def load_or_reset(_load, _reset, fname, cat_ids):
    n = 11
    if ctx.triggered_id == "reset":
        out = [no_update] * n
        out[7] = ["active"] * len(cat_ids)
        out[8] = {"nodes": {}, "links": {}}
        out[10] = "All switches are back on."
        return out
    if not fname:
        out = [no_update] * n
        out[7] = [no_update] * len(cat_ids)
        out[10] = "Pick a saved scenario first."
        return out
    try:
        sc = Scenario.load(os.path.join(SCEN, fname))
    except Exception as ex:
        out = [no_update] * n
        out[7] = [no_update] * len(cat_ids)
        out[10] = f"Could not read the scenario: {ex}"
        return out
    k = kb()
    process = (sc.process or "").upper()
    if not process and sc.machine in k.machines.index:
        process = k.machines.loc[sc.machine, "process"]   # older scenario files
    return [process if process in k.processes.index else no_update,
            sc.machine if sc.machine in k.machines.index else no_update,
            sc.material if sc.material in k.materials.index else no_update,
            [o for o in sc.objectives if o in k.nodes.index],
            ["drafts"] if sc.include_drafts else [], sc.max_detail,
            sc.direct_links,
            [sc.category_states.get(i["cat"], "active") for i in cat_ids],
            {"nodes": {a: b for a, b in sc.node_states.items() if a in k.nodes.index},
             "links": {a: False for a, b in sc.link_states.items()
                       if b is False and a in k.links.index}},
            sc.name, f"Loaded '{sc.name}'."]


if __name__ == "__main__":
    k0 = kb(force=True)
    if k0 is not None:
        print(f"Loaded {len(k0.nodes)} nodes, {len(k0.links)} links, "
              f"{len(k0.evidence)} evidence rows.")
        for issue in k0.errors:
            print(issue.text())
    print("Open http://127.0.0.1:8050 in your browser. Stop with Ctrl+C.")
    app.run(debug=False, host="127.0.0.1", port=8050)
