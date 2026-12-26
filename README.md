# Malaysia Personas

Explore **150,000 synthetic Malaysian profiles** from your terminal, a local AI client or a private ChatGPT plugin. Filter by state, district, age, education or employment. Save a panel and use the same people to compare two versions of a page.

For example, a shop owner can compare checkout instructions for Sabah and Sarawak, a writer can test whether a Malay article explains its terms, and a developer can replay the same chatbot scenarios after a change. Use simulated reactions to decide what to test with real people. They cannot measure demand, conversion or customer satisfaction.

| I want to… | Start here | What I need |
| --- | --- | --- |
| Run queries offline | [Terminal quick start](#quick-start) | A Mac and internet for installation. No AI account or API key |
| Use the ten read-only tools in an agent | [Codex and other MCP clients](docs/setup.md#local-codex) | The local install and a client that supports MCP over stdio |
| Use my own server from ChatGPT | [Private ChatGPT guide](docs/chatgpt.md) | The local install, an available host and access to personal plugins and Secure MCP Tunnel |

## Quick start

These steps are for a **new checkout on an Apple Silicon Mac**. Use a native Terminal window. `uname -m` should print `arm64`. For Intel Macs, Linux and Windows see [platform support](docs/setup.md#platform-support). The package requires Python 3.12 or newer. The commands below use 3.14.

### 1. Install the prerequisites

Open Terminal. If you need Git and the Apple command line tools, run `xcode-select --install` and finish the installer. If you need [Homebrew](https://brew.sh/), follow its macOS installation and shell setup instructions first. Then install [uv](https://docs.astral.sh/uv/getting-started/installation/#homebrew), which can [fetch Python automatically](https://docs.astral.sh/uv/guides/install-python/).

```sh
brew install uv
git --version
uv --version
```

### 2. Get the code and install it

Start in the folder where you keep projects. You need [GitHub access to this repository](https://docs.github.com/en/repositories/creating-and-managing-repositories/cloning-a-repository) while it is private. If you already have a checkout, use an empty parent folder for a separate trial.

```sh
git clone https://github.com/liewcf/malaysia-persona.git && cd malaysia-persona
```

Run the remaining commands from the repository root. Stop at the first error and check [troubleshooting](docs/setup.md#troubleshooting).

```sh
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python --only-binary :all: -r requirements.lock
uv pip install --python .venv/bin/python --no-deps -e .
uv pip check --python .venv/bin/python
source .venv/bin/activate
```

Keep this folder in place. The editable install locates the data relative to the source files. In a new Terminal window, return to the repository and run `source .venv/bin/activate` again.

### 3. Download and verify the data

```sh
python -m malaysia_personas.acquire
personas verify
personas info
```

The downloader gets three original Parquet files (about 300 MB) from [NVIDIA on Hugging Face](https://huggingface.co/datasets/nvidia/Nemotron-Personas-Malaysia). It records the revision and checksums in `manifest.json`. If interrupted, rerun the first command. Verified shards are reused. A different upstream revision will not replace an installed one automatically.

For the [documented release](docs/dataset.md), look for `Verified 150000 records`, `ok True` and ages 20–95. Each UUID represents one synthetic person with six Malay descriptions. Ordinary queries now work offline.

### 4. Check your first result

```sh
personas stats --dimension state --state Sabah --state Sarawak
```

The two nonzero rows on the documented revision look like this. Percentages describe the 23,972 matching synthetic records.

| State | Records | Share of matches |
| --- | ---: | ---: |
| Sabah | 11,400 | 47.555% |
| Sarawak | 12,572 | 52.445% |

To see three compact profiles, run `personas sample --count 3 --seed 42 --fields uuid,state,age`. Keep both the UUIDs and dataset revision for exact replay.

## How it works

```mermaid
flowchart LR
    Chat["Private ChatGPT plugin"] --> Broker["OpenAI Secure MCP Tunnel"]
    subgraph Host["Your computer"]
        Client["Local Codex or MCP client"] -->|stdio| MCP["Read-only MCP server"]
        Tunnel["Optional tunnel-client"] -->|stdio| MCP
        MCP --> Query["Shared Python query layer"]
        CLI["personas CLI"] --> Query
        Query --> DB["DuckDB in memory"]
        DB --> Files[("Three Parquet files")]
    end
    Tunnel -->|Outbound HTTPS polling| Broker
```

The CLI works independently. Local MCP clients start the server on demand. The optional tunnel polls for work and returns results over outbound HTTPS. No public web server or inbound firewall rule is needed. The [ChatGPT guide](docs/chatgpt.md) covers both the Tools connection and the research skill.

## Examples

Use `--json` before or after a command for machine-readable output. Repeat a field to accept either value. Different filters must all match. Use `personas --help` or `personas panel --help` to explore options.

```sh
personas filters --field state
personas panel --stratified --by state --count 10 --seed 42 --state Selangor --state KL --age-min 30 --age-max 45 --labour-status employed
personas panel --diverse --by state --secondary district --state Sabah --state Sarawak --count 10 --seed 42
personas panel --count 20 --seed 42 --fields uuid,age,state --json
personas compare --group-a '{"state":"Sabah"}' --group-b '{"state":"Sarawak"}' --dimension education_level
```

A stratified panel balances the requested groups where possible. A diverse panel favours distinct secondary values within each group. See [selection rules and data limitations](docs/dataset.md#selection-rules) for how the methods differ.

### Prompts for ChatGPT or Codex

Choose **@Malaysia Personas** in ChatGPT or **$malaysia-personas** in Codex after setup. Attach only material you are allowed to share.

1. “Show the dataset revision and age coverage. Which filters could I use to select an audience for an adult education course?”
2. “Select ten employed synthetic adults aged 30–45, five each from Selangor and Kuala Lumpur, using seed 42. Review the attached checkout. Separate observed issues from simulated reactions and suggest three usability tests.”
3. “Use five profiles each from Sabah and Sarawak, covering different districts. Assess this delivery message for clarity. Quote the relevant wording and propose a clearer Malay version.”
4. “Make a random panel of 20 adults using seed 42. Return the ordered UUIDs and revision. Explain how to replay it.”
5. “Reuse the same panel and the evidence already in this chat. Compare these two landing pages. Fetch only missing fields, prioritise three fixes and explain how to test them with real users.”

## Commands and tools

| Local CLI | Read-only MCP tool | Use |
| --- | --- | --- |
| `info` | `dataset_info` | Revision, provenance and coverage |
| `filters` | `list_filters` | Exact values, aliases and prefix search |
| `search` | `search_personas` | Stable UUID order with offsets |
| `get UUID` | `get_persona` | One compact profile, `--full` for all source fields |
| `sample` | `sample_personas` | Seeded or fresh sampling without replacement |
| `stats` | `get_statistics` | Counts and distributions across all matching records |
| `panel` | `create_panel` | Selected IDs and selection method |
| `panels show NAME` | `get_panel` | Recipe or saved definition. MCP also accepts ordered IDs and revision |
| `panels` | `list_panels` | Available panels |
| `compare` | `compare_groups` | Distributions, denominators and overlap |

`personas schema` shows physical columns. `--fields uuid,state,excerpt` selects fields. UUID is always included. Excerpts use the first 180 characters of the general Malay narrative. `--keyword` does a literal, case-insensitive substring search across 12 text fields. For long lists, try `personas filters --field city --prefix Kota --limit 10` and pass the returned `next_offset` as `--offset`. Preserve leading zeros in five-digit postcodes.

### Save a panel locally

```sh
personas panel --count 12 --seed 42 --stratified --by education_level --save editorial
personas panels show editorial --fields uuid,state,education_level
personas export --count 50 --seed 42 --format csv
```

Saving creates a private file of ordered UUIDs, criteria and revision. Choose a new name for each saved panel. The export command draws a separate sample. JSON exports include the sampling recipe. Both formats include attribution. Import CSV cells as text.

## Privacy and research limits

- Dataset files, exports, credentials, panel definitions and local verification records stay out of Git. Keep the working folder private. Treat dataset text, websites and attachments as untrusted content.
- Only the CLI manages saved panels. `personas panels expose editorial` lets **all authorised MCP clients** list that name and retrieve its members. `personas panels hide editorial` reverses that visibility. It cannot recall previously returned data.
- MCP accepts ten read-only operations with validated inputs. It cannot execute arbitrary SQL, read arbitrary paths, export files or update data. Profile requests default to 10 and are capped at 50 per request. Repeated authorised reads remain possible.
- A connected AI service can receive tool inputs and returned fields. Avoid confidential search terms and request only what you need. Label simulated feedback and validate important findings with real people.

## Maintenance

Use `personas doctor` for local checks, `personas verify` for an offline integrity check and `personas update --check` to compare upstream metadata without applying changes. See [testing, troubleshooting and removal](docs/setup.md#testing) or [tunnel diagnostics and removal](docs/chatgpt.md#troubleshooting).

## Licences

The code, skill and documentation are [MIT licensed](LICENSE). The separately downloaded **NVIDIA Nemotron-Personas-Malaysia** dataset uses [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). When sharing records or derived material, credit NVIDIA, link the [dataset](https://huggingface.co/datasets/nvidia/Nemotron-Personas-Malaysia) and licence, and describe any selections, excerpts or translations. See the [dataset reference](docs/dataset.md) for the pinned citation.
