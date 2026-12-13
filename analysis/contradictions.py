"""Classifies every relation whose evidence disagrees, using the graph."""
import sys, json
sys.path.insert(0, ".")
from kg import KnowledgeBase, Engine, Scenario

kb = KnowledgeBase.load("data/knowledge_graph.xlsx")
L, links, ev = kb.nodes["label"], kb.links, kb.evidence
SCEN = {"PLA (semi-crystalline)": "pla", "ABS (amorphous)": "abs"}
eng = {k: Engine(kb, Scenario(machine="prusa_mk4", material=m, direct_links="never"))
       for k, m in SCEN.items()}

rows = []
for lid, grp in ev.groupby("link_id"):
    signs = set(s for s in grp["sign_reported"] if s in ("+", "-"))
    contra = (grp["supports"] == "contradicts").any()
    nones = (grp["sign_reported"] == "none").any()
    if not (len(signs) > 1 or contra or (nones and signs)):
        continue
    l = links.loc[lid]
    s, t = l["source"], l["target"]
    res = {}
    for name, e in eng.items():
        r = e.reach(t).get(s)
        res[name] = None if r is None else {
            "net": r["sign"], "n_paths": r["n_paths"],
            "paths": [(p["sign"], " > ".join(L[n] for n in p["nodes"][1:-1]) or "direct")
                      for p in e.paths(s, t, k=8)]}
    nets = {k: (v["net"] if v else "no path") for k, v in res.items()}
    kind = "sign conflict" if len(signs) > 1 else ("contradicting row" if contra else "effect vs no effect")
    if any(v == "mixed" for v in nets.values()):
        cls = "a"
    else:
        cls = ""
    vals = set(nets.values())
    if len(vals) > 1:
        cls += "b"
    if not cls:
        cls = "c"
    rows.append(dict(link=lid, source=L[s], target=L[t], direct=bool(l["direct"]), kind=kind,
                     evidence=[(r["citation"].split(" (")[0] + " (" + str(r["year"]) + ")", r["sign_reported"], r["supports"], r["study_conditions"], r["finding"]) for _, r in grp.iterrows()],
                     nets=nets, cls=cls, res=res))
print(len(rows), "conflicting relations")
for r in rows:
    print(f"\n[{r['cls']}] {r['source']} -> {r['target']}  ({r['kind']}, direct={r['direct']})  nets={r['nets']}")
    for e in r["evidence"]:
        print("    ev:", e[0], e[1], e[2], "|", e[3])
    for name, v in r["res"].items():
        if v:
            for sg, p in v["paths"][:6]:
                print(f"      {name[:3]} {sg} {p}")
json.dump(rows, open("analysis/contradictions.json", "w"), indent=1, default=str)
