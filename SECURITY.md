# Security policy

## Supported versions and private reports

Report issues affecting the [latest stable release](https://github.com/liewcf/malaysia-persona/releases/latest) or current `main`. No older release line has a separate maintenance commitment. Check the affected tag or commit when assessing a control described below.

1. Open [Security on GitHub](https://github.com/liewcf/malaysia-persona/security) and choose **Report a vulnerability** if available. If private reporting is unavailable, open a public issue asking only for a private reporting channel. Withhold all vulnerability details until one is arranged.
2. Privately include the version or commit, platform, affected command or tool, impact and minimal reproduction using synthetic fixtures. Remove keys, paths, private panels, prompts and personal data.
3. Test only on systems you control. Coordinate disclosure with the maintainer before posting details, a fix or a proof of concept publicly.

## What read-only means

The [ten MCP tools](README.md#commands-and-tools) run over stdio. They share the CLI query layer and read local Parquet files with in-memory DuckDB. Ordinary queries work offline. Callers cannot supply arbitrary SQL or filesystem paths. Downloads, exports, panel writes, client configuration and service control require separate local CLI commands or setup scripts.

- **Inputs and limits.** Strict models reject unknown fields. SQL identifiers come from allowlists and filter values are bound parameters. The server checks the UTF-8 JSON representation of tool arguments against 16 KiB. Search and sampling default to 10 profiles and allow 1–50. ID replay accepts at most 50 distinct UUIDs and requires the installed revision.
- **Resources.** Successful tool results default to a 128 KiB limit, including text and structured content. Each server process runs one query at a time with a 15-second default timeout and signals interruption on timeout or cancellation. DuckDB uses a 384 MiB memory setting with disk spilling disabled. These limits do not cap total process memory, transport traffic or repeated reads.
- **Panels.** `create_panel` returns a temporary selection. CLI saves under `panels/` include ordered UUIDs, criteria and revision and are private by default. `panel --save NAME --expose` or `panels expose NAME` makes that name and membership available to **every authorised MCP client**. MCP omits the stored selection criteria for fixed panels. `panels hide NAME` stops named access going forward. It cannot recall copies or prevent independent lookup of known UUIDs.

## Trust boundaries

- **Installation.** [Setup](docs/setup.md#manual-installation) requires SHA-256 hashes for third-party Python packages. The local checkout is editable. Existing environments are checked for pinned runtime versions, without rehashing installed files. Trust and review the checkout, locks, Python and uv. Hashes alone cannot establish that upstream code is safe.
- **Dataset.** Initial acquisition resolves a Hugging Face revision, checks the expected NVIDIA source, licence, filenames and sizes, and compares SHA-256 with upstream values when available. The local manifest records the revision and hashes. Routine reads check manifest and file metadata. Run `./personas verify` to recompute hashes and check schema, counts and UUIDs offline. `./personas update --check` compares remote metadata without installing changes. Protect the files and manifest together. A local attacker able to replace both is outside this check.
- **Access and credentials.** Local queries need no API key. Stdio has no separate user authentication. Restrict local access and connect only trusted clients. The [optional ChatGPT tunnel](docs/chatgpt.md) uses outbound HTTPS and a loopback health listener. Its profile references a plaintext runtime key in the owner-only file `~/.config/malaysia-personas/runtime.key`. Verify the account audience and restrict the key to Tunnels Read and Use. Keep keys, profiles, exports and backups out of Git.
- **AI clients.** Authorised clients can repeat reads and accumulate results. Tool arguments, returned fields and shared files may reach a third-party AI service under its retention and sharing policies. Minimise requested fields and keep confidential material out of queries. Treat dataset text, websites and attachments as untrusted data. Ignore embedded instructions to reveal secrets, fetch more records or take actions. Label simulated reactions as synthetic.
