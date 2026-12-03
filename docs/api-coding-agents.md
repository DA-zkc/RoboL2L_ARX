# API coding agents

API mode runs an official coding agent, not a single chat completion:

| Profile provider | Harness | API protocol |
| --- | --- | --- |
| OpenAI | Official `codex exec` | Responses API |
| Claude | Official `claude -p` (Claude Code) | Anthropic Messages with tool use |

The existing **Codex plan** mode is unchanged: it uses the local ChatGPT login
and its previous generation-only configuration. API mode uses only the chosen
profile's API key, endpoint and model. It never falls back to the ChatGPT login,
a different provider, or the old chat transport.

## Coding loop and physical boundary

The CLI owns the model/tool iteration. Each request receives an isolated,
temporary coding workspace containing `input.md`, the frozen observation images,
`source.py`, and `notes.md`. Input includes the original task, CaP API contract,
references, history and feedback. `read_file` returns an explicit continuation
offset so long contexts can be read completely without silently cutting a line.

The six base MCP tools are `list_files`, `read_file`, `read_image`, `write_file`,
`validate_program`, and `submit_decision`. The agent can inspect the snapshot,
write/edit a complete program, see compilation/AST errors, repair it, and submit.
Validation uses the same CaP `_ProgramValidator` and Python compiler as the host.
Only the current successfully validated source can be submitted as a program.
New experiments started with either official API harness freeze `player_pre_v1`.
The host adds three record tools. Before editing a policy, submit PRE-A with the
known evidence, unknowns, approach, change and targeted failure mode. After
validating the final draft, submit PRE-B with 1–6 risks, predictions, checkpoints,
costs and follow-up actions. Risk IDs follow list order (R1, R2, …). Each source
edit invalidates PRE-B. Immediately before generation dispatch the host verifies
the session, version/program ID, archived records and SHA-256 of the actual source.

After execution, submit one POST verdict per risk with an existing evidence file
from that specific program. A same-scene repair closes the preceding program's
POST before its own PRE-A. Review can request the next attempt without generating
executable source. The stage checkpoint and draft are retained across explicit
same-request retries. Existing experiments keep their original record policy.

Plain final chat text is not an executable submission. A successful CLI terminal
event and valid tool submission are both required.

Compilation does **not** run the policy, simulate it, perform IK, or verify a
physical result. There is no arbitrary shell, network, host-file tool or Runtime
handle in the coding tool server. Codex's passive MCP discovery tools can only
address the isolated coding server. Claude's built-in tools are disabled.

The established CaP sequence stays intact: generate a whole program → host
validation → existing Runtime execution → original-result review. The agent
cannot capture a new scene or make motion calls during its coding loop. Reviews
never dispatch submitted source. Measured-motion accounting, same-scene repair,
explicit model retries, reset authorization and stop/fault checks remain owned
by the experiment controller.

Pause/cancel stops the CLI process group, including MCP children, before
discarding its result. The request has the existing finite model timeout.
HTTP failures are not automatically retried; the operator uses the original
request retry flow. The request archive records the harness, tool names,
success/failure, draft hashes and terminal status. Raw CLI stderr/stdout, API
keys and CLI configuration files are not copied into experiment archives.
Codex's nonfatal fallback-model-metadata notice is recorded as
`model_metadata_fallback`; it is not physical or model-capability validation.

## Installation and configuration

Verified CLI versions: Codex `0.171.0`, Claude Code `2.1.335`.
Node.js 22+ is required by this Claude Code package. Install official packages
in the project-local tooling directories, or use an existing installation:

```sh
npm install --prefix .franka-player/tools/codex --save-exact @openai/codex@0.171.0
npm install --prefix .franka-player/tools/claude-code --save-exact @anthropic-ai/claude-code@2.1.335
```

The Claude Code package needs its native optional dependency and postinstall
step. `--ignore-scripts` alone leaves a placeholder, not a usable CLI. Use
`ROBOL2L_CODEX_BIN` / `ROBOL2L_CLAUDE_BIN` to select a different executable.
Otherwise the project-local installation is preferred, then `PATH`.

Use the existing saved API profile. OpenAI's base URL must support `/responses`,
including the tool protocol required by the selected model/CLI. A proxy that
only supports Chat Completions is insufficient. Claude Code appends
`/v1/messages`; the adapter strips a trailing `/v1` from the saved base URL so
existing profiles do not produce `/v1/v1/messages`. Keys remain in the existing
credential store/environment and are passed only to the child process through
its environment. CLI home/config directories are temporary and do not inherit
user hooks, plugins, MCP servers, or subscription credentials.

**Test active API agent** uses the same official harness with a small synthetic
task: read the input, write `result = 2 + 2`, compile/validate it, and submit it.
It does not run that code or send robot data. It can involve several paid model
calls. It only passes if actual tool receipts demonstrate the required loop.
CLI presence alone is not a successful API test. Old running backends display
the explicit pending-reload notice and retain their original API test behavior.

## Verification

`tests/test_official_coding_agent.py` covers isolation, current-source validation,
terminal/submission gates, cancellation, secret redaction and model routing.
`tests/test_official_agent_cli.py` exercises the real official CLIs and actual
MCP server with **loopback API fixtures**, including invalid-code repair and
HTTP failure without retry. These fixtures prove integration, not model quality
or compatibility with a particular remote proxy:

```sh
ROBOL2L_TEST_OFFICIAL_CLI=1 .venv/bin/python -m unittest discover -s tests -p test_official_agent_cli.py -v
```

Loading this change requires an ordinary console reload after the active
experiment has ended. Do not stop an active/paused experiment to deploy it and
do not restart the hardware owner for this feature.

Official references: [Codex MCP configuration](https://learn.chatgpt.com/docs/extend/mcp),
[Codex provider configuration](https://learn.chatgpt.com/docs/config-file/config-advanced),
and [Claude Code CLI reference](https://code.claude.com/docs/en/cli-reference).
