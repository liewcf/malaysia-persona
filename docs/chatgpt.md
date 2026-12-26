# Private ChatGPT setup

Run the [local quick start](../README.md#quick-start) first. Use the same Apple Silicon Mac and checkout for the commands below. Run `source .venv/bin/activate` when you open a new Terminal. The CLI and [local Codex](setup.md#local-codex) work independently of this guide.

There are **two pieces** in ChatGPT.

| Name | What it does | How to check it |
| --- | --- | --- |
| **Malaysia Personas Tools** | Connects your account to the ten read-only MCP tools on your Mac | Ask it to call `dataset_info` |
| **Malaysia Personas** | Combines that connection with the research skill, including panel reuse | Select this plugin for actual reviews and run the two-call check below |

Use your own personal account throughout. Creating a private plugin in a shared workspace can still place it under workspace control. If you cannot confirm personal scope or lack access to custom MCP servers, stop before enabling remote access. You can still use the local tools.

## 1. Check the Mac first

Install the [official OpenAI tunnel client](https://github.com/openai/tunnel-client#install-with-homebrew) if missing. If it is already installed for another integration, check its version and path without upgrading or restarting it.

```sh
brew install openai/tools/tunnel-client
```

```sh
command -v tunnel-client
tunnel-client --version
personas doctor
.venv/bin/python scripts/setup_tunnel.py
.venv/bin/python scripts/test_tunnel.py
```

The managed service uses `/opt/homebrew/bin/tunnel-client`. The preflight checks the dataset, a dummy profile and a temporary LaunchAgent file. The proxy test starts and closes its own loopback processes. Expect two healthy cycles with ten read-only tools and matching ordered IDs. Neither check needs your runtime key or registers a live service.

The real client initiates outbound HTTPS to `api.openai.com` and runs the local stdio server. Do not open ports, configure port forwarding or start a public HTTP server. The private health listener uses an automatically selected loopback port.

## 2. Create a dedicated tunnel and key

The [Secure MCP Tunnel guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) distinguishes Platform permissions from ChatGPT permissions. You need **Tunnels Read + Manage** to administer the tunnel. The operator selecting it and the runtime key need **Tunnels Read + Use**.

1. In [Platform tunnel settings](https://platform.openai.com/settings/organization/tunnels), choose your personal organisation. Check for an existing **Malaysia Personas** tunnel before creating one. The setup script verifies this exact name, allowing hyphens in place of spaces.
2. For the description, use “Private read-only access to synthetic Malaysian audience research on my Mac.” Associate only your personal organisation and intended personal ChatGPT workspace where applicable. Check the audience and who can use the tunnel. Leave unrelated tunnels alone.
3. Keep the dedicated tunnel ID available locally. In [API keys](https://platform.openai.com/settings/organization/api-keys) create a separate key named **Malaysia Personas Runtime** in the appropriate project. Choose **Restricted**. Select both **Read** and **Use** under **Tunnels** and leave all other permissions off. Choose an expiry you can manage and plan replacement before it expires.
4. Confirm the restrictions in the dashboard. The script can check the tunnel identity and metadata, but cannot prove exclusive access or the absence of extra key permissions. Never put the key in a prompt, shell command, plugin archive, repository or screenshot.

## 3. Enable the Mac service

Run this in a private, interactive Terminal. Use the actual tunnel ID and enter the key **only** at the hidden prompt. Confirm the scope question only after verifying the previous step.

```sh
.venv/bin/python scripts/setup_tunnel.py --enable
personas service status --json
```

Look for `healthy`, `ready` and `polling` all true and zero failures. Tool discovery can still be empty. The dedicated `local.malaysia-personas.tunnel` LaunchAgent starts after GUI login. Keep the Mac awake, online and logged in. A reboot requires a login before this job runs. Do not run another copy of the tunnel client manually.

The private profile and runtime key live under `~/.config/malaysia-personas/`. Health information, bounded event logs and private packages live under `~/.local/state/malaysia-personas/`. Keep both directories private. The installer refuses to overwrite conflicting files.

## 4. Connect the tools

Follow [OpenAI's custom MCP instructions](https://developers.openai.com/api/docs/guides/custom-mcp-server) in ChatGPT on the web.

1. Open [Plugins](https://chatgpt.com/plugins) in your personal context, select **+**, then **Add custom MCP server**. Name it **Malaysia Personas Tools**.
2. Choose **Tunnel** under Connection and select only the dedicated tunnel. Use **No authentication** for the MCP server itself. The stdio server has no OAuth endpoint. The separate runtime key authenticates the tunnel client on the Mac. Never paste it into ChatGPT.
3. Read the risk notice. Proceed only if the target and scope are correct. Choose **Create as a plugin**, install and connect privately. Verify the [ten tool names](../README.md#commands-and-tools). Stop if unexpected tools appear.
4. Start a new chat, select **@Malaysia Personas Tools**, and ask “Call dataset_info once. Return only the record count and revision.” Compare both with `personas info` on the Mac.

Run `personas service status --json` again. After discovery, expect `mcp_initialized` and `toolset_matches` to be true and `tools_observed` to be 10. A green health check alone does not verify a ChatGPT call.

## 5. Attach the research skill

Keep the Tools connection installed. Create the **Malaysia Personas** research plugin **once** using either route. For an existing plugin, edit that same private plugin and preserve the app connection. Do not submit to a public directory or share with a workspace.

### Use the exact project package

Use this route if you can obtain the verified connected **app ID** and have Plugin Creator in Codex. Open the Tools connection's app details or ask Plugin Creator to identify its registered app. The [project packager](../scripts/package_plugin.py) expects the actual `asdk_app_…` app ID. A technical `plugin_asdk_app_…` connection reference, a plugin ID and a tunnel ID are different inputs. If only a connection reference is available, use the conversational route below. Do not guess an ID.

```sh
.venv/bin/python scripts/package_plugin.py
```

Enter the connected app ID when prompted. The command requires a healthy tunnel and a matching tool list. It writes a versioned ZIP outside the repository and refuses to overwrite it. Inspect the archive locally. It should contain just `plugin.json`, `.app.json` and the skill's `SKILL.md`, `agents/openai.yaml` and `scripts/panel_reuse.py`. The app binding is private. Do not upload your checkout or data directory.

In your personal Codex session, give Plugin Creator the printed path to that archive and this instruction.

> Create one private personal plugin called Malaysia Personas from the verified ZIP at [local archive path]. Preserve its existing Malaysia Personas Tools app mapping, research skill and bundled helper. Stop if the active scope is a workspace or a plugin already exists. Confirm personal ownership, private visibility and the connected app. Do not publish or share.

### Use the conversational editor

In a fresh personal ChatGPT conversation, select **@Plugin Creator** if available. Use the [plugin creation guide](https://learn.chatgpt.com/docs/build-plugins) and [registered MCP mapping guidance](https://developers.openai.com/plugins/build/plugins). Provide the [skill instructions](../skills/malaysia-personas/SKILL.md), [agent metadata](../skills/malaysia-personas/agents/openai.yaml) and [helper](../skills/malaysia-personas/scripts/panel_reuse.py) as reference files where supported.

> Create a private personal plugin named Malaysia Personas. Include my already connected Malaysia Personas Tools app and preserve the supplied skill and helper under skills/malaysia-personas/. Use only that app's ten read-only tools. Keep the existing app connection. If you cannot include the app or preserve the files, tell me what is missing. Do not create a second MCP server, publish or share.

Review the result against the source files. If the editor cannot attach the app or files, keep using the verified Tools connection until the exact package can be installed. In either route, confirm the research plugin lists **Malaysia Personas Tools** under Apps, then install and connect it privately.

## 6. Verify end to end

1. On the Mac, run `personas service status --json`. Note the process ID and the received and delivered counters.
2. In a **new** personal ChatGPT web chat, select **@Malaysia Personas** and run the following prompt.

   > Use only Malaysia Personas Tools. Call dataset_info once and create_panel once with count 3, seed 42 and fields ["uuid", "state"]. Return the source revision, record count and ordered IDs and states. Identify the data as synthetic. Report any missing tool instead of guessing.

3. On the Mac, compare both results using the commands below.

```sh
personas info
personas panel --count 3 --seed 42 --fields uuid,state --json
personas service status --json
```

4. Check that the revision, count, order and states match and that requests and responses advanced on the same process. Discovery and other sessions can add traffic. Use the conversation's tool history to count actual calls.
5. In the same chat, ask “Reuse those exact three profiles. Summarise the state counts from this conversation with zero new tool calls.” Check the answer against the previous turn and confirm there was no new research call.

Repeat the new-chat check on each device you intend to use. Web success alone cannot verify mobile or desktop. Hosted use on another device needs the plugin and an available Mac, with no direct SSH connection to the Mac.

### Optional Codex check of the hosted plugin

Only for a signed-in Codex account with the same installed private plugin. In a private editor create `.runtime/registration.json` locally with your plugin's actual `plugin_id`, connected `app_id` and installed `version` as three JSON strings. Keep the directory owner-only and the file readable only by you. Never include a runtime key. Skip this step if you lack the registration details.

```sh
.venv/bin/python scripts/test_codex.py --hosted
```

This check disables the local MCP entry for the test process, compares the installed skill with the checkout and checks tool calls through the tunnel. It expects an exact skill match. The regular web check needs no local registration file.

## Troubleshooting

| Symptom | Next check |
| --- | --- |
| Tunnel absent in ChatGPT | Check the intended personal organisation, ChatGPT association, custom MCP access and operator's Read + Use permissions. |
| No polling | Confirm network access, login, key expiry and tunnel identity. Inspect `personas service logs` locally. |
| Skill appears but tools are missing | Test **@Malaysia Personas Tools** alone. Refresh tool discovery, check the research plugin's Apps section and reconnect it. Start a new chat. |
| The packager refuses to run | Confirm all ten tools were discovered since the last launch. Verify the app ID and check for an existing ZIP of the same version. Preserve previous packages privately. |
| More calls than expected | Check the chat's tool history. For follow-ups, retain ordered IDs, revision and requested fields. Supply a private panel JSON only if evidence is missing. |

If a restart is genuinely needed, `personas service restart` targets only this verified job. It interrupts active requests on this tunnel. Never restart all clients or change other integrations to diagnose this one.

## Remove the private integration

1. Preserve any research material and private settings you need. Disconnect and remove only your **Malaysia Personas** plugin and **Malaysia Personas Tools** connection in the personal account.
2. Inspect `~/Library/LaunchAgents/local.malaysia-personas.tunnel.plist` locally and confirm its program belongs to this checkout. If it matches, unload only that job with `launchctl bootout "gui/$(id -u)/local.malaysia-personas.tunnel"`. Move the matching plist out of LaunchAgents into a private backup so it stays unloaded after login.
3. Confirm `personas service status --json` shows `loaded` false. Revoke the dedicated runtime key and remove the dedicated tunnel in Platform settings. Retire the revoked key file and protect any remaining private profile, archives or backups.
4. Keep the CLI and local Codex if you still use them, or follow the [local uninstall steps](setup.md#uninstall-or-move). Leave shared tunnel-client installations and unrelated jobs alone.
