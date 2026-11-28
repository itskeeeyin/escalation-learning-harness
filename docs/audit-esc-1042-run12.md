# Audit log

Case `ESC-1042` · run `ESC-1042-happy` · recorded 2026-11-28.

| timestamp | turn | step | actor | call | status | failure_class | message | next_step | routing_decision | cost_usd | duration_s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-11-28T18:58:21Z | 1 | 0 | small model | record_intake() | ok |  |  |  | stay | 0.000345 | 0.834171 |
| 2026-11-28T18:58:21Z | 1 | 1 | harness | record_intake() | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:21Z | 2 | 2 | small model | classify_priority(impact=2, urgency=1) | ok |  |  |  | stay | 0.000344 | 0.558266 |
| 2026-11-28T18:58:21Z | 2 | 3 | harness | classify_priority(impact=2, urgency=1) | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:22Z | 3 | 4 | small model | classify_priority(impact=2, urgency=1) | ok |  |  |  | retry:confidence | 0.000692 | 1.0357 |
| 2026-11-28T18:58:22Z | 3 | 5 | harness | classify_priority(impact=2, urgency=1) | recoverable error | StepAlreadyDone | classify_priority is already complete. Priority is not confirmed. call confirm_priority next. | {"args": {}, "reason": "Priority is not confirmed.", "tool": "confirm_priority"} |  | 0 | 0.0 |
| 2026-11-28T18:58:23Z | 4 | 6 | small model | confirm_priority() | ok |  |  |  | stay | 0.000354 | 0.519181 |
| 2026-11-28T18:58:23Z | 4 | 7 | harness | confirm_priority() | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:24Z | 5 | 8 | small model | confirm_priority() | ok |  |  |  | retry:confidence | 0.000737 | 1.442263 |
| 2026-11-28T18:58:24Z | 5 | 9 | harness | confirm_priority() | recoverable error | StepAlreadyDone | confirm_priority is already complete. The customer draft is not approved. call approve_draft next. | {"args": {}, "reason": "The customer draft is not approved.", "tool": "approve_draft"} |  | 0 | 0.0 |
| 2026-11-28T18:58:28Z | 6 | 10 | large model | approve_draft() | ok |  |  |  | escalate:stall:confirm_priority | 0.008246 | 4.127617 |
| 2026-11-28T18:58:28Z | 6 | 11 | harness | approve_draft() | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:30Z | 7 | 12 | small model | record_handoff(escalation_type=functional, team=support) | ok |  |  |  | stay | 0.00043 | 1.676485 |
| 2026-11-28T18:58:30Z | 7 | 13 | harness | record_handoff(escalation_type=functional, team=support) | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:32Z | 8 | 14 | small model | record_handoff(escalation_type=functional, team=engineering) | ok |  |  |  | retry:confidence | 0.00078 | 2.016685 |
| 2026-11-28T18:58:32Z | 8 | 15 | harness | record_handoff(escalation_type=functional, team=engineering) | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:35Z | 9 | 16 | large model | record_handoff(escalation_type=hierarchical, team=executive) | ok |  |  |  | escalate:stall:record_handoff | 0.008468 | 3.006141 |
| 2026-11-28T18:58:35Z | 9 | 17 | harness | record_handoff(escalation_type=hierarchical, team=executive) | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:36Z | 10 | 18 | small model | propose_jira() | ok |  |  |  | retry:confidence | 0.000762 | 1.275978 |
| 2026-11-28T18:58:36Z | 10 | 19 | harness | propose_jira() | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:38Z | 11 | 20 | small model | propose_jira() | ok |  |  |  | retry:confidence | 0.000784 | 1.545824 |
| 2026-11-28T18:58:38Z | 11 | 21 | harness | propose_jira() | recoverable error | DuplicateProposal | Write 0 is already proposed. Call approve_write with proposal_index 0. Write 0 is already proposed. call approve_write next. | {"args": {"proposal_index": 0}, "reason": "Write 0 is already proposed.", "tool": "approve_write"} |  | 0 | 0.0 |
| 2026-11-28T18:58:39Z | 12 | 22 | small model | approve_write(proposal_index=0) | ok |  |  |  | retry:confidence | 0.000761 | 1.003019 |
| 2026-11-28T18:58:39Z | 12 | 23 | harness | approve_write(proposal_index=0) | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:43Z | 13 | 24 | small model | execute_write(proposal_index=0) | ok |  |  |  | retry:confidence | 0.00097 | 4.223411 |
| 2026-11-28T18:58:43Z | 13 | 25 | harness | execute_write(proposal_index=0) | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:44Z | 14 | 26 | small model | load_recovery_evidence() | ok |  |  |  | stay | 0.000417 | 1.082199 |
| 2026-11-28T18:58:44Z | 14 | 27 | harness | load_recovery_evidence() | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:46Z | 15 | 28 | small model | load_recovery_evidence() | ok |  |  |  | retry:confidence | 0.000798 | 1.444451 |
| 2026-11-28T18:58:46Z | 15 | 29 | harness | load_recovery_evidence() | recoverable error | StepAlreadyDone | load_recovery_evidence is already complete. Recovery is not confirmed. call confirm_recovery next. | {"args": {}, "reason": "Recovery is not confirmed.", "tool": "confirm_recovery"} |  | 0 | 0.0 |
| 2026-11-28T18:58:47Z | 16 | 30 | small model | confirm_recovery() | ok |  |  |  | retry:confidence | 0.000801 | 1.380827 |
| 2026-11-28T18:58:47Z | 16 | 31 | harness | confirm_recovery() | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:50Z | 17 | 32 | small model | match_recurrence() | ok |  |  |  | stay | 0.000512 | 2.569252 |
| 2026-11-28T18:58:50Z | 17 | 33 | harness | match_recurrence() | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:51Z | 18 | 34 | small model | match_known_error() | ok |  |  |  | confidence_missing | 0.000785 | 1.140965 |
| 2026-11-28T18:58:51Z | 18 | 35 | harness | match_known_error() | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:53Z | 19 | 36 | small model | match_known_error() | ok |  |  |  | retry:confidence | 0.000847 | 2.006772 |
| 2026-11-28T18:58:53Z | 19 | 37 | harness | match_known_error() | recoverable error | StepAlreadyDone | match_known_error is already complete. run_learning requires recovery confirmed. call run_learning next. | {"args": {}, "reason": "run_learning requires recovery confirmed.", "tool": "run_learning"} |  | 0 | 0.0 |
| 2026-11-28T18:58:53Z | 20 | 38 | small model | run_learning() | ok |  |  |  | retry:confidence | 0.000797 | 0.779927 |
| 2026-11-28T18:58:53Z | 20 | 39 | harness | run_learning() | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:55Z | 21 | 40 | small model | approve_plan() | ok |  |  |  | retry:confidence | 0.000842 | 1.756591 |
| 2026-11-28T18:58:55Z | 21 | 41 | harness | approve_plan() | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:58:57Z | 22 | 42 | small model | approve_plan() | ok |  |  |  | retry:confidence | 0.000841 | 1.684123 |
| 2026-11-28T18:58:57Z | 22 | 43 | harness | approve_plan() | recoverable error | StepAlreadyDone | approve_plan is already complete. Completion evidence is not loaded. call load_completion_evidence next. | {"args": {}, "reason": "Completion evidence is not loaded.", "tool": "load_completion_evidence"} |  | 0 | 0.0 |
| 2026-11-28T18:58:58Z | 23 | 44 | small model | load_completion_evidence() | ok |  |  |  | retry:confidence | 0.000835 | 1.107447 |
| 2026-11-28T18:58:58Z | 23 | 45 | harness | load_completion_evidence() | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:59:00Z | 24 | 46 | small model | verify_change(action_id=ENG) | ok |  |  |  | retry:confidence | 0.000862 | 1.883798 |
| 2026-11-28T18:59:00Z | 24 | 47 | harness | verify_change(action_id=ENG) | recoverable error | EffectivenessUnconfirmed | Engineering effectiveness is unconfirmed until the returned proof is resubmitted. Engineering proof is incomplete. call return_engineering_proof next. | {"args": {}, "reason": "Engineering proof is incomplete.", "tool": "return_engineering_proof"} |  | 0 | 0.0 |
| 2026-11-28T18:59:01Z | 25 | 48 | small model | verify_change(action_id=ENG) | ok |  |  |  | retry:confidence | 0.000857 | 1.340163 |
| 2026-11-28T18:59:01Z | 25 | 49 | harness | verify_change(action_id=ENG) | recoverable error | EffectivenessUnconfirmed | Engineering effectiveness is unconfirmed until the returned proof is resubmitted. Engineering proof is incomplete. call return_engineering_proof next. | {"args": {}, "reason": "Engineering proof is incomplete.", "tool": "return_engineering_proof"} |  | 0 | 0.0 |
| 2026-11-28T18:59:02Z | 26 | 50 | large model | return_engineering_proof() | ok |  |  |  | escalate:stall:EffectivenessUnconfirmed | 0.008417 | 0.985791 |
| 2026-11-28T18:59:02Z | 26 | 51 | harness | return_engineering_proof() | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:59:04Z | 27 | 52 | small model | resubmit_engineering_proof() | ok |  |  |  | confidence_missing | 0.000873 | 1.899577 |
| 2026-11-28T18:59:04Z | 27 | 53 | harness | resubmit_engineering_proof() | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:59:06Z | 28 | 54 | small model | verify_change(action_id=PROD) | ok |  |  |  | retry:confidence | 0.000902 | 2.114948 |
| 2026-11-28T18:59:06Z | 28 | 55 | harness | verify_change(action_id=PROD) | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:59:07Z | 29 | 56 | small model | verify_change(action_id=SUP) | ok |  |  |  | stay | 0.000458 | 1.147795 |
| 2026-11-28T18:59:07Z | 29 | 57 | harness | verify_change(action_id=SUP) | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:59:10Z | 30 | 58 | large model | verify_change(action_id=ENG) | ok |  |  |  | escalate:stall:verify_change | 0.009476 | 2.580547 |
| 2026-11-28T18:59:10Z | 30 | 59 | harness | verify_change(action_id=ENG) | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:59:11Z | 31 | 60 | small model | verify_change(action_id=CS) | ok |  |  |  | stay | 0.000449 | 0.91295 |
| 2026-11-28T18:59:11Z | 31 | 61 | harness | verify_change(action_id=CS) | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:59:13Z | 32 | 62 | small model | verify_change(action_id=CS) | ok |  |  |  | retry:confidence | 0.0009 | 1.75071 |
| 2026-11-28T18:59:13Z | 32 | 63 | harness | verify_change(action_id=CS) | recoverable error | StepAlreadyDone | verify_change is already complete. DOC is not verified. call verify_change with action_id=DOC next. | {"args": {"action_id": "DOC"}, "reason": "DOC is not verified.", "tool": "verify_change"} |  | 0 | 0.0 |
| 2026-11-28T18:59:15Z | 33 | 64 | large model | verify_change(action_id=DOC) | ok |  |  |  | escalate:stall:verify_change | 0.009645 | 2.340891 |
| 2026-11-28T18:59:15Z | 33 | 65 | harness | verify_change(action_id=DOC) | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:59:17Z | 34 | 66 | small model | verify_change(action_id=OPS) | ok |  |  |  | retry:confidence | 0.000908 | 1.632158 |
| 2026-11-28T18:59:17Z | 34 | 67 | harness | verify_change(action_id=OPS) | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:59:18Z | 35 | 68 | small model | verify_change(action_id=EXEC) | ok |  |  |  | retry:confidence | 0.000908 | 1.554861 |
| 2026-11-28T18:59:18Z | 35 | 69 | harness | verify_change(action_id=EXEC) | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:59:20Z | 36 | 70 | large model | close_case() | ok |  |  |  | escalate:stall:verify_change | 0.009708 | 1.954127 |
| 2026-11-28T18:59:20Z | 36 | 71 | harness | close_case() | ok |  |  |  |  | 0 | 0.0 |
| 2026-11-28T18:59:21Z | 37 | 72 | small model | complete_run(summary=ESC-1042 practice case completed: intake, priority classification, handoffs, draft approval, recovery, recurrence/known error matching, learning, plan approval, change verification, and case closure.) | ok |  |  |  | stay | 0.000498 | 1.341879 |
| 2026-11-28T18:59:21Z | 37 | 73 | harness | complete_run(summary=ESC-1042 practice case completed: intake, priority classification, handoffs, draft approval, recovery, recurrence/known error matching, learning, plan approval, change verification, and case closure.) | ok |  |  |  |  | 0 | 0.0 |

## Summary

- Completed: True
- failure_class: None
- Error counts: DuplicateProposal 1, EffectivenessUnconfirmed 2, StepAlreadyDone 6
- Open obligations: none
