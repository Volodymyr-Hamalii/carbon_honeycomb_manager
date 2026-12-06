# MCP connectors, and the one in this project

Ukrainian version: [`mcp_description_ua.md`](mcp_description_ua.md). Keep the two files in sync.

This document has three parts:

1. **Part 1** - general background: what MCP is, what a connector does, what decides whether one
   works well.
2. **Part 2** - how this repository is wired: the big picture, the technology stack, a file-by-file
   map, the life of one tool call, and the day-to-day facts you need to operate it.
3. **Part 3** - reference: the tools, the conventions they share, the validation report, performance
   and geometry findings, and how to extend the server.

## The short version

- The application used to have one front end: the CustomTkinter GUI (MVP modules under `src/mvp/`).
- The MCP server is a **second front end over the same domain layer**. The GUI calls
  `src/projects/...` through presenters; the MCP server calls the same code through typed functions
  decorated with `@server.tool()`. Nothing in the domain layer knows MCP exists.
- An AI agent (Claude Code, Codex, the Claude desktop app) launches the server as a child process
  (`uv run python -m src.mcp_server`), reads its list of 33 tools, and calls them over stdin/stdout
  using JSON-RPC. To the agent they look like built-in tools named
  `mcp__carbon-honeycomb-manager__<tool>`.
- The server **measures, edits and reports - it never decides whether a structure is good**. The
  rules (rules 1-5, the 8%/10% corridor, priorities, the procedure) live in **skills**: markdown
  files under `.claude/skills/` and `.agents/skills/`. Server = instrument, skill = lab procedure,
  agent = the operator.

---

## Part 1. What an MCP connector is

### The problem it solves

An AI agent can read and write files and run shell commands, but that is a blunt instrument for a
codebase like this one. To answer "what is the distance from this intercalated atom to the nearest
carbon", the agent would have to write a throwaway Python script, import the right modules, guess at
the API, run it, and parse the output. Every time. It is slow, it is easy to get wrong, and the agent
has to re-derive your domain knowledge from scratch on every session.

The **Model Context Protocol (MCP)** is an open protocol that inverts this: instead of the agent
figuring out how to use your code, _you_ publish a set of named, documented, typed operations, and
the agent calls them the same way it calls its built-in tools. MCP is to AI agents roughly what a
REST API is to web clients - a stable contract in front of your internals.

### The three moving parts

1. **Host / client** - the application the user talks to (Claude Code, the Claude desktop app,
   Cowork, an IDE plugin). It owns the conversation and decides which tools to call.
2. **Server (the "connector")** - your process. It advertises a list of capabilities and executes
   them when asked. This is the part you write.
3. **Transport** - how the two talk. Two options matter in practice:
   - **stdio** - the client launches your server as a child process and talks over its stdin/stdout.
     Simple, local, no ports, no auth. This is what a project-local connector should use.
   - **streamable HTTP** - your server runs somewhere reachable over the network. Needed for shared
     or hosted servers, and then authentication becomes your problem.

The messages themselves are **JSON-RPC 2.0**. The handshake is: the client sends `initialize`, the
server answers with its name, version, capabilities and `instructions`; the client then sends
`tools/list` and receives every tool's name, description and JSON Schema; afterwards each call is a
`tools/call` request with arguments and a response with the result (or an error).

### What a server can advertise

- **Tools** - functions the agent can call. Each has a name, a description, and a JSON Schema for its
  arguments. This is what you will use 95% of the time, and the only thing this project uses.
- **Resources** - readable content addressed by URI (like files). Useful for "here is a document, read
  it if you need it".
- **Prompts** - reusable prompt templates the user can invoke.

### The parts that actually decide whether it works

The protocol is the easy half. What determines whether an agent uses your connector well:

- **Tool descriptions are the API documentation, and the only one the agent gets.** The agent picks a
  tool by reading its name, its docstring and its parameter names. A tool called `process` with the
  docstring `"process the data"` will be used wrongly or not at all. Say what it returns, what the
  units are, and when _not_ to use it.
- **Granularity.** Too coarse ("build the whole structure") and the agent cannot steer or recover from
  a bad intermediate step. Too fine ("add two floats") and it burns turns on plumbing. Aim for
  operations a domain expert would name out loud.
- **Payload size.** Every result goes into the model's context. Returning 300 carbon coordinates when
  the agent needed a count is expensive and crowds out its reasoning. Offer a summary by default and a
  way to ask for the detail.
- **Statelessness.** Tools that mutate hidden server state are hard for an agent to reason about,
  because it cannot see that state. Prefer passing data in and getting data out.
- **Where the rules live.** See below - this is the single most important design decision in this
  connector.

### Rules belong in the skill, not in the server

A connector that answers "is this structure correct?" has baked one particular definition of
"correct" into code. The moment you want a second workflow with different criteria, you have to fork
the server or add flags to it.

The alternative: the server answers "here are the measurements and here is what is outside the
bounds _you gave me_", and the criteria live in a **skill** - a markdown document the agent loads
that describes the rules, the priorities and the procedure. Rules become text you can edit and argue
about; the server stays a measuring instrument. Multiple skills with contradictory rules can then
share one connector.

### Security, briefly

An MCP server runs with your permissions. A stdio server launched from a project config is as
trusted as the repository it lives in. Two habits worth keeping:

- Treat tool _arguments_ as untrusted input - they are ultimately produced by a model that may have
  read untrusted content. Validate paths and indexes rather than interpolating them into file
  operations.
- Be deliberate about which tools can destroy data. A tool that overwrites a file should say so in
  its description, and irreversible operations are better left to the human.

---

## Part 2. How the connector in this project works

### What it is for

`carbon-honeycomb-manager` exposes this project's domain layer - carbon channel geometry, distance
measurement, intercalated-atom editing and validation - so an agent can build intercalated structures
interactively instead of the user doing it by hand in the GUI and in Excel.

It was built for the task in
[`tasks/task_1.0_create_tools_for_claude_work.md`](../tasks/task_1.0_create_tools_for_claude_work.md)
and has grown with later tasks (polygon-reference workflow, elementary-cell cutting, CSV-first files,
run checkpoints).

### The big picture

```
 ┌────────────────────┐              ┌──────────────────────────────┐
 │  User              │              │  User                        │
 │  clicks the GUI    │              │  talks to an AI agent        │
 └─────────┬──────────┘              └──────────────┬───────────────┘
           │                                        │  loads a skill (rules + procedure)
           ▼                                        ▼
 ┌────────────────────┐              ┌──────────────────────────────┐
 │ src/mvp/*          │              │ MCP client (Claude Code, …)  │
 │ View → Presenter → │              └──────────────┬───────────────┘
 │ Model              │                             │  JSON-RPC over stdin/stdout
 └─────────┬──────────┘                             ▼
           │                         ┌──────────────────────────────┐
           │                         │ src/mcp_server/              │
           │                         │ @server.tool() functions     │
           │                         │ + adapter, cache, serializers│
           │                         └──────────────┬───────────────┘
           ▼                                        ▼
 ┌──────────────────────────────────────────────────────────────────┐
 │ DOMAIN LAYER  src/projects/*  src/services/*  src/entities/*     │
 │ CarbonHoneycombModeller, IntercalationAndSorption,               │
 │ StructureValidator, InterAtomsEditor, InterAtomsFileManager, …   │
 └──────────────────────────────────┬───────────────────────────────┘
                                    ▼
                    data/projects/{project}/{element}/
                    init_data/{structure}/ljout.dat   (carbon)
                    result_data/{structure}/*.csv     (intercalated atoms)
```

The same operation therefore exists twice: as a GUI button and as an MCP tool, both calling one
implementation. For example the button `Generate near planes` and the tool
`generate_atoms_near_planes` both end in `IntercalationAndSorption.generate_inter_plane_coordinates`.
That is why a fix in the domain layer improves both front ends, and why the server stays thin.

Three layers of responsibility, each replaceable on its own:

| Layer       | What it holds                                                      | Where                               |
| ----------- | ------------------------------------------------------------------ | ----------------------------------- |
| Rules       | what counts as a good structure, priorities, procedure             | skills (`SKILL.md`)                 |
| Instrument  | measurements, edits, file access, no opinions                      | `src/mcp_server/` + domain layer    |
| Agent/human | decides the next step, interprets numbers, asks the user questions | Claude / Codex / you                |

### Technology stack

| Piece                  | Technology                                                                              | Role here                                            |
| ---------------------- | --------------------------------------------------------------------------------------- | ---------------------------------------------------- |
| Protocol               | Model Context Protocol, JSON-RPC 2.0                                                    | the contract between agent and server                |
| Server SDK             | official Python `mcp` package, pinned `mcp==2.0.0` in `pyproject.toml`; `MCPServer` class from `mcp.server.mcpserver` | registers tools, builds JSON Schemas, runs the loop  |
| Transport              | stdio (the client spawns the process)                                                   | no ports, no auth, trusted like the repo             |
| Runtime / packaging    | Python >= 3.12, `uv` (`uv run python -m src.mcp_server`, `uv sync`)                      | reproducible environment, no manual venv path        |
| Numerics               | NumPy, pandas                                                                           | geometry, distance matrices, tables                  |
| Plotting backend       | matplotlib, forced to `Agg` (headless)                                                  | the domain layer imports `pyplot`; no GUI in a server|
| Client registration    | `.mcp.json` (project scope)                                                             | tells MCP clients how to launch the server           |
| Agent permissions      | `.claude/settings.json` (`permissions.allow`)                                           | which MCP tools run without a confirmation prompt    |
| Rules                  | Claude/Codex skills (markdown)                                                          | the "what is correct" knowledge, outside the server  |
| Tests                  | pytest on a synthetic channel (`tests/conftest.py`)                                     | fast, deterministic, no data files                   |

How a tool's schema is produced: the SDK reads the Python function signature (type hints become the
JSON Schema, default values make arguments optional) and the docstring (becomes the tool description
the agent sees). That is why every tool is fully annotated and why docstrings are written for the
agent rather than for a developer.

### File map

**The server package, `src/mcp_server/`**

| File                              | Responsibility                                                                                                   |
| --------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| `__main__.py`                     | entry point (`python -m src.mcp_server`): sets `MPLBACKEND=Agg`, fixes `sys.path`, moves stdout log handlers to stderr, runs `server.run(transport="stdio")` |
| `server.py`                       | creates the `MCPServer` instance, holds `SERVER_INSTRUCTIONS`, defines all 33 `@server.tool()` functions plus private helpers (`_resolve_atoms`, `_resolve_selected_indexes`, `_edit_result`, `_build_validation_report`, `_attach_atom_ids`) |
| `channel_provider.py`             | `ChannelProvider`: `lru_cache` (16 entries) of built carbon channels, per-element constants lookup, `clear_cache()` |
| `mvp_params_adapter.py`           | `MvpParamsAdapter`: packs explicit tool arguments into the GUI-shaped `MvpParams` dataclass the domain expects    |
| `validation_targets_builder.py`   | `ValidationTargetsBuilder`: fills unset validation targets from `get_intercalation_constants` and the structure's geometry |
| `serializers.py`                  | numpy/pandas objects <-> JSON-friendly lists and dicts (rounding, NaN -> `null`, atom records)                    |
| `run_checkpoint_store.py`         | `RunCheckpointStore`: atomic JSON checkpoints under `result_data/{structure}/.agent-runs/`, validated `run_id`    |
| `__init__.py`                     | package docstring and exports                                                                                    |

**Everything around it**

| Path                                                        | Why it matters                                                                              |
| ----------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| `.mcp.json`                                                 | registers the server for MCP clients (command, args, env)                                   |
| `.claude/settings.json`                                     | pre-approves MCP tools for Claude Code                                                      |
| `.claude/skills/*/SKILL.md`, `.agents/skills/*/SKILL.md`    | the rules and procedures; `.claude` for Claude, `.agents` for Codex; kept behaviourally in sync by tests |
| `.claude/skills/save-channel-dists/scripts/`                | a skill that also ships a script (writes `model_dists.txt`)                                 |
| `src/projects/intercalation_and_sorption/`                  | the domain code the tools wrap (validator, editor, file manager, cell cutter, polygon analyzer) |
| `src/projects/carbon_honeycomb_actions/`                    | channel construction (`CarbonHoneycombModeller`)                                            |
| `src/services/utils/` (`PathBuilder`, `FileReader`, `Constants`, `Logger`) | path containment, file I/O, element constants (`ATOM_PARAMS_MAP`), stderr logging |
| `src/interfaces/`, `src/entities/`                          | protocols and dataclasses (`PMvpParams`, `ValidationTargets`, `Points`, ...) used across layers |
| `tests/`                                                    | domain tests; `test_polygon_reference_mcp_and_skills.py` guards the MCP surface and skill sync |
| `tasks/*.md`                                                | specifications each MCP capability was built from                                           |
| `data/projects/`                                            | input structures and results the tools read and write                                       |

### The life of one tool call

Take "validate this structure" as the example.

1. **Start.** When the agent session begins, the client reads `.mcp.json`, spawns
   `uv run python -m src.mcp_server` with `MPLBACKEND=Agg` and `LEVEL=30`, and keeps the process
   alive for the whole session.
2. **Import.** `__main__.py` configures the environment, imports `server.py`. Importing it executes
   every `@server.tool()` decorator, which registers the functions. `server.run(transport="stdio")`
   starts the JSON-RPC loop.
3. **Handshake.** The client sends `initialize`; the server answers with its name, version and
   `SERVER_INSTRUCTIONS` (the short "rule-agnostic, element-agnostic, coordinates are `[x, y, z]`
   in angstroms" text the agent always sees). Then `tools/list` returns all 33 tool schemas. The
   agent now "has" these tools.
4. **Call.** A skill tells the agent to validate; the agent emits
   `validate_structure(element="ar", structure="A1-7_h3", file_name="one_ch-ABAB-v1-Claude.csv", ...)`.
   The client forwards it as `tools/call`.
5. **Argument handling.** The SDK validates the arguments against the generated schema. The tool
   body resolves the atoms (`_resolve_atoms`: inline `atoms` or `file_name`, never both).
6. **Geometry.** `ChannelProvider.get_channel(...)` returns the carbon channel - building it on the
   first call (seconds to ~80 s for large structures), instantly from cache afterwards.
7. **Targets.** `ValidationTargetsBuilder.build(...)` takes every argument the caller passed and fills
   the rest from `get_intercalation_constants` (which resolves through `ATOM_PARAMS_MAP[element]`
   and the structure's real C-C distances).
8. **Domain work.** `StructureValidator.build_report(...)` computes the numbers.
   `_attach_atom_ids` adds stable `atom_id`s next to the index-based findings.
9. **Return.** The dict is serialized to JSON (rounded, NaN -> `null`) and sent back. The agent reads
   measurements and violation flags and decides what to edit next - guided by the skill.
10. **Errors.** Any exception becomes a tool error with its message; the agent sees it and can
    correct the call.

### Two design rules it follows

**It is rule-agnostic.** `validate_structure` takes every target and tolerance as an argument -
target distance to carbon, target distance between intercalated atoms, the deviation corridor, the
hard minimum, the z-periodicity tolerance. Unset arguments fall back to the values from
`get_intercalation_constants` for that element and structure. The report contains measurements and
violation flags; it never says "good" or "bad". The rules of the current workflow (rules 1-5, their
priority, the 8%/10% corridor, the rule-4-versus-corridor trade-off) live in the skill markdown.
A future skill with different rules reuses the server unchanged.

**It is element-agnostic.** `element` is a required argument of every structure tool, and all physical
constants resolve through `ATOM_PARAMS_MAP[element]` and the carbon geometry of the structure itself.
There are no argon numbers in the code. The same tools work for `ar`, `xe`, `kr` and `al`.

> Note: `Average {element}-C distance` depends on the **structure** as well as the element, because it
> is averaged with the real C-C distances of that structure. Do not cache it per element.

A third habit follows from these two: **the server is as stateless as practical.** Tools take atoms
in (inline or from a file) and return atoms out. The only server-side state is a performance cache of
carbon geometry, which is a pure function of the files on disk.

### Skills: where the rules live

Each skill is a `SKILL.md` with front matter (`name`, `description`) and a body the agent reads when
the skill is triggered.

| Skill                                                            | Purpose                                                                                   |
| ---------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| `calculate-intercalation-structure-related-carbon-atoms`         | build/validate ordered repeating layers in one channel; writes `one_ch-{type}-v{i}-Claude.csv`; rules 1-5 and their priority |
| `calculate-intercalation-structure-related-carbon-polygon-points`| the same goal driven from polygon centers / vertices / edge midpoints; writes `one_ch-polygon-...csv` |
| `save-channel-dists`                                             | writes `model_dists.txt` with minimum distances for every `final_one_ch-polygon-*.csv`    |
| `validate-task-md`                                               | reviews a task spec before implementation (not MCP-related)                               |

Every skill exists twice - `.agents/skills/` for Codex and `.claude/skills/` for Claude - and tests
assert that the pairs stay behaviourally synchronized. If you change a rule, change both.

### Registration

[`.mcp.json`](../.mcp.json) in the repository root:

```json
{
  "mcpServers": {
    "carbon-honeycomb-manager": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "python", "-m", "src.mcp_server"],
      "env": { "MPLBACKEND": "Agg", "LEVEL": "30" }
    }
  }
}
```

Any MCP client that reads `.mcp.json` from the project root picks it up. Dependencies come from
`pyproject.toml` (`uv sync`), which pins `mcp==2.0.0`. `uv run` makes the launch independent of a
hand-managed virtual-environment path.

The two environment variables matter:

- `MPLBACKEND=Agg` - the domain layer imports `matplotlib.pyplot`; without a headless backend a
  server process can try to touch a GUI.
- `LEVEL=30` - raises the project logger to `warning`, so routine `info` lines do not flood stderr.

In Claude Code the tools appear as `mcp__carbon-honeycomb-manager__<tool_name>`. Tools listed in
`.claude/settings.json` under `permissions.allow` run without a confirmation prompt; the whole server
can be allowed with the bare server entry `mcp__carbon-honeycomb-manager`.

### Why stdio needs care about stdout

Over the stdio transport, **stdout is the protocol channel**. A stray `print()` anywhere in the
import chain corrupts the JSON-RPC stream and the client drops the connection. `__main__.py` therefore
sets the matplotlib backend and moves any root logging handler that writes to stdout over to stderr
before the server starts. If you add code to the server or to anything it imports, log with
`Logger` (stderr) - do not print.

### Operating it day to day

- **Restart after code changes.** The server process is long-lived and its tool list is read at
  startup. After editing `src/mcp_server/` or the domain code, reconnect the server in the client
  (in Claude Code: `/mcp`) or start a new session, otherwise you are talking to the old code.
- **First call per structure is slow.** Channel construction is cached per process; see
  [Performance](#performance).
- **New data on disk.** If `init_data` files change while the server runs, the cache is stale until
  `ChannelProvider.clear_cache()` or a restart.
- **Writes are conservative.** Only `write_inter_atoms` (explicit file name), the edit tools with
  `output_file_name`, `write_final_structure`, `convert_csv_to_dat`, `cut_intercalated_cell` with
  `write_files`, and the checkpoint tools write to disk. Final files, `.dat` conversions and cell
  folders never overwrite existing ones.
- **Debugging.** The server logs to stderr (level via `LEVEL`). To check that it starts, run
  `uv run python -m src.mcp_server`; it then waits silently for JSON-RPC on stdin (stop with
  Ctrl-C). The domain logic is easier to debug directly in Python or pytest than through the agent.
- **What is not exposed.** Plot windows (`PlotWindow`) and the `data_converter` module have no MCP
  tools, and from `init_data` only the channel parameters are available; the agent works with
  numbers, not pictures. Conversely, `.dat` export is covered by `convert_csv_to_dat`.
- **Contract test.** `tests/test_polygon_reference_mcp_and_skills.py` asserts the tool count (33) and
  that this document says `33 tools`. Adding or removing a tool means updating the test, the count
  below, and the Ukrainian twin of this file.

---

## Part 3. Reference

### The tools

33 tools, grouped by what they do.

**Discovery**

| Tool                | Returns                                                                                                           |
| ------------------- | ----------------------------------------------------------------------------------------------------------------- |
| `list_projects`     | project directories under `data/projects`                                                                         |
| `list_elements`     | elements with data, plus the elements the code supports                                                           |
| `list_structures`   | init-data structure directories for an element (real subdirectories only, so stray `.DS_Store` files are skipped) |
| `list_result_files` | result-data files and the next free version per ordered layer type                                                  |

**Metadata**

| Tool                          | Returns                                                                                         |
| ----------------------------- | ----------------------------------------------------------------------------------------------- |
| `get_intercalation_constants` | the GUI `Get intercalation constants` table for an element + structure pair                     |
| `get_channel_params`          | channel center, coordinate limits, z self-repeat period, per-plane polygon and edge-hole counts |
| `get_plane_geometry`          | plane equation, polygon centers and edge holes of one wall                                      |
| `get_carbon_coordinates`      | carbon coordinates of the channel or of a single wall                                           |

**Intercalated atoms**

| Tool                    | Does                                                                                                   |
| ----------------------- | ------------------------------------------------------------------------------------------------------ |
| `read_inter_atoms`      | reads coordinate `.csv` plus legacy `.xlsx` / `.dat` files                                             |
| `write_inter_atoms`     | writes `atom_id, x_inter, y_inter, z_inter`; new files should use CSV                                  |
| `convert_csv_to_dat`    | converts a result file (`.csv`, legacy `.xlsx`/`.dat`) to a new `x y z` `.dat` file; never overwrites |
| `write_final_structure` | revalidates required checks and writes `one_ch[-{family}]-{type}-v{i}-{author}.csv` without overwriting |
| `get_distance_matrix`   | the GUI `Get distance matrix` for a saved file                                                         |

**Generators** (the GUI buttons)

`generate_atoms_near_planes`, `generate_atoms_opposite_centers`, `generate_atoms_opposite_faces`.

**Polygon-reference workflow**

- `get_polygon_reference_sites` returns stable ring-center, carbon-vertex and C-C edge-midpoint
  sites with source provenance and all wall/inward-normal associations. It supports type, wall,
  detail and result-limit filters.
- `generate_atoms_at_polygon_sites` is a pure, unmerged candidate generator. Center candidates use
  the center target; vertex and edge-midpoint candidates use the face target. Targets may be passed
  explicitly or resolved from the element constants.
- `measure_polygon_site_distances` reports per-atom in-plane alignment and interpolated normal
  targets, the -8%/+10% corridor flags, recommended inward shifts, and explicit central-atom
  exemptions. It accepts inline atoms or a saved file. By default it measures against the nearest
  wall; `reference_wall_index` fixes one source wall for all atoms, while aligned
  `reference_wall_indexes` supports mixed-wall models. It never makes an acceptance decision.
- `measure_candidate_addition_distances` supports a post-build saturation audit. It measures each
  proposed polygon-site or axial-gap candidate against the existing model, optionally with minimum-
  image wrapping over the caller's z repeat length. The minimum allowed distance is an explicit
  argument. Candidates are independent measurements, so a jointly inserted symmetric set still
  needs full validation.

**Edit primitives**

`add_atoms`, `delete_atoms`, `move_atoms_on_vector`, `move_atoms_to_channel_center`,
`move_atoms_along_plane_normal`, `shift_atoms_along_z`, `translate_atoms_along_z`.

**Validation**

`validate_structure` - the numeric report described below.

Pass `required_z_period_multiplier` when the intended elementary cell deliberately spans a known
number of carbon periods. The seam is then measured against that explicit cell instead of an
incidental shorter repeat inferred from a finite coordinate sample. The value must not exceed
`max_z_period_multiplier`.

**Elementary cell**

`cut_intercalated_cell` is the GUI `Cut intercalated structure cell`. It cuts the xy prism over four
channel centers and the minimal height `c = n * carbon_z_period` after which carbon and intercalated
atoms together repeat (`tolerance` and `min_overlap_atoms` are arguments), and returns `c`, `n`, the
`cell_params.txt` basis parameters, atom counts and warnings. A repeat that no overlap can confirm
(a file shorter than the period) is reported as `z_repeat_verified: false`. With `write_files` it
creates a new `cell_{type}_v{i}[_{j}]` folder with the carbon and intercalated `.dat` files and
`cell_params.txt`; existing folders are never overwritten. Without it nothing is written. Use `all_ch`
files: a `one_ch` file gives an incomplete cell and a warning.

**Long-running search**

- `compare_structures` compares unordered candidates, optionally modulo the carbon z period.
- `save_run_checkpoint`, `load_run_checkpoint`, `list_run_checkpoints` persist explicit JSON run
  state under the structure's `.agent-runs` result subdirectory, so an interrupted agent loop can
  resume.

### GUI button to MCP tool

| GUI (`intercalation_and_sorption` module, except the last row) | MCP tool                                                         |
| --------------------------------------- | ---------------------------------------------------------------- |
| Get intercalation constants             | `get_intercalation_constants`                                    |
| Generate near planes                    | `generate_atoms_near_planes`                                     |
| Generate opposite centers / faces       | `generate_atoms_opposite_centers`, `generate_atoms_opposite_faces` |
| Get distance matrix                     | `get_distance_matrix`                                            |
| Cut intercalated structure cell         | `cut_intercalated_cell`                                          |
| Get polygon-site distances              | `measure_polygon_site_distances`                                 |
| Channel parameters (`init_data` module) | `get_channel_params`, `get_plane_geometry`                       |

The MCP side also has tools with no GUI counterpart: the edit primitives, `validate_structure`,
`write_final_structure`, `compare_structures`, the checkpoint tools and the polygon-reference
generators. These exist because an agent needs fine-grained steps and a numeric gate before writing.

### Tool behaviour hints

Every tool declares MCP annotations (`ToolAnnotations`, constants at the top of `server.py`), so a
client can tell a safe read from a write without guessing. All tools are local (`openWorldHint=False`).

| Annotation constant   | Tools                                                                                             | read-only | destructive | idempotent |
| --------------------- | ------------------------------------------------------------------------------------------------- | --------- | ----------- | ---------- |
| `READ_ONLY`           | discovery, metadata, `read_inter_atoms`, `get_distance_matrix`, all generators, polygon-reference tools, `validate_structure`, `compare_structures`, `load_run_checkpoint`, `list_run_checkpoints` | yes       | no          | yes        |
| `WRITES_NEW_FILES`    | `write_final_structure`, `convert_csv_to_dat`, `cut_intercalated_cell`                            | no        | no          | no         |
| `MAY_OVERWRITE_FILES` | `write_inter_atoms` and the seven edit tools (they write only when `output_file_name` is given)   | no        | yes         | yes        |
| `SAVES_CHECKPOINT`    | `save_run_checkpoint` (replaces the checkpoint with the same `run_id`)                            | no        | yes         | yes        |

The hints are advisory: they describe behaviour, they do not enforce it. A client may use them to
decide which tools need a confirmation prompt, but it does not have to; permission allowlists
(`.claude/settings.json`) remain the user's decision. `tests/test_mcp_tool_annotations.py` fails if a
tool has no annotation or is classified inconsistently, so a new tool cannot silently ship without one.

### Conventions the tools share

- Coordinates are lists of `[x, y, z]` triples in angstroms, rounded to 3 decimal places. Results
  also expose stable `atom_id` values. Measured values are rounded to 4.
- Atoms are returned once, as two aligned lists: `coordinates` (`[x, y, z]` triples) and
  `atom_ids`. Pass `coordinates` back as `atoms=` together with `atom_ids=` on the next call. There
  is deliberately no third, record-style copy of the same atoms: it only cost context tokens.
- Every edit tool takes the atoms either **inline** via `atoms` or **from a file** via `file_name`,
  and returns the resulting coordinates. It writes a file only when `output_file_name` is given. This
  keeps the server stateless and lets an agent chain edits without file churn.
- Edit results are re-sorted by z, y, x after every operation. Atom indexes therefore shift, but
  `atom_id` remains stable; edit by `selected_atom_ids` whenever possible.
- The three MCP generators are pure and write no intermediate files. The GUI-facing generator
  methods still save their coordinate output, now as CSV.
- Path construction resolves every generated path and rejects any argument that escapes
  `data/projects`. Final names validate stacking/author components and never overwrite an existing
  final file. Checkpoint `run_id`s are limited to letters, digits, `_` and `-`.
- Errors are raised as exceptions; the client sees them as tool errors with the message.

### The validation report

`validate_structure` returns, per atom: coordinates; minimum distance to carbon and its deviation
from the target in percent; minimum distance to the nearest intercalated atom and its deviation;
minimum distance to a wall plane and which plane; whether the atom sits near a wall; the distances to
the 6 nearest carbon atoms and their spread; and which wall feature (hexagon center, pentagon center,
edge hole) the atom sits opposite to, at what normal distance and with what in-plane offset.

Aggregated: min / max / mean / median of each of those, the near-wall and central carbon distances
separately, the z range, and how many atoms sit opposite each kind of feature.

Plus four checks:

- `hard_floor_check` - no explicit pair of intercalated atoms and no inferred periodic seam closer
  than the physical minimum. Explicit offending pairs are listed; `periodic_seam_min_distance` and
  `periodic_seam_passed` cover the tiled-cell boundary. The guarded final writer therefore cannot
  accept a finite cell that becomes a hard clash when repeated.
- `dist_to_carbon_corridor_check` and `dist_between_inter_atoms_corridor_check` - which atoms fall
  below or above the allowed deviation corridor. The carbon one applies to near-wall atoms only (see
  below); the intercalated-intercalated one applies to every atom.
- `z_periodicity_check` - the smallest number `N` of carbon z periods after which the structure maps
  onto itself, the resulting repeat length, whether the match could be **verified against overlapping
  atoms**, and the tiling `seam` distances.

And two summaries: `violations` (a list of the checks that failed) and `compromise` (`both`,
`rule_4_over_corridor`, `corridor_over_rule_4`, `neither`).

#### Near-wall atoms versus central atoms

The intercalated-carbon equilibrium distance only constrains the atoms that actually touch a wall. The
atoms filling the middle of a wide channel are held in place by their intercalated neighbours, so they
sit far above `target_dist_to_carbon` - and that is correct, not a defect.

An atom counts as **near-wall** when its perpendicular distance to the closest wall plane is at most
`near_wall_max_dist_to_plane`, which defaults to `dist_to_carbon_upper_bound` (the upper edge of the
carbon corridor). The rationale for the default: an atom already further from the wall than the
largest acceptable intercalated-carbon distance cannot be at equilibrium with that wall.

Only near-wall atoms are checked against the carbon corridor. The rest appear in
`dist_to_carbon_corridor_check.atom_indexes_exempt` and never produce a violation. Note the split is
safe in the other direction: an atom that is _too close_ to a wall necessarily has a small distance to
the plane, so it is always classified near-wall and always checked.

Measured on the shipped references (argon, `target_dist_to_carbon` about 2.60 Å, near-wall limit about
2.86 Å):

| structure         | near-wall | dist to plane | dev from target | central | dist to plane | dev from target |
| ----------------- | --------- | ------------- | --------------- | ------- | ------------- | --------------- |
| `C2-7_h3` v1-ABAB | 18        | 2.504-2.604   | -0.1% .. +1.6%  | 9       | 3.984-6.834   | +54% .. +163%   |
| `B4-7_h7` v1-ABAB | 16        | 2.674-2.675   | +2.9% .. +7.5%  | 21      | 3.421-6.549   | +32% .. +152%   |
| `A3-7_h3` v1-ABAB | 18        | 2.160-2.168   | about 0%        | 9       | 3.648-6.620   | +43% .. +161%   |
| `B1-7_h7` v1-ABAB | 12        | 2.500-2.572   | about 0%        | 0       | -             | -               |

No atom in any reference lands between about 2.7 and 3.4 Å from a wall, so the two populations are
cleanly separated and the default limit is comfortably inside the gap.

Report `summary.min_dist_to_carbon_near_wall` for rule 1, not `summary.min_dist_to_carbon` - the
latter mixes both populations and looks alarming for a perfectly good structure (`B4-7_h7` reads a
mean deviation of +45% undivided, versus +5% across the atoms rule 1 actually constrains).

#### How the z self-repeat check works

Shifting the atom set along Oz by `N × carbon_z_period` must map it onto itself. Only the region
where the original and the shifted set overlap can be compared, which gives three outcomes:

- **match** - the sets agree inside the overlap;
- **mismatch** - they do not;
- **nothing to compare** - the set is shorter than the shift, so it repeats trivially but nothing was
  actually verified. Reported as `verified_by_overlap: false`.

The third case is normal and expected for a correctly built _elementary cell_, which by definition is
exactly one repeat tall. For those, read the `seam` block instead: the atoms are reduced to one
primitive cell, tiled once, and `min_dist_across_seam` is compared with `min_dist_inside_cell`. A much
smaller seam distance means the tiling clashes; a much larger one means it leaves a gap.
The seam distance is also part of `hard_floor_check`, so a seam below the physical hard minimum
fails the default `write_final_structure` gate even when all explicit pairs are safe.

Verified against the shipped references:

| structure    | file                              | atoms | min dist to C (mean) | nearest inter-inter | `min_period_multiplier`         |
| ------------ | --------------------------------- | ----- | -------------------- | ------------------- | ------------------------------- |
| `ar/A1-7_h3` | `final_one_ch-v1.xlsx`            | 3     | 2.717                | 4.320 (+15.1%)      | 1, verified                     |
| `ar/C0-7_h3` | `final_one_ch-v3-ABC.xlsx`        | 12    | 2.580                | 3.888 (+3.6%)       | 9, seam 3.904 vs interior 3.888 |
| `ar/B4-7_h7` | `final_one_ch-v1-ABAB-Volod.xlsx` | 37    | 3.764                | 3.758 (+0.1%)       | 2, verified                     |

`A1-7_h3` is reported as `rule_4_over_corridor` - it repeats along z but its 4.320 A spacing is above
the +10% corridor - which is exactly the trade-off recorded for it by hand.

### Performance

Building a carbon channel derives the wall planes, polygons and edge holes geometrically from the raw
`.dat` coordinates. It costs about 0.6 s for `ar/A1-7_h3` (72 atoms) and about 80 s for `ar/C0-7_h3`
(324 atoms), because the polygon search is combinatorial in the number of wall atoms.

`ChannelProvider` therefore memoizes the channel objects (`lru_cache`, 16 entries). Since
`CarbonHoneycombChannel` is a frozen dataclass with cached derived properties, caching the instance
caches the whole geometry: the first tool call against a large structure is slow, everything after it
is fast. Call `ChannelProvider.clear_cache()` if the init-data files change while the server is
running.

Practical consequence for an agent session: expect one slow call per structure, then work normally.

### The `PMvpParams` adapter

Every domain entry point (`IntercalationAndSorption.*`, `CarbonHoneycombModeller.*`) takes a
`PMvpParams` - a dataclass shaped around the GUI, carrying coordinate limits, a file name and a dozen
flags. Rewriting those signatures to take explicit arguments would touch every presenter and view, so
the MCP layer keeps `MvpParamsAdapter` instead: tools expose explicit typed arguments and the adapter
packs them into the dataclass the domain expects. Refactoring the domain signatures is deliberately
out of scope.

### Extending it

To add a tool:

1. Put the actual work in the domain layer (`src/projects/...` or `src/services/...`), with an
   interface in `src/interfaces/` when it becomes part of the public surface. The server should be a
   thin wrapper.
2. Add a `@server.tool(annotations=...)` function in `src/mcp_server/server.py`, choosing the
   matching constant (`READ_ONLY`, `WRITES_NEW_FILES`, `MAY_OVERWRITE_FILES`, `SAVES_CHECKPOINT`)
   and adding the name to `tests/test_mcp_tool_annotations.py`. Its signature becomes the JSON
   Schema, so annotate everything and give defaults for optional arguments.
3. Write the docstring for the agent, not for a developer: what it returns, in what units, and when
   not to use it. Mention any surprising behaviour - that is the only place the agent will see it.
4. Keep it rule-agnostic. If the tool needs a threshold, make it a parameter with a default resolved
   from the project constants.
5. Return JSON-friendly values (`serializers.py` has the helpers) and keep the payload proportionate.
6. Add a test. The domain logic is unit-testable without the server - see `tests/`, which uses a
   synthetic 6-wall channel with a hand-computed geometry instead of the real data files, so the
   suite runs in under a second.
7. Update the tool count in `test_mcp_tool_list_and_documented_count_are_current`, the count in this
   document ("N tools") and the Ukrainian twin, and mention the tool in the relevant skill pair if a
   workflow should use it.
8. Reconnect the server in the client to pick up the new tool list.

To change a **rule** (for example the corridor percentages or the priority of rule 4), edit the skill
pair, not the server.

### Known geometry findings worth knowing

Four defects were fixed while building this connector, and one of them changed observable behaviour.

**The polygon bond threshold.** `CarbonHoneycombPlaneActions` decided which pairs of wall atoms form a
polygon edge using `max(per-atom minimum distance) × 1.25`, which resolves to 1.863 A. In the shipped
structures the real C-C bonds span 1.440-1.540 A, but the two atoms flanking an edge hole of an
armchair-oriented wall are 1.641 A apart and are **not** bonded. Those spurious edges short-circuited
the real hexagons into 5-cycles, which is why `ar/C0-7_h3` reported 17 pentagons and 0 hexagons per
plane. The threshold is now `min(distance) × 1.1`, which sits between the longest real bond (+6.9%)
and the shortest non-bond (+14.0%).

After the fix, across all 24 shipped `ar` and `xe` structures: pentagon count is 0 everywhere, and the
hexagon counts are stable (`A1-7_h3` 3 per plane, `B4-7_h7` 24 per plane, `C1/C2/C3` 5/10/15).

**`C0-7_h3` walls genuinely contain no complete polygon.** This is the expected geometry, not a
remaining bug. `C0` is the narrowest armchair-oriented wall: its atom columns sit at x = 0, 1.428,
2.148, 3.575, and an armchair hexagon needs four columns spaced 0.72, 1.44, 0.72. No such set fits
inside the wall - every hexagon of a `C0` wall straddles a channel edge and so belongs to two planes
at once. Consequences:

- `hexagons_per_plane` and `pentagons_per_plane` are all zeros for `C0-7_h3`; `edge_holes_per_plane`
  is 17 and carries the wall features for rule 3.
- `ave_dist_between_closest_hexagon_centers` used to crash with
  `ValueError: XA must be a 2-dimensional array`. It now falls back to all polygon centers and
  returns `NaN` (serialized as `null`) with a warning when there are fewer than two.
- `CarbonHoneycombModeller.get_channel_params` used to crash the same way, with
  `IndexError: too many indices for array`, while computing `Min distance between hexagon layers`
  from an empty center array. It now returns `NaN` for that constant, with a warning. This one was
  found by running the tools on `xe/C0-7_h3`, and it broke `get_channel_params` for every C-family
  structure.
- `generate_atoms_near_planes` produces fewer candidates for `C0` than it used to, because it no
  longer places atoms opposite the 17 phantom pentagons. The remaining candidates come from the edge
  holes.
- To keep rule 3 measurable there, the validation report includes the per-atom
  `nearest_carbon_distances` and `nearest_carbon_spread`. An atom opposite a ring center is roughly
  equidistant from 6 carbon atoms, so a small spread indicates good placement even when
  `opposite_feature` is `null`.

If per-plane polygons turn out to be needed for the C-family, the fix is ring detection on the whole
channel bond graph rather than per plane - that would recover the bent hexagons that straddle the
edges. The polygon-reference tools (`get_polygon_reference_sites`) already do this whole-channel ring
detection for their own purposes; the per-plane `hexagons`/`pentagons` counts are unchanged.

**`PointsMover.move_on_vector` ignored the z component**, applying `vector[2]` to the y column. Fixed;
it is used by `FullChannelBuilder` and `InterAtomsSetter` as well as by the new editor.
