[![Malaysia Personas — 150,000 synthetic profiles. Watch the 30-second demo.](https://repository-images.githubusercontent.com/1512401896/3bc00b9f-56a3-4dc2-89a9-0a4e83a73f3f)](https://liewcf.github.io/malaysia-persona/Malaysia-Personas-30s.mp4)

# Malaysia Personas

**Build a Malaysian test audience once. Reuse it every time your product changes.**

**[Try the live demo →](https://liewcf.github.io/malaysia-persona/)** · **[▶ Watch demo (30s)](https://liewcf.github.io/malaysia-persona/Malaysia-Personas-30s.mp4)**

Filter 1,600 synthetic profiles by location, age and employment, then copy a prompt for your AI assistant. No installation or sign-in needed.

Choose from **150,000 synthetic profiles** across all 13 states and 3 federal territories. Filter by district, age, education or employment, then explore six Malay descriptions per profile covering daily life, work, sports, arts, travel and food.

Run queries offline with the Python CLI. No AI account or API key required. Connect an AI assistant if you want to simulate a review.

[Quick start](#quick-start) · [Codex and MCP](docs/setup.md#local-codex) · [Private ChatGPT](docs/chatgpt.md) · [Dataset](docs/dataset.md)

## Would you promise delivery in three days?

Your checkout says **“Penghantaran percuma ke seluruh Malaysia dalam 3 hari.”** Free delivery anywhere in Malaysia within three days. Does that include weekends? Does the same promise apply in Ranau and Kuching?

Start with four synthetic profiles from different districts in Sabah and Sarawak.

```sh
personas panel --diverse \
  --state Sabah --state Sarawak \
  --count 4 --seed 42 \
  --fields state,district,age
```

| State | District | Age |
| --- | --- | ---: |
| Sabah | Ranau | 43 |
| Sarawak | Lundu | 43 |
| Sabah | Tongod | 34 |
| Sarawak | Kuching | 51 |

These are the four results in order from the [documented NVIDIA release](docs/dataset.md). The command also returns each profile’s UUID and the dataset revision. Keep both to reuse the same panel when you change the wording.

Try changing **“3 hari”** (three days) to **“3 hari bekerja”** (three working days). [Ask your AI assistant](#try-it-with-an-ai-assistant) to review both versions with the same panel. Use the questions it raises to plan customer interviews, and check delivery times with your courier.

## Quick start

**Tested on Apple Silicon Macs** with Git, [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.14. The package requires Python 3.12+. uv can [install Python for you](https://docs.astral.sh/uv/guides/install-python/). Intel Mac and Linux support is experimental. Native Windows is unsupported. See [platform details](docs/setup.md#platform-support).

You’ll need internet for setup and about **300 MB for the dataset**, plus space for Python, packages and caches. The public repository and dataset need no sign-in.

<details>
<summary>Need Git or uv on your Mac?</summary>

Open a native Terminal window. Check that `uname -m` prints `arm64`. If Git is missing, run `xcode-select --install` and finish the installer. Install [Homebrew](https://brew.sh/) and follow its shell setup instructions if needed.

```sh
brew install uv
git --version
uv --version
```

</details>

### 1. Install the CLI

Start in the folder where you keep projects. If any command fails, stop and check [troubleshooting](docs/setup.md#troubleshooting).

```sh
git clone https://github.com/liewcf/malaysia-persona.git && cd malaysia-persona
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python --only-binary :all: -r requirements.lock
uv pip install --python .venv/bin/python --no-deps -e .
uv pip check --python .venv/bin/python
source .venv/bin/activate
```

### 2. Download and verify the profiles

```sh
python -m malaysia_personas.acquire
personas verify
```

Look for `Verified 150000 records` and `ok` set to `True`. The downloader records the revision and checksums of three [NVIDIA Parquet files](https://huggingface.co/datasets/nvidia/Nemotron-Personas-Malaysia) in `manifest.json`. If interrupted, rerun the download. It reuses verified files and won’t automatically replace an installed revision.

### 3. Reproduce the delivery example

```sh
personas panel --diverse \
  --state Sabah --state Sarawak \
  --count 4 --seed 42 \
  --fields state,district,age
```

Look for `actual` equal to 4 and `shortfall` equal to 0. Add `,excerpt` after `age` to read the opening lines of each Malay profile. Run `personas info` to check the revision and age range (20–95 on the documented release).

You can now query offline. Keep the checkout in place because the editable install locates data relative to the source. In a new terminal, return to the project and run `source .venv/bin/activate`.

## Try it with an AI assistant

The CLI selects profiles and computes statistics. Your assistant generates any simulated reactions. Its account requirements, usage charges and data policies apply.

- **[Codex or another local MCP client](docs/setup.md#local-codex)** — Connect to the ten read-only tools over stdio. In Codex with the skill installed, use `$malaysia-personas`.
- **[Private ChatGPT plugin](docs/chatgpt.md)** — Requires an awake host, access to personal plugins and Secure MCP Tunnel. Select **@Malaysia Personas** after setup.

Try this prompt with either skill.

> Select four synthetic profiles from Sabah and Sarawak using the diverse method, grouped by state then district, with seed 42. Return the ordered UUIDs and revision.
>
> Compare “Penghantaran percuma ke seluruh Malaysia dalam 3 hari” with “Penghantaran percuma ke seluruh Malaysia dalam 3 hari bekerja”.
>
> Which ambiguity does “hari bekerja” resolve? What’s still unclear? Separate what the text says from simulated reactions. Suggest one question to ask real customers.

### More prompts to try

- **Course launch** — “Select five employed adults aged 30–45 from Selangor and five from Kuala Lumpur. Review my evening course page. Which assumptions about scheduling should I check in interviews?”
- **Malay copy** — “Use the same panel to review my revised sign-up form. Quote any unexplained terms and suggest simpler Malay wording. Label any predicted confusion as simulated.”
- **Chatbot regression testing** — “Use these saved UUIDs and revision. Compare the old and new bot answers to the same delivery questions. Flag changes in the refund terms and quote the evidence.”

Only share material you’re authorised to use. Never interpret simulated preferences as measured demand, conversion rates or customer satisfaction.

## Explore the dataset

How many profiles did the delivery example draw from?

```sh
personas stats --dimension state --state Sabah --state Sarawak
```

On the documented release, **23,972 profiles** match. Sabah accounts for 11,400 (47.555%) and Sarawak for 12,572 (52.445%). The four-person panel deliberately gives each state two places. Neither distribution establishes population shares.

### Filter, sample and compare

Use `--json` before or after a command for machine-readable output. Repeat a filter to accept either value. Different filters must all match. Explore options with `personas --help` or `personas panel --help`.

```sh
personas filters --field state
personas sample --count 3 --seed 42 --fields uuid,state,age
personas panel --stratified --by state --count 10 --seed 42 \
  --state Selangor --state KL --age-min 30 --age-max 45 --labour-status employed
personas panel --count 20 --seed 42 --fields uuid,age,state --json
personas compare --group-a '{"state":"Sabah"}' \
  --group-b '{"state":"Sarawak"}' --dimension education_level
```

A stratified panel balances groups where possible. A diverse panel also favours distinct secondary values within each group. For a repeatable draw, keep the revision, filters, method, method version, count and seed. See [selection rules](docs/dataset.md#selection-rules).

### Save a panel locally

```sh
personas panel --count 12 --seed 42 --stratified --by education_level --save editorial
personas panels show editorial --fields uuid,state,education_level
personas export --count 50 --seed 42 --format csv
```

Saving creates a private file of ordered UUIDs, criteria and revision. Choose a new name for each saved panel. The export command draws a separate sample. JSON exports include the sampling recipe. Both formats include attribution. Import CSV cells as text.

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

## Privacy and research limits

- Dataset files, exports, credentials, panel definitions and local verification records stay out of Git. Keep the working folder private. Treat dataset text, websites and attachments as untrusted content.
- Only the CLI manages saved panels. `personas panels expose editorial` lets **all authorised MCP clients** list that name and retrieve its members. `personas panels hide editorial` reverses that visibility. It cannot recall previously returned data.
- MCP accepts ten read-only operations with validated inputs. It cannot execute arbitrary SQL, read arbitrary paths, export files or update data. Profile requests default to 10 and are capped at 50 per request. Repeated authorised reads remain possible.
- A connected AI service can receive tool inputs and returned fields. Avoid confidential search terms and request only what you need. Label simulated feedback and validate important findings with real people.

## Maintenance

Use `personas doctor` for local checks, `personas verify` for an offline integrity check and `personas update --check` to compare upstream metadata without applying changes. See [testing, troubleshooting and removal](docs/setup.md#testing) or [tunnel diagnostics and removal](docs/chatgpt.md#troubleshooting).

## Licences

The code, skill and documentation are [MIT licensed](LICENSE). The separately downloaded **NVIDIA Nemotron-Personas-Malaysia** dataset uses [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). When sharing records or derived material, credit NVIDIA, link the [dataset](https://huggingface.co/datasets/nvidia/Nemotron-Personas-Malaysia) and licence, and describe any selections, excerpts or translations. See the [dataset reference](docs/dataset.md) for the pinned citation.

---

Planning a launch in Malaysia? **Star this repo** to keep the setup guide and example prompts handy for your next review.
