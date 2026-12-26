# Malaysia Personas

Search, sample and compare synthetic Malaysian audiences from the terminal or a read-only MCP client. DuckDB queries the original Parquet files directly. The CLI and MCP server share a Python query layer and work offline after the initial download.

The [NVIDIA Nemotron-Personas-Malaysia dataset](https://huggingface.co/datasets/nvidia/Nemotron-Personas-Malaysia) is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [documented revision](docs/dataset.md) contains 150,000 synthetic people aged 20–95, each with six Malay narratives. Treat simulated reactions as hypotheses to validate with real people.

## Quick start

Use macOS, Python 3.12 or newer and `uv`. Run these commands from the repository root. The editable install keeps data paths relative to the checkout.

```sh
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python --only-binary :all: -r requirements.lock
uv pip install --python .venv/bin/python --no-deps -e .
source .venv/bin/activate
python -m malaysia_personas.acquire
personas verify
personas info
personas sample --count 3 --seed 42 --fields uuid,state,age
```

The download is about 300 MB. Acquisition resolves the upstream revision and creates `data/` and `manifest.json` locally. Rerun the acquisition command to resume an interrupted download. It preserves verified files and refuses to replace an installed revision automatically.

## Connect an MCP client

Set the client's stdio command to the absolute path of `.venv/bin/personas-mcp` in this checkout, with no arguments. This requires no HTTP listener. For example, a Codex configuration can use the following entry after replacing the example path.

```toml
[mcp_servers.malaysia_personas]
command = "/absolute/path/to/checkout/.venv/bin/personas-mcp"
```

Alternatively, `.venv/bin/python scripts/install_local.py` installs CLI symlinks, links the [research skill](skills/malaysia-personas/SKILL.md) and adds a Codex entry with a ten-tool allowlist. It backs up an existing configuration before editing it and stops on conflicting entries.

For optional ChatGPT access, the [tunnel template](config/tunnel.yaml.in) and [plugin manifest](config/plugin.json) require your own tunnel and connected app. The [macOS setup script](scripts/setup_tunnel.py) runs a preflight by default. Its `--enable` option provisions a dedicated LaunchAgent and prompts for credentials. The [packaging script](scripts/package_plugin.py) generates the app binding from your own app ID. Keep live configurations and generated packages private.

## Five examples for Terminal

Use the activated environment or installed CLI symlinks. Use `--json` before or after the command for machine output. Repeating a category accepts either value. Different filters all apply. Use `--help` on any command for options.

```sh
personas filters --field state
personas panel --stratified --by state --count 10 --seed 42 --state Selangor --state KL --age-min 30 --age-max 45 --labour-status employed
personas panel --diverse --by state --secondary district --state Sabah --state Sarawak --count 10 --seed 42
personas panel --count 20 --seed 42 --fields uuid,age,state --json
personas compare --group-a '{"state":"Sabah"}' --group-b '{"state":"Sarawak"}' --dimension education_level
```

## Five prompts for ChatGPT or Codex

Select **Malaysia Personas** in a fresh conversation when connected. In Codex, invoke `$malaysia-personas`. Include the content to review where needed.

1. “Use Malaysia Personas to show the dataset revision and age coverage. List supported filters and explain which audience criteria are unavailable.”
2. “Select ten employed synthetic adults aged 30–45, five from Selangor and five from Kuala Lumpur. Use seed 42. Review the attached WooCommerce checkout. Separate observed issues from simulated reactions and suggest three usability tests.”
3. “Use five profiles each from Sabah and Sarawak, covering different districts. Assess this delivery message for clarity. Quote the relevant wording, explain uncertainty and propose a clearer Malay version.”
4. “Make a temporary random panel of 20 adults using seed 42. Show the ordered UUIDs and dataset revision only. Tell me how to replay that exact panel.”
5. “Compare education distributions in Sabah and Sarawak across the full synthetic dataset. Include counts, denominators, missing values and limitations. Then evaluate this article with four deliberately varied profiles. Keep the two analyses separate.”

## Commands and tools

| Local CLI | Read-only MCP tool | Use |
| --- | --- | --- |
| `info` | `dataset_info` | Revision, provenance and coverage |
| `filters` | `list_filters` | Exact values, aliases, and paged prefix search |
| `search` | `search_personas` | Stable UUID order with offsets |
| `get UUID` | `get_persona` | One compact profile, `--full` for all source fields |
| `sample` | `sample_personas` | Seeded or fresh sampling without replacement |
| `stats` | `get_statistics` | Full eligible population by dimension |
| `panel` | `create_panel` | Return selected IDs and selection method |
| `panels show NAME` | `get_panel` | Recipe or saved definition. MCP also accepts ordered IDs and revision |
| `panels` | `list_panels` | Available panels |
| `compare` | `compare_groups` | Distribution counts, percentages and overlap |

`personas schema` prints physical columns. `--fields uuid,state,excerpt` selects output and always includes UUID. Excerpts take the first 180 characters from the general Malay narrative. Use `--keyword` for a literal, case-insensitive substring across all 12 narrative and attribute fields. For long lists try `personas filters --field city --prefix Kota --limit 10` and follow `next_offset`. Search uses the same pagination rule. Pass postcodes as five-character strings.

### Local-only management

```sh
personas panel --count 12 --seed 42 --stratified --by education_level --save editorial
personas panels show editorial --fields uuid,state,education_level
personas panels expose editorial
personas panels hide editorial
personas export --count 50 --seed 42 --format csv
```

Saving creates an owner-only file with ordered UUIDs and criteria. Choose a non-sensitive slug. `expose` allows all authorized MCP clients to list that name and request its records. `hide` removes that access. `personas panels remove NAME` deletes only the specified custom definition. Save under a new name to regenerate after a revision change. Preset recipes are read-only. Exports are unique local JSON or CSV files under `exports/`, with attribution. JSON includes the full sampling recipe. Original text is untrusted. Import CSV cells as text.

The default request size is 10 and the maximum is 50, including local samples and export batches. No client can request arbitrary files, issue SQL or change saved panels via MCP. Per-request limits do not prevent repeated authorized reads. ChatGPT and other remote agents may receive the requested subsets, tool inputs and outputs. Do not pass proprietary content in search filters.

## Maintenance and tests

Use `personas doctor` to check the local setup and `personas verify` to recheck file hashes and the schema offline. `personas update --check` contacts Hugging Face for metadata only. The optional tunnel has its own `personas service status` and `personas service logs` commands.

After acquisition, run the test suite from the repository root. Dataset-specific assertions use the revision documented in the [dataset reference](docs/dataset.md).

```sh
.venv/bin/python -m unittest discover -s tests -v
```

Keep datasets, exports, saved panels, local verification files and credentials out of Git. The optional integration checks in `scripts/test_codex.py` depend on a configured client. Hosted and replay checks also need private registration or panel records under `.runtime/`.
