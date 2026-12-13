# AM design knowledge graph (detailed design, material extrusion)

A knowledge graph that links machine, material, process parameters, path,
geometry, build setup, post-processing and environment to the design outputs
(geometric accuracy, surface quality, mechanical properties, as-printed material,
part performance, production, manufacturability, mass). Effects run through a
middle layer of physical mechanisms. Every category, parameter and link can be
switched off.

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

## How the app reasons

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

## State of the content (draft)

- 157 nodes, 444 links (418 influences, of which 64 direct; 26 limits),
  243 evidence rows from 102 sources. 22 nodes and 31 links belong to the
  technologies other than MEX (process parameters, energy density, degree of
  cure, green strength) and carry no evidence.
- **All links have status `draft`.** 140 links have at least one source.
  Detail level runs from 1 (established physical or geometric relation) to
  4 (expert judgement). 242 links have detail level 4: drafted
  without a source and not yet checked. Level 1 was assigned to geometric or
  definitional relations
  (e.g. number of layers = height / layer height); check these too.
- Evidence findings are paraphrased from paper abstracts only, not from full
  texts. The `doi` column is empty; each row has a link to the paper record.
- The focus is material extrusion on the Prusa MK4 and XL with PLA and ABS.
  Their catalogue values come from the Prusa product pages, the Prusament PLA
  datasheet and the BASF Ultrafuse ABS datasheet. Values the vendor does not
  publish (positioning accuracy, speeds, cooling capacity, nozzle clearance)
  are empty.
- The other catalogue rows (common MEX filaments such as PETG, ASA, PA-CF, and
  one or two typical machines and materials for PBF, VPP, MJT, BJT, DED and
  SHL) are there for availability only: they can be chosen, but carry no
  datasheet values, and the non-MEX technologies have no parameters or
  mechanisms of their own yet.
- Continuous-fiber and multi-axis nodes are in the structure but switch off for
  the current machines and materials.
- A relation without a row in `links` has not been assessed. It does not mean
  "no effect"; that is recorded with sign `none`.

To verify a link: check its evidence rows, set `verified` to TRUE there, adjust
sign / strength / detail_level, and set the link `status` to `verified`. Untick
"Include draft links" in the app to work with verified links only. For the paper,
use the two-rater workflow below instead of editing the workbook by hand.

## Verifying the graph (two raters)

1. `python analysis/verification.py make` writes `verification/link_verification.xlsx`
   (rater A: every link and evidence record), `verification/rater_B_sample.xlsx`
   (rater B: a stratified random sample of 100 links, seed 20261128) and
   `verification/sample.json`. It never overwrites existing workbooks unless
   `--force` is given.
2. Both raters fill only the yellow columns. The `guide` sheet defines the link
   decisions (accept / change / reject) and the evidence check (correct /
   corrected / wrong). Rater B works independently of rater A.
3. `python analysis/verification.py kappa` gives the agreement on the sample:
   Cohen's kappa with a 95 % bootstrap interval, Gwet's AC1 and the list of
   disagreements (`verification/kappa_results.json`). Run it before the
   disagreements are resolved; then record the consensus in rater A's workbook.
4. `python analysis/verification.py report` gives the shares of accepted, changed
   and rejected links and the evidence check (`verification/verification_report.json`).
   Both commands print a sentence for Section 4.1 of the paper.
5. `python analysis/verification.py apply` shows what would change in
   `data/knowledge_graph.xlsx`; `apply --write` writes it after a backup to
   `data/backups/`, re-validates the workbook and restores the backup if it no
   longer loads. Rejected links are switched off (`enabled` = FALSE) and keep a
   note; wrong evidence records move to the sheet `evidence_rejected`.

Afterwards re-run `python analysis/metrics.py` and `python paper/figures/figures.py`
so that the numbers and figures in the paper match the verified graph.
