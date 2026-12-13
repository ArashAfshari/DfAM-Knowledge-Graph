"""Checks of the engine against the shipped workbook. Run:  python -m pytest tests"""
import os
import sys

import networkx as nx
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from kg import Engine, KnowledgeBase, Scenario  # noqa: E402
from kg.engine import mul, net_sign  # noqa: E402
from kg.model import Condition, parse_conditions  # noqa: E402

KB = KnowledgeBase.load(os.path.join(ROOT, "data", "knowledge_graph.xlsx"))


def eng(**kw):
    kw.setdefault("machine", "prusa_xl")
    kw.setdefault("material", "pla")
    return Engine(KB, Scenario(**kw))


def test_workbook_has_no_errors():
    assert [i.text() for i in KB.errors] == []


def test_sign_algebra():
    assert mul("+", "-") == "-" and mul("-", "-") == "+" and mul("?", "-") == "?"
    assert net_sign({"+"}) == "+" and net_sign({"+", "?"}) == "+"
    assert net_sign({"+", "-"}) == "mixed" and net_sign({"?"}) == "depends"


def test_conditions():
    c = parse_conditions("machine.axes >= 5; material.reinforcement != none")
    assert [x.evaluate({"machine.axes": 3}) for x in c] == [False, None]
    assert Condition("material.polymer_class", "==", "amorphous").evaluate(
        {"material.polymer_class": "Amorphous"}) is True


def test_graph_is_acyclic_and_complete():
    e = eng()
    assert nx.is_directed_acyclic_graph(e.graph)
    assert e.cycle_breaks == []
    for o in KB.nodes[KB.nodes["layer"] == "output"].index:
        if e.transmits(o):
            assert e.backward(o)["levers"], f"no input reaches {o}"


def test_material_selection_switches_links():
    pla, abs_ = eng(material="pla"), eng(material="abs")
    assert pla.node_state["mp_cryst"][0] == "active"
    assert abs_.node_state["mp_cryst"][0] == "na"
    assert pla.node_state["c_tension"][0] == "na"      # no continuous fiber
    assert pla.node_state["t_tilt"][0] == "na"         # 3-axis machine
    assert "pp_anneal" in {r["node"] for r in pla.backward("mp_cryst")["levers"]}


def test_process_selects_catalogues_and_nodes():
    assert "MEX" in KB.processes.index
    assert {"prusa_xl", "prusa_mk4"} <= set(KB.machines_for("MEX").index)
    assert {"pla", "abs"} <= set(KB.materials_for("mex").index)
    assert "prusa_xl" not in KB.machines_for("PBF").index
    assert "pla" not in KB.materials_for("PBF").index
    assert "ss316l" in KB.materials_for("PBF").index      # 'PBF; BJT; DED'
    assert "ss316l" in KB.materials_for("BJT").index
    mex = eng(process="MEX")
    assert mex.process == "MEX"
    assert mex.node_state["x_weld"][0] == "active"
    # the technology is taken from the machine when it is not given
    assert eng().process == "MEX"
    # another technology: MEX-only nodes drop out, 'all' nodes stay
    pbf = Engine(KB, Scenario(process="PBF"))
    assert pbf.node_state["x_weld"][0] == "na"
    assert pbf.node_state["o_tens"][0] == "active"
    # a machine of another technology than the scenario's is ignored
    mixed = eng(process="PBF")
    assert "machine.axes" not in mixed.context and mixed.process == "PBF"
    sc = Scenario.from_dict({"process": "MEX", "machine": "prusa_xl"})
    assert sc.process == "MEX"


def test_disabled_node_cuts_paths():
    base = eng(material="abs")
    assert "p_fan" in base.reach("o_ilss")
    cut = eng(material="abs", node_states={"x_weld": "disabled"})
    assert "x_weld" not in cut.graph
    assert "p_fan" not in cut.reach("o_ilss")


def test_disabled_category_and_link():
    e = eng(category_states={"Post-processing": "disabled"})
    # nodes of another technology are 'na' before the category is looked at
    assert all(e.node_state[n][0] in ("disabled", "na")
               for n in KB.nodes[KB.nodes["category"] == "Post-processing"].index)
    assert e.node_state["pp_anneal"][0] == "disabled"
    lid = KB.links[(KB.links["source"] == "x_stair") &
                   (KB.links["target"] == "o_ra")].index[0]
    off = eng(link_states={lid: False})
    assert not off.graph.has_edge("x_stair", "o_ra")


def test_fixed_inputs_stay_in_graph_but_rank_last():
    e = eng(node_states={"p_layer_h": "fixed"})
    rows = e.backward("o_ra")["levers"]
    assert rows[-1]["state"] == "fixed" or any(
        r["node"] == "p_layer_h" and r["state"] == "fixed" for r in rows)
    states = [r["state"] for r in rows]
    assert states == sorted(states, key=lambda s: s != "active")


def test_direct_links_hidden_when_mechanism_path_exists():
    e = eng()
    lid = KB.links[(KB.links["source"] == "p_layer_h") &
                   (KB.links["target"] == "o_ra")].index[0]
    assert e.link_state[lid] == (False, "covered by a path through the mechanisms")
    cut = eng(node_states={"x_stair": "disabled", "x_overh": "disabled",
                           "x_bead": "disabled", "x_cool": "disabled",
                           "x_rstress": "disabled"})
    always = eng(direct_links="always")
    assert always.link_state[lid][0]
    never = eng(direct_links="never")
    assert not never.link_state[lid][0]
    if not nx.has_path(nx.DiGraph(
            [(u, v) for u, v, d in cut.graph.edges(data=True)
             if d["id"] != lid]), "p_layer_h", "o_ra"):
        assert cut.link_state[lid][0]


def test_known_relations():
    e = eng()
    r = e.reach("o_time")
    assert r["p_layer_h"]["sign"] == "-" and r["p_speed"]["sign"] == "-"
    assert e.reach("o_ra")["p_layer_h"]["best_sign"] == "+"
    assert e.reach("o_warp")["x_bedadh"]["sign"] == "-"
    d = e.direct_evidence("p_layer_h", "o_tens")
    assert d["n"] >= 3 and d["conflict"]


def test_tradeoff_layer_height():
    e = eng()
    rows = e.tradeoffs(["o_time", "o_ra"])
    hit = [r for r in rows if r["node"] == "p_layer_h"]
    assert hit and hit[0]["kind"] in ("conflict", "possible conflict")


def test_paths_and_forward():
    e = eng()
    ps = e.paths("p_fan", "o_ilss")
    assert ps and ps[0]["nodes"][0] == "p_fan" and ps[0]["nodes"][-1] == "o_ilss"
    assert all(len(p["links"]) == len(p["nodes"]) - 1 for p in ps)
    assert "o_warp" in {r["node"] for r in e.forward("mat_contr")}


def test_filters():
    strict = eng(max_detail=2)
    assert strict.graph.number_of_edges() < eng().graph.number_of_edges()
    assert eng(include_drafts=False).graph.number_of_edges() == 0


def test_compare_pla_abs():
    a, b = eng(material="pla"), eng(material="abs")
    c = a.compare(b, ["o_warp"])
    labels = {x["node"]: x for x in c["attributes"]}
    assert "mat_contr" in labels
    verdicts = {e["objective"]: e["verdict"] for e in labels["mat_contr"]["effects"]}
    assert verdicts["o_warp"] == "A better"     # PLA contracts less than ABS
    assert "mp_cryst" in c["nodes_only_a"]


def test_scenario_roundtrip(tmp_path):
    s = Scenario(name="PLA on XL", machine="prusa_xl", material="pla",
                 node_states={"p_fan": "fixed"}, objectives=["o_ra"])
    path = s.save(str(tmp_path))
    assert Scenario.load(path).to_dict() == s.to_dict()
