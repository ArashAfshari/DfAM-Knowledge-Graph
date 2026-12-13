"""Figures 1-3 for the ICED27 paper."""
import json, os
HERE = os.path.dirname(os.path.abspath(__file__))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

BLUE, ORANGE, INK, MUTED, GRID = "#3F6FB5", "#D27D2D", "#1F2328", "#5B6470", "#D9DDE3"
FILL = {"input": "#EEF1F8", "mech": "#EAF5F1", "out": "#FBF3E6"}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "axes.edgecolor": MUTED,
                     "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": INK})
M = json.load(open(os.path.join(HERE, "..", "..", "analysis", "metrics.json")))


def box(ax, x, y, w, h, text, fc, ec=MUTED, fs=7.5, bold=False, ls="-"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.01,rounding_size=0.015",
                                fc=fc, ec=ec, lw=0.8, ls=ls))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, color=INK,
            fontweight="bold" if bold else "normal", wrap=True)


def arrow(ax, p, q, color=MUTED, lw=1.0, style="-|>", ls="-", rad=0.0):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=9, color=color, lw=lw,
                                 ls=ls, connectionstyle=f"arc3,rad={rad}", shrinkA=2, shrinkB=2))


# ---------------------------------------------------------------- Figure 1
fig, ax = plt.subplots(figsize=(6.3, 4.8))
ax.set_xlim(0, 1); ax.set_ylim(-0.15, 1.02); ax.axis("off")
# Layer headings: the graph's name (characteristic-mechanism-property, from CPM/PDD) and the matching level of
# Olson's processing-structure-property-performance chain (PSPP).
# Mechanism classes are process-independent; examples are given for polymer MEX | metal LPBF/WAAM.
cols = [(0.02, 0.24, "Characteristics\n(inputs I)\nPSPP: processing", "input",
         ["Machine*", "Material*", "Process parameters", "Path algorithm", "Geometry features",
          "Build setup", "Environment"]),
        (0.335, 0.33, "Mechanisms\n(M)\nPSPP: structure", "mech",
         [("Heat transfer & thermal history", "cooling rate, thermal gradients"),
          ("Melting & solidification", "polymer melt flow | melt pool"),
          ("Interlayer & track bonding", "polymer interdiffusion | remelting"),
          ("Porosity formation", "inter-bead voids | lack-of-fusion pores"),
          ("Microstructure evolution", "crystallinity, orientation | grains, phases"),
          ("Contraction & residual stress", "shrinkage | thermal-cycle stresses"),
          ("Surface formation", "stair-stepping | adhered particles"),
          ("Stress concentration & load path", "notches, pores, load-path alignment")]),
        (0.75, 0.23, "Properties\n(outputs O)\nPSPP: properties, performance", "out",
         ["Material properties", "Geometric accuracy", "Surface quality",
          "Mechanical properties", "Manufacturability"])]
bh, gap = 0.066, 0.028                                       # gap > 2 x box padding, so boxes do not touch
n_max = max(len(c[4]) for c in cols)
top = 0.80
mid = top - (n_max - 1) * (bh + gap) / 2 + bh / 2          # vertical centre of the longest column
for x, bw, head, kind, items in cols:
    ax.text(x + bw / 2, 0.955, head, ha="center", va="center", fontsize=7.3, fontweight="bold", color=INK,
            linespacing=1.25)
    y0 = mid + (len(items) - 1) * (bh + gap) / 2 - bh / 2   # centre each column on the same line
    for i, it in enumerate(items):
        y = y0 - i * (bh + gap)
        if isinstance(it, tuple):
            box(ax, x, y, bw, bh, "", FILL[kind])
            ax.text(x + bw / 2, y + bh * 0.70, it[0], ha="center", va="center", fontsize=7.0, color=INK)
            ax.text(x + bw / 2, y + bh * 0.24, it[1], ha="center", va="center", fontsize=6.0, color=MUTED,
                    style="italic")
        else:
            box(ax, x, y, bw, bh, it, FILL[kind])
arrow(ax, (0.272, mid), (0.323, mid), INK, 1.4)
arrow(ax, (0.677, mid), (0.738, mid), INK, 1.4)
ax.text(0.2975, mid + 0.035, "links", ha="center", fontsize=7, color=MUTED)
ax.text(0.7075, mid + 0.035, "links", ha="center", fontsize=7, color=MUTED)
# traces
arrow(ax, (0.06, 0.035), (0.94, 0.035), BLUE, 1.6)
ax.text(0.5, 0.055, "forward trace = analysis (characteristics → properties)", ha="center", fontsize=7.5, color=BLUE)
arrow(ax, (0.94, -0.015), (0.06, -0.015), ORANGE, 1.6)
ax.text(0.5, -0.052, "backward trace = synthesis (required properties → candidate characteristics), with computed trade-offs",
        ha="center", fontsize=7.5, color=ORANGE)
ax.text(0.02, -0.115, "* from catalogues.  Mechanism examples: polymer material extrusion | metal LPBF and WAAM.  Each link: type, sign,"
        "\n   strength 1–3, confidence 1–4, conditions, moderators, evidence.  Each node, category and link: On / Fixed / Off per scenario.",
        fontsize=6.3, color=MUTED, va="center")
fig.savefig(os.path.join(HERE, "fig1_concept.png"), dpi=300, bbox_inches="tight")
plt.close(fig)

# ---------------------------------------------------------------- Figure 2
fig, ax = plt.subplots(figsize=(6.3, 3.2))
ax.set_xlim(-0.01, 1.04); ax.set_ylim(-0.08, 1); ax.axis("off")
W, H = 0.175, 0.11
pos = {"lh": (0.0, 0.445), "bead": (0.22, 0.70), "cool": (0.22, 0.19),
       "weld": (0.43, 0.19), "poro": (0.43, 0.86), "bz": (0.64, 0.58), "bxy": (0.64, 0.31),
       "tens": (0.845, 0.445)}
lab = {"lh": "Layer height", "bead": "Bead flattening &\ncontact width", "cool": "Cooling rate",
       "weld": "Weld time\nabove Tg", "poro": "Porosity", "bz": "Interlayer\nbonding",
       "bxy": "Bead-to-bead\nbonding", "tens": "Tensile strength"}
kind = {"lh": "input", "tens": "out", "poro": "out"}
for k, (x, y) in pos.items():
    box(ax, x, y, W, H, lab[k], FILL[kind.get(k, "mech")], fs=6.8, bold=k in ("lh", "tens"))
E = [("lh", "bead", "-", 3), ("lh", "cool", "-", 2), ("bead", "poro", "-", 3), ("bead", "bz", "+", 2),
     ("bead", "bxy", "+", 2), ("cool", "weld", "-", 3), ("weld", "bz", "+", 3), ("weld", "bxy", "+", 2),
     ("poro", "tens", "-", 3), ("bz", "tens", "+", 2), ("bxy", "tens", "+", 2)]


def anchor(k, side):
    x, y = pos[k]
    return (x + W, y + H / 2) if side == "r" else (x, y + H / 2)


for s, t, sg, st in E:
    p, q = anchor(s, "r"), anchor(t, "l")
    c = BLUE if sg == "+" else ORANGE
    arrow(ax, p, q, c, 0.5 + 0.55 * st)
    mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
    ax.text(mx - 0.012, my + 0.035, "+" if sg == "+" else "−", color=c, fontsize=9, fontweight="bold",
            ha="center", va="center")
ax.text(0.0, -0.06, "Path sign = product of link signs.  Via bead flattening: −  (thicker layers flatten less, more voids, "
        "smaller bonds).\nVia cooling: +  (thicker layers hold heat longer, longer weld time).  "
        "Net: mixed.  Line width = strength; moderator on interlayer bonding: build orientation.",
        fontsize=6.6, color=MUTED)
ax.text(0.845, 0.92, "Evidence\nVieweger 2024: −\nGajjar 2025: −\nMenargues 2025: +",
        fontsize=6.8, color=INK, va="top",
        bbox=dict(boxstyle="round,pad=0.3", fc="white", ec=GRID))
fig.savefig(os.path.join(HERE, "fig2_layer_height.png"), dpi=300, bbox_inches="tight")
plt.close(fig)

# ---------------------------------------------------------------- Figure 3
fig, (a1, a2) = plt.subplots(1, 2, figsize=(6.3, 2.7), gridspec_kw={"width_ratios": [1, 1], "wspace": 0.75})
top = M["coupling_top"][::-1]
names = [d["label"].replace("Hotend temperature & melt capacity", "Hotend & melt capacity")
         .replace("Moisture content of the filament", "Filament moisture")
         .replace("Melt fluidity (melt flow rate)", "Melt fluidity") for d in top]
single = [d["single"] for d in top]
dep = [d["depends"] for d in top]
mixed = [d["mixed"] for d in top]
y = range(len(top))
a1.barh(y, single, color=BLUE, height=0.6, edgecolor="white", lw=1, label="one sign")
a1.barh(y, mixed, left=single, color=ORANGE, height=0.6, edgecolor="white", lw=1, label="mixed")
a1.barh(y, dep, left=[a + b for a, b in zip(single, mixed)], color=GRID, height=0.6, edgecolor="white", lw=1, label="no single direction")
for i, d in enumerate(top):
    a1.text(d["objectives"] + 0.5, i, str(d["objectives"]), va="center", fontsize=6.8, color=INK)
a1.set_yticks(list(y)); a1.set_yticklabels(names, fontsize=6.8)
a1.set_xlabel(f"objectives reached (of {M['n_objectives']})", fontsize=7)
a1.set_title("(a) Most coupled inputs (PLA, MK4)", fontsize=8, loc="left")
a1.legend(fontsize=6.5, frameon=False, loc="upper center", bbox_to_anchor=(0.45, -0.2), ncol=3)
cov = {k: v for k, v in M["evidence_coverage"].items() if not k.startswith("(")}
cats = sorted(cov, key=lambda k: cov[k]["links"])
tot = [cov[c]["links"] for c in cats]
ev = [cov[c]["with_evidence"] for c in cats]
y2 = range(len(cats))
a2.barh(y2, tot, color=GRID, height=0.6, label="links into category")
a2.barh(y2, ev, color=BLUE, height=0.6, label="with evidence rows")
for i, (t, e) in enumerate(zip(tot, ev)):
    a2.text(t + 1.5, i, f"{e}/{t}", va="center", fontsize=6.8, color=INK)
a2.set_yticks(list(y2)); a2.set_yticklabels(cats, fontsize=6.8)
a2.set_xlabel("influence links", fontsize=7)
a2.set_title("(b) Evidence coverage by output category", fontsize=8, loc="left")
a2.legend(fontsize=6.5, frameon=False, loc="upper center", bbox_to_anchor=(0.45, -0.2), ncol=2)
for a in (a1, a2):
    a.spines[["top", "right"]].set_visible(False)
    a.tick_params(axis="x", labelsize=6.8)
    a.grid(axis="x", color=GRID, lw=0.5); a.set_axisbelow(True)
a2.set_xlim(0, max(tot) * 1.2); a1.set_xlim(0, M["n_objectives"])
fig.savefig(os.path.join(HERE, "fig3_structure.png"), dpi=300, bbox_inches="tight")
plt.close(fig)
print("ok")
