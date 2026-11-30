"""Read one Jira issue into lesson-attention events.

Changelog histories, comments, and watchers become lesson events. The event
schema lives in ``lesson_events``. Handoff teams come from
``lesson_metrics.HANDOFF_TEAMS``. This module does not score an attention
index and does not decide stall or done.

Default mode loads a labeled sample fixture and does not open a socket.
``INTEGRATIONS_MODE=live`` plus ``JIRA_BASE_URL``, ``JIRA_EMAIL``, and
``JIRA_API_TOKEN`` reads one issue. CI leaves that mode unset.

Every event is labeled example data, because the lesson schema rejects
anything else. A live read is still example input. It is not a production feed.

Docs:
- https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issues/#api-rest-api-3-issue-issueidorkey-get
- https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-comments/#api-rest-api-3-issue-issueidorkey-comment-get
- https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-watchers/#api-rest-api-3-issue-issueidorkey-watchers-get
"""

from datetime import date, datetime

from integrations.base import IntegrationFailure, LiveConfigError
from integrations.fixtures import load
from integrations.transport import mode, require_env
from lesson_events import EXAMPLE_LABEL
from lesson_metrics import HANDOFF_TEAMS
from measurement import OWNERS

# Jira status name -> (artifact state, lifecycle). Names outside this map fail.
# "In Progress" is the usual Jira status for work underway. Routed, Accepted,
# Implemented, and Held are separate names so those lifecycle stages stay distinct.
JIRA_STATUS = {
    "To Do": ("Opened", "created"),
    "Open": ("Opened", "created"),
    "Routed": ("In progress", "routed"),
    "Accepted": ("In progress", "accepted"),
    "In Progress": ("In progress", "accepted"),
    "Implemented": ("In progress", "implemented"),
    "Done": ("Done", "verified"),
    "Held": ("Held", "held"),
}

HANDOFF_PREFIX = "handoff-"
EVIDENCE_PREFIX = "evidence-"
OWNER_TEAMS = {name for name, _blurb in OWNERS}
DISCLAIMER = (
    "Invented Jira issue for a personal project. People, account ids, and dates are examples. "
    "This is not a live lessons system and not a personal track record."
)


class JiraCollectFailure(IntegrationFailure):
    """A Jira lesson read failed a named check."""

    def __init__(self, message):
        super().__init__(type(self).__name__, message)


class UnrecognizedJiraStatus(JiraCollectFailure):
    """The Jira status name is not in the status map."""


class UnrecognizedHandoffLabel(JiraCollectFailure):
    """A handoff- label names a function that is not in the handoff map."""


class JiraPayloadMalformed(JiraCollectFailure):
    """The issue, comment, or watcher payload is missing a field this collector reads."""


class JiraChangelogMissing(JiraCollectFailure):
    """The changelog is absent, or a current watcher has no changelog entry."""


class JiraTeamLookupMissing(JiraCollectFailure):
    """The team lookup is missing, or an account id is not in it."""


def _dict(value, where):
    if not isinstance(value, dict):
        raise JiraPayloadMalformed(f"{where} is not an object.")
    return value


def _as_of(value):
    if not isinstance(value, str) or len(value) != 10:
        raise JiraPayloadMalformed("as_of needs a YYYY-MM-DD date.")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise JiraPayloadMalformed("as_of needs a YYYY-MM-DD date.") from exc
    return value


def _person(lookup, account_id, display_name):
    if not isinstance(lookup, dict):
        raise JiraTeamLookupMissing("Team lookup is missing.")
    who = display_name or account_id or "unknown"
    if not account_id or account_id not in lookup:
        raise JiraTeamLookupMissing(f"No team for Jira account {account_id or 'unknown'} ({who}).")
    team = lookup[account_id]
    if team not in OWNER_TEAMS:
        raise JiraTeamLookupMissing(
            f"Jira account {account_id} maps to {team}, which is not an owner team."
        )
    return team


def _author(record, where, lookup):
    author = record.get("author")
    if not isinstance(author, dict):
        raise JiraPayloadMalformed(f"{where} is missing an author.")
    account_id = author.get("accountId")
    display = author.get("displayName")
    if not account_id or not display:
        raise JiraPayloadMalformed(f"{where} is missing author accountId or displayName.")
    return account_id, display, _person(lookup, account_id, display)


def _moment(value, where):
    """Return an aware datetime and the YYYY-MM-DD date written in the timestamp."""
    if not isinstance(value, str) or len(value) < 20:
        raise JiraPayloadMalformed(f"{where} is missing a created timestamp.")
    day = value[:10]
    try:
        date.fromisoformat(day)
    except ValueError as exc:
        raise JiraPayloadMalformed(f"{where} timestamp {value} has no YYYY-MM-DD date.") from exc
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    if len(text) >= 5 and text[-5] in "+-" and text[-3] != ":":
        text = text[:-2] + ":" + text[-2:]
    try:
        moment = datetime.fromisoformat(text)
    except ValueError as exc:
        raise JiraPayloadMalformed(f"{where} timestamp {value} is not a date and time.") from exc
    if moment.tzinfo is None:
        raise JiraPayloadMalformed(f"{where} timestamp {value} has no timezone offset.")
    return moment, day


def _reject_partial(page, rows, where):
    total = page.get("total")
    if type(total) is int and total != len(rows):
        raise JiraPayloadMalformed(f"{where} is a partial page ({len(rows)} of {total}).")


def _status_pair(name, where):
    if not name:
        raise JiraPayloadMalformed(f"{where} is missing a status name.")
    pair = JIRA_STATUS.get(name)
    if pair is None:
        raise UnrecognizedJiraStatus(f"Jira status {name} is not in the status map.")
    return pair


def _handoff_function(token):
    """Return the function for a handoff- label, or None when the label is not a handoff.

    Jira labels cannot contain a space. ``handoff-DC-ops`` is the function ``DC ops``.
    """
    if not isinstance(token, str) or not token.startswith(HANDOFF_PREFIX):
        return None
    suffix = token[len(HANDOFF_PREFIX):]
    if suffix in HANDOFF_TEAMS:
        return suffix
    spaced = suffix.replace("-", " ")
    if spaced in HANDOFF_TEAMS:
        return spaced
    raise UnrecognizedHandoffLabel(
        f"Handoff label {token} names a function that is not in the handoff map."
    )


def _label_tokens(value, where):
    if value is None or value == "":
        return []
    if not isinstance(value, str):
        raise JiraPayloadMalformed(f"{where} label value is not a string.")
    return value.split()


def _minutes(value, where):
    if type(value) is bool or not isinstance(value, (int, str)) or value == "":
        raise JiraPayloadMalformed(f"{where} timespent is not a number of seconds.")
    try:
        seconds = int(value)
    except ValueError as exc:
        raise JiraPayloadMalformed(f"{where} timespent {value} is not a number of seconds.") from exc
    if seconds < 0:
        raise JiraPayloadMalformed(f"{where} timespent cannot be negative.")
    return seconds // 60


def _body(event_type, team, actor, **detail):
    event = {
        "type": event_type,
        "team": team,
        "actor": actor,
        "example": True,
        "label": EXAMPLE_LABEL,
    }
    event.update({key: value for key, value in detail.items() if value is not None})
    return event


def _adf(node, where):
    if not isinstance(node, dict) or node.get("type") != "doc":
        raise JiraPayloadMalformed(f"{where} body is not an Atlassian document.")
    texts = []
    mentions = []

    def walk(current):
        if not isinstance(current, dict):
            raise JiraPayloadMalformed(f"{where} body has a node that is not an object.")
        kind = current.get("type")
        if kind == "text":
            texts.append(current.get("text") or "")
        elif kind == "mention":
            mentions.append(current.get("attrs") if isinstance(current.get("attrs"), dict) else {})
        for child in current.get("content") or []:
            walk(child)

    walk(node)
    return "".join(texts).strip(), mentions


def _histories(issue):
    key = issue.get("key") or "?"
    changelog = issue.get("changelog")
    if not isinstance(changelog, dict):
        raise JiraChangelogMissing(f"Issue {key} changelog is missing.")
    if "histories" in changelog:
        rows = changelog["histories"]
    elif "values" in changelog:
        rows = changelog["values"]
    else:
        raise JiraChangelogMissing(f"Issue {key} changelog has no histories.")
    if not isinstance(rows, list):
        raise JiraChangelogMissing(f"Issue {key} changelog histories is not a list.")
    _reject_partial(changelog, rows, f"Issue {key} changelog")
    return rows


def _add(pending, created, where, event):
    moment, day = _moment(created, where)
    pending.append((day, moment, len(pending), event))


def _changelog_events(histories, lookup):
    pending = []
    watcher_ids = set()
    status_names = []
    wont_do = False
    for history in histories:
        if not isinstance(history, dict):
            raise JiraPayloadMalformed("Changelog history is not an object.")
        where = f"Changelog {history.get('id') or '?'}"
        _account, actor, team = _author(history, where, lookup)
        created = history.get("created")
        items = history.get("items")
        if not isinstance(items, list):
            raise JiraPayloadMalformed(f"{where} is missing items.")
        for item in items:
            if not isinstance(item, dict) or not item.get("field"):
                raise JiraPayloadMalformed(f"{where} has an item without a field.")
            field = item["field"]
            normal = str(field).lower()
            to_string = item.get("toString")
            item_where = f"{where} field {field}"
            if normal == "status":
                state, lifecycle = _status_pair(to_string, item_where)
                status_names.append(to_string)
                _add(pending, created, item_where, _body(
                    "status_change", team, actor, state=state, lifecycle=lifecycle,
                ))
            elif normal == "assignee":
                account_id = item.get("to")
                if not account_id:
                    _add(pending, created, item_where, _body(
                        "field_update", team, actor, field=field, value=to_string,
                    ))
                    continue
                if not to_string:
                    raise JiraPayloadMalformed(f"{item_where} is missing the assignee name.")
                owner_team = _person(lookup, account_id, to_string)
                _add(pending, created, item_where, _body(
                    "owner_assigned", owner_team, actor, owner=to_string,
                ))
            elif normal == "labels":
                previous = set(_label_tokens(item.get("fromString"), item_where))
                for token in _label_tokens(to_string, item_where):
                    if token in previous:
                        continue
                    function = _handoff_function(token)
                    if function is None:
                        _add(pending, created, item_where, _body(
                            "field_update", team, actor, field="labels", value=token,
                        ))
                        continue
                    _add(pending, created, item_where, _body(
                        "handoff", HANDOFF_TEAMS[function], actor, function=function,
                    ))
            elif normal == "timespent":
                _add(pending, created, item_where, _body(
                    "worklog", team, actor, minutes=_minutes(item.get("to"), item_where),
                ))
            elif normal == "attachment":
                if not to_string:
                    raise JiraPayloadMalformed(f"{item_where} is missing a filename.")
                _add(pending, created, item_where, _body(
                    "attachment_added", team, actor, attachment=to_string,
                ))
                if to_string.startswith(EVIDENCE_PREFIX):
                    _add(pending, created, item_where, _body(
                        "evidence_attached", team, actor, evidence_ref=f"example:{to_string}",
                    ))
            elif normal == "link":
                if not to_string:
                    raise JiraPayloadMalformed(f"{item_where} is missing a link.")
                _add(pending, created, item_where, _body(
                    "link_added", team, actor, link=to_string,
                ))
            elif normal in {"watcher", "watchers", "watches"}:
                account_id = item.get("to")
                if not account_id:
                    continue
                if not to_string:
                    raise JiraPayloadMalformed(f"{item_where} is missing a display name.")
                watcher_team = _person(lookup, account_id, to_string)
                watcher_ids.add(account_id)
                _add(pending, created, item_where, _body(
                    "watcher_added", watcher_team, to_string,
                    watcher=to_string, watcher_team=watcher_team,
                ))
            elif normal == "resolution":
                if not to_string:
                    raise JiraPayloadMalformed(f"{item_where} is missing a resolution name.")
                if to_string == "Done":
                    _add(pending, created, item_where, _body("done_declared", team, actor))
                else:
                    if to_string == "Won't Do":
                        wont_do = True
                    _add(pending, created, item_where, _body(
                        "field_update", team, actor, field=field, value=to_string,
                    ))
            else:
                event = _body("field_update", team, actor, field=field)
                if to_string:
                    event["value"] = to_string
                _add(pending, created, item_where, event)
    return pending, wont_do, watcher_ids, status_names


def _comment_events(comments, lookup, pending):
    page = _dict(comments, "Comments payload")
    rows = page.get("comments")
    if not isinstance(rows, list):
        raise JiraPayloadMalformed("Comments payload is missing a comments list.")
    _reject_partial(page, rows, "Comments")
    for comment in rows:
        if not isinstance(comment, dict):
            raise JiraPayloadMalformed("Comment is not an object.")
        comment_id = comment.get("id") or "?"
        where = f"Comment {comment_id}"
        _account, actor, team = _author(comment, where, lookup)
        text, mentions = _adf(comment.get("body"), where)
        if not text:
            raise JiraPayloadMalformed(f"{where} has no text.")
        _add(pending, comment.get("created"), where, _body("comment", team, actor, text=text))
        for attrs in mentions:
            account_id = attrs.get("id")
            mention_text = attrs.get("text")
            if not account_id or not mention_text:
                raise JiraPayloadMalformed(f"{where} has a mention without an account id or text.")
            mentioned = mention_text[1:] if str(mention_text).startswith("@") else mention_text
            if not mentioned:
                raise JiraPayloadMalformed(f"{where} has an empty mention.")
            mentioned_team = _person(lookup, account_id, mentioned)
            _add(pending, comment.get("created"), where, _body(
                "mention", team, actor, mentioned=mentioned, mentioned_team=mentioned_team,
            ))


def _check_watchers(watchers, watcher_ids, lookup):
    page = _dict(watchers, "Watchers payload")
    rows = page.get("watchers")
    if not isinstance(rows, list):
        raise JiraPayloadMalformed("Watchers payload is missing a watchers list.")
    watch_count = page.get("watchCount")
    if type(watch_count) is int and watch_count != len(rows):
        raise JiraPayloadMalformed(
            f"Watchers payload is a partial page ({len(rows)} of {watch_count})."
        )
    for watcher in rows:
        if not isinstance(watcher, dict):
            raise JiraPayloadMalformed("Watcher is not an object.")
        account_id = watcher.get("accountId")
        display = watcher.get("displayName")
        if not account_id or not display:
            raise JiraPayloadMalformed("Watcher is missing accountId or displayName.")
        if account_id not in watcher_ids:
            raise JiraChangelogMissing(f"Watcher {display} has no changelog entry.")
        _person(lookup, account_id, display)


def _check_current_status(fields, status_names):
    status = fields.get("status")
    if not isinstance(status, dict):
        raise JiraPayloadMalformed("Issue status is missing.")
    current = status.get("name")
    _status_pair(current, "Issue status")
    if status_names and status_names[-1] != current:
        raise JiraPayloadMalformed(
            f"Issue status is {current} but the changelog ends on {status_names[-1]}."
        )


def _events(issue_key, pending):
    pending.sort()
    events = []
    for index, (day, _moment_value, _seq, event) in enumerate(pending, start=1):
        event["id"] = f"{issue_key}-e{index:02d}"
        event["at"] = day
        events.append(event)
    if not events:
        raise JiraPayloadMalformed(f"Issue {issue_key} produced no lesson events.")
    return events


def parse_bundle(payload, *, mode_name):
    """Turn an issue, a comment page, and a watchers page into lesson events."""
    payload = _dict(payload, "Jira bundle")
    if payload.get("example") is not True or payload.get("label") != EXAMPLE_LABEL:
        raise JiraPayloadMalformed("Jira lesson bundle must be labeled example data.")
    as_of = _as_of(payload.get("as_of"))
    if "team_lookup" not in payload or not isinstance(payload.get("team_lookup"), dict):
        raise JiraTeamLookupMissing("Team lookup is missing.")
    lookup = payload["team_lookup"]
    for name in ("issue", "comments", "watchers"):
        if name not in payload:
            raise JiraPayloadMalformed(f"Jira bundle is missing {name}.")
    issue = _dict(payload["issue"], "Issue")
    issue_key = issue.get("key")
    if not isinstance(issue_key, str) or not issue_key:
        raise JiraPayloadMalformed("Issue is missing a key.")
    fields = _dict(issue.get("fields"), "Issue fields")
    summary = fields.get("summary")
    if not isinstance(summary, str) or not summary:
        raise JiraPayloadMalformed(f"Issue {issue_key} is missing summary.")
    histories = _histories(issue)
    pending, wont_do, watcher_ids, status_names = _changelog_events(histories, lookup)
    _comment_events(payload["comments"], lookup, pending)
    _check_watchers(payload["watchers"], watcher_ids, lookup)
    _check_current_status(fields, status_names)
    artifact = {
        "id": issue_key,
        "title": summary,
        "example": True,
        "label": EXAMPLE_LABEL,
        "wont_do": wont_do,
        "events": _events(issue_key, pending),
    }
    return {
        "example": True,
        "label": EXAMPLE_LABEL,
        "disclaimer": payload.get("disclaimer") or DISCLAIMER,
        "as_of": as_of,
        "mode": mode_name,
        "issue_key": issue_key,
        "artifacts": [artifact],
    }


def _fetch(issue_key):
    """GET the issue changelog, the comment page, and the watchers. Live mode only."""
    if mode() != "live":
        raise LiveConfigError("Refused to read Jira because INTEGRATIONS_MODE is offline.")
    import base64
    from urllib.parse import quote

    from integrations.transport import http_json

    env = require_env(["JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN"])
    token = base64.b64encode(f"{env['JIRA_EMAIL']}:{env['JIRA_API_TOKEN']}".encode()).decode()
    headers = {"Authorization": f"Basic {token}"}
    quoted = quote(issue_key, safe="-")
    base = env["JIRA_BASE_URL"].rstrip("/")
    _status, issue = http_json(
        f"{base}/rest/api/3/issue/{quoted}?expand=changelog",
        method="GET",
        headers=headers,
    )
    _status, comments = http_json(
        f"{base}/rest/api/3/issue/{quoted}/comment",
        method="GET",
        headers=headers,
    )
    _status, watchers = http_json(
        f"{base}/rest/api/3/issue/{quoted}/watchers",
        method="GET",
        headers=headers,
    )
    return issue, comments, watchers


class JiraCollector:
    """Offline by default. Live reads three Jira resources and stays out of CI."""

    name = "jira"
    direction = "inbound"

    def load_sample(self):
        return parse_bundle(load("jira_lesson_issue.json"), mode_name="offline")

    def parse(self, payload, *, mode_name="offline"):
        return parse_bundle(payload, mode_name=mode_name)

    def collect(self, issue_key=None, team_lookup=None, *, as_of=None):
        """Load the sample, or read one issue when INTEGRATIONS_MODE is live."""
        if mode() != "live":
            if issue_key is not None or team_lookup is not None or as_of is not None:
                raise LiveConfigError(
                    "Refused to read a named Jira issue because INTEGRATIONS_MODE is offline."
                )
            return self.load_sample()
        return self.collect_live(issue_key, team_lookup, as_of)

    def collect_live(self, issue_key, team_lookup, as_of):
        if mode() != "live":
            raise LiveConfigError("Refused to read Jira because INTEGRATIONS_MODE is offline.")
        if not isinstance(issue_key, str) or not issue_key:
            raise JiraPayloadMalformed("Live Jira read needs an issue key.")
        checked_as_of = _as_of(as_of)
        if not isinstance(team_lookup, dict):
            raise JiraTeamLookupMissing("Team lookup is missing.")
        issue, comments, watchers = _fetch(issue_key)
        return parse_bundle({
            "example": True,
            "label": EXAMPLE_LABEL,
            "disclaimer": DISCLAIMER,
            "as_of": checked_as_of,
            "team_lookup": team_lookup,
            "issue": issue,
            "comments": comments,
            "watchers": watchers,
        }, mode_name="live")
