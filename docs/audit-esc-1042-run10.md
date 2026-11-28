# Audit log

Case `ESC-1042` · run `ESC-1042-happy` · recorded 2026-11-28.

| timestamp | turn | step | actor | tool | args | status | failure_class | message | next_step | routing_decision | cost_usd |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-11-28 | 1 | 0 | small model | classify_priority | {"tool_calls": [{"arguments": {"impact": 2, "urgency": 1}, "id": "call_8e71391715c74f9ead278f50", "name": "classify_priority"}]} | ok |  |  |  | stay | 0.000439 |
| 2026-11-28 | 1 | 1 | harness | classify_priority | {"impact": 2, "urgency": 1} | ok |  |  |  |  | 0 |
| 2026-11-28 | 2 | 2 | small model | confirm_priority | {"tool_calls": [{"arguments": {}, "id": "call_06f1d1524a3f4d8e97d804be", "name": "confirm_priority"}]} | ok |  |  |  | stay | 0.000388 |
| 2026-11-28 | 2 | 3 | harness | confirm_priority | {} | recoverable error | SkipIntake | Confirm priority only after intake has recorded the case. Call record_intake first. Intake is not recorded. call record_intake next. | {"args": {}, "reason": "Intake is not recorded.", "tool": "record_intake"} |  | 0 |
| 2026-11-28 | 3 | 4 | small model | record_intake | {"tool_calls": [{"arguments": {}, "id": "call_ea567ea6d4b24066bdfd1cc6", "name": "record_intake"}]} | ok |  |  |  | stay | 0.00033 |
| 2026-11-28 | 3 | 5 | harness | record_intake | {} | ok |  |  |  |  | 0 |
| 2026-11-28 | 4 | 6 | small model | record_intake | {"tool_calls": [{"arguments": {}, "id": "call_256f34ae786048999bce84d8", "name": "record_intake"}]} | ok |  |  |  | retry:confidence | 0.000671 |
| 2026-11-28 | 4 | 7 | harness | record_intake | {} | recoverable error | PolicyGate | Unknown review action. Priority is not confirmed. call confirm_priority next. | {"args": {}, "reason": "Priority is not confirmed.", "tool": "confirm_priority"} |  | 0 |
| 2026-11-28 | 5 | 8 | large model | confirm_priority | {"tool_calls": [{"arguments": {}, "id": "chatcmpl-tool-b03d84f7dd980762", "name": "confirm_priority"}]} | ok |  |  |  | escalate:stall:record_intake | 0.007829 |
| 2026-11-28 | 5 | 9 | harness | confirm_priority | {} | ok |  |  |  |  | 0 |
| 2026-11-28 | 6 | 10 | small model | record_handoff | {"tool_calls": [{"arguments": {"escalation_type": "functional", "team": "support"}, "id": "call_8cc6ea4865b34f2eadab8bab", "name": "record_handoff"}]} | ok |  |  |  | stay | 0.000381 |
| 2026-11-28 | 6 | 11 | harness | record_handoff | {"escalation_type": "functional", "team": "support"} | ok |  |  |  |  | 0 |
| 2026-11-28 | 7 | 12 | small model | record_handoff | {"tool_calls": [{"arguments": {"escalation_type": "functional", "team": "engineering"}, "id": "call_69711ff42ef94e59bdcd71d6", "name": "record_handoff"}]} | ok |  |  |  | retry:confidence | 0.000748 |
| 2026-11-28 | 7 | 13 | harness | record_handoff | {"escalation_type": "functional", "team": "engineering"} | ok |  |  |  |  | 0 |
| 2026-11-28 | 8 | 14 | large model | record_handoff | {"tool_calls": [{"arguments": {"escalation_type": "hierarchical", "team": "executive"}, "id": "chatcmpl-tool-be56930651aec18c", "name": "record_handoff"}]} | ok |  |  |  | escalate:stall:record_handoff | 0.008113 |
| 2026-11-28 | 8 | 15 | harness | record_handoff | {"escalation_type": "hierarchical", "team": "executive"} | ok |  |  |  |  | 0 |
| 2026-11-28 | 9 | 16 | small model | propose_jira | {"tool_calls": [{"arguments": {}, "id": "call_f6b9ccf86a054399b610231d", "name": "propose_jira"}]} | ok |  |  |  | retry:confidence | 0.000732 |
| 2026-11-28 | 9 | 17 | harness | propose_jira | {} | ok |  |  |  |  | 0 |
| 2026-11-28 | 10 | 18 | small model | propose_jira | {"tool_calls": [{"arguments": {}, "id": "call_3f185394344a41ed9e64b33f", "name": "propose_jira"}]} | ok |  |  |  | retry:confidence | 0.000727 |
| 2026-11-28 | 10 | 19 | harness | propose_jira | {} | recoverable error | DuplicateProposal | Write 0 is already proposed. Call approve_write with proposal_index 0. |  |  | 0 |
| 2026-11-28 | 11 | 20 | small model | approve_write | {"tool_calls": [{"arguments": {"proposal_index": 0}, "id": "call_39a53c66f71d449288a2ec65", "name": "approve_write"}]} | ok |  |  |  | retry:confidence | 0.000715 |
| 2026-11-28 | 11 | 21 | harness | approve_write | {"proposal_index": 0} | ok |  |  |  |  | 0 |
| 2026-11-28 | 12 | 22 | small model | execute_write | {"tool_calls": [{"arguments": {"proposal_index": 0}, "id": "call_1ec14fbd4c964f05aec60a1c", "name": "execute_write"}]} | ok |  |  |  | retry:confidence | 0.000738 |
| 2026-11-28 | 12 | 23 | harness | execute_write | {"proposal_index": 0} | ok |  |  |  |  | 0 |
| 2026-11-28 | 13 | 24 | small model | execute_write | {"tool_calls": [{"arguments": {"proposal_index": 0}, "id": "call_98ca7eb2821a45009518a3af", "name": "execute_write"}]} | ok |  |  |  | retry:confidence | 0.000761 |
| 2026-11-28 | 13 | 25 | harness | execute_write | {"proposal_index": 0} | ok |  |  |  |  | 0 |
| 2026-11-28 | 14 | 26 | large model | approve_draft | {"tool_calls": [{"arguments": {}, "id": "chatcmpl-tool-9d0093d6a9bd21a7", "name": "approve_draft"}]} | ok |  |  |  | escalate:stall:execute_write | 0.008399 |
| 2026-11-28 | 14 | 27 | harness | approve_draft | {} | ok |  |  |  |  | 0 |
| 2026-11-28 | 15 | 28 | small model | approve_draft | {"tool_calls": [{"arguments": {}, "id": "call_29ebd9a6475e481d865adca1", "name": "approve_draft"}]} | ok |  |  |  | retry:confidence | 0.000779 |
| 2026-11-28 | 15 | 29 | harness | approve_draft | {} | recoverable error | PolicyGate | This version has already been reviewed. Revise it before reviewing again. Recovery evidence is not loaded. call load_recovery_evidence next. | {"args": {}, "reason": "Recovery evidence is not loaded.", "tool": "load_recovery_evidence"} |  | 0 |
| 2026-11-28 | 16 | 30 | small model | approve_draft | {"tool_calls": [{"arguments": {}, "id": "call_099c40fddfc84193a496cfd8", "name": "approve_draft"}]} | ok |  |  |  | retry:confidence | 0.000754 |
| 2026-11-28 | 16 | 31 | harness | approve_draft | {} | recoverable error | PolicyGate | This version has already been reviewed. Revise it before reviewing again. Recovery evidence is not loaded. call load_recovery_evidence next. | {"args": {}, "reason": "Recovery evidence is not loaded.", "tool": "load_recovery_evidence"} |  | 0 |
| 2026-11-28 | 17 | 32 | large model | load_recovery_evidence | {"tool_calls": [{"arguments": {}, "id": "chatcmpl-tool-a9be0fc474ffcea0", "name": "load_recovery_evidence"}]} | ok |  |  |  | escalate:stall:PolicyGate | 0.007748 |
| 2026-11-28 | 17 | 33 | harness | load_recovery_evidence | {} | ok |  |  |  |  | 0 |
| 2026-11-28 | 18 | 34 | small model | load_recovery_evidence | {"tool_calls": [{"arguments": {}, "id": "call_da283c0482ee444ebabf1a9a", "name": "load_recovery_evidence"}]} | ok |  |  |  | retry:confidence | 0.000855 |
| 2026-11-28 | 18 | 35 | harness | load_recovery_evidence | {} | recoverable error | PolicyGate | Approve the customer draft first. The approved draft is missing. Call approve_draft before load_recovery_evidence. Recovery is not confirmed. call confirm_recovery next. | {"args": {}, "reason": "Recovery is not confirmed.", "tool": "confirm_recovery"} |  | 0 |
| 2026-11-28 | 19 | 36 | small model | confirm_recovery | {"tool_calls": [{"arguments": {}, "id": "call_618a961abc48412dac2580b0", "name": "confirm_recovery"}]} | ok |  |  |  | retry:confidence | 0.000969 |
| 2026-11-28 | 19 | 37 | harness | confirm_recovery | {} | ok |  |  |  |  | 0 |
| 2026-11-28 | 20 | 38 | small model | confirm_recovery | {"tool_calls": [{"arguments": {}, "id": "call_cb5baee1992745059a4323cc", "name": "confirm_recovery"}]} | ok |  |  |  | retry:confidence | 0.000816 |
| 2026-11-28 | 20 | 39 | harness | confirm_recovery | {} | recoverable error | PolicyGate | Recovery requires validation, acceptance and an approved draft. Recovery evidence or an approved draft is missing. Call approve_draft, then load_recovery_evidence, then confirm_recovery. run_learning requires recovery confirmed. call run... | {"args": {}, "reason": "run_learning requires recovery confirmed.", "tool": "run_learning"} |  | 0 |
| 2026-11-28 | 21 | 40 | small model | run_learning | {"tool_calls": [{"arguments": {}, "id": "call_73f7170612ee44efa013dfc5", "name": "run_learning"}]} | ok |  |  |  | retry:confidence | 0.000832 |
| 2026-11-28 | 21 | 41 | harness | run_learning | {} | ok |  |  |  |  | 0 |
| 2026-11-28 | 22 | 42 | small model | run_learning | {"tool_calls": [{"arguments": {}, "id": "call_725f356bcaa34394b668c511", "name": "run_learning"}]} | ok |  |  |  | retry:confidence | 0.00082 |
| 2026-11-28 | 22 | 43 | harness | run_learning | {} | recoverable error | PolicyGate | Confirm customer recovery before running the learning agents. Customer recovery is not confirmed. Call confirm_recovery before run_learning. The follow-up plan is not approved. call approve_plan next. | {"args": {}, "reason": "The follow-up plan is not approved.", "tool": "approve_plan"} |  | 0 |
| 2026-11-28 | 23 | 44 | small model | approve_plan | {"tool_calls": [{"arguments": {}, "id": "call_90036d849df34c439b1bdcc1", "name": "approve_plan"}]} | ok |  |  |  | retry:confidence | 0.00082 |
| 2026-11-28 | 23 | 45 | harness | approve_plan | {} | ok |  |  |  |  | 0 |
| 2026-11-28 | 24 | 46 | small model | approve_plan | {"tool_calls": [{"arguments": {}, "id": "call_b12eceff8e1d4dd59e2cfb09", "name": "approve_plan"}]} | ok |  |  |  | retry:confidence | 0.000854 |
| 2026-11-28 | 24 | 47 | harness | approve_plan | {} | recoverable error | PolicyGate | Run and review the learning agents first. The learning plan has not been run. Call run_learning before approve_plan. Completion evidence is not loaded. call load_completion_evidence next. | {"args": {}, "reason": "Completion evidence is not loaded.", "tool": "load_completion_evidence"} |  | 0 |
| 2026-11-28 | 25 | 48 | small model | run_learning | {"tool_calls": [{"arguments": {}, "id": "call_c0b915c0e6bb45c7b2b40749", "name": "run_learning"}]} | ok |  |  |  | retry:confidence | 0.000917 |
| 2026-11-28 | 25 | 49 | harness | run_learning | {} | recoverable error | PolicyGate | Confirm customer recovery before running the learning agents. Customer recovery is not confirmed. Call confirm_recovery before run_learning. Completion evidence is not loaded. call load_completion_evidence next. | {"args": {}, "reason": "Completion evidence is not loaded.", "tool": "load_completion_evidence"} |  | 0 |
| 2026-11-28 | 26 | 50 | large model | load_completion_evidence | {"tool_calls": [{"arguments": {}, "id": "chatcmpl-tool-a3caf1cfd3ede892", "name": "load_completion_evidence"}]} | ok |  |  |  | escalate:stall:PolicyGate | 0.008207 |
| 2026-11-28 | 26 | 51 | harness | load_completion_evidence | {} | ok |  |  |  |  | 0 |
| 2026-11-28 | 27 | 52 | small model | load_completion_evidence | {"tool_calls": [{"arguments": {}, "id": "call_2b3942004bc84860a8974d9d", "name": "load_completion_evidence"}]} | ok |  |  |  | retry:confidence | 0.000842 |
| 2026-11-28 | 27 | 53 | harness | load_completion_evidence | {} | recoverable error | PolicyGate | Approve the follow-up plan first. The follow-up plan is not approved. Call approve_plan before load_completion_evidence. Engineering proof is incomplete. call return_engineering_proof next. | {"args": {}, "reason": "Engineering proof is incomplete.", "tool": "return_engineering_proof"} |  | 0 |
| 2026-11-28 | 28 | 54 | small model | match_recurrence | {"tool_calls": [{"arguments": {}, "id": "call_6ce7f6910bb9454fb2fb385e", "name": "match_recurrence"}]} | ok |  |  |  | stay | 0.000478 |
| 2026-11-28 | 28 | 55 | harness | match_recurrence | {} | ok |  |  |  |  | 0 |
| 2026-11-28 | 29 | 56 | small model | verify_change | {"tool_calls": [{"arguments": {"action_id": "ENG"}, "id": "call_5d304de2a04844cd9cf48b2f", "name": "verify_change"}]} | ok |  |  |  | stay | 0.000475 |
| 2026-11-28 | 29 | 57 | harness | verify_change | {"action_id": "ENG"} | recoverable error | EffectivenessUnconfirmed | Engineering effectiveness is unconfirmed until the returned proof is resubmitted. Engineering proof is incomplete. call return_engineering_proof next. | {"args": {}, "reason": "Engineering proof is incomplete.", "tool": "return_engineering_proof"} |  | 0 |
| 2026-11-28 | 30 | 58 | small model | return_engineering_proof | {"tool_calls": [{"arguments": {}, "id": "call_4c5a33801ff14b498cf697fe", "name": "return_engineering_proof"}]} | ok |  |  |  | stay | 0.000456 |
| 2026-11-28 | 30 | 59 | harness | return_engineering_proof | {} | ok |  |  |  |  | 0 |
| 2026-11-28 | 31 | 60 | small model | resubmit_engineering_proof | {"tool_calls": [{"arguments": {}, "id": "call_1f0f2b6be1724f28b5c17361", "name": "resubmit_engineering_proof"}]} | ok |  |  |  | stay | 0.00045 |
| 2026-11-28 | 31 | 61 | harness | resubmit_engineering_proof | {} | ok |  |  |  |  | 0 |
| 2026-11-28 | 32 | 62 | small model | verify_change | {"tool_calls": [{"arguments": {"action_id": "ENG"}, "id": "call_27ca79102a844af2851db884", "name": "verify_change"}]} | ok |  |  |  | retry:confidence | 0.000894 |
| 2026-11-28 | 32 | 63 | harness | verify_change | {"action_id": "ENG"} | ok |  |  |  |  | 0 |
| 2026-11-28 | 33 | 64 | small model | verify_change | {"tool_calls": [{"arguments": {"action_id": "ENG"}, "id": "call_d3e7d37d821f4b6c9b8dab76", "name": "verify_change"}]} | ok |  |  |  | retry:confidence | 0.000868 |
| 2026-11-28 | 33 | 65 | harness | verify_change | {"action_id": "ENG"} | recoverable error | PolicyGate | ENG is already verified. PROD is not verified. call verify_change with action_id=PROD next. | {"args": {"action_id": "PROD"}, "reason": "PROD is not verified.", "tool": "verify_change"} |  | 0 |
| 2026-11-28 | 34 | 66 | large model | verify_change | {"tool_calls": [{"arguments": {"action_id": "PROD"}, "id": "chatcmpl-tool-9df6d7b11742c26c", "name": "verify_change"}]} | ok |  |  |  | escalate:stall:verify_change | 0.009082 |
| 2026-11-28 | 34 | 67 | harness | verify_change | {"action_id": "PROD"} | ok |  |  |  |  | 0 |
| 2026-11-28 | 35 | 68 | small model | verify_change | {"tool_calls": [{"arguments": {"action_id": "PROD"}, "id": "call_090047e01bd147169cd29288", "name": "verify_change"}]} | ok |  |  |  | retry:confidence | 0.000942 |
| 2026-11-28 | 35 | 69 | harness | verify_change | {"action_id": "PROD"} | recoverable error | PolicyGate | PROD is already verified. SUP is not verified. call verify_change with action_id=SUP next. | {"args": {"action_id": "SUP"}, "reason": "SUP is not verified.", "tool": "verify_change"} |  | 0 |
| 2026-11-28 | 36 | 70 | small model | verify_change | {"tool_calls": [{"arguments": {"action_id": "SUP"}, "id": "call_428939459d564051959ccdc1", "name": "verify_change"}]} | ok |  |  |  | retry:confidence | 0.000896 |
| 2026-11-28 | 36 | 71 | harness | verify_change | {"action_id": "SUP"} | ok |  |  |  |  | 0 |
| 2026-11-28 | 37 | 72 | large model | verify_change | {"tool_calls": [{"arguments": {"action_id": "SUP"}, "id": "chatcmpl-tool-ba46fa1481aa1578", "name": "verify_change"}]} | ok |  |  |  | escalate:stall:verify_change | 0.009672 |
| 2026-11-28 | 37 | 73 | harness | verify_change | {"action_id": "SUP"} | recoverable error | PolicyGate | SUP is already verified. CS is not verified. call verify_change with action_id=CS next. | {"args": {"action_id": "CS"}, "reason": "CS is not verified.", "tool": "verify_change"} |  | 0 |
| 2026-11-28 | 38 | 74 | small model | verify_change | {"tool_calls": [{"arguments": {"action_id": "CS"}, "id": "call_09d4550382fd4a3c8ef4ee2e", "name": "verify_change"}]} | ok |  |  |  | retry:confidence | 0.000921 |
| 2026-11-28 | 38 | 75 | harness | verify_change | {"action_id": "CS"} | ok |  |  |  |  | 0 |
| 2026-11-28 | 39 | 76 | small model | verify_change | {"tool_calls": [{"arguments": {"action_id": "DOC"}, "id": "call_15982ac8a0ae441b8fb873f9", "name": "verify_change"}]} | ok |  |  |  | retry:confidence | 0.000947 |
| 2026-11-28 | 39 | 77 | harness | verify_change | {"action_id": "DOC"} | ok |  |  |  |  | 0 |
| 2026-11-28 | 40 | 78 | large model | verify_change | {"tool_calls": [{"arguments": {"action_id": "OPS"}, "id": "chatcmpl-tool-a8291c6c35f5d066", "name": "verify_change"}]} | ok |  |  |  | escalate:stall:verify_change | 0.009821 |
| 2026-11-28 | 40 | 79 | harness | verify_change | {"action_id": "OPS"} | ok |  |  |  |  | 0 |
| 2026-11-28 | 40 | 80 | harness | step_budget | {} | hard stop | StepBudgetExceeded | Stopped at the published step cap of 40 model turns. |  |  | 0 |

## Summary

- Completed: False
- failure_class: StepBudgetExceeded
- Error counts: DuplicateProposal 1, EffectivenessUnconfirmed 1, PolicyGate 12, SkipIntake 1, StepBudgetExceeded 1
- Open obligations: known error is not recorded; case stage is Verify
