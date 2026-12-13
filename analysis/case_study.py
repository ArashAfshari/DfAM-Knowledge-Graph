"""Case study (Section 5.2): bracket on a Prusa MK4, PLA vs ABS."""
import sys, json
sys.path.insert(0, ".")
from kg import KnowledgeBase, Engine, Scenario

kb = KnowledgeBase.load("data/knowledge_graph.xlsx")
L = kb.nodes["label"]
OBJ = ["o_part_load", "o_dim", "o_time"]
base = dict(machine="prusa_mk4", direct_links="auto", objectives=OBJ,
            category_states={"Machine": "fixed", "Post-processing": "disabled"})
A = Engine(kb, Scenario(name="Bracket PLA", material="pla", **base))
B = Engine(kb, Scenario(name="Bracket ABS", material="abs", **base))
out = {"summary_A": A.summary(), "summary_B": B.summary()}
for name, e in (("A", A), ("B", B)):
    res = {}
    for o in OBJ:
        lv = e.backward(o)["levers"]
        res[o] = dict(n_levers=len(lv),
                      active=[(r["label"], r["sign"], r["strength"], r["detail"], r["n_paths"]) for r in lv if r["state"] == "active"][:8],
                      fixed=[(r["label"], r["sign"]) for r in lv if r["state"] == "fixed"][:6])
    tr = e.tradeoffs(OBJ)
    res["conflicts"] = [(r["label"], L[r["a"]], r["sign_a"], L[r["b"]], r["sign_b"], r["strength"]) for r in tr if r["kind"] == "conflict"]
    res["possible"] = [(r["label"], L[r["a"]], r["sign_a"], L[r["b"]], r["sign_b"]) for r in tr if r["kind"] == "possible conflict"][:12]
    out[name] = res
cmp = A.compare(B, OBJ)
out["compare"] = dict(
    attributes=[(a["label"], a["a"], a["b"], [(L[x["objective"]], x["sign"], x["verdict"]) for x in a["effects"]]) for a in cmp["attributes"]],
    links_only_A=[(l, L[kb.links.loc[l, "source"]], L[kb.links.loc[l, "target"]]) for l in cmp["links_only_a"]],
    links_only_B=[(l, L[kb.links.loc[l, "source"]], L[kb.links.loc[l, "target"]]) for l in cmp["links_only_b"]],
    lever_changes={L[o]: [(r["label"], r["a"] and r["a"]["sign"], r["b"] and r["b"]["sign"]) for r in rows] for o, rows in cmp["levers"].items()})
# one explained chain for the paper: chamber temperature -> load capacity
for name, e in (("A", A), ("B", B)):
    out["paths_" + name] = [(p["sign"], " > ".join(L[n] for n in p["nodes"])) for p in e.paths("p_t_nozzle", "o_part_load", k=4)]
json.dump(out, open("analysis/case_study.json", "w"), indent=1, default=str)
print(json.dumps(out, indent=1, default=str, ensure_ascii=False))
