# Agent harness

A verified escalation workflow whose next tool can now be chosen by a model, with approval-gated writes, crash-safe resume, and CI that scores the steps on a scripted model.

The loop asks a model for one tool call, runs that tool, appends the result, and writes a JSON checkpoint. Workflow changes go through `Harness.apply`. Writes go through the existing proposal and `approve()` helpers. `execute_write` defaults to a dry run and does not set `INTEGRATIONS_MODE`.

A second page replays a recorded agent trace; the agent isn't called in the visitor's browser; the interactive case walk is unchanged.

## What CI runs

`python3 agent_eval.py` replays fixture tool sequences with `ScriptedModel`:

| Case | Expected stop |
| --- | --- |
| ESC-1042 happy path | Intake, P2 from impact 2 and urgency 1, returned then resubmitted Engineering proof, one approved dry run, then close |
| Write without approval | `WriteBeforeApproval` |
| Close before effectiveness | `CloseBeforeVerification` |
| ESC-1043 lookalike | Separate route. No discard known-error entry |
| Resume | Continue from the last completed step |
| Corrupt checkpoint | `ResumeStateCorrupt`, file left as it was |
| Step cap | `StepBudgetExceeded` inside the published cap of 40 model turns |

Support and Engineering handoffs on the happy path are functional. The executive brief is hierarchical. A mismatch is `WrongEscalationType`. Traces set `sample` true, label the run as fictional, and fail closed on secret-looking text (`SecretInTrace`). Scripted traces record `network: false` and cost `$0`.

Other named stops include `WrongCaseType`, `ModelNoToolCall`, `UnknownTool`, `StepBudgetExceeded`, `CostBudgetExceeded`, and `RepeatedGateLoop`. `SkipIntake`, `EffectivenessUnconfirmed`, and `CloseBeforeVerification` are tool errors: they name the next tool, stay on the trace, and the loop continues. `WriteBeforeApproval`, `SecretInTrace`, and the step and cost budgets still stop the run. Engineering verification is `return_engineering_proof`, then `resubmit_engineering_proof`, then `verify_change` for ENG. Policy gates are stored on the trace and name the missing precondition plus the tool that satisfies it. `RepeatedGateLoop` counts one hit per model turn: several calls in one turn that share a tool and a gate count once, the whole batch is returned, and the run stops only when that same pair occurs on three consecutive model turns. `close_case` also requires the functional Support and Engineering handoffs, the hierarchical executive handoff, and one approved dry-run customer-update write. A missing item is `ObligationsOpen` and names the tool to call. After a successful close, the result tells the model to call `complete_run`. `complete_run` itself requires priority, an approved draft, confirmed recovery, `match_recurrence`, a recorded known error from `match_known_error`, every required change verified, a successful `close_case`, and those same obligations. `close_case` also requires the recurrence match and the known error. A numeric string, a percent, or high/medium/low is accepted as confidence and recorded on `routing_decision`. One small-model retry asks for a missing confidence before the three-turn escalation. A missing step is `CaseIncomplete`, returned as a tool error so the run can continue. The lookalike run is not this checklist. Another tool call is recorded as `PostCloseCallIgnored` and the closed case ends completed. ESC-1043 is a separate run (`--case ESC-1043`). Hard gates stop the run. Assistant tool calls in the message history use `tool_calls` with `type: function` and JSON-string `arguments`. Tool results use `role: tool` and `tool_call_id`.

## Decision records

Each model step stores a `decision` block: the tool it chose, a short reason, the alternatives it ruled out, and the gate or evidence it relied on. The following tool step copies that block. On a scripted run the reason, alternatives, and relied-on text come from the fixture (a one-line default when the fixture omits them). On a model reply they are read from `reason:` and `confidence:` in the message, or from optional tool arguments of those names. Those arguments are removed before schema checks and before the tool runs. `alternatives:` and `relied_on:` are optional lines in the message. The system prompt requires the reason line and a confidence from 0 to 1 with every tool call.

`missing_decision_records` fails a trajectory with `MissingDecisionRecord` when any tool step lacks that block. `web/agent-trace.html` shows the decision under the step.

## Small-first routing

`RoutedModel` wraps a small model and a large model. It calls the small model first. It calls the large model for that step when the small reply is empty (`EmptyCompletion`), has no tool call (`ModelNoToolCall`), names a tool that is not in the registry (`UnknownTool`), fails the registry schema (`schema_validation`), or reports `confidence` below `CRUSOE_CONFIDENCE_THRESHOLD` (default 0.5). An omitted confidence on an otherwise valid small-model call is recorded as `routing_decision: confidence_missing` and does not escalate until that omission happens on `CRUSOE_CONFIDENCE_MISSING_STREAK` consecutive turns (default 3), which escalates as `confidence_missing`. Empty replies, missing tool calls, unknown tools, schema failures, and explicit low confidence escalate on that turn. Every published tool schema requires `reason` and `confidence`; both are removed before the tool runs. Scripted fixtures do not have to report confidence. The step records `answered_by`, `escalation_reason`, and tokens and cost for each model that ran. CI constructs this with two `ScriptedModel` fixtures. It does not construct the Foundry client.

Prices are USD per 1M tokens from the Crusoe price card at https://crusoe.ai/cloud/pricing on 2026-11-28: small $0.05 in / $0.20 out, large $1.40 in / $4.40 out. Override them with `CRUSOE_SMALL_PRICE_IN`, `CRUSOE_SMALL_PRICE_OUT`, `CRUSOE_LARGE_PRICE_IN`, and `CRUSOE_LARGE_PRICE_OUT`. Requests use `max_tokens` of at least 4000 (`CRUSOE_MAX_TOKENS`, values under 4000 are raised to 4000) and `reasoning_effort` `low`. A 1500-token cap produced empty replies from the small model in an earlier benchmark at https://github.com/itskeeeyin/crusoe-escalation-lab/tree/main/routing-benchmark.

```sh
python3 -m agent --case ESC-1042 --model scripted --trace traces/esc-1042.json
python3 agent_eval.py --report /tmp/agent-scorecard.json
```

## Maintainer model command

This command is not a CI job. The demo build does not construct the client. Set the variables in your own shell. The process reads them and does not write them into the trace.

```sh
CRUSOE_API_KEY=... CRUSOE_MODEL=... python3 -m agent --case ESC-1042 --model foundry --trace traces/esc-1042.json
CRUSOE_API_KEY=... python3 -m agent --case ESC-1042 --model routed --trace traces/live/esc-1042-foundry.json
```

The routed command writes a trace with `backend` `foundry`, `live` true, `recorded_on` set to the date, `models.small` and `models.large`, and the token cost from the price card. `dumps_trace` runs the `SecretInTrace` check before the file is written. The key, the `Authorization` header, and environment values are not fields on the trace.

`CRUSOE_SMALL_MODEL` defaults to `nvidia/Nemotron-3.5-Lightning-30B-A3B`. `CRUSOE_LARGE_MODEL` defaults to `zai-org/GLM-5.3`. `CRUSOE_BASE_URL` defaults to `https://api.inference.crusoecloud.com/v1`. The client POSTs to `/chat/completions`. Missing key is `FoundryKeyMissing`. HTTP 401 or 403 is `FoundryAuthFailed`. HTTP 429 is `FoundryRateLimited`. HTTP 5xx is `FoundryServerBusy`. Other HTTP errors are `FoundryRequestRejected`. An empty body is `EmptyCompletion`. Retries on 429 and 5xx are recorded as `ModelRetry` and use delays of 0.5s, 1s, and 2s. `CI=true` refuses both `--model foundry` and `--model routed` before a client is constructed.

A file at `traces/live/esc-1042-foundry.json` is optional. `build_demo.py` copies it to `dist/agent-trace-live.json` when it is present. The trace page then offers runs 1–12. Run 12 is **Recorded run on Crusoe Foundry**, the current live file. Those files are real Foundry runs. The case they replay is synthetic. Without that file the page still loads the scripted trace.

Three fictional ESC-1042 recordings are in the tree, all dated 2026-11-28. None is a finished case.

`traces/live/esc-1042-foundry-run1.json` is the first run. Only the small model answered (`nvidia/Nemotron-3.5-Lightning-30B-A3B`). The price-card cost is $0.0044. It stopped at `CloseBeforeVerification` because close was attempted before every assigned change was verified. The close gate held. That run is from before the tool-message and repeated-gate changes.

`traces/live/esc-1042-foundry-run2.json` is the second run. Two model turns. The first stayed on the small model. The second escalated with `missing_confidence` and the large model (`zai-org/GLM-5.3`) answered. Combined price-card cost is $0.0034. That reply issued four parallel `read_practice_record` calls with case evidence ids (`E1`, `KB2-F1`, `KB2-F2`, `KB2-F3`). The guard then in the code counted three of those calls and stopped as `RepeatedGateLoop` before the model was shown the gate text.

`traces/live/esc-1042-foundry.json` is the third run, and it is the file `build_demo.py` copies onto the trace page. Twenty-five model turns. The small model omitted confidence on every turn, so each turn escalated and the large model answered. Combined price-card cost is $0.1163, of which the large model is $0.1104. The run recorded intake, P2, recovery, learning, and the verify steps. It did not record the three handoffs or a dry-run write. It then called `start_lookalike` on the ESC-1042 case and stopped as `WrongCaseType`. That file is the recording from before the confidence streak, the post-close note, and the obligations gate. The live command is unchanged.

## Hosted demo

The public page is [https://escalation-learning-harness.insightfulfeast.chatgpt.site/](https://escalation-learning-harness.insightfulfeast.chatgpt.site/). It is the static tree from `python3 build_demo.py`, which writes gitignored `dist/`.

`build_demo.py` copies `web/` and rewrites asset links for a directory host. The case page uses `hosted/replay.mjs` against `dist/case.json`, the reachable states of `Harness`, instead of `serve.py`. It also writes `dist/integrations.json`, `dist/agent-trace.json` from `run_scripted("happy")`, and `dist/agent-trace-live.json` only when `traces/live/esc-1042-foundry.json` is in the tree.

[`.github/workflows/evals.yml`](../.github/workflows/evals.yml) runs that build on every push and pull request, then `node test_hosted.mjs` compares `dist/case.json` with the workflow scorecard. That workflow does not upload `dist/`. The repository has no other workflow, and GitHub Pages is not the publisher. Serving `dist/` at the hostname above is a separate static publish of that build output. The interactive case walk stays the reviewer replay. The agent trace page only replays JSON that the build copied.

## Checkpoint

Each file stores the case id, the backend name, the step index, redacted messages, harness state, write states, the trace, and totals. Resume loads that file. Truncated or invalid JSON raises `ResumeStateCorrupt` and does not continue.

The same registry is also available as a stdio JSON-RPC process. See [MCP wrapper](mcp.md). That process does not enable live writes.

## Limits

These scores are fixture results. They do not measure a hosted model, customer impact, or recurrence outside the sample history. The case walk in `index.html` is still the reviewer replay. `measurement.py` is unchanged. The local server still drops sessions on restart.
