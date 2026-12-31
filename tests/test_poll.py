"""Tests for polling broker reply threads."""

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from smokescreen.brokers.registry import BrokerRegistry
from smokescreen.config import Settings
from smokescreen.email.client import GmailClient, ThreadSearchStats
from smokescreen.jobs.poll import (
    _broker_reply_excerpt,
    _poll_label_query,
    _poll_label_thread_ids,
    _process_thread,
    run_poll,
    run_timeout_escalation,
)
from smokescreen.models import (
    Broker,
    BrokerStatus,
    EmailMessage,
    OptOutRecord,
    PendingWhitelistStatus,
    StateTransition,
    ThreadHistoryEntry,
    VerificationAddress,
    VerificationDocument,
    VerificationProfile,
    WhitelistEntry,
)
from smokescreen.state.sqlite import SQLiteStore

OUTREACH_SENT_AT = datetime(2026, 7, 8, 16, 0, tzinfo=UTC)
OUTREACH_AFTER_QUERY = "after:20260708"
NEW_THREAD_QUERY = (
    '-in:sent after:20260708 {subject:"Personal Data Deletion Request" '
    '"request the removal of my personal information from your database"}'
)


class FakeGmail:
    def __init__(
        self,
        *,
        search_results: list[str] | None = None,
        search_results_by_query: dict[str, list[str]] | None = None,
        messages: dict[str, EmailMessage] | None = None,
        threads: dict[str, list[EmailMessage]] | None = None,
    ) -> None:
        self.search_results = search_results or []
        self.search_results_by_query = search_results_by_query or {}
        self.messages = messages or {}
        self.threads = threads or {}
        self.searches: list[str] = []
        self.fetched_threads: list[str] = []
        self.labeled_threads: list[tuple[str, str]] = []
        self.sent_messages: list[dict] = []

    def search(self, query: str, max_results: int = 50) -> list[str]:
        self.searches.append(query)
        if query in self.search_results_by_query:
            return self.search_results_by_query[query]
        return self.search_results

    def search_thread_ids(self, query: str, *, stats: ThreadSearchStats) -> set[str]:
        ids = self.search(query)
        stats.message_count = len(ids)
        stats.page_count = 1
        return {self.messages[mid].thread_id for mid in ids}

    def get_message(self, message_id: str) -> EmailMessage:
        return self.messages[message_id]

    def get_thread(self, thread_id: str) -> list[EmailMessage]:
        self.fetched_threads.append(thread_id)
        return self.threads.get(thread_id, [])

    def label_thread(self, thread_id: str, label_name: str) -> None:
        self.labeled_threads.append((thread_id, label_name))

    def send(self, **kwargs) -> EmailMessage:
        self.sent_messages.append(kwargs)
        return EmailMessage(
            message_id="sent-identity",
            thread_id=kwargs.get("thread_id", ""),
            sender=kwargs.get("sender", ""),
            to=kwargs.get("to", ""),
            subject=kwargs.get("subject", ""),
            body=kwargs.get("body", ""),
        )


def _settings(tmp_path, **kwargs) -> Settings:
    data = {
        "sqlite_path": tmp_path / "test.db",
        "sender_email": "me@example.com",
        "sender_name": "Test User",
        "ai_provider": "anthropic",
        "dry_run": False,
    }
    data.update(kwargs)
    return Settings(**data)


def _registry() -> BrokerRegistry:
    return BrokerRegistry(
        [
            Broker(
                id="labeled",
                name="Labeled Broker",
                domain="labeled.example",
                privacy_email="privacy@labeled.example",
            ),
            Broker(
                id="unlabeled",
                name="Unlabeled Broker",
                domain="unlabeled.example",
                privacy_email="privacy@unlabeled.example",
            ),
        ]
    )


def _initial_sent_history(
    message_id: str = "sent-labeled",
    *,
    at: datetime = OUTREACH_SENT_AT,
) -> list[StateTransition]:
    return [
        StateTransition(
            from_status=BrokerStatus.PENDING.value,
            to_status=BrokerStatus.INITIAL_SENT.value,
            transitioned_at=at,
            reason="initial opt-out request sent",
            message_id=message_id,
        )
    ]


def _seed_store(store: SQLiteStore) -> None:
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-labeled",
            last_message_id="sent-labeled",
            state_history=_initial_sent_history("sent-labeled"),
        )
    )
    store.upsert(
        OptOutRecord(
            broker_id="unlabeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-unlabeled",
            last_message_id="sent-unlabeled",
            state_history=_initial_sent_history("sent-unlabeled"),
        )
    )
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    store.add_whitelist(
        WhitelistEntry(broker_id="unlabeled", email="privacy@unlabeled.example")
    )


def _seed_labeled_reply(store: SQLiteStore) -> None:
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-labeled",
            last_message_id="sent-labeled",
        )
    )
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )


def _labeled_reply_gmail() -> FakeGmail:
    return FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="sent-labeled",
                    thread_id="thread-labeled",
                    sender="me@example.com",
                    subject="Opt out request",
                    body="Please remove me.",
                ),
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Re: request",
                    body="We received your request.",
                ),
            ]
        }
    )


def _mock_anthropic_response(label: str) -> MagicMock:
    content_block = MagicMock()
    content_block.text = label
    return MagicMock(content=[content_block])


def _mock_anthropic(label: str) -> MagicMock:
    client = MagicMock()
    client.messages.create.return_value = _mock_anthropic_response(label)
    return client


def _mock_anthropic_sequence(labels: list[str]) -> MagicMock:
    client = MagicMock()
    client.messages.create.side_effect = [
        _mock_anthropic_response(label) for label in labels
    ]
    return client


def _info_request_response(fields: list[str], other_details: str = "") -> str:
    return (
        '{"classification":"INFO_REQUEST",'
        f'"requested_fields":{fields!r},'
        f'"other_details":"{other_details}"'
        "}"
    ).replace("'", '"')


def _mock_gemini(label: str) -> MagicMock:
    client = MagicMock()
    client.models.generate_content.return_value = MagicMock(text=label)
    return client


def _record(
    *,
    broker_id: str = "labeled",
    status: BrokerStatus = BrokerStatus.INITIAL_SENT,
) -> OptOutRecord:
    return OptOutRecord(
        broker_id=broker_id,
        status=status,
        thread_id="thread-labeled",
        last_message_id="sent-labeled",
    )


def _history_tuples(
    record: OptOutRecord,
) -> list[tuple[str, str, str | None, str | None]]:
    return [
        (
            transition.from_status,
            transition.to_status,
            transition.reason,
            transition.message_id,
        )
        for transition in record.state_history
    ]


@pytest.mark.parametrize(
    ("sender", "subject", "body", "rule", "evidence"),
    [
        (
            "support@la-beled.zendesk.com",
            "Personal Data Deletion Request - Test User - 123",
            "Request received",
            "c",
            ["subject"],
        ),
        (
            "help@recordsdesk.test",
            "Privacy request",
            "Received\n> DEAR Labeled\n> Broker Privacy Team,\n> I am writing to "
            "request the removal of my personal\n> information from your database",
            "b",
            ["letter", "greeting"],
        ),
        (
            "tickets@labeled.example",
            "[#1] Personal Data Deletion Request - Test User",
            "Request received",
            "a",
            ["subject"],
        ),
    ],
)
def test_new_thread_matched(tmp_path, sender, subject, body, rule, evidence):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    _seed_store(store)
    reply = EmailMessage(
        message_id="reply",
        thread_id="new",
        sender=sender,
        subject=subject,
        body=body,
        date=OUTREACH_SENT_AT,
    )
    gmail = FakeGmail(
        search_results_by_query={NEW_THREAD_QUERY: ["reply"]},
        messages={"reply": reply},
        threads={"new": [reply]},
    )
    with (
        patch("smokescreen.jobs.poll.utc_now", return_value=OUTREACH_SENT_AT),
        patch("smokescreen.jobs.poll.log.info") as info,
    ):
        assert run_poll(settings, _registry(), store, gmail) == ["labeled"]

    info.assert_any_call(
        "poll_new_thread_matched",
        broker_id="labeled",
        thread_id="new",
        message_id="reply",
        sender_domain=sender.split("@")[1],
        rule=rule,
        evidence=evidence,
    )
    assert gmail.searches.count(NEW_THREAD_QUERY) == 1
    assert gmail.fetched_threads.count("new") == 1
    assert gmail.labeled_threads == [("new", settings.poll_label)]
    record = store.get("labeled")
    assert record.thread_ids == ["thread-labeled", "new"]
    pending = store.list_pending_whitelist(PendingWhitelistStatus.PENDING)
    if rule == "a":
        assert not pending
    else:
        assert record.status == BrokerStatus.NEEDS_MANUAL
        assert record.needs_manual_reason.reason_code == "untrusted_sender_reply"
        assert [(entry.broker_id, entry.email) for entry in pending] == [
            ("labeled", sender)
        ]
    assert not gmail.sent_messages
    store.close()


def test_new_thread_rejections_and_known_threads(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    _seed_store(store)
    registry = _registry()
    for broker in registry.all():
        broker.aliases.append("shared.test")
    other = store.get("unlabeled")
    earlier = OUTREACH_SENT_AT - timedelta(days=1)
    other.state_history = _initial_sent_history("sent-unlabeled", at=earlier)
    other.thread_history = [
        ThreadHistoryEntry(
            cycle_number=1,
            thread_ids=["old"],
            started_at=earlier,
            ended_at=earlier,
            final_status="COMPLETED",
        )
    ]
    store.upsert(other)

    def reply(key, sender="tickets@labeled.example", date=OUTREACH_SENT_AT):
        return EmailMessage(
            message_id=key,
            thread_id=key,
            sender=sender,
            date=date,
            subject="Personal Data Deletion Request",
        )

    messages = {
        m.message_id: m
        for m in [
            reply("old"),
            reply("thread-unlabeled"),
            reply("early", date=OUTREACH_SENT_AT - timedelta(seconds=1)),
            reply("undated", date=None),
            reply("shared", "help@shared.test"),
            reply("own", settings.sender_email),
            reply("mixed", "help@unknown.test"),
        ]
    }
    threads = {key: [message] for key, message in messages.items()}
    threads["mixed"].append(
        EmailMessage(
            message_id="unrelated",
            thread_id="mixed",
            sender="tickets@labeled.example",
            date=OUTREACH_SENT_AT,
            subject="Other",
        )
    )
    query = NEW_THREAD_QUERY.replace("20260708", "20260707")
    gmail = FakeGmail(
        search_results_by_query={query: list(messages)},
        messages=messages,
        threads=threads,
    )
    with (
        patch("smokescreen.jobs.poll.utc_now", return_value=OUTREACH_SENT_AT),
        patch("smokescreen.jobs.poll.log.info") as info,
    ):
        assert run_poll(settings, registry, store, gmail) == []
    reasons = {
        call.kwargs["thread_id"]: call.kwargs["reason"]
        for call in info.call_args_list
        if call.args[0] == "poll_new_thread_unmatched"
    }
    assert reasons == {
        "early": "before_cycle_start",
        "undated": "no_date",
        "shared": "ambiguous_broker",
        "own": "only_own_messages",
        "mixed": "no_broker",
    }
    assert sorted(gmail.fetched_threads) == sorted(reasons)
    assert not gmail.labeled_threads
    assert not gmail.sent_messages
    store.close()


def test_new_thread_fetch_failure_does_not_skip_other_threads(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    _seed_store(store)
    reply = EmailMessage(
        message_id="reply",
        thread_id="new",
        sender="tickets@labeled.example",
        subject="Personal Data Deletion Request",
        date=OUTREACH_SENT_AT,
    )
    gmail = FakeGmail(
        search_results_by_query={NEW_THREAD_QUERY: ["broken", "reply"]},
        messages={"broken": EmailMessage(thread_id="broken"), "reply": reply},
    )

    def fetch(thread_id):
        if thread_id == "broken":
            raise RuntimeError("unavailable")
        return [reply] if thread_id == "new" else []

    with (
        patch("smokescreen.jobs.poll.utc_now", return_value=OUTREACH_SENT_AT),
        patch.object(gmail, "get_thread", side_effect=fetch),
        patch("smokescreen.jobs.poll.log.warning") as warning,
    ):
        assert run_poll(settings, _registry(), store, gmail) == ["labeled"]
    warning.assert_any_call(
        "poll_new_thread_scan_failed", thread_id="broken", error="unavailable"
    )
    assert store.get("labeled").thread_ids == ["thread-labeled", "new"]
    store.close()


def test_new_thread_search_failure_keeps_poll_and_timeouts(tmp_path):
    settings = _settings(tmp_path, poll_label="")
    store = SQLiteStore(settings.sqlite_path)
    _seed_labeled_reply(store)
    gmail = _labeled_reply_gmail()
    with (
        patch("smokescreen.jobs.poll.utc_now", return_value=OUTREACH_SENT_AT),
        patch.object(gmail, "search_thread_ids", side_effect=RuntimeError("offline")),
        patch("smokescreen.jobs.poll.log.warning") as warning,
        patch(
            "smokescreen.jobs.poll.run_timeout_escalation", return_value=[]
        ) as escalation,
    ):
        assert run_poll(settings, _registry(), store, gmail) == ["labeled"]
    escalation.assert_called_once()
    warning.assert_any_call("poll_new_thread_scan_failed", error="offline")
    store.close()


def test_poll_label_scopes_active_threads(tmp_path):
    settings = _settings(tmp_path, poll_label="custom-label")
    store = SQLiteStore(settings.sqlite_path)
    _seed_store(store)
    gmail = FakeGmail(
        search_results_by_query={"label:custom-label": ["msg-labeled"]},
        messages={
            "msg-labeled": EmailMessage(
                message_id="msg-labeled",
                thread_id="thread-labeled",
            )
        },
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Re: request",
                    body="We need more context.",
                )
            ],
            "thread-unlabeled": [
                EmailMessage(
                    message_id="reply-unlabeled",
                    thread_id="thread-unlabeled",
                    sender="privacy@unlabeled.example",
                    subject="Re: request",
                    body="We need more context.",
                )
            ],
        },
    )

    processed = run_poll(settings, _registry(), store, gmail=gmail)

    assert processed == ["labeled"]
    assert gmail.searches == [
        "label:custom-label",
        NEW_THREAD_QUERY,
        f"in:inbox from:unlabeled.example {OUTREACH_AFTER_QUERY}",
    ]
    assert gmail.fetched_threads == ["thread-labeled"]
    assert store.get("labeled").status == BrokerStatus.NEEDS_MANUAL
    assert store.get("unlabeled").status == BrokerStatus.INITIAL_SENT
    store.close()


def test_poll_processes_oldest_of_60_labeled_threads(tmp_path):
    settings = _settings(tmp_path, poll_label="custom-label")
    store = SQLiteStore(settings.sqlite_path)
    _seed_store(store)
    with patch("smokescreen.email.client.build"):
        gmail = GmailClient(None)
    messages = gmail._service.users().messages()
    matches = [{"id": str(i), "threadId": f"thread-{i}"} for i in range(59)]
    matches.append({"id": "sent-labeled", "threadId": "thread-labeled"})
    messages.list.return_value.execute.side_effect = [
        {"messages": matches[:50], "nextPageToken": "older"},
        {"messages": matches[50:]},
        {},  # Domain search for the unlabeled broker.
    ]
    reply = EmailMessage(
        message_id="reply-labeled",
        thread_id="thread-labeled",
        sender="privacy@external.example",
        subject="Re: request",
        body="We need more context.",
    )
    with patch.object(gmail, "get_thread", return_value=[reply]) as get_thread:
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    assert processed == ["labeled"]
    get_thread.assert_called_once_with("thread-labeled")
    assert store.get("labeled").status == BrokerStatus.NEEDS_MANUAL
    store.close()


def test_poll_label_search_warns_at_page_limit(tmp_path):
    settings = _settings(tmp_path, poll_label="custom-label")
    with patch("smokescreen.email.client.build"):
        gmail = GmailClient(None)
    messages = gmail._service.users().messages()
    messages.list.return_value.execute.side_effect = [
        {"messages": [{"id": str(i), "threadId": str(i)}], "nextPageToken": "more"}
        for i in range(100)
    ]
    with patch("smokescreen.jobs.poll.log") as log:
        assert _poll_label_thread_ids(settings, gmail) == {str(i) for i in range(100)}

    counts = dict(page_count=100, message_count=100, thread_count=100)
    log.warning.assert_called_once_with(
        "poll_label_search_truncated", poll_label="custom-label", **counts
    )
    log.info.assert_any_call(
        "poll_label_threads",
        poll_label="custom-label",
        query="label:custom-label",
        **counts,
    )


def test_blank_poll_label_keeps_thread_only_polling(tmp_path):
    settings = _settings(tmp_path, poll_label="")
    store = SQLiteStore(settings.sqlite_path)
    _seed_store(store)
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Re: request",
                    body="We need more context.",
                )
            ],
            "thread-unlabeled": [
                EmailMessage(
                    message_id="reply-unlabeled",
                    thread_id="thread-unlabeled",
                    sender="privacy@unlabeled.example",
                    subject="Re: request",
                    body="We need more context.",
                )
            ],
        }
    )

    processed = run_poll(settings, _registry(), store, gmail=gmail)

    assert processed == ["labeled", "unlabeled"]
    assert gmail.searches == [NEW_THREAD_QUERY]
    assert gmail.fetched_threads == ["thread-labeled", "thread-unlabeled"]
    store.close()


def test_poll_label_query_quotes_labels_with_spaces():
    assert _poll_label_query("privacy replies") == 'label:"privacy replies"'


def test_new_thread_discovered_appended_to_thread_ids_not_overwriting(tmp_path):
    settings = _settings(
        tmp_path,
        anthropic_api_key="test-key",
        poll_label="custom-label",
    )
    store = SQLiteStore(settings.sqlite_path)
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-original",
            last_message_id="sent-original",
            state_history=_initial_sent_history("sent-original"),
        )
    )
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        search_results_by_query={
            "label:custom-label": ["msg-other"],
            f"in:inbox from:labeled.example {OUTREACH_AFTER_QUERY}": ["reply-alt"],
        },
        messages={
            "msg-other": EmailMessage(
                message_id="msg-other",
                thread_id="thread-other",
            ),
            "reply-alt": EmailMessage(
                message_id="reply-alt",
                thread_id="thread-alt",
                sender="Support <case@notifications.labeled.example>",
                subject="Re: request",
                body="Your opt-out request is complete.",
                date=OUTREACH_SENT_AT + timedelta(hours=1),
                in_reply_to="sent-original",
            ),
        },
        threads={
            "thread-alt": [
                EmailMessage(
                    message_id="reply-alt",
                    thread_id="thread-alt",
                    sender="Support <case@notifications.labeled.example>",
                    subject="Re: request",
                    body="Your opt-out request is complete.",
                    date=OUTREACH_SENT_AT + timedelta(hours=1),
                    in_reply_to="sent-original",
                )
            ]
        },
    )
    anthropic_client = _mock_anthropic("COMPLETED")

    with patch("smokescreen.jobs.poll.Anthropic") as anthropic:
        anthropic.return_value = anthropic_client
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    assert processed == ["labeled"]
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.COMPLETED
    assert updated.thread_id == "thread-original"
    assert updated.thread_ids == ["thread-original", "thread-alt"]
    assert updated.last_message_id == "reply-alt"
    assert _history_tuples(updated) == [
        (
            "PENDING",
            "INITIAL_SENT",
            "initial opt-out request sent",
            "sent-original",
        ),
        (
            "INITIAL_SENT",
            "COMPLETED",
            "broker completed deletion",
            "reply-alt",
        ),
    ]
    assert gmail.fetched_threads == ["thread-alt"]
    assert gmail.labeled_threads == [("thread-alt", "custom-label")]
    assert store.list_pending_whitelist(PendingWhitelistStatus.PENDING) == []
    anthropic_client.messages.create.assert_called_once()
    store.close()


def test_poll_processes_reply_from_alternate_sender_matching_domain(tmp_path):
    settings = _settings(
        tmp_path,
        anthropic_api_key="test-key",
        poll_label="",
    )
    store = SQLiteStore(settings.sqlite_path)
    _seed_labeled_reply(store)
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="sent-labeled",
                    thread_id="thread-labeled",
                    sender="me@example.com",
                    subject="Opt out request",
                    body="Please remove me.",
                ),
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="no-reply@notifications.labeled.example",
                    subject="Re: request",
                    body="Your opt-out request is complete.",
                ),
            ]
        }
    )
    anthropic_client = _mock_anthropic("COMPLETED")

    with patch("smokescreen.jobs.poll.Anthropic") as anthropic:
        anthropic.return_value = anthropic_client
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    assert processed == ["labeled"]
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.COMPLETED
    assert updated.last_message_id == "reply-labeled"
    assert store.list_pending_whitelist(PendingWhitelistStatus.PENDING) == []
    anthropic_client.messages.create.assert_called_once()
    store.close()


def test_late_reply_in_current_cycle_processed_correctly(tmp_path):
    settings = _settings(
        tmp_path,
        anthropic_api_key="test-key",
        poll_label="",
    )
    store = SQLiteStore(settings.sqlite_path)
    current_cycle_start = OUTREACH_SENT_AT - timedelta(days=45)
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-labeled",
            last_message_id="sent-labeled",
            state_history=_initial_sent_history(
                "sent-labeled",
                at=current_cycle_start,
            ),
        )
    )
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="sent-labeled",
                    thread_id="thread-labeled",
                    sender="me@example.com",
                    subject="Opt out request",
                    body="Please remove me.",
                    date=current_cycle_start,
                ),
                EmailMessage(
                    message_id="reply-late",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Re: request",
                    body="Your opt-out request is complete.",
                    date=OUTREACH_SENT_AT,
                ),
            ]
        }
    )
    anthropic_client = _mock_anthropic("COMPLETED")

    with patch("smokescreen.jobs.poll.Anthropic") as anthropic:
        anthropic.return_value = anthropic_client
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    updated = store.get("labeled")
    assert processed == ["labeled"]
    assert updated.status == BrokerStatus.COMPLETED
    assert updated.last_message_id == "reply-late"
    anthropic_client.messages.create.assert_called_once()
    store.close()


def test_multiple_threads_in_current_cycle_all_polled(tmp_path):
    settings = _settings(
        tmp_path,
        anthropic_api_key="test-key",
        poll_label="",
    )
    store = SQLiteStore(settings.sqlite_path)
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-primary",
            thread_ids=["thread-primary", "thread-alt"],
            last_message_id="sent-primary",
            state_history=_initial_sent_history("sent-primary"),
        )
    )
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-primary": [
                EmailMessage(
                    message_id="sent-primary",
                    thread_id="thread-primary",
                    sender="me@example.com",
                    subject="Opt out request",
                    body="Please remove me.",
                )
            ],
            "thread-alt": [
                EmailMessage(
                    message_id="reply-alt",
                    thread_id="thread-alt",
                    sender="privacy@labeled.example",
                    subject="Re: request",
                    body="Your opt-out request is complete.",
                )
            ],
        }
    )
    anthropic_client = _mock_anthropic("COMPLETED")

    with patch("smokescreen.jobs.poll.Anthropic") as anthropic:
        anthropic.return_value = anthropic_client
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    updated = store.get("labeled")
    assert processed == ["labeled"]
    assert gmail.fetched_threads == ["thread-primary", "thread-alt"]
    assert updated.status == BrokerStatus.COMPLETED
    assert updated.thread_id == "thread-primary"
    assert updated.thread_ids == ["thread-primary", "thread-alt"]
    assert updated.last_message_id == "reply-alt"
    anthropic_client.messages.create.assert_called_once()
    store.close()


def test_poll_updates_last_message_id_after_alternate_sender_reply(tmp_path):
    settings = _settings(
        tmp_path,
        anthropic_api_key="test-key",
        poll_label="custom-label",
    )
    store = SQLiteStore(settings.sqlite_path)
    store.set_verification_profile(
        VerificationProfile(
            home_addresses=[
                VerificationAddress(
                    street="1 Main St",
                    city="Springfield",
                    state="CA",
                    zip="90210",
                    country="US",
                )
            ]
        )
    )
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-original",
            last_message_id="sent-original",
            state_history=_initial_sent_history("sent-original"),
        )
    )
    gmail = FakeGmail(
        search_results_by_query={
            "label:custom-label": ["msg-other"],
            f"in:inbox from:labeled.example {OUTREACH_AFTER_QUERY}": ["reply-alt"],
        },
        messages={
            "msg-other": EmailMessage(
                message_id="msg-other",
                thread_id="thread-other",
            ),
            "reply-alt": EmailMessage(
                message_id="reply-alt",
                thread_id="thread-alt",
                sender="Support <case@notifications.labeled.example>",
                subject="Identity verification",
                body="Please send your home address.",
                date=OUTREACH_SENT_AT + timedelta(hours=1),
                in_reply_to="sent-original",
            ),
        },
        threads={
            "thread-alt": [
                EmailMessage(
                    message_id="reply-alt",
                    thread_id="thread-alt",
                    sender="Support <case@notifications.labeled.example>",
                    subject="Identity verification",
                    body="Please send your home address.",
                    date=OUTREACH_SENT_AT + timedelta(hours=1),
                    in_reply_to="sent-original",
                )
            ]
        },
    )
    anthropic_client = _mock_anthropic(_info_request_response(["home_address"]))

    with patch("smokescreen.jobs.poll.Anthropic") as anthropic:
        anthropic.return_value = anthropic_client
        first = run_poll(settings, _registry(), store, gmail=gmail)
        second = run_poll(settings, _registry(), store, gmail=gmail)

    assert first == ["labeled"]
    assert second == []
    assert len(gmail.sent_messages) == 1
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.FOLLOW_UP_SENT
    assert updated.thread_id == "thread-original"
    assert updated.thread_ids == ["thread-original", "thread-alt"]
    assert updated.last_message_id == "reply-alt"
    assert anthropic_client.messages.create.call_count == 2
    store.close()


def test_domain_search_filters_by_outreach_date(tmp_path):
    settings = _settings(tmp_path, poll_label="custom-label")
    store = SQLiteStore(settings.sqlite_path)
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-original",
            last_message_id="sent-original",
            state_history=_initial_sent_history("sent-original"),
        )
    )
    gmail = FakeGmail(
        search_results_by_query={"label:custom-label": ["msg-other"]},
        messages={
            "msg-other": EmailMessage(
                message_id="msg-other",
                thread_id="thread-other",
            )
        },
    )

    processed = run_poll(settings, _registry(), store, gmail=gmail)

    assert processed == []
    assert f"in:inbox from:labeled.example {OUTREACH_AFTER_QUERY}" in gmail.searches
    store.close()


def test_alternate_sender_uses_current_cycle_start_as_cutoff(tmp_path):
    settings = _settings(tmp_path, poll_label="")
    store = SQLiteStore(settings.sqlite_path)
    prior_start = OUTREACH_SENT_AT - timedelta(days=40)
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-current",
            last_message_id="sent-current",
            state_history=[
                StateTransition(
                    from_status="PENDING",
                    to_status="INITIAL_SENT",
                    transitioned_at=prior_start,
                    reason="initial opt-out request sent",
                    message_id="sent-prior",
                ),
                StateTransition(
                    from_status="PENDING",
                    to_status="INITIAL_SENT",
                    transitioned_at=OUTREACH_SENT_AT,
                    reason="initial opt-out request sent",
                    message_id="sent-current",
                ),
            ],
        )
    )
    gmail = FakeGmail(
        threads={
            "thread-current": [
                EmailMessage(
                    message_id="sent-current",
                    thread_id="thread-current",
                    sender="me@example.com",
                    subject="Opt out request",
                    body="Please remove me.",
                    date=OUTREACH_SENT_AT,
                )
            ]
        }
    )

    processed = run_poll(settings, _registry(), store, gmail=gmail)

    assert processed == []
    assert f"in:inbox from:labeled.example {OUTREACH_AFTER_QUERY}" in gmail.searches
    store.close()


def test_alternate_sender_cutoff_fallback_when_no_state_history(tmp_path):
    settings = _settings(tmp_path, poll_label="")
    store = SQLiteStore(settings.sqlite_path)
    created_at = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-current",
            last_message_id="sent-current",
            created_at=created_at,
            updated_at=created_at,
        )
    )
    gmail = FakeGmail(
        threads={
            "thread-current": [
                EmailMessage(
                    message_id="sent-current",
                    thread_id="thread-current",
                    sender="me@example.com",
                    subject="Opt out request",
                    body="Please remove me.",
                    date=created_at,
                )
            ]
        }
    )

    with patch(
        "smokescreen.jobs.poll.utc_now", return_value=created_at + timedelta(days=1)
    ):
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    assert processed == []
    assert "in:inbox from:labeled.example after:20260701" in gmail.searches
    store.close()


def test_domain_match_validates_in_reply_to_header(tmp_path):
    settings = _settings(
        tmp_path,
        anthropic_api_key="test-key",
        poll_label="",
    )
    store = SQLiteStore(settings.sqlite_path)
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-original",
            last_message_id="sent-original",
            state_history=_initial_sent_history("sent-original"),
        )
    )
    gmail = FakeGmail(
        search_results_by_query={
            f"in:inbox from:labeled.example {OUTREACH_AFTER_QUERY}": ["reply-alt"],
        },
        messages={
            "reply-alt": EmailMessage(
                message_id="reply-alt",
                thread_id="thread-alt",
                sender="Support <case@notifications.labeled.example>",
                subject="Re: request",
                body="Your opt-out request is complete.",
                date=OUTREACH_SENT_AT + timedelta(minutes=5),
                in_reply_to="sent-original",
            ),
        },
        threads={
            "thread-original": [
                EmailMessage(
                    message_id="sent-original",
                    thread_id="thread-original",
                    sender="me@example.com",
                    subject="Opt out request",
                    body="Please remove me.",
                )
            ],
            "thread-alt": [
                EmailMessage(
                    message_id="reply-alt",
                    thread_id="thread-alt",
                    sender="Support <case@notifications.labeled.example>",
                    subject="Re: request",
                    body="Your opt-out request is complete.",
                    date=OUTREACH_SENT_AT + timedelta(minutes=5),
                    in_reply_to="sent-original",
                )
            ],
        },
    )
    anthropic_client = _mock_anthropic("COMPLETED")

    with patch("smokescreen.jobs.poll.Anthropic") as anthropic:
        anthropic.return_value = anthropic_client
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    updated = store.get("labeled")
    assert processed == ["labeled"]
    assert updated.status == BrokerStatus.COMPLETED
    assert updated.thread_id == "thread-original"
    assert updated.thread_ids == ["thread-original", "thread-alt"]
    anthropic_client.messages.create.assert_called_once()
    store.close()


def test_domain_match_rejected_when_before_outreach_date(tmp_path):
    settings = _settings(
        tmp_path,
        anthropic_api_key="test-key",
        poll_label="",
    )
    store = SQLiteStore(settings.sqlite_path)
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-original",
            last_message_id="sent-original",
            state_history=_initial_sent_history("sent-original"),
        )
    )
    gmail = FakeGmail(
        search_results_by_query={
            f"in:inbox from:labeled.example {OUTREACH_AFTER_QUERY}": ["old-reply"],
        },
        messages={
            "old-reply": EmailMessage(
                message_id="old-reply",
                thread_id="thread-old",
                sender="Support <case@notifications.labeled.example>",
                subject="Re: old request",
                body="Please send your home address.",
                date=OUTREACH_SENT_AT - timedelta(minutes=1),
                in_reply_to="sent-original",
            ),
        },
    )
    anthropic_client = _mock_anthropic("COMPLETED")

    with patch("smokescreen.jobs.poll.Anthropic") as anthropic:
        anthropic.return_value = anthropic_client
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    updated = store.get("labeled")
    assert processed == []
    assert updated.status == BrokerStatus.INITIAL_SENT
    assert updated.thread_id == "thread-original"
    anthropic_client.messages.create.assert_not_called()
    store.close()


def test_reply_from_prior_cycle_not_processed_and_not_corrupting(tmp_path):
    settings = _settings(
        tmp_path,
        anthropic_api_key="test-key",
        poll_label="",
    )
    store = SQLiteStore(settings.sqlite_path)
    prior_start = OUTREACH_SENT_AT - timedelta(days=45)
    prior_end = OUTREACH_SENT_AT - timedelta(days=15)
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-current",
            thread_ids=["thread-current"],
            last_message_id="sent-current",
            state_history=[
                StateTransition(
                    from_status="PENDING",
                    to_status="INITIAL_SENT",
                    transitioned_at=prior_start,
                    reason="initial opt-out request sent",
                    message_id="sent-prior",
                ),
                StateTransition(
                    from_status="INITIAL_SENT",
                    to_status="COMPLETED",
                    transitioned_at=prior_end,
                    reason="broker completed deletion",
                    message_id="reply-prior-complete",
                ),
                StateTransition(
                    from_status="PENDING",
                    to_status="INITIAL_SENT",
                    transitioned_at=OUTREACH_SENT_AT,
                    reason="initial opt-out request sent",
                    message_id="sent-current",
                ),
            ],
            thread_history=[
                ThreadHistoryEntry(
                    cycle_number=1,
                    thread_ids=["thread-prior"],
                    started_at=prior_start,
                    ended_at=prior_end,
                    final_status="COMPLETED",
                )
            ],
        )
    )
    gmail = FakeGmail(
        search_results_by_query={
            f"in:inbox from:labeled.example {OUTREACH_AFTER_QUERY}": [
                "reply-prior-late"
            ],
        },
        messages={
            "reply-prior-late": EmailMessage(
                message_id="reply-prior-late",
                thread_id="thread-prior",
                sender="Support <case@notifications.labeled.example>",
                subject="Re: old request",
                body="Your old request was completed.",
                date=OUTREACH_SENT_AT + timedelta(hours=1),
                in_reply_to="sent-prior",
            ),
        },
        threads={
            "thread-current": [
                EmailMessage(
                    message_id="sent-current",
                    thread_id="thread-current",
                    sender="me@example.com",
                    subject="New opt out request",
                    body="Please remove me again.",
                    date=OUTREACH_SENT_AT,
                )
            ]
        },
    )
    anthropic_client = _mock_anthropic("COMPLETED")

    with (
        patch("smokescreen.jobs.poll.Anthropic") as anthropic,
        patch("smokescreen.jobs.poll.log") as log,
    ):
        anthropic.return_value = anthropic_client
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    updated = store.get("labeled")
    assert processed == []
    assert updated.status == BrokerStatus.INITIAL_SENT
    assert updated.thread_id == "thread-current"
    assert updated.thread_ids == ["thread-current"]
    assert updated.last_message_id == "sent-current"
    assert any(
        call.args and call.args[0] == "poll_domain_match_prior_cycle"
        for call in log.info.call_args_list
    )
    anthropic_client.messages.create.assert_not_called()
    store.close()


def test_domain_match_rejected_when_no_matching_in_reply_to(tmp_path):
    settings = _settings(
        tmp_path,
        anthropic_api_key="test-key",
        poll_label="",
    )
    store = SQLiteStore(settings.sqlite_path)
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-original",
            last_message_id="sent-original",
            state_history=_initial_sent_history("sent-original"),
        )
    )
    gmail = FakeGmail(
        search_results_by_query={
            f"in:inbox from:labeled.example {OUTREACH_AFTER_QUERY}": [
                "unrelated-reply"
            ],
        },
        messages={
            "unrelated-reply": EmailMessage(
                message_id="unrelated-reply",
                thread_id="thread-unrelated",
                sender="Support <case@notifications.labeled.example>",
                subject="Re: old request",
                body="Please send your home address.",
                date=OUTREACH_SENT_AT + timedelta(minutes=5),
                in_reply_to="historical-message",
            ),
        },
        threads={
            "thread-original": [
                EmailMessage(
                    message_id="sent-original",
                    thread_id="thread-original",
                    sender="me@example.com",
                    subject="Opt out request",
                    body="Please remove me.",
                    rfc_message_id="<sent-original@example.com>",
                )
            ],
        },
    )
    anthropic_client = _mock_anthropic("COMPLETED")

    with patch("smokescreen.jobs.poll.Anthropic") as anthropic:
        anthropic.return_value = anthropic_client
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    updated = store.get("labeled")
    assert processed == []
    assert updated.status == BrokerStatus.INITIAL_SENT
    assert updated.thread_id == "thread-original"
    anthropic_client.messages.create.assert_not_called()
    store.close()


def test_domain_match_does_not_overwrite_thread_id_when_validation_fails(tmp_path):
    settings = _settings(
        tmp_path,
        anthropic_api_key="test-key",
        poll_label="",
    )
    store = SQLiteStore(settings.sqlite_path)
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-original",
            last_message_id="sent-original",
            state_history=_initial_sent_history("sent-original"),
        )
    )
    gmail = FakeGmail(
        search_results_by_query={
            f"in:inbox from:labeled.example {OUTREACH_AFTER_QUERY}": ["bad-reply"],
        },
        messages={
            "bad-reply": EmailMessage(
                message_id="bad-reply",
                thread_id="thread-alt",
                sender="Support <case@notifications.labeled.example>",
                subject="Re: old request",
                body="Please send your home address.",
                date=OUTREACH_SENT_AT + timedelta(minutes=5),
            ),
        },
    )
    anthropic_client = _mock_anthropic("COMPLETED")

    with patch("smokescreen.jobs.poll.Anthropic") as anthropic:
        anthropic.return_value = anthropic_client
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    updated = store.get("labeled")
    assert processed == []
    assert updated.thread_id == "thread-original"
    assert updated.last_message_id == "sent-original"
    anthropic_client.messages.create.assert_not_called()
    store.close()


def test_poll_thread_not_in_label_logs_at_info_level(tmp_path):
    settings = _settings(tmp_path, poll_label="custom-label")
    store = SQLiteStore(settings.sqlite_path)
    _seed_labeled_reply(store)
    gmail = FakeGmail(
        search_results_by_query={"label:custom-label": ["msg-other"]},
        messages={
            "msg-other": EmailMessage(
                message_id="msg-other",
                thread_id="thread-other",
            )
        },
    )

    with patch("smokescreen.jobs.poll.log") as log:
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    assert processed == []
    log.info.assert_any_call(
        "poll_thread_not_in_label",
        broker_id="labeled",
        thread_id="thread-labeled",
        poll_label="custom-label",
    )
    log.debug.assert_not_called()
    store.close()


def test_run_poll_defaults_to_gemini_provider(tmp_path):
    settings = Settings(
        sqlite_path=tmp_path / "test.db",
        sender_email="me@example.com",
        sender_name="Test User",
        dry_run=False,
        gemini_project="vertex-project",
        gemini_location="global",
        poll_label="",
    )
    store = SQLiteStore(settings.sqlite_path)
    _seed_labeled_reply(store)
    gmail = _labeled_reply_gmail()
    gemini_classifier = _mock_gemini("ACKNOWLEDGMENT")

    with (
        patch("smokescreen.jobs.poll.Anthropic") as anthropic,
        patch("smokescreen.jobs.poll.genai.Client") as gemini_client,
    ):
        gemini_client.return_value = gemini_classifier
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    assert processed == ["labeled"]
    anthropic.assert_not_called()
    gemini_client.assert_called_once_with(
        vertexai=True,
        project="vertex-project",
        location="global",
    )
    assert (
        gemini_classifier.models.generate_content.call_args.kwargs["model"]
        == "gemini-3.1-flash-lite"
    )
    store.close()


def test_run_poll_accepts_explicit_anthropic_provider(tmp_path):
    settings = _settings(
        tmp_path,
        ai_provider="anthropic",
        anthropic_api_key="test-key",
        poll_label="",
    )
    store = SQLiteStore(settings.sqlite_path)
    _seed_labeled_reply(store)
    gmail = _labeled_reply_gmail()
    anthropic_client = _mock_anthropic("ACKNOWLEDGMENT")

    with (
        patch("smokescreen.jobs.poll.Anthropic") as anthropic,
        patch("smokescreen.jobs.poll.genai.Client") as gemini_client,
    ):
        anthropic.return_value = anthropic_client
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    assert processed == ["labeled"]
    anthropic.assert_called_once_with(api_key="test-key")
    gemini_client.assert_not_called()
    store.close()


def test_run_poll_uses_gemini_provider(tmp_path):
    settings = _settings(
        tmp_path,
        ai_provider="gemini",
        gemini_project="vertex-project",
        gemini_location="global",
        poll_label="",
    )
    store = SQLiteStore(settings.sqlite_path)
    _seed_labeled_reply(store)
    gmail = _labeled_reply_gmail()
    gemini_classifier = _mock_gemini("ACKNOWLEDGMENT")

    with (
        patch("smokescreen.jobs.poll.Anthropic") as anthropic,
        patch("smokescreen.jobs.poll.genai.Client") as genai_client,
    ):
        genai_client.return_value = gemini_classifier
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    assert processed == ["labeled"]
    anthropic.assert_not_called()
    genai_client.assert_called_once_with(
        vertexai=True,
        project="vertex-project",
        location="global",
    )
    call = gemini_classifier.models.generate_content.call_args.kwargs
    assert call["model"] == "gemini-3.1-flash-lite"
    assert "We received your request." in call["contents"]
    store.close()


def test_process_thread_marks_manual_without_anthropic_key(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record()
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Re: request",
                    body="We need more context.",
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=None,
    )

    assert processed is True
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.NEEDS_MANUAL
    assert updated.previous_status == BrokerStatus.INITIAL_SENT
    assert updated.notes == "No Anthropic API key configured"
    assert updated.needs_manual_reason is not None
    assert updated.needs_manual_reason.reason_code == "other"
    assert (
        updated.needs_manual_reason.short_summary == "No Anthropic API key configured"
    )
    assert updated.needs_manual_reason.broker_reply_excerpt == "We need more context."
    assert store.list_pending_whitelist(PendingWhitelistStatus.PENDING) == []
    assert gmail.sent_messages == []
    store.close()


def test_process_thread_persists_manual_review_reply_details(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    record.notes = "stale review note"
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Portal action required",
                    body="Please log in to our privacy portal to finish the opt-out.",
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=_mock_anthropic("NEEDS_MANUAL"),
    )

    assert processed is True
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.NEEDS_MANUAL
    assert updated.last_message_id == "reply-labeled"
    assert updated.previous_status == BrokerStatus.AWAITING_RESPONSE
    assert (
        updated.notes == "Subject: Portal action required\n\n"
        "Please log in to our privacy portal to finish the opt-out."
    )
    assert updated.needs_manual_reason is not None
    assert updated.needs_manual_reason.reason_code == "classifier_returned_needs_manual"
    assert updated.needs_manual_reason.broker_reply_excerpt == (
        "Please log in to our privacy portal to finish the opt-out."
    )
    assert (
        updated.needs_manual_reason.classifier_output["classification"]
        == "NEEDS_MANUAL"
    )
    store.close()


def test_broker_reply_excerpt_uses_parsed_reply(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Re: request",
                    body=(
                        "Please upload a signed authorization form.\n\n"
                        "On Sat, Jul 4, 2026 at 1:53 PM "
                        "Mark Derdzinski <mark@example.com> wrote:\n"
                        "> Please delete my profile.\n"
                        "> This is the original outreach."
                    ),
                )
            ]
        }
    )
    anthropic_client = _mock_anthropic("NEEDS_MANUAL")

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=anthropic_client,
    )

    assert processed is True
    updated = store.get("labeled")
    assert updated.needs_manual_reason is not None
    assert (
        updated.needs_manual_reason.broker_reply_excerpt
        == "Please upload a signed authorization form."
    )
    assert "Please delete my profile" not in (
        updated.needs_manual_reason.broker_reply_excerpt
    )
    classifier_prompt = anthropic_client.messages.create.call_args.kwargs["messages"][
        0
    ]["content"]
    assert "Please upload a signed authorization form." in classifier_prompt
    assert "Please delete my profile" not in classifier_prompt
    store.close()


def test_excerpt_uses_classifier_other_details_when_present(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Re: request",
                    body=(
                        "THIS EMAIL RESPONSE IS AN AUTOREPLY\n\n"
                        "Please use our portal links for any support request."
                    ),
                )
            ]
        }
    )
    anthropic_client = _mock_anthropic(
        '{"classification":"NEEDS_MANUAL",'
        '"requested_fields":[],'
        '"other_details":"Middle initial, additional addresses, phone numbers, '
        'emails, and usernames."}'
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=anthropic_client,
    )

    assert processed is True
    updated = store.get("labeled")
    assert updated.needs_manual_reason is not None
    assert updated.needs_manual_reason.broker_reply_excerpt == (
        "Classifier summary: Middle initial, additional addresses, phone "
        "numbers, emails, and usernames."
    )
    assert updated.needs_manual_reason.classifier_output["other_details"] == (
        "Middle initial, additional addresses, phone numbers, emails, and usernames."
    )
    store.close()


def test_excerpt_skips_autoreply_boilerplate():
    message = EmailMessage(
        subject="Re: request",
        body=(
            "THIS EMAIL RESPONSE IS AN AUTOREPLY\n\n"
            "https://portal.example/privacy\n"
            "https://portal.example/opt-out\n\n"
            "-----\n"
            "Please complete the opt-out in the privacy portal."
        ),
    )

    assert (
        _broker_reply_excerpt(message)
        == "Please complete the opt-out in the privacy portal."
    )


def test_excerpt_skips_satisfaction_survey_wrapper():
    message = EmailMessage(
        subject="Re: request",
        body=(
            "How would you rate our support?\n\n"
            "Please take a moment to answer our customer satisfaction survey.\n\n"
            "## In replies all text above this line is added to the ticket ##\n"
            "Middle initial, additional addresses, phone numbers, emails, and "
            "usernames."
        ),
    )

    assert _broker_reply_excerpt(message) == (
        "Middle initial, additional addresses, phone numbers, emails, and usernames."
    )


def test_excerpt_skips_ticketing_separator_and_shows_quoted_content():
    message = EmailMessage(
        subject="Re: request",
        body=(
            "Please reply above this line.\n\n"
            "## In replies all text above this line is added to the ticket ##\n"
            "> Please provide the phone numbers and email aliases on the listing.\n"
            "> We cannot process the request without them."
        ),
    )

    assert _broker_reply_excerpt(message) == (
        "Please provide the phone numbers and email aliases on the listing.\n"
        "We cannot process the request without them."
    )


def test_excerpt_max_1500_chars():
    message = EmailMessage(subject="Re: request", body="x" * 1600)

    assert _broker_reply_excerpt(message) == "x" * 1500


def test_raw_reply_body_stored_on_needs_manual_reason(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    raw_body = (
        "Please log in to our privacy portal to finish the opt-out.\n\n"
        "On Sat, Jul 4, 2026 at 1:53 PM Mark Derdzinski <mark@example.com> wrote:\n"
        "> Please delete my profile."
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Re: request",
                    body=raw_body,
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=_mock_anthropic("NEEDS_MANUAL"),
    )

    assert processed is True
    updated = store.get("labeled")
    assert updated.needs_manual_reason is not None
    assert updated.needs_manual_reason.raw_reply_body == raw_body
    store.close()


def test_needs_manual_transition_records_previous_status(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.AWAITING_RESPONSE_PINGED)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Portal action required",
                    body="Please log in to our privacy portal to finish the opt-out.",
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=_mock_anthropic("NEEDS_MANUAL"),
    )

    assert processed is True
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.NEEDS_MANUAL
    assert updated.previous_status == BrokerStatus.AWAITING_RESPONSE_PINGED
    store.close()


def test_poll_processes_self_reply_when_bypass_enabled(tmp_path):
    settings = _settings(tmp_path, allow_self_reply=True)
    store = SQLiteStore(settings.sqlite_path)
    record = _record()
    store.upsert(record)
    store.add_whitelist(WhitelistEntry(broker_id="labeled", email="me@example.com"))
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="sent-labeled",
                    thread_id="thread-labeled",
                    sender="me@example.com",
                    subject="Opt out request",
                    body="Please remove me.",
                ),
                EmailMessage(
                    message_id="reply-self",
                    thread_id="thread-labeled",
                    sender="me@example.com",
                    subject="Re: request",
                    body="We received your request.",
                ),
            ]
        }
    )
    anthropic_client = _mock_anthropic("ACKNOWLEDGMENT")

    with patch("smokescreen.jobs.poll.log") as log:
        processed = _process_thread(
            settings=settings,
            record=record,
            broker_name="Labeled Broker",
            broker_email="privacy@labeled.example",
            store=store,
            gmail=gmail,
            ai_client=anthropic_client,
        )

    assert processed is True
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.AWAITING_RESPONSE
    assert updated.last_message_id == "reply-self"
    assert _history_tuples(updated) == [
        (
            "INITIAL_SENT",
            "AWAITING_RESPONSE",
            "broker acknowledged request",
            "reply-self",
        )
    ]
    anthropic_client.messages.create.assert_called_once()
    log.warning.assert_any_call(
        "self_reply_bypass_active",
        broker="labeled",
        sender="me@example.com",
    )
    store.close()


def test_retry_classification_after_our_reply_lands_in_awaiting_response(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.FOLLOW_UP_SENT)
    record.last_message_id = None
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="broker-ask",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Verification needed",
                    body="Please send your home address.",
                ),
                EmailMessage(
                    message_id="sent-home-address",
                    thread_id="thread-labeled",
                    sender="me@example.com",
                    subject="Re: Verification needed",
                    body="My home address is 123 Oak Street.",
                ),
            ]
        }
    )
    anthropic_client = _mock_anthropic("AWAITING_RESPONSE")

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=anthropic_client,
    )

    assert processed is True
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.AWAITING_RESPONSE
    assert updated.last_message_id == "broker-ask"
    assert gmail.sent_messages == []
    assert _history_tuples(updated) == [
        (
            "FOLLOW_UP_SENT",
            "AWAITING_RESPONSE",
            "broker acknowledged request",
            "broker-ask",
        )
    ]
    classifier_prompt = anthropic_client.messages.create.call_args.kwargs["messages"][
        0
    ]["content"]
    assert "[1] inbound from privacy@labeled.example" in classifier_prompt
    assert "[2] outbound from us" in classifier_prompt
    assert "full parsed body:\nPlease send your home address." in classifier_prompt
    assert "My home address is 123 Oak Street." in classifier_prompt
    store.close()


def test_poll_filters_self_reply_by_default(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record()
    store.upsert(record)
    store.add_whitelist(WhitelistEntry(broker_id="labeled", email="me@example.com"))
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="sent-labeled",
                    thread_id="thread-labeled",
                    sender="me@example.com",
                    subject="Opt out request",
                    body="Please remove me.",
                ),
                EmailMessage(
                    message_id="reply-self",
                    thread_id="thread-labeled",
                    sender="me@example.com",
                    subject="Re: request",
                    body="We received your request.",
                ),
            ]
        }
    )
    anthropic_client = _mock_anthropic("ACKNOWLEDGMENT")

    with patch("smokescreen.jobs.poll.log") as log:
        processed = _process_thread(
            settings=settings,
            record=record,
            broker_name="Labeled Broker",
            broker_email="privacy@labeled.example",
            store=store,
            gmail=gmail,
            ai_client=anthropic_client,
        )

    assert processed is False
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.INITIAL_SENT
    assert updated.last_message_id == "sent-labeled"
    assert store.list_pending_whitelist(PendingWhitelistStatus.PENDING) == []
    anthropic_client.messages.create.assert_not_called()
    log.warning.assert_not_called()
    store.close()


def test_process_thread_sends_follow_up_reply_from_verification_profile(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    store.set_verification_profile(
        VerificationProfile(
            home_addresses=[
                VerificationAddress(
                    street="1 Main St",
                    city="Springfield",
                    state="CA",
                    zip="90210",
                    country="US",
                )
            ],
            phone_numbers=["+1 555 0100"],
        )
    )
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Identity verification",
                    body="Please send your home address and phone number.",
                    has_attachments=True,
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=_mock_anthropic(
            _info_request_response(["home_address", "phone_number"])
        ),
    )

    assert processed is True
    assert len(gmail.sent_messages) == 1
    sent = gmail.sent_messages[0]
    assert sent["to"] == "privacy@labeled.example"
    assert sent["subject"] == "Re: Identity verification"
    assert sent["thread_id"] == "thread-labeled"
    assert "Home address: 1 Main St; Springfield, CA 90210; US" in sent["body"]
    assert "Phone number: +1 555 0100" in sent["body"]
    assert "attached" not in sent["body"].lower()
    assert "attachment_paths" not in sent
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.FOLLOW_UP_SENT
    assert updated.retries == 1
    assert updated.last_message_id == "reply-labeled"
    assert updated.requested_fields == ["home_address", "phone_number"]
    assert updated.missing_fields == []
    assert _history_tuples(updated) == [
        (
            "AWAITING_RESPONSE",
            "INFO_REQUESTED",
            "broker asked for verification info",
            "reply-labeled",
        ),
        (
            "INFO_REQUESTED",
            "FOLLOW_UP_SENT",
            "sent requested verification info",
            "reply-labeled",
        ),
    ]
    store.close()


def test_info_request_documents_available_auto_responds(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    store.set_verification_profile(
        VerificationProfile(
            documents=[
                VerificationDocument(
                    label="Utility Bill",
                    storage_note="Offline file cabinet",
                ),
                VerificationDocument(
                    label="Driver License",
                    storage_note="Physical wallet",
                ),
            ],
        )
    )
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Identity verification",
                    body="Please send proof of address and a copy of your ID.",
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=_mock_anthropic(_info_request_response(["documents"])),
    )

    assert processed is True
    assert len(gmail.sent_messages) == 1
    sent = gmail.sent_messages[0]
    assert sent["to"] == "privacy@labeled.example"
    assert sent["subject"] == "Re: Identity verification"
    assert sent["thread_id"] == "thread-labeled"
    assert (
        "Available documents on request: Utility Bill, Driver License" in sent["body"]
    )
    assert "Offline file cabinet" not in sent["body"]
    assert "Physical wallet" not in sent["body"]
    assert "attachment_paths" not in sent
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.FOLLOW_UP_SENT
    assert updated.requested_fields == ["documents"]
    assert updated.missing_fields == []
    assert updated.retries == 1
    store.close()


def test_info_request_max_retries_records_failed_transition(tmp_path):
    settings = _settings(tmp_path, max_retries=1)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.FOLLOW_UP_SENT)
    record.retries = 1
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="More info needed",
                    body="Please send your phone number.",
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=_mock_anthropic(_info_request_response(["phone_number"])),
    )

    assert processed is True
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.FAILED
    assert updated.notes == "Max retries exceeded"
    assert updated.last_message_id == "reply-labeled"
    assert _history_tuples(updated) == [
        (
            "FOLLOW_UP_SENT",
            "FAILED",
            "max retries exceeded",
            "reply-labeled",
        )
    ]
    store.close()


def test_composer_fallback_to_template_on_llm_failure(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    store.set_verification_profile(
        VerificationProfile(
            home_addresses=[
                VerificationAddress(
                    street="1 Main St",
                    city="Springfield",
                    state="CA",
                    zip="90210",
                    country="US",
                )
            ]
        )
    )
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Identity verification",
                    body="Please send your home address.",
                )
            ]
        }
    )
    client = _mock_anthropic_sequence([_info_request_response(["home_address"])])
    client.messages.create.side_effect = [
        _mock_anthropic_response(_info_request_response(["home_address"])),
        RuntimeError("timeout"),
    ]

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=client,
    )

    assert processed is True
    assert len(gmail.sent_messages) == 1
    sent = gmail.sent_messages[0]
    assert sent["subject"] == "Re: Identity verification"
    assert "Thank you for your response. As requested" in sent["body"]
    assert "Home address: 1 Main St; Springfield, CA 90210; US" in sent["body"]
    assert store.get("labeled").status == BrokerStatus.FOLLOW_UP_SENT
    store.close()


def test_rejected_transitions_to_needs_manual_broker_rejected(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Request rejected",
                    body="We cannot process this deletion request.",
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=_mock_anthropic("REJECTED"),
    )

    assert processed is True
    assert gmail.sent_messages == []
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.NEEDS_MANUAL
    assert updated.previous_status == BrokerStatus.AWAITING_RESPONSE
    assert updated.last_message_id == "reply-labeled"
    assert updated.needs_manual_reason is not None
    assert updated.needs_manual_reason.reason_code == "broker_rejected"
    assert updated.needs_manual_reason.short_summary == (
        "Broker rejected the deletion request. Review and choose to accept or escalate."
    )
    assert (
        updated.needs_manual_reason.broker_reply_excerpt
        == "We cannot process this deletion request."
    )
    assert updated.needs_manual_reason.classifier_output["classification"] == "REJECTED"
    assert updated.needs_manual_reason.missing_fields == []
    assert updated.needs_manual_reason.transitioned_at.tzinfo is not None
    assert _history_tuples(updated) == [
        (
            "AWAITING_RESPONSE",
            "NEEDS_MANUAL",
            "Broker rejected the deletion request. Review and choose to "
            "accept or escalate.",
            "reply-labeled",
        )
    ]
    store.close()


def test_second_rejection_after_rebuttal_transitions_to_terminal_rejected(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.REJECTED_REBUTTED)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Request still rejected",
                    body="We still reject this request.",
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=_mock_anthropic("REJECTED"),
    )

    assert processed is True
    assert gmail.sent_messages == []
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.REJECTED
    assert updated.last_message_id == "reply-labeled"
    assert _history_tuples(updated) == [
        (
            "REJECTED_REBUTTED",
            "REJECTED",
            "broker rejected after rebuttal",
            "reply-labeled",
        )
    ]
    store.close()


def test_info_request_documents_missing_needs_manual(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Identity verification",
                    body="Please send a copy of your ID.",
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=_mock_anthropic(_info_request_response(["documents"])),
    )

    assert processed is True
    assert gmail.sent_messages == []
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.NEEDS_MANUAL
    assert updated.requested_fields == ["documents"]
    assert updated.missing_fields == ["documents"]
    assert updated.needs_manual_reason is not None
    assert (
        updated.needs_manual_reason.reason_code == "documents_requested_none_available"
    )
    assert "documents-not-available" in updated.notes
    store.close()


def test_process_thread_info_request_missing_profile_field_needs_manual(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Identity verification",
                    body="Please send your phone number.",
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=_mock_anthropic(_info_request_response(["phone_number"])),
    )

    assert processed is True
    assert gmail.sent_messages == []
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.NEEDS_MANUAL
    assert updated.requested_fields == ["phone_number"]
    assert updated.missing_fields == ["phone_number"]
    assert updated.previous_status == BrokerStatus.AWAITING_RESPONSE
    assert updated.needs_manual_reason is not None
    assert updated.needs_manual_reason.reason_code == "info_request_missing_fields"
    assert updated.needs_manual_reason.missing_fields == ["phone_number"]
    assert (
        updated.needs_manual_reason.classifier_output["classification"]
        == "INFO_REQUEST"
    )
    assert "You are missing: Phone number" in updated.notes
    store.close()


def test_ledger_entry_created_on_needs_manual_transition(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Identity verification",
                    body="Please send your phone number.",
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=_mock_anthropic(_info_request_response(["phone_number"])),
    )

    assert processed is True
    entries = store.list_profile_gap_ledger()
    assert len(entries) == 1
    assert entries[0].broker_id == "labeled"
    assert entries[0].field_name == "phone_number"
    assert entries[0].ask_count == 1
    assert entries[0].first_asked_at == entries[0].last_asked_at
    store.close()


def test_ledger_entry_updated_on_repeat_broker_ask(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )

    for message_id in ("reply-one", "reply-two"):
        record = _record(status=BrokerStatus.AWAITING_RESPONSE)
        record.last_message_id = f"sent-{message_id}"
        store.upsert(record)
        gmail = FakeGmail(
            threads={
                "thread-labeled": [
                    EmailMessage(
                        message_id=message_id,
                        thread_id="thread-labeled",
                        sender="privacy@labeled.example",
                        subject="Identity verification",
                        body="Please send your phone number.",
                    )
                ]
            }
        )

        processed = _process_thread(
            settings=settings,
            record=record,
            broker_name="Labeled Broker",
            broker_email="privacy@labeled.example",
            store=store,
            gmail=gmail,
            ai_client=_mock_anthropic(_info_request_response(["phone_number"])),
        )
        assert processed is True

    entries = store.list_profile_gap_ledger()
    assert len(entries) == 1
    assert entries[0].broker_id == "labeled"
    assert entries[0].field_name == "phone_number"
    assert entries[0].ask_count == 2
    assert entries[0].last_asked_at >= entries[0].first_asked_at
    store.close()


def test_process_thread_info_request_other_needs_manual(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Identity verification",
                    body="Please send your account number.",
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=_mock_anthropic(
            _info_request_response(["other"], other_details="Account number")
        ),
    )

    assert processed is True
    assert gmail.sent_messages == []
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.NEEDS_MANUAL
    assert updated.requested_fields == ["other"]
    assert updated.missing_fields == ["other"]
    assert updated.requested_other_details == "Account number"
    assert "Account number" in updated.notes
    assert store.list_profile_gap_ledger() == []
    store.close()


def test_process_thread_info_request_without_requested_fields_needs_manual(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Identity verification",
                    body="Please send whatever you can.",
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=_mock_anthropic("INFO_REQUEST"),
    )

    assert processed is True
    assert gmail.sent_messages == []
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.NEEDS_MANUAL
    assert updated.requested_fields == []
    assert updated.missing_fields == ["other"]
    assert "could not identify the exact fields" in updated.notes
    store.close()


def test_run_poll_handles_first_reply_info_request(tmp_path):
    settings = _settings(
        tmp_path,
        anthropic_api_key="test-key",
        dry_run=True,
        poll_label="",
    )
    store = SQLiteStore(settings.sqlite_path)
    store.set_verification_profile(
        VerificationProfile(
            home_addresses=[
                VerificationAddress(
                    street="1 Main St",
                    city="Springfield",
                    state="CA",
                    zip="90210",
                )
            ]
        )
    )
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="alpha-thread",
            last_message_id="alpha-sent",
        )
    )
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="caseworker@vendor.example")
    )
    gmail = FakeGmail(
        threads={
            "alpha-thread": [
                EmailMessage(
                    message_id="alpha-sent",
                    thread_id="alpha-thread",
                    sender="me@example.com",
                    subject="Opt out request",
                    body="Please remove me.",
                ),
                EmailMessage(
                    message_id="alpha-vendor",
                    thread_id="alpha-thread",
                    sender="caseworker@vendor.example",
                    subject="Identity verification",
                    body="Please send your home address.",
                ),
            ]
        }
    )

    with patch("smokescreen.jobs.poll.Anthropic") as anthropic:
        anthropic.return_value = _mock_anthropic(
            _info_request_response(["home_address"])
        )
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    assert processed == ["labeled"]
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.FOLLOW_UP_SENT
    assert updated.retries == 1
    assert updated.last_message_id == "alpha-vendor"
    assert updated.requested_fields == ["home_address"]
    assert gmail.sent_messages == []
    store.close()


def test_poll_continues_after_single_record_exception(tmp_path):
    settings = _settings(tmp_path, poll_label="")
    store = SQLiteStore(settings.sqlite_path)
    _seed_store(store)
    gmail = FakeGmail()

    with (
        patch("smokescreen.jobs.poll._process_thread") as process_thread,
        patch("smokescreen.jobs.poll.log") as log,
    ):
        process_thread.side_effect = [RuntimeError("boom"), True]
        processed = run_poll(settings, _registry(), store, gmail=gmail)

    assert processed == ["unlabeled"]
    assert process_thread.call_count == 2
    log.exception.assert_called_once_with(
        "poll_record_processing_failed",
        broker_id="labeled",
        error_type="RuntimeError",
        error_message="boom",
    )
    store.close()


def test_process_thread_marks_needs_manual_for_unknown_sender(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record()
    store.upsert(record)
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="reply@labeled.example",
                    subject="Re: request",
                    body="x" * 250,
                )
            ]
        }
    )
    anthropic_client = _mock_anthropic("COMPLETED")

    with patch("smokescreen.jobs.poll.log") as log:
        processed = _process_thread(
            settings=settings,
            record=record,
            broker_name="Labeled Broker",
            broker_email="privacy@labeled.example",
            store=store,
            gmail=gmail,
            ai_client=anthropic_client,
        )

    assert processed is True
    pending = store.list_pending_whitelist(PendingWhitelistStatus.PENDING)
    assert len(pending) == 1
    assert pending[0].broker_id == "labeled"
    assert pending[0].email == "reply@labeled.example"
    assert pending[0].message_subject == "Re: request"
    assert pending[0].message_snippet == "x" * 200
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.NEEDS_MANUAL
    assert updated.previous_status == BrokerStatus.INITIAL_SENT
    assert updated.needs_manual_reason is not None
    assert updated.needs_manual_reason.reason_code == "untrusted_sender_reply"
    assert updated.needs_manual_reason.broker_reply_excerpt == "x" * 250
    assert (
        updated.notes == "Reply received from untrusted sender reply@labeled.example - "
        "approve in Trusted Senders if legitimate"
    )
    assert _history_tuples(updated) == [
        (
            "INITIAL_SENT",
            "NEEDS_MANUAL",
            "Reply came from untrusted sender reply@labeled.example.",
            "reply-labeled",
        )
    ]
    log.warning.assert_any_call(
        "poll_needs_manual_untrusted_sender",
        broker="labeled",
        sender="reply@labeled.example",
    )
    anthropic_client.messages.create.assert_not_called()
    store.close()


def test_run_poll_deduplicates_pending_whitelist_for_repeated_unknown_reply(
    tmp_path,
):
    settings = _settings(tmp_path, poll_label="")
    store = SQLiteStore(settings.sqlite_path)
    store.upsert(
        OptOutRecord(
            broker_id="labeled",
            status=BrokerStatus.INITIAL_SENT,
            thread_id="thread-labeled",
            last_message_id="sent-labeled",
        )
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="sent-labeled",
                    thread_id="thread-labeled",
                    sender="me@example.com",
                    subject="Opt out request",
                    body="Please remove me.",
                ),
                EmailMessage(
                    message_id="vendor-labeled",
                    thread_id="thread-labeled",
                    sender="caseworker@vendor.example",
                    subject="Verify identity",
                    body="Please verify your identity.",
                ),
            ]
        }
    )

    first = run_poll(settings, _registry(), store, gmail=gmail)
    second = run_poll(settings, _registry(), store, gmail=gmail)

    assert first == ["labeled"]
    assert second == []
    pending = store.list_pending_whitelist(PendingWhitelistStatus.PENDING)
    assert len(pending) == 1
    assert pending[0].email == "caseworker@vendor.example"
    assert pending[0].message_subject == "Verify identity"
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.NEEDS_MANUAL
    assert updated.last_message_id == "vendor-labeled"
    assert _history_tuples(updated) == [
        (
            "INITIAL_SENT",
            "NEEDS_MANUAL",
            "Reply came from untrusted sender caseworker@vendor.example.",
            "vendor-labeled",
        )
    ]
    store.close()


def test_poll_deduplicates_when_last_message_id_matches(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    record.last_message_id = "reply-labeled"
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Re: request",
                    body="Please verify your identity.",
                )
            ]
        }
    )
    anthropic_client = _mock_anthropic("NEEDS_MANUAL")

    with patch("smokescreen.jobs.poll.log") as log:
        processed = _process_thread(
            settings=settings,
            record=record,
            broker_name="Labeled Broker",
            broker_email="privacy@labeled.example",
            store=store,
            gmail=gmail,
            ai_client=anthropic_client,
        )

    assert processed is False
    anthropic_client.messages.create.assert_not_called()
    assert store.get("labeled").status == BrokerStatus.AWAITING_RESPONSE
    log.info.assert_any_call(
        "poll_message_already_processed",
        broker="labeled",
        message_id="reply-labeled",
        thread_id="thread-labeled",
    )
    store.close()


def test_poll_does_not_send_duplicate_follow_up_for_same_message(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    store.set_verification_profile(
        VerificationProfile(
            home_addresses=[
                VerificationAddress(
                    street="1 Main St",
                    city="Springfield",
                    state="CA",
                    zip="90210",
                    country="US",
                )
            ]
        )
    )
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Identity verification",
                    body="Please send your home address.",
                )
            ]
        }
    )
    anthropic_client = _mock_anthropic(_info_request_response(["home_address"]))

    first = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=anthropic_client,
    )
    second = _process_thread(
        settings=settings,
        record=store.get("labeled"),
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=anthropic_client,
    )

    assert first is True
    assert second is False
    assert len(gmail.sent_messages) == 1
    assert anthropic_client.messages.create.call_count == 2
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.FOLLOW_UP_SENT
    assert updated.last_message_id == "reply-labeled"
    store.close()


def test_poll_does_not_re_transition_needs_manual_for_same_message(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.NEEDS_MANUAL)
    record.previous_status = BrokerStatus.AWAITING_RESPONSE
    record.last_message_id = "reply-labeled"
    record.notes = "existing manual review"
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender="privacy@labeled.example",
                    subject="Portal action required",
                    body="Please use our portal.",
                )
            ]
        }
    )
    anthropic_client = _mock_anthropic("COMPLETED")

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=anthropic_client,
    )

    assert processed is False
    anthropic_client.messages.create.assert_not_called()
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.NEEDS_MANUAL
    assert updated.previous_status == BrokerStatus.AWAITING_RESPONSE
    assert updated.notes == "existing manual review"
    assert updated.last_message_id == "reply-labeled"
    store.close()


def test_process_thread_accepts_display_name_from_header(tmp_path):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record()
    store.upsert(record)
    store.add_whitelist(
        WhitelistEntry(broker_id="labeled", email="privacy@labeled.example")
    )
    gmail = FakeGmail(
        threads={
            "thread-labeled": [
                EmailMessage(
                    message_id="reply-labeled",
                    thread_id="thread-labeled",
                    sender='"Labeled Privacy Team" <privacy@labeled.example>',
                    subject="Re: request",
                    body="We need more context.",
                )
            ]
        }
    )

    processed = _process_thread(
        settings=settings,
        record=record,
        broker_name="Labeled Broker",
        broker_email="privacy@labeled.example",
        store=store,
        gmail=gmail,
        ai_client=None,
    )

    assert processed is True
    assert store.get("labeled").status == BrokerStatus.NEEDS_MANUAL
    assert store.list_pending_whitelist(PendingWhitelistStatus.PENDING) == []
    store.close()


# --- Timeout escalation (sm-aa1) ---


def _seed_record(
    store: SQLiteStore,
    *,
    broker_id: str,
    status: BrokerStatus,
    days_ago: int,
) -> None:
    now = datetime.utcnow()
    stale = now - timedelta(days=days_ago)
    store.upsert(
        OptOutRecord(
            broker_id=broker_id,
            status=status,
            thread_id=f"thread-{broker_id}",
            last_message_id=f"msg-{broker_id}",
            created_at=stale,
            updated_at=stale,
        )
    )


def test_timeout_escalation_pings_stale_waiting_record(tmp_path):
    """After state_timeout_days without a state change, waiting records get
    pinged and transition to their paired *_PINGED state."""
    settings = _settings(tmp_path, dry_run=True, state_timeout_days=14)
    store = SQLiteStore(settings.sqlite_path)
    _seed_record(
        store,
        broker_id="labeled",
        status=BrokerStatus.AWAITING_RESPONSE,
        days_ago=15,
    )

    processed = run_timeout_escalation(settings, _registry(), store, gmail=None)

    assert processed == ["labeled"]
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.AWAITING_RESPONSE_PINGED
    assert _history_tuples(updated) == [
        (
            "AWAITING_RESPONSE",
            "AWAITING_RESPONSE_PINGED",
            "sent silent status-check ping",
            "msg-labeled",
        )
    ]
    store.close()


def test_timeout_escalation_is_idempotent_within_window(tmp_path):
    """A second sweep inside the same timeout window does not ping again or
    escalate — updated_at moved forward on the first sweep."""
    settings = _settings(tmp_path, dry_run=True, state_timeout_days=14)
    store = SQLiteStore(settings.sqlite_path)
    _seed_record(
        store,
        broker_id="labeled",
        status=BrokerStatus.AWAITING_RESPONSE,
        days_ago=20,
    )

    first = run_timeout_escalation(settings, _registry(), store, gmail=None)
    second = run_timeout_escalation(settings, _registry(), store, gmail=None)

    assert first == ["labeled"]
    assert second == []  # no work left this window
    assert store.get("labeled").status == BrokerStatus.AWAITING_RESPONSE_PINGED
    store.close()


def test_timeout_escalation_second_strike_moves_to_needs_manual(tmp_path):
    """After a second silent window on a pinged state, escalate."""
    settings = _settings(tmp_path, dry_run=True, state_timeout_days=14)
    store = SQLiteStore(settings.sqlite_path)
    _seed_record(
        store,
        broker_id="labeled",
        status=BrokerStatus.AWAITING_RESPONSE_PINGED,
        days_ago=15,
    )

    processed = run_timeout_escalation(settings, _registry(), store, gmail=None)

    assert processed == ["labeled"]
    updated = store.get("labeled")
    assert updated.status == BrokerStatus.NEEDS_MANUAL
    assert "AWAITING_RESPONSE" in updated.notes
    assert updated.previous_status == BrokerStatus.AWAITING_RESPONSE_PINGED
    assert updated.needs_manual_reason is not None
    assert updated.needs_manual_reason.reason_code == "timeout_escalation_second_window"
    assert (
        updated.needs_manual_reason.classifier_output["timed_out_status"]
        == "AWAITING_RESPONSE_PINGED"
    )
    assert _history_tuples(updated) == [
        (
            "AWAITING_RESPONSE_PINGED",
            "NEEDS_MANUAL",
            "No broker reply after two timeout windows.",
            "msg-labeled",
        )
    ]
    store.close()


def test_timeout_escalation_leaves_fresh_records_alone(tmp_path):
    """Records that had a state transition inside the window aren't touched."""
    settings = _settings(tmp_path, dry_run=True, state_timeout_days=14)
    store = SQLiteStore(settings.sqlite_path)
    _seed_record(
        store,
        broker_id="labeled",
        status=BrokerStatus.INITIAL_SENT,
        days_ago=3,
    )

    processed = run_timeout_escalation(settings, _registry(), store, gmail=None)

    assert processed == []
    assert store.get("labeled").status == BrokerStatus.INITIAL_SENT
    store.close()


def test_timeout_escalation_sends_ping_email_when_not_dry_run(tmp_path):
    """The ping path sends a live email via gmail.send when dry_run is off."""
    settings = _settings(tmp_path, dry_run=False, state_timeout_days=14)
    store = SQLiteStore(settings.sqlite_path)
    _seed_record(
        store,
        broker_id="labeled",
        status=BrokerStatus.INITIAL_SENT,
        days_ago=20,
    )
    gmail = FakeGmail()

    processed = run_timeout_escalation(settings, _registry(), store, gmail=gmail)

    assert processed == ["labeled"]
    assert len(gmail.sent_messages) == 1
    sent = gmail.sent_messages[0]
    assert sent["to"] == "privacy@labeled.example"
    assert "deletion request" in sent["subject"].lower()
    assert store.get("labeled").status == BrokerStatus.INITIAL_SENT_PINGED
    store.close()


def test_timeout_escalation_continues_after_single_record_exception(tmp_path):
    settings = _settings(tmp_path, dry_run=True, state_timeout_days=14)
    store = SQLiteStore(settings.sqlite_path)
    _seed_record(
        store,
        broker_id="labeled",
        status=BrokerStatus.AWAITING_RESPONSE,
        days_ago=20,
    )
    _seed_record(
        store,
        broker_id="unlabeled",
        status=BrokerStatus.AWAITING_RESPONSE,
        days_ago=20,
    )

    def fake_silent_ping(**kwargs):
        record = kwargs["record"]
        if record.broker_id == "labeled":
            raise RuntimeError("boom")
        record.status = BrokerStatus.AWAITING_RESPONSE_PINGED
        record.updated_at = kwargs["now"]
        kwargs["store"].upsert(record)

    with (
        patch(
            "smokescreen.jobs.poll._send_silent_ping",
            side_effect=fake_silent_ping,
        ),
        patch("smokescreen.jobs.poll.log") as log,
    ):
        processed = run_timeout_escalation(settings, _registry(), store, gmail=None)

    assert processed == ["unlabeled"]
    assert store.get("labeled").status == BrokerStatus.AWAITING_RESPONSE
    assert store.get("unlabeled").status == BrokerStatus.AWAITING_RESPONSE_PINGED
    log.exception.assert_called_once_with(
        "timeout_record_processing_failed",
        broker_id="labeled",
        error_type="RuntimeError",
        error_message="boom",
        current_status="AWAITING_RESPONSE",
    )
    store.close()


FORM_URL = "https://privacy.examplebroker.test/requests/new"


def _process_classified_reply(tmp_path, payload, body, received=None):
    settings = _settings(tmp_path)
    store = SQLiteStore(settings.sqlite_path)
    record = _record(status=BrokerStatus.AWAITING_RESPONSE)
    store.upsert(record)
    sender = "privacy@labeled.example"
    reply = EmailMessage(
        message_id="reply",
        thread_id=record.thread_id,
        sender=sender,
        subject="Privacy request",
        body=body,
        date=received,
    )
    gmail = FakeGmail(threads={record.thread_id: [reply]})
    client = _mock_anthropic(json.dumps(payload))
    with patch("smokescreen.jobs.poll.utc_now", return_value=OUTREACH_SENT_AT):
        assert _process_thread(
            settings=settings,
            record=record,
            broker_name="Labeled",
            broker_email=sender,
            broker_sender_domains={"labeled.example"},
            store=store,
            gmail=gmail,
            ai_client=client,
        )
        updated = store.get("labeled")
        assert updated.last_message_id == "reply"
        assert not _process_thread(
            settings=settings,
            record=updated,
            broker_name="Labeled",
            broker_email=sender,
            broker_sender_domains={"labeled.example"},
            store=store,
            gmail=gmail,
            ai_client=client,
        )
    client.messages.create.assert_called_once()
    assert gmail.sent_messages == []
    store.close()
    return updated


def test_web_form_reply(tmp_path):
    body = f"Unmonitored mailbox. Complete the form at {FORM_URL} within 10 days."
    with patch("smokescreen.jobs.poll.log") as log:
        updated = _process_classified_reply(
            tmp_path,
            {
                "classification": "NEEDS_MANUAL",
                "web_form": True,
                "form_url": FORM_URL,
                "deadline": 10,
            },
            body,
            OUTREACH_SENT_AT - timedelta(days=3),
        )
    log.info.assert_any_call(
        "poll_sender_domain_trusted", broker="labeled", matched_domain="labeled.example"
    )
    log.info.assert_any_call(
        "poll_web_form", broker="labeled", url_kept=True, deadline_kept=True
    )
    assert FORM_URL not in str(log.mock_calls)
    assert "privacy@labeled.example" not in str(log.mock_calls)
    assert updated.status == BrokerStatus.NEEDS_MANUAL
    reason = updated.needs_manual_reason
    assert reason.reason_code == "broker_requires_web_form"
    assert "web form by 2026-07-15" in reason.short_summary
    assert reason.classifier_output == {
        "classification": "NEEDS_MANUAL",
        "requested_fields": [],
        "other_details": "",
        "form_url": FORM_URL,
        "respond_by": "2026-07-15",
    }
    assert reason.raw_reply_body == reason.broker_reply_excerpt == body
    assert body in updated.notes


@pytest.mark.parametrize(
    "url,check,host",
    [
        ("javascript:alert(1)", "scheme", None),
        ("mailto:privacy@example.test", "scheme", None),
        ("ftp://portal.test/private", "scheme", "portal.test"),
        ("https:///form", "host", None),
        ("https://[broken", "host", None),
        (FORM_URL + "x" * 2000, "length", "privacy.examplebroker.test"),
        (FORM_URL + " bad", "invalid_characters", "privacy.examplebroker.test"),
        (
            "https://user:password@missing.test:443/private?token=secret#fragment",
            "missing_from_body",
            "missing.test",
        ),
    ],
)
def test_drop_invalid_form_url(tmp_path, url, check, host):
    body = "Use the form at " + (FORM_URL if check == "missing_from_body" else url)
    with patch("smokescreen.jobs.poll.log") as log:
        updated = _process_classified_reply(
            tmp_path,
            {"classification": "NEEDS_MANUAL", "web_form": True, "form_url": url},
            body,
        )
    log.warning.assert_any_call("poll_form_url_dropped", check=check, host=host)
    assert url not in str(log.mock_calls)
    assert "password" not in str(log.mock_calls)
    assert "secret" not in str(log.mock_calls)
    reason = updated.needs_manual_reason
    assert reason.reason_code == "broker_requires_web_form"
    assert "form_url" not in reason.classifier_output
    assert "respond_by" not in reason.classifier_output


@pytest.mark.parametrize(
    "deadline,expected",
    [
        (10, "2026-07-18"),
        (0, None),
        (366, None),
        ("2025-07-07", None),
        ("2025-07-08", "2025-07-08"),
        ("2028-07-08", "2028-07-08"),
        ("2028-07-09", None),
    ],
)
def test_form_deadline_without_message_date(tmp_path, deadline, expected):
    updated = _process_classified_reply(
        tmp_path,
        {"classification": "NEEDS_MANUAL", "web_form": True, "deadline": deadline},
        "Use our web form.",
    )
    reason = updated.needs_manual_reason
    assert reason.reason_code == "broker_requires_web_form"
    assert reason.classifier_output.get("respond_by") == expected
    assert (" by " in reason.short_summary) == bool(expected)


@pytest.mark.parametrize(
    "extra,body,reason",
    [
        (
            {"no_records": True},
            "No records found. You are on our suppression list.",
            "broker reported no records",
        ),
        ({}, "Deletion complete.", "broker completed deletion"),
    ],
)
def test_poll_completion_reason(tmp_path, extra, body, reason):
    with patch("smokescreen.jobs.poll.log") as log:
        updated = _process_classified_reply(
            tmp_path, {"classification": "COMPLETED", **extra}, body
        )
    assert updated.status == BrokerStatus.COMPLETED
    assert updated.state_history[-1].reason == reason
    assert updated.last_completed_at == OUTREACH_SENT_AT
    log.info.assert_any_call("poll_completed", broker="labeled", **extra)
