# Design for Additive Manufacturing Knowledge Graph

The developed knowledge graph accompanied by paper published in ICED 27 Proceedings

## Start

1. Install Python 3.10 or newer.
2. In this folder: `pip install -r requirements.txt`
3. `python app.py` (or double-click `run_app.bat`)
4. Open http://127.0.0.1:8050 in a browser.

Built and tested with Python 3.13, dash 4.5.0, dash-cytoscape 1.0.2,
networkx 3.7, pandas 3.0.5, openpyxl 3.1.5.

## Files

| File | Purpose |
|---|---|
| `data/knowledge_graph.xlsx` | Source of truth. Sheets: guide, nodes, links, evidence, machine_catalogue, material_catalogue, process_families |
| `app.py` | The local app (visual graph, switches, questions) |
| `kg/model.py` | Reads and checks the workbook |
| `kg/engine.py` | Applies a scenario and answers questions (NetworkX) |
| `scenarios/*.json` | Saved scenarios |
| `tests/test_engine.py` | Checks of the engine: `python -m pytest tests` |
| `analysis/verification.py` | Two-rater verification: rater workbooks, Cohen's kappa, shares, write-back |
| `verification/` | Rater workbooks and results (created by `verification.py make`) |

## Editing the graph

Edit `data/knowledge_graph.xlsx` in Excel, save, and press **Reload data** in
the app. The `guide` sheet explains every column. New machines and materials are
new rows in the two catalogue sheets; their `process` column says which AM
technology they belong to. New columns in a catalogue can be used in
conditions (`material.<column> == value`) and as `catalogue_field` of a node.
After adding a new category, refresh the browser page.

## The Knowledge Graph includes:

- **Scenario** = AM technology + machine + material + your switches. The
  technology (an ISO/ASTM 52900 process family from `process_families`) is
  chosen first; only machines and materials with that `process` are offered,
  and nodes whose `process_tags` do not include it are not applicable. Only
  material extrusion (MEX) is detailed so far. Selecting a machine or
  material switches nodes and links on or off through their `conditions`
  (e.g. crystallinity links only for semi-crystalline polymers, continuous-fiber
  nodes only for continuous-fiber materials, tool orientation only from 5 axes).
- **States**: *On*; *Fixed* (inputs only: already decided, its effects stay, but
  it is not offered as a lever and is ranked last); *Off* (not evaluated: every
  path through it is cut).
- **Sign of a path** = product of the signs of its links. An input can reach an
  objective by several paths: `raises` / `lowers` if all agree, `mixed` if they
  disagree, `no single direction` if only optimum- or option-type links are
  involved.
- **Ranking**: a path is as strong as its weakest link; inputs are ranked by
  their strongest path, then by detail level, then by number of paths. This is a
  qualitative ranking, not a prediction.
- **Direct links** (dashed) are empirical input-output results without a stated
  mechanism. In *Auto* they are hidden while a path through the mechanisms
  connects the same two nodes, and they come back when you cut that path. Their
  sources are always shown as "Studies" next to a traced relation.
- **Trade-offs** use the `direction` (max / min) of each objective: a conflict
  is an input that improves one objective and worsens the other when raised.
- **Comparison** of two scenarios shows catalogue values that differ, parts of
  the graph used in only one scenario, and inputs that act differently. Verdicts
  ("A better") hold all else equal only.
