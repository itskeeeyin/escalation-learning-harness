# Decisions

ADR-style notes for the agent loop. The case evidence and practice records are synthetic. The files under `traces/live/` are real Crusoe Foundry runs of that synthetic case. Dates are the recording day, 2026-11-28.

## Run table

Counts are taken from the committed trace files. `small` and `large` are model turns whose routing `answered_by` is that tier. Run 1 has no routing block; every turn is the small model.

| Run | File | Completed | failure_class | Cost USD | Turns | Small | Large |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `traces/live/esc-1042-foundry-run1.json` | no | CloseBeforeVerification | 0.004412 | 21 | 21 | 0 |
| 2 | `traces/live/esc-1042-foundry-run2.json` | no | RepeatedGateLoop | 0.003404 | 2 | 1 | 1 |
| 3 | `traces/live/esc-1042-foundry-run3.json` | no | WrongCaseType | 0.116349 | 25 | 0 | 25 |
| 4 | `traces/live/esc-1042-foundry-run4.json` | yes | none | 0.033094 | 9 | 4 | 5 |
| 5 | `traces/live/esc-1042-foundry-run5.json` | no | EffectivenessUnconfirmed | 0.069861 | 19 | 8 | 11 |
| 6 | `traces/live/esc-1042-foundry-run6.json` | yes | none | 0.129246 | 26 | 6 | 20 |
| 7 | `traces/live/esc-1042-foundry-run7.json` | no | SkipIntake | 0.000826 | 2 | 2 | 0 |
| 8 | `traces/live/esc-1042-foundry-run8.json` | no | RepeatedGateLoop | 0.019011 | 27 | 27 | 0 |
| 9 | `traces/live/esc-1042-foundry-run9.json` | no | StepBudgetExceeded | 0.105514 | 40 | 30 | 10 |
| 10 | `traces/live/esc-1042-foundry-run10.json` | no | StepBudgetExceeded | 0.092086 | 40 | 32 | 8 |
| 11 | `traces/live/esc-1042-foundry.json` | no | StepBudgetExceeded | 0.058189 | 40 | 37 | 3 |
| 12 | `traces/live/esc-1042-foundry.json` | yes | none | 0.076009 | 37 | 31 | 6 |

The current `traces/live/esc-1042-foundry.json` is run 12. Run 11 is `traces/live/esc-1042-foundry-run11.json`. Run 10 is `traces/live/esc-1042-foundry-run10.json`.

## PR 13 — obligations and confidence streak

- Date: 2026-11-28
- Context: Run 3 (`traces/live/esc-1042-foundry-run3.json`) escalated every turn because confidence was omitted (large-model cost 0.11041 of 0.116349) and then called `start_lookalike` on the closed ESC-1042 case.
- Decision: Publish `reason` and `confidence` on every tool schema and strip them before execution. An omitted confidence is `confidence_missing` and escalates only after `CRUSOE_CONFIDENCE_MISSING_STREAK` consecutive turns (default 3). Empty replies, missing tool calls, unknown tools, schema failures, and explicit low confidence escalate immediately. `close_case` requires the three handoffs and one approved dry-run customer update (`ObligationsOpen`). A call after close is `PostCloseCallIgnored` and the closed case ends completed.
- Alternatives: Escalate on the first omitted confidence (that is what run 3 did). Treat a post-close call as `WrongCaseType` and stop.
- Consequences: Scripted fixtures still omit confidence. A live small model that never sends confidence still reaches the large model on the third turn. Close can be recovered by calling the named tool.
- Commit / PR: `dc0f088`, merged as PR 13 (`ae31c49`).

## PR 14 and PR 15 — Streamlit demo

- Date: 2026-11-28
- Context: The browser case walk and the static trace page were the only viewers. Recorded Foundry traces needed a second viewer that can load the committed files.
- Decision: Add a Streamlit replay of the synthetic ESC-1042 case and the recorded traces (PR 14, `b97f5f0`, merge `a0b98f7`). Point the trace smoke check at run 3 and link the hosted Streamlit app from the README (PR 15, merge `2c02a01`).
- Alternatives: Keep the static `dist/` page as the only viewer.
- Consequences: `test_streamlit_app` loads the committed live files and must stay green. The interactive case walk is unchanged.
- Commit / PR: PR 14 and PR 15.

## PR 16 — complete_run requires the full case path

- Date: 2026-11-28
- Context: Run 4 (`traces/live/esc-1042-foundry-run4.json`) completed after 9 turns. `complete_run` succeeded once the handoffs and an approved dry-run write existed, without priority, draft approval, recovery confirmation, change verification, or `close_case`.
- Decision: `complete_run` raises `CaseIncomplete`, a recoverable tool error, listing each missing step and the tool to call. The system prompt states the required order.
- Alternatives: Let `complete_run` mean "stop now" whenever the model calls it. Make `CaseIncomplete` a hard stop.
- Consequences: An early `complete_run` stays on the trace and the run continues. The lookalike run is not on this checklist.
- Commit / PR: `916a1f6`, merged as PR 16 (`dc7f9f9`).

## PR 17 — recoverable verification gates

- Date: 2026-11-28
- Context: Run 5 (`traces/live/esc-1042-foundry-run5.json`) hard-stopped as `EffectivenessUnconfirmed` when `verify_change` for ENG followed `return_engineering_proof` and skipped `resubmit_engineering_proof`.
- Decision: `EffectivenessUnconfirmed` and `CloseBeforeVerification` are tool errors. They name the next tool and the loop continues. `RepeatedGateLoop` still stops three repeats. `WriteBeforeApproval`, `SecretInTrace`, and the step and cost budgets stay hard stops. The prompt states return, then resubmit, then verify.
- Alternatives: Keep both classes as hard stops. Auto-call `resubmit_engineering_proof` inside `verify_change`.
- Consequences: A skipped resubmit is visible on the trace and the model can call the named tool. Three repeats still stop.
- Commit / PR: `51d9964`, merged as PR 17 (`31c2f2d`).

## PR 18 — known error and confidence forms

- Date: 2026-11-28
- Context: Run 6 (`traces/live/esc-1042-foundry-run6.json`) completed with `known_error` null. It skipped `match_recurrence` and `match_known_error`. 20 of 26 turns escalated as `escalate:confidence_missing`, and 22 of 26 tool steps used the fallback reason. The saved tool arguments are empty objects.
- Decision: `close_case` and `complete_run` require a recurrence match and a recorded known error. Confidence accepts a number, a numeric string, a percent, high/medium/low, and JSON in the message. Each non-canonical form is named on `routing_decision`. One small-model retry asks for a missing reason and confidence before the three-turn escalation. Retry cost is added to the small model.
- Alternatives: Escalate on the first omitted confidence. Infer the known error inside `close_case` without a tool call.
- Consequences: A skipped match is `CaseIncomplete` and names `match_recurrence` and `match_known_error`. `retry:confidence` stays the routing value when the retry returns a plain number.
- Commit / PR: `20aaf20` and `efb4e25` on PR 18.

## PR 18 — SkipIntake is recoverable

- Date: 2026-11-28
- Context: Run 7 (`traces/live/esc-1042-foundry-run7.json`) hard-stopped as `SkipIntake` after 2 turns. `confirm_priority` ran before `record_intake`.
- Decision: `SkipIntake` is a tool error. The message tells the model to call `record_intake` first. The loop continues. Three repeats still stop as `RepeatedGateLoop`. The scripted trajectory `recover_intake` records intake and then confirms priority.
- Alternatives: Keep `SkipIntake` as a hard stop. Call `record_intake` automatically before `confirm_priority`.
- Consequences: One skipped intake does not end the run. The failure class remains `SkipIntake` on that step.
- Commit / PR: `faf5999` on PR 18.

## PR 18 — write loop and stall handoff

- Date: 2026-11-28
- Context: Run 8 (`traces/live/esc-1042-foundry-run8.json`, recorded when that file was `traces/live/esc-1042-foundry.json` at `f724ceb`) called `propose_jira` 15 times, approved proposal 0, then called `approve_write` on that approved write until `RepeatedGateLoop`. It never called `execute_write`. Cost 0.019011, 27 turns, all answered by the small model.
- Decision: `approve_write` on an already-approved write raises `WriteAlreadyApproved` and names `execute_write` with that proposal index. `propose_jira`, `propose_slack`, and `propose_servicenow` raise `DuplicateProposal` when an open proposed or approved write for the same tool and operation exists, and name `approve_write` or `execute_write`. Both are recoverable and count toward `RepeatedGateLoop`. In `RoutedModel`, the same small-model tool on 3 consecutive turns (`CRUSOE_STALL_TURNS`, default 3), or the same recoverable gate twice in a row, sends the next turn to the large model as `escalate:stall:<tool or error class>`. `retry:confidence` is unchanged.
- Alternatives: Stop at `RepeatedGateLoop` only, which is what run 8 did. Collapse duplicate proposals into the first write without telling the model.
- Consequences: A second propose or a second approve stays on the trace and names the next tool. After two identical gates, the following turn does not call the small model. The third identical tool call is answered by the large model.
- Commit / PR: `141bc93` on PR 18.

## PR 18 — next-step hints on recoverable gates

- Date: 2026-11-28
- Context: Run 9 (`traces/live/esc-1042-foundry-run9.json`, recorded when that file was `traces/live/esc-1042-foundry.json`) hit `StepBudgetExceeded` at 40 turns. It recorded 15 `PolicyGate` errors and 3 `EffectivenessUnconfirmed` errors while calling draft, recovery, learning, and proof tools out of order. `run_learning` never succeeded, so `approve_plan`, completion evidence, engineering proof, verify, close, and `complete_run` never ran. Cost 0.105514. 30 turns stayed on the small model and 10 went to the large model.
- Decision: Every recoverable `PolicyGate`, `EffectivenessUnconfirmed`, `CloseBeforeVerification`, and `CaseIncomplete` carries `next_step` with `tool`, `args`, and `reason`, derived from the case state. The same hint is in the message, including required arguments when they are known. Example: recovery is not confirmed, so the next call is `confirm_recovery`.
- Alternatives: Leave the harness sentence as the only hint. Auto-advance the harness to the next legal command.
- Consequences: A scripted out-of-order `run_learning` names `record_intake` and the rest of the happy path can still finish. The trace step stores `next_step` even when the message text is shortened.
- Commit / PR: `7ce3f2c` on PR 18.

## PR 18 — finished steps and known-error order

- Date: 2026-11-28
- Context: Run 10 (`traces/live/esc-1042-foundry-run10.json`, recorded when that file was `traces/live/esc-1042-foundry.json` at `47cce6f`) hit `StepBudgetExceeded` at 40 turns. Cost 0.092086. 32 turns stayed on the small model and 8 went to the large model. Next-step hints were followed on 11 of 14 errors, then the model called `approve_draft`, `approve_plan`, and `load_completion_evidence` again after those steps were already done. It never called `match_known_error` (`known_error` stayed null) and never called `verify_change` for EXEC.
- Decision: A tool whose step is already complete raises `StepAlreadyDone` with `next_step` aimed at the next incomplete step. `DuplicateProposal` also stores `next_step` (`approve_write` or `execute_write`, with `proposal_index`). Both stay recoverable and count toward `RepeatedGateLoop`. After `match_recurrence` succeeds, `match_known_error` is the required next case-path tool. Any other case-path tool raises `PolicyGate` with that `next_step` until the known error is recorded.
- Alternatives: Let the harness reject the repeat with the old `PolicyGate` text. Record the known error automatically inside `match_recurrence`.
- Consequences: A second `approve_draft` names `load_recovery_evidence` and the rest of the path can still finish. `run_learning` immediately after `match_recurrence` names `match_known_error` and does not run the learning agents.
- Commit / PR: `b1c420f` on PR 18.

## PR 18 — support audit log

- Date: 2026-11-28
- Context: Run 10 left a 40-turn trace. A support review needs the same file as a chronological log without opening the JSON.
- Decision: `python3 -m agent.audit <trace.json> [--format md|jsonl|csv]` renders timestamp, turn, step, actor (small model, large model, or harness), tool and redacted arguments, status (`ok`, `recoverable error`, or `hard stop`), failure class, message, `next_step`, routing decision, and cost. The log ends with completed, failure class, error counts, and open obligations still visible on the outcome. Missing and unreadable files raise `TraceFileMissing` and `TraceMalformed`. The Streamlit page has an Audit log section with an errors-only filter and a download button. `docs/audit-esc-1042-run10.md` is the rendered log for run 10.
- Alternatives: Keep the step table in Streamlit as the only review surface.
- Consequences: The renderer does not rewrite `traces/live`. Credential-shaped text is replaced in the rendered log.
- Commit / PR: `b1c420f` on PR 18.

## PR 18 — remaining-steps checklist

- Date: 2026-11-28
- Context: Run 11 (`traces/live/esc-1042-foundry.json` at `7225009`) hit `StepBudgetExceeded` at 40 turns. Cost 0.058189. 37 turns stayed on the small model and 3 went to the large model. `next_step` was followed on 14 of 14 errors. Eleven `StepAlreadyDone` repeats, an early `complete_run`, and an early `verify_change` for EXEC used the turns before EXEC was verified, before `close_case`, and before a successful `complete_run`.
- Decision: Before each model turn the harness sends one short case-state block: completed steps, remaining steps in the required order, and the single next tool with arguments when they are known. The model step stores a hash plus those lists. Finished steps are not listed as remaining.
- Alternatives: Keep sending only the error's `next_step` after a bad call. Append a new state message on every turn and leave the old ones in the thread.
- Consequences: The scripted happy path still completes. A fresh turn names `record_intake`. After the draft is approved, that step is in the done list and the next tool is `load_recovery_evidence`.
- Commit / PR: `231ebfd` on PR 18.

## PR 18 — audit log times and remaining steps

- Date: 2026-11-28
- Context: Run 11's audit log used the recording date as every step time and showed raw `tool_calls` JSON, including call ids. The summary named the stage instead of the steps still open.
- Decision: New traces store an ISO 8601 wall-clock timestamp on each step. A trace step with no timestamp is rendered as `not recorded`; the turn and step numbers keep the order, and no time is invented. Markdown and CSV show `tool(args)` for model rows. JSONL keeps the full arguments. Each row includes `duration_s` when the step stored latency. The summary's open obligations are the required steps that never succeeded. `docs/audit-esc-1042-run11.md` is that rendering of the current live trace.
- Alternatives: Copy `recorded_on` onto every step. Leave the call id in the markdown table.
- Consequences: Run 11's log says `not recorded` on every row. A new scripted step matches `YYYY-MM-DDTHH:MM:SSZ`.
- Commit / PR: `231ebfd` on PR 18.
