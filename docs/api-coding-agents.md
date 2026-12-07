# API coding agents

API mode runs an official coding agent, not a single chat completion:

| Profile provider | Harness | API protocol |
| --- | --- | --- |
| OpenAI | Official `codex exec` | Responses API |
| Claude | Official `claude -p` (Claude Code) | Anthropic Messages with tool use |

**Codex plan** uses the same official coding-agent loop and offline MCP tools,
authenticated with the existing local ChatGPT login and Codex subscription usage.
It ignores user CLI configuration and does not inherit API keys or provider overrides.
Credentials remain managed by the official CLI; no credential copy is created.
New experiments use the same Player protocol, cancellation and submission checks. API mode uses only the chosen
profile's API key, endpoint and model. It never falls back to the ChatGPT login,
a different provider, or the old chat transport.

## Coding loop and physical boundary

The CLI owns the model/tool iteration. Each request receives an isolated,
temporary coding workspace containing `input.md`, the frozen observation images,
`source.py`, and `notes.md`. Input includes the original task, CaP API contract,
references, history and feedback. `read_file` returns an explicit continuation
offset so long contexts can be read completely without silently cutting a line.
Both providers receive the complete frozen text and labeled JPEG images in the
first request: Codex uses stdin plus native `--image` attachments; Claude Code
uses a stream-json user message. They can revisit files with the same MCP tools.
No task, reference, source or receipt is removed by this delivery change.

The six base MCP tools are `list_files`, `read_file`, `read_image`, `write_file`,
`validate_program`, and `submit_decision`. The agent can inspect the snapshot,
write/edit a complete program, see compilation/AST errors, repair it, and submit.
Validation uses the same CaP `_ProgramValidator` and Python compiler as the host.
Only the current successfully validated source can be submitted as a program.
New official CLI experiments use `player_prompt_v2`. During generation Codex
uses the supplied frozen text/images, then writes `source.py` and calls
`submit_decision` once with PRE-A analysis and PRE-B predictions. The tool reads
the current file, checks the CaP AST, compiles it and saves the decision with that
source. The tool audit records its SHA-256. During review, POST accompanies the
final decision and no source is dispatched. A failed validation can be corrected.

For `player_prompt_v2` reviews, Codex receives the full prepared review text in
its first prompt and the frozen images through native `--image` attachments.
Claude receives the text and images in its first native multimodal message.
Review exposes only `submit_decision`, with a required nonempty POST. There is
no file-reading round trip or code editing during review. The host replaces
code-authoring instructions and removes API function/type schemas; task criteria,
operator context, references, existing bounded history, source, measurement
receipts, uncertainty and image content are preserved. This does not make model
judgments independent physical verification. Legacy ordered Player reviews retain
their original protocol.
Each formal CLI invocation has a default budget of 900 seconds; the quick API
test retains its independent 30-second budget. Existing `player_pre_v1`
experiments retain their ordered records and retry checkpoints. After PRE-A
and the draft write, these experiments pass structured `risks` in the final
`submit_decision` call. That call checks the source and each risk, binds PRE-B to
the source hash and writes the submission. An edit invalidates the submission.
New Player generation workspaces expose a single final submission path.
Workspaces created by earlier controller versions keep their original tools.

Plain final chat text is not an executable submission. A successful CLI terminal
event and valid tool submission are both required.
After a successful `submit_decision`, the MCP server asks Claude Code to end the
turn locally and honor stop hooks. Claude Code can then emit its terminal result
without another model request. A rejected submission leaves the turn open for repair.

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
The host does not automatically retry transport failures; the operator uses the
original request retry flow. API profiles disable CLI request/stream retries;
the built-in ChatGPT provider may use its own bounded connection retries, which
are now observable when emitted by the CLI. The request archive records the harness, tool names,
success/failure, draft hashes and terminal status. Raw CLI stderr/stdout, API
keys and CLI configuration files are not copied into experiment archives.
The archive records CLI exit code and host deadline markers for both providers,
plus input mode and safe completion event classifications/order. Claude also
records event counts. Codex intermediate error events remain in the audit but do
not reject a later successful `turn.completed`. An explicit `turn.failed`, an
error after completion, missing completion, unexpected tool, nonzero exit,
cancellation, or missing/invalid submission still rejects the request. Raw error
text is never archived. HTTP status is retained when identifiable.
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

For the ARX bundled Codex CLI in ChatGPT subscription mode, the optional
`.franka-player/panel/openai-proxy-port` file holds a decimal port on
`127.0.0.1`. The workstation launcher for this CLI reads the file on each
subscription request and passes the HTTPS proxy to that child process.
With no file, the CLI keeps its inherited environment. API profiles keep their
own connection settings. An explicit `ROBOL2L_CODEX_BIN` selects the executable
provided by the operator. No credentials belong in the port file.

Use the existing saved API profile. OpenAI's base URL must support `/responses`,
including the tool protocol required by the selected model/CLI. A proxy that
only supports Chat Completions is insufficient. Claude Code appends
`/v1/messages`; the adapter strips a trailing `/v1` from the saved base URL so
existing profiles do not produce `/v1/v1/messages`. Keys remain in the existing
credential store/environment and are passed only to the child process through
its environment. CLI home/config directories are temporary and do not inherit
user hooks, plugins, MCP servers, or subscription credentials.

**Quick API test** invokes the selected official CLI with the saved endpoint,
key and model, asking only for a brief reply. A nonempty reply and a successful
CLI terminal event pass; no exact reply wording, file writes, validation or
decision submission are required. The test uses an empty temporary workspace,
no coding MCP server, low reasoning effort and an independent 30-second process
budget (plus brief process cleanup). It does not send robot data. There is no
automatic HTTP retry or chat-interface fallback. Production coding requests
retain their complete tool loop and normal timeout. The UI displays elapsed time.
Old backends explicitly show that the quick test needs a reload. The full coding
loop remains available to offline integration fixtures as `probe_coding_loop()`.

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

## Explicit retry budget

A failed model request retried by the operator has a 300-second per-call budget,
including the official CLI tool loop. This applies to original-input generation
and review retries and the legacy review-retry entry. Ordinary generation/review
keep their configured budgets; the API smoke test remains 30 seconds. The scoped
budget is archived as `timeout_s` and restored before any later ordinary call.
Provider errors may still arrive before the local deadline; this limit does not
mask those errors or automatically retry a failed request.

## Live progress and waiting

The runner incrementally reads CLI stdout/stderr and MCP audit records while the
process is alive. It uses independent positional reads of private regular files,
so it neither consumes the child's stream nor blocks it on an undrained pipe.
Only allowlisted event types, tool identities, numeric usage, timing and safe
diagnostic codes are retained. Model reasoning, code arguments, raw provider
errors and credentials are excluded. Timelines are bounded to 256 events.

`experiment/state` exposes `model_progress_supported` and the current request's
`model_progress`, bound to the experiment and request IDs. Small atomic snapshots
are stored under `model-progress/<request-id>.json`; final telemetry is attached
to `agent.progress` in the original request archive. Restarted or unrelated
requests never reuse old progress. The UI shows elapsed time, the actual deadline,
time since observed activity, latest tool, and emitted connection retries.
After 30 seconds without new activity it reports an unknown wait, not proof of
healthy reasoning or a deadlock. A successful submit is shown as waiting for
CLI completion and final validation. Silence alone does not cancel or retry.

Codex also exports transport **counters** to a token-protected, loopback-only
OTLP collector for this process. `exec --json` omits stream deltas, while these
official counters cover SSE and WebSocket frame kinds. Only fixed event names,
counts and local receipt times are retained; metric resource attributes and
payloads are discarded. The export interval is one second. An unchanged
cumulative export does not count as activity. The UI distinguishes an active
coding tool, a response already started by the model service, and CLI shutdown.
If the backend buffers a whole function call, there may still be no intermediate
frames: this is reported as waiting for subsequent model response data, not
asserted to be healthy reasoning. Queueing, generation and transport latency
inside the service cannot be separated by these counters.

Each Codex worker sets `analytics.enabled=false` and disables remote OTEL logs
and traces. It does not change the user's global CLI settings or model selection.
Codex 0.171.0 otherwise flushes its product-analytics queue during normal shutdown
(up to 25 seconds). The worker still waits for the real terminal event and exit
code and validates the submitted source; it never treats submission alone as
success or kills a successful process early. Local model-catalog refresh timeouts
are labeled separately from generation-request failures.

The 2026-12-04 same-input subscription check completed successfully in 183.7 s.
The observed CLI shutdown tail dropped from 16.738 s to below 0.1 s (50 ms polling).
An 82 s transport silence remained before the first full `write_file` call;
that WebSocket response emitted no function-argument deltas. Thus the shutdown
delay is repaired, but this is not evidence that remote generation is faster or
that the historical 90.661 s can be reconstructed frame by frame. A local
analytics-delay A/B independently reproduced 8.985 s versus 0.001 s shutdown tails.

`read_file` accepts omitted/null optional range arguments as documented defaults;
invalid ranges and paths still fail, with fixed error codes and bounded numeric
range parameters in the audit. Codex completion validation scans beyond large
tool results rather than losing the terminal event at a 16 MB prefix limit.
The selected model/reasoning setting and ordinary/explicit-retry budgets remain
unchanged. These changes remove input-fetch round trips and expose waits; they
do not guarantee a maximum remote inference latency below the request deadline.
