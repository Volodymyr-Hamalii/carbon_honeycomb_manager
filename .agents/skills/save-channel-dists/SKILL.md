---
name: save-channel-dists
description: Write model_dists.txt into result_data/{structure} folders, listing min distance to plane / carbon / inter for every final_one_ch-polygon-*.csv model. Use when asked to save, refresh or create channel/model distance summaries for an element or specific structures.
---

# Save channel model distances

Creates `data/projects/{project_dir}/{element}/result_data/{structure}/model_dists.txt` with, for each
`final_one_ch-polygon-*.csv` in that folder, the minimum over all intercalated atoms of the
`Min distance to` plane / C / inter values (the same numbers as the GUI `Get polygon-site distances`
table and the MCP `get_distance_matrix` tool, rounded to 2 decimals).

## Input

- `element` (required, e.g. `ar`; verify with `list_elements`).
- Optional list of structures (verify with `list_structures`); default is every structure of the element.
- Optional `project_dir`, default `intercalation_and_sorption`.

Ask only if `element` is missing.

## Run

From the repo root, as one plain command (no `cd`, heredocs or loops):

```
PYTHONPATH=. uv run python .claude/skills/save-channel-dists/scripts/save_channel_dists.py {element} [structure ...]
```

The script overwrites an existing `model_dists.txt` (it is a derived summary) and skips structures with no
matching CSV. Then show the user the printed summary and spot-check one file.

## Output format

```
{structure}

* {model_type}
Min distance to plane (A):  {dist}
Min distance to carbon (A): {dist}
Min distance to inter (A):  {dist}

* {next model_type}
...
```

`model_type` is the file name between `final_one_ch-polygon-` and `.csv`, without a trailing `-Claude`
(`ABAB-v1-Claude.csv` -> `ABAB-v1`; `-extended` and versions like `v2.2` are kept). Models are sorted by file name.

## Notes

- Only `final_one_ch-polygon-*.csv` files are used; other result files are ignored.
- `data/` is git-ignored, so the generated files are not committed.
- The script's `print()` calls are fine here; they live outside `src/`.
