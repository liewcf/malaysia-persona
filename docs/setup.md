# Local installation and clients

Start with the [Terminal quick start](../README.md#quick-start). The CLI is complete on its own. Add only the client connections you want. To use ChatGPT from another device, see the [private ChatGPT guide](chatgpt.md).

## Prerequisites

On Apple Silicon, open a native Terminal window. Check that `uname -m` prints `arm64`. If Git is missing, run `xcode-select --install` and finish the installer. Install [Homebrew](https://brew.sh/) and follow its shell setup instructions if needed.

```sh
brew install uv
git --version
uv --version
```

The package requires Python 3.12 or newer. The installer uses [uv to obtain Python 3.14](https://docs.astral.sh/uv/guides/install-python/) for a new environment.

## Platform support

| Host | Local CLI and stdio MCP | Managed ChatGPT tunnel |
| --- | --- | --- |
| Apple Silicon Mac, native `arm64` | Tested with Python 3.14 and the pinned packages | macOS LaunchAgent with the [OpenAI Homebrew client](https://github.com/openai/tunnel-client#install-with-homebrew) |
| Intel Mac | Experimental source build below. The default binary-only install fails | Unsupported by this setup script |
| Linux x86-64 or ARM64 with glibc | Experimental. Python 3.14 dependencies resolved in a dry run, execution untested | No launchd integration |
| Native Windows | Unsupported. File locking and permissions use Unix APIs | Unsupported |

Only Apple Silicon was tested end to end locally. A successful dependency check does not establish that the program runs on another operating system. The managed tunnel requires `/opt/homebrew/bin/tunnel-client`, a logged-in macOS GUI user and an awake Mac. Any eligible ChatGPT device can be a client without installing the dataset.

## Manual installation

The commands below reproduce the automated setup on Apple Silicon. Keep the checkout in place. The editable install finds data relative to the source files.

### 1. Install the CLI

Start in the folder where you keep projects. If any command fails, stop and check [troubleshooting](#troubleshooting).

```sh
git clone https://github.com/liewcf/malaysia-persona.git && cd malaysia-persona
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python --only-binary :all: --require-hashes \
  -r requirements.lock -r requirements-build.lock
uv pip install --python .venv/bin/python --offline --no-build-isolation --no-deps -e .
uv pip check --python .venv/bin/python
source .venv/bin/activate
```

### 2. Download and verify the profiles

```sh
python -m malaysia_personas.acquire
personas verify
```

Look for `Verified 150000 records` and `ok` set to `True`. The downloader records the revision and checksums of three [NVIDIA Parquet files](https://huggingface.co/datasets/nvidia/Nemotron-Personas-Malaysia) in `manifest.json`. If interrupted, rerun the download. It reuses verified files and won’t automatically replace an installed revision.

Run `./personas info` to check the installed revision and age range. In a new terminal, use `./personas` from the checkout without activation.

### Intel Mac experiment

The pinned [cryptography 51.0.1 files](https://pypi.org/project/cryptography/51.0.1/#files) lack an Intel macOS wheel. If you have Apple Silicon and `uname -m` shows `x86_64`, first reopen Terminal without Rosetta. On a real Intel Mac, the source-build dependency check passed, but compilation and runtime remain untested.

For an expert trial, install the Xcode command line tools, Git, Homebrew and uv as in [prerequisites](#prerequisites). After cloning and creating `.venv`, replace **only** the binary-only install command with these [source build prerequisites](https://cryptography.io/en/51.0.1/installation/#building-cryptography-on-macos) and command.

```sh
brew install openssl@3 rust
OPENSSL_DIR="$(brew --prefix openssl@3)" uv pip install --python .venv/bin/python \
  --no-binary cryptography --require-hashes -r requirements.lock -r requirements-build.lock \
  --build-constraint requirements.lock --build-constraint requirements-build.lock
```

Continue with the editable install, verification and [local tests](#testing). The Python hashes cover the source archive and pinned Python build dependencies. You must trust the separate native compiler, Rust dependencies and OpenSSL installation.

### Linux experiment

Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) for Linux. Run the three quick-start commands in Bash and follow the [local tests](#testing). Skip the macOS prerequisites, LaunchAgent, benchmark and Mac-to-Mac bundle. No system-wide Python installation is required.

## Local Codex

Use this option on the same machine as the dataset. It requires neither an OpenAI tunnel nor SSH. If you need the [Codex CLI](https://developers.openai.com/codex/cli/), install it on macOS with `brew install --cask codex`, then launch `codex` and follow its sign-in prompts.

From the repository root, use **one** of the following setups. The installer includes the skill. Manual MCP configuration only registers the tools.

### Install the tools and skill

For the default `~/.codex` configuration, review [the installer](../scripts/install_local.py), then run the following. You can also use `./setup.sh --codex` as the third quick-start command. If you use a different `CODEX_HOME`, follow the manual instructions instead.

```sh
./setup.sh --codex
codex mcp get malaysia_personas
.venv/bin/python scripts/test_codex.py
```

The installer checks the dataset, links `personas` and `personas-mcp` under `~/.local/bin`, links the [research skill](../skills/malaysia-personas/SKILL.md) under `~/.agents/skills/malaysia-personas` and registers just the ten tools in `~/.codex/config.toml`. It backs up existing nonempty settings under `~/.local/state/malaysia-personas/` before editing them. A conflicting entry or link stops installation.

The test starts a temporary local Codex thread without model inference. Expect ten read-only tools, a record count, 20 matching ordered UUIDs and an enabled skill. In a fresh session, try this prompt.

> $malaysia-personas Use dataset_info once, then create_panel once with count 3, seed 42 and fields uuid and state. Report the dataset revision, number of distinct UUIDs and states. Do not use another data source.

### Manual MCP configuration

Run `pwd -P` in the checkout. Substitute the resulting absolute directory below and add the table once to your [Codex configuration](https://developers.openai.com/codex/mcp/). Back up the file first. For a different MCP client, select **stdio**, use the same absolute command and leave arguments empty.

```toml
[mcp_servers.malaysia_personas]
command = "/absolute/path/to/malaysia-persona/.venv/bin/personas-mcp"
startup_timeout_sec = 20
tool_timeout_sec = 25
```

The server exposes only the [ten documented research tools](../README.md#commands-and-tools). Start a fresh session and ask for `dataset_info`. The bundled `test_codex.py` also checks the skill, so it expects the full installation above. For a custom Codex home, you can separately link the [skill folder](../skills/malaysia-personas) into [your user skills directory](https://developers.openai.com/codex/skills/) if no entry with that name exists.

### Optional second Mac over SSH

Most people can use the private ChatGPT connection or install locally. This alternative is for two Macs with **existing**, authorised noninteractive SSH over Tailscale. It assumes the full Tailscale macOS app, MagicDNS, an Ed25519 SSH host key and the same absolute executable path on the server as when you make the bundle.

1. On the server, review [the bundle builder](../scripts/build_air.py) and run `.venv/bin/python scripts/build_air.py`. Transfer only the generated `.runtime/Malaysia-Personas-Air.zip` over a trusted private channel. It contains the host name, account, public host key, paths and skill. Keep it out of Git.
2. On the client Mac, install Codex CLI first. Verify the host key with the server owner, extract the ZIP, enter the extracted `Malaysia-Personas-Air` folder and run `/usr/bin/python3 install_air.py`. Never transfer a private key or disable host key checking.
3. The [client installer](../examples/install_air.py) checks the handshake, ten tools, revision and a seeded panel before adding the SSH command and skill. Start a new session and check `dataset_info`. A mismatched host key or existing configuration requires review.

## Updating dependencies

The [runtime lock](../requirements.lock) pins direct and transitive packages. The [build lock](../requirements-build.lock) supplies setuptools for the offline editable build and maturin for the Intel Mac experiment. Repeat setup preserves completed environments and checks installed runtime versions, executables and dataset integrity. Test updates in a fresh checkout.

Use a trusted PyPI connection and review changes before installing. Edit direct pins in `pyproject.toml` first. The following [uv compilation](https://docs.astral.sh/uv/pip/compile/) keeps compatible pins in the existing output. To update one transitive dependency, add `--upgrade-package NAME` to the first command. Adjust the explicit build pins below only after checking the build requirements.

```sh
uv pip compile pyproject.toml --python-version 3.12 --no-build --generate-hashes \
  --no-header --no-annotate -o requirements.lock
printf '%s\n' 'setuptools==84.2.1' 'maturin==1.17.3 ; sys_platform == "darwin" and platform_machine == "x86_64"' |
  uv pip compile - --universal --python-version 3.12 --no-build --generate-hashes \
    --no-header --no-annotate -o requirements-build.lock
git diff -- pyproject.toml requirements.lock requirements-build.lock
```

Keep all published hashes that uv emits for the selected versions so other platforms can use their wheels. Investigate any unexpected changes against the release files. Never bypass a mismatch. Repeat the [manual installation](#manual-installation) and tests. The [security workflow](../.github/workflows/security.yml) checks both locks for known PyPI advisories on pull requests, pushes to `main`, weekly and on manual dispatch. It does not change pins.

## Testing

After installing the CLI, run the security checks with synthetic fixtures and no dataset download.

```sh
.venv/bin/python -m unittest -v tests.test_security tests.test_service \
  tests.test_setup.SetupTests.test_hash_enforcement_and_existing_version_check
```

After acquisition, run the following from the root of a clean checkout. The assertions target the [documented revision](dataset.md). No account, live tunnel or private panel is needed.

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python scripts/acceptance.py
```

The suite exercises the CLI, duplicate detection, panel replay, every MCP tool and isolated service fixtures. The seven acceptance cases write `.runtime/acceptance.json` with synthetic records. Keep that file private. The optional local Codex check `.venv/bin/python scripts/test_codex.py --panel-500` creates a separate 500-person panel and excludes ten comparison IDs. It saves the result locally and may replace a prior test result of the same name. The `--reuse` integration check needs additional private replay fixtures. Standard tests cover the reuse logic without them.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Git reports “Repository not found” | Confirm the clone URL and that your GitHub account has access to the repository. Never embed credentials in a URL. |
| `uv` or `brew` is missing | Finish Homebrew's shell setup and reopen Terminal. Check `command -v brew` and `command -v uv`. |
| Setup reports an incompatible or incomplete `.venv` | Keep the existing environment intact. Check that it belongs to this checkout and uses the pinned dependencies. Use a fresh checkout for a separate trial. Setup only resumes package installation for an environment it created and marked as unfinished. |
| `personas` is missing or uses another installation | Run `./personas doctor` from the checkout. Use `source .venv/bin/activate` only if you want the shorter `personas` command. |
| A download stops | Check disk space and connectivity to Hugging Face, then rerun `./setup.sh`. Leave partial files in place. |
| Hash, revision or schema mismatch | Keep the existing data and manifest. Run `./personas verify` and `./personas update --check`. Compare the upstream revision and checksums before trying a separate clean checkout. |
| No tools in Codex | Check `codex mcp get malaysia_personas`, the absolute path and active config. Start a fresh session after installing. The stdio executable waits for protocol input when run by itself. |
| Tools appear twice | Choose one connection for the task. Inspect the local entry and installed hosted plugin before disabling anything. |
| A panel is unavailable | Verify the revision, full ordered IDs and name. A locally saved panel is private by default. Expose it only if all authorised clients should see it. |

## Uninstall or move

1. If enabled, [remove the dedicated ChatGPT integration](chatgpt.md#remove-the-private-integration) first. Its LaunchAgent depends on the checkout.
2. Back up the current Codex settings. Run `codex mcp get malaysia_personas` and verify the entry targets this installation. For the default user config, remove only that entry with `codex mcp remove malaysia_personas`. If you configured another client or project manually, remove only the entry you added there.
3. Inspect `~/.local/bin/personas`, `~/.local/bin/personas-mcp` and `~/.agents/skills/malaysia-personas` with `ls -l`. Unlink only symlinks pointing to this checkout. On a second Mac, review its copied skill and dedicated `~/.config/malaysia-personas/known_hosts` separately.
4. Close the client session and run `deactivate` if the virtual environment is active. Back up the checkout, original data, manifest, saved panels, exports and any private test evidence before moving or deleting anything. Moving an editable install requires recreating the virtual environment and updating its client paths. Leave shared Python, Homebrew and other services in place.
