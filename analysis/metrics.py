"""Structure metrics of the knowledge graph for the paper (Section 4.2)."""
import sys, json
from collections import Counter
sys.path.insert(0, ".")
import networkx as nx
from kg import KnowledgeBase, Engine, Scenario

kb = KnowledgeBase.load("data/knowledge_graph.xlsx")
N, Lk, E = kb.nodes, kb.links, kb.evidence
out = {}
out["nodes"] = int(len(N))
out["nodes_by_layer"] = N["layer"].value_counts().to_dict()
out["inputs_by_category"] = N[N.layer == "input"]["category"].value_counts().to_dict()
out["outputs_by_category"] = N[N.layer == "output"]["category"].value_counts().to_dict()
out["links"] = int(len(Lk))
infl = Lk[Lk.type == "influences"]
out["influences"] = int(len(infl))
out["direct"] = int(infl["direct"].sum())
out["mechanistic"] = int((~infl["direct"]).sum())
out["constrains"] = int((Lk.type == "constrains").sum())
out["with_conditions"] = int((Lk["conditions"].fillna("").astype(str).str.strip() != "").sum())
out["with_moderators"] = int((Lk["moderators"].fillna("").astype(str).str.strip() != "").sum())
out["detail_levels"] = {int(k): int(v) for k, v in Lk["detail_level"].value_counts().sort_index().items()}
out["signs"] = Lk["sign"].value_counts().to_dict()
out["evidence_rows"] = int(len(E))
out["sources"] = int(E["citation"].nunique())
out["links_with_evidence"] = int(E["link_id"].nunique())
out["verified_links"] = int((Lk["status"] == "verified").sum())

# hubs: mechanism nodes by degree in the full influence graph
G = nx.DiGraph()
for lid, r in infl.iterrows():
    G.add_edge(r.source, r.target)
mech = N[N.layer == "mechanism"].index
deg = sorted(((G.in_degree(m), G.out_degree(m), m) for m in mech if m in G),
             key=lambda t: -(t[0] + t[1]))
out["hub_mechanisms"] = [dict(id=m, label=N.loc[m, "label"], into=i, out=o) for i, o, m in deg[:8]]

# coupling: per input, how many objectives it reaches (PLA on MK4, mechanistic only)
eng = Engine(kb, Scenario(machine="prusa_mk4", material="pla", direct_links="never"))
objs = [o for o in N[(N.layer == "output") & N["direction"].isin(["max", "min"])].index]
reach = {o: eng.reach(o) for o in objs}
inputs = N[N.layer == "input"].index
coup = []
for i in inputs:
    hit = [o for o in objs if i in reach[o]]
    if hit:
        mixed = sum(1 for o in hit if reach[o][i]["sign"] == "mixed")
        single = sum(1 for o in hit if reach[o][i]["sign"] in ("+", "-"))
        coup.append(dict(id=i, label=N.loc[i, "label"], category=N.loc[i, "category"],
                         objectives=len(hit), single=single, mixed=mixed,
                         depends=len(hit) - single - mixed))
coup.sort(key=lambda d: -d["objectives"])
out["n_objectives"] = len(objs)
out["coupling_top"] = coup[:10]
out["inputs_reaching_any"] = len(coup)
out["mean_objectives_per_input"] = round(sum(c["objectives"] for c in coup) / len(coup), 1)
out["share_mixed"] = round(sum(c["mixed"] for c in coup) / sum(c["objectives"] for c in coup), 3)

# conflict density among the mechanical + geometric + production objectives
key = ["o_tens", "o_flex", "o_impact", "o_dim", "o_warp", "o_ra", "o_time", "o_cost"]
tr = eng.tradeoffs(key)
out["tradeoff_pairs"] = Counter(r["kind"] for r in tr)
conf_inputs = Counter(r["label"] for r in tr if r["kind"] == "conflict")
out["most_conflicting_inputs"] = conf_inputs.most_common(8)

# evidence coverage per objective category: share of incoming influence links with evidence
ev_links = set(E["link_id"])
cov = {}
for cat in N[N.layer == "output"]["category"].unique():
    tgt = N[(N.layer == "output") & (N.category == cat)].index
    inc = infl[infl.target.isin(tgt)]
    cov[cat] = dict(links=int(len(inc)), with_evidence=int(inc.index.isin(ev_links).sum()))
mech_l = infl[~infl.direct]
cov["(mechanistic links, all)"] = dict(links=int(len(mech_l)), with_evidence=int(mech_l.index.isin(ev_links).sum()))
dir_l = infl[infl.direct]
cov["(direct links, all)"] = dict(links=int(len(dir_l)), with_evidence=int(dir_l.index.isin(ev_links).sum()))
out["evidence_coverage"] = cov

json.dump(out, open("analysis/metrics.json", "w"), indent=1, default=str)
print(json.dumps(out, indent=1, default=str))
