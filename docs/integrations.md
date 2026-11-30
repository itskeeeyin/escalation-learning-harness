# Tool adapters

Inbound adapters parse documented API shapes from labeled fixtures. They do not read a live PagerDuty, Slack, ServiceNow, Salesforce, or Pylon account. The Jira lesson collector can read one issue when `INTEGRATIONS_MODE=live`. That mode is off by default, and CI does not set it. The harness can propose follow-up writes. CI and the hosted demo load those fixtures from [integrations/fixtures](../integrations/fixtures). They do not call ServiceNow, Pylon, Salesforce, Jira, PagerDuty, or Slack.

![Sample tool replay: inbound fixtures, the learning record, and proposed writes](images/integrations.svg)

## What each adapter does

| Tool | Direction | Sample payload | Public shape used |
| --- | --- | --- | --- |
| PagerDuty | In | Webhook `incident.triggered` and log entries | Incident `id`, `status`, `urgency`, `html_url`; v3 webhook `event.event_type` and `event.data`; log entry `type` |
| Slack | In, and a proposed status post | `conversations.replies` thread | `messages[].ts`, `thread_ts`, `text`; outbound `chat.postMessage` body |
| ServiceNow | In, and proposed work notes | Table API incident, problem, and change_request | `sys_id`, `number`, `state`, `priority`, `short_description`; incident `problem_id`; problem `rfc`; change `parent`; PATCH `work_notes` |
| Salesforce | In | SOQL Case query | `Id`, `CaseNumber`, `Subject`, `Status`, `Priority`, `AccountId` |
| Pylon | In | Issue and account | `data.id`, `number`, `title`, `body_html`, `state`, `account`, `link` |
| Jira | Out | Create-issue request built from the lesson | REST v3 `fields.project`, `summary`, `issuetype`, description `doc` |
| Jira lesson read | In, optional | `jira_lesson_issue.json` | Issue `changelog.histories`, comment document, watchers |

Doc pages cited in the adapter modules:

- PagerDuty incident, webhooks, and log entries: [get an incident](https://docs.pagerduty.com/developer/api/reference/rest/incidents/get-incident), [webhooks](https://docs.pagerduty.com/developer/webhooks-overview), [list log entries](https://docs.pagerduty.com/developer/api/reference/rest/log-entries/list-log-entries)
- Slack: [conversations.replies](https://api.slack.com/methods/conversations.replies), [chat.postMessage](https://api.slack.com/methods/chat.postMessage)
- ServiceNow Table API: [Table API](https://www.servicenow.com/docs/r/xanadu/api-reference/rest-apis/c_TableAPI.html)
- Salesforce Case: [Case object](https://developer.salesforce.com/docs/atlas.en-us.object_reference.meta/object_reference/sforce_api_objects_case.htm), [query](https://developer.salesforce.com/docs/atlas.en-us.api_rest.meta/api_rest/dome_query.htm)
- Pylon: [issues](https://docs.usepylon.com/pylon-docs/developer/api/api-reference/issues), [conventions](https://docs.usepylon.com/pylon-docs/developer/api/conventions)
- Jira: [create issue](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issues/#api-rest-api-3-issue-post), [get issue](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issues/#api-rest-api-3-issue-issueidorkey-get), [get comments](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-comments/#api-rest-api-3-issue-issueidorkey-comment-get), [get watchers](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-watchers/#api-rest-api-3-issue-issueidorkey-watchers-get)

State values in the fixtures are the vendors' documented defaults (for example ServiceNow incident `6` means Resolved, Pylon `closed`, PagerDuty `triggered`). A tenant can rename statuses. The adapters reject a status they do not recognize instead of guessing.

## Jira lesson events

`integrations/jira_collect.py` reads one issue's changelog, comments, and watchers and writes lesson events. The event schema is [Lesson attention](lesson-attention.md). This collector does not score the attention index, and it does not apply the stall or done rules. Those stay in `lesson_events` and `lesson_metrics`.

The default is offline. `JiraCollector().collect()` loads [integrations/fixtures/jira_lesson_issue.json](../integrations/fixtures/jira_lesson_issue.json). That file is marked `_sample: true`. The people, account ids, and dates are invented. Every event is labeled `example data`. The lesson schema rejects a record that is not labeled that way, so a live read is labeled the same way. That label means the record is example input. It does not mean a company Jira project was imported.

Handoff labels use the prefix `handoff-`. The function strings, and the team each function maps to, are `lesson_metrics.HANDOFF_TEAMS`: PS and FDEs map to Field / professional services engineers, Training to Support, DC ops to Data center / hardware operations, and SAs to Solutions Architects. Jira labels cannot contain a space, so DC ops is the label `handoff-DC-ops`. Any other `handoff-` label raises `UnrecognizedHandoffLabel`.

| Jira status | Artifact state | Lifecycle |
| --- | --- | --- |
| To Do, Open | Opened | created |
| Routed | In progress | routed |
| Accepted, In Progress | In progress | accepted |
| Implemented | In progress | implemented |
| Done | Done | verified |
| Held | Held | held |

`In Progress` is the usual Jira name for work that is underway, and this collector maps it to accepted. Routed, Accepted, Implemented, and Held stay separate names so those stages do not collapse. Any other status name raises `UnrecognizedJiraStatus`.

Changelog fields become events: status, assignee, labels, other fields such as priority, `timespent` (seconds converted to minutes), Attachment, Link, resolution `Done` (a `done_declared` event), and Watchers. An attachment whose filename starts with `evidence-` also adds `evidence_attached`. Comments become `comment` events. Mention nodes in the comment body become `mention` events. Resolution `Won't Do` sets `wont_do` on the artifact.

The watchers resource has no date. Each current watcher needs a changelog entry, and a watcher without one raises `JiraChangelogMissing`. A missing changelog does too. A broken issue, comment, or watcher body raises `JiraPayloadMalformed`. Account ids are translated through `team_lookup` on the sample file. That lookup is harness data, not a Jira field. A missing lookup, a missing account, or a team name that is not an owner team raises `JiraTeamLookupMissing`.

| Failure | When it is raised |
| --- | --- |
| `UnrecognizedJiraStatus` | The status name is not in the map above |
| `UnrecognizedHandoffLabel` | A `handoff-` label is not in the handoff map |
| `JiraPayloadMalformed` | The issue, comment, or watcher body is missing a field this collector reads |
| `JiraChangelogMissing` | The changelog is absent, or a current watcher has no changelog entry |
| `JiraTeamLookupMissing` | The team lookup is missing, or an account id is not in it |
| `LiveConfigError` | Live mode is missing a variable, or a named issue was requested while offline |

A live read is optional. Set `INTEGRATIONS_MODE=live` and provide `JIRA_BASE_URL`, `JIRA_EMAIL`, and `JIRA_API_TOKEN`. The collector then GETs the issue with `expand=changelog`, the comment list, and the watchers list. The caller also passes an issue key, a team lookup, and an `as_of` date. Offline mode never opens a socket. CI does not set `INTEGRATIONS_MODE=live`. Tests mock the HTTP helper. This is not a production importer.

## Sample replay

`integrations/replay.py` walks one fictional case, ESC-1042:

1. PagerDuty page and timeline.
2. Slack incident-channel thread.
3. ServiceNow incident (resolved), problem (root-cause analysis), and change request (authorize). The incident points at the problem, and the problem points at the change. The change note stays proposed.
4. Salesforce Case (closed).
5. Pylon issue and account.
6. Lesson for Engineering, Product, and Customer Success, using the titles and acceptance criteria already in `scenario.json`.
7. Proposed Jira tasks, a Slack status post, and a ServiceNow work note.

The replay approves only the Engineering Jira task and then dry-runs it. The dry run returns the request body and sets `network` to false. The other writes stay `proposed`.

The browser page [web/integrations.html](../web/integrations.html) renders that replay. From a checkout, `python3 serve.py` serves it at [127.0.0.1:8796/integrations.html](http://127.0.0.1:8796/integrations.html). The hosted build copies the same page next to the practice case. The page has no credentials and no send button.

## Live sends

The Jira lesson collector above is the only live read, and it stays off unless `INTEGRATIONS_MODE=live`. There is no client that lists PagerDuty incidents, queries Salesforce, or searches Pylon. Set `INTEGRATIONS_MODE=live` only for that Jira read or for a send to Jira, Slack, or ServiceNow, and provide only the variables that call needs. The process reads them from the environment. Do not commit them.

| Call | Variables |
| --- | --- |
| Jira create issue | `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN`, optional `JIRA_PROJECT` (default `LEARN`) |
| Jira lesson read | `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN`, plus an issue key, a team lookup, and `as_of` passed by the caller |
| Slack post | `SLACK_BOT_TOKEN` |
| ServiceNow work note | `SERVICENOW_INSTANCE`, `SERVICENOW_USER`, `SERVICENOW_PASSWORD` |

A write still has to be approved first (`state` moves from `proposed` to `approved`). Execution defaults to `dry_run=True`. `dry_run=False` while mode is `offline` returns status `refused` and does not open a socket. CI does not set `INTEGRATIONS_MODE=live`.

The adapters parse the documented response shapes from fixtures. The Jira lesson read uses the same rule: environment variables only, and not in CI.
