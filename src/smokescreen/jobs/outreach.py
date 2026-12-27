"""Outreach job: send initial opt-out emails for PENDING brokers."""

from __future__ import annotations

from datetime import timedelta

import structlog

from smokescreen.brokers.registry import BrokerRegistry
from smokescreen.config import Settings
from smokescreen.email.client import GmailClient
from smokescreen.email.outbound import capture_message_id, generate_reference_code
from smokescreen.email.templates import render_initial_opt_out
from smokescreen.models import BrokerStatus, OptOutRecord, as_aware_utc, utc_now
from smokescreen.state.broker_selections import list_or_seed_enabled_brokers
from smokescreen.state.machine import (
    set_current_thread,
    snapshot_current_cycle,
    transition_record_status,
)
from smokescreen.state.store import StateStore

log = structlog.get_logger()


def _check_rerequest(record: OptOutRecord, interval_days: int) -> bool:
    """Return True if a COMPLETED record is due for re-request."""
    if record.status != BrokerStatus.COMPLETED:
        return False
    if record.last_completed_at is None:
        log.warning(
            "rerequest_missing_last_completed_at",
            broker=record.broker_id,
            updated_at=record.updated_at.isoformat(),
        )
        return False
    ref_time = as_aware_utc(record.last_completed_at)
    return utc_now() - ref_time >= timedelta(days=interval_days)


def _label_outbound_thread(
    settings: Settings,
    gmail: GmailClient,
    *,
    broker_id: str,
    thread_id: str,
) -> None:
    """Apply the configured poll label without blocking successful sends."""
    label = settings.poll_label.strip()
    if not label:
        return
    if not thread_id:
        log.warning(
            "label_apply_failed",
            broker=broker_id,
            thread_id=thread_id,
            label=label,
            reason="missing_thread_id",
        )
        return

    try:
        gmail.label_thread(thread_id, label)
    except Exception as exc:
        log.warning(
            "label_apply_failed",
            broker=broker_id,
            thread_id=thread_id,
            label=label,
            error=str(exc),
        )
        return

    log.info("thread_labeled", broker=broker_id, thread_id=thread_id, label=label)


def run_outreach(
    settings: Settings,
    registry: BrokerRegistry,
    store: StateStore,
    gmail: GmailClient | None = None,
    *,
    enforce_selections: bool = True,
) -> list[str]:
    """Send initial opt-out emails to enabled PENDING brokers.

    Also re-queues COMPLETED brokers whose re-request interval has elapsed.
    Returns list of broker IDs that were processed.

    Outreach is gated on the persisted enabled-brokers selection. A missing
    selections document is seeded from registry defaults once; after that, the
    persisted list is authoritative. If no brokers are enabled, this returns
    immediately without sending. Callers that pass a pre-filtered ``registry``
    and want to bypass the gate (for example, the one-shot ``/api/outreach``
    endpoint with an explicit ``broker_ids`` filter) may pass
    ``enforce_selections=False``.
    """
    processed: list[str] = []

    if enforce_selections:
        enabled = set(list_or_seed_enabled_brokers(store, registry))
        if not enabled:
            log.warning("no_brokers_enabled_outreach_skipped")
            return processed
        brokers_to_process = [b for b in registry.all() if b.id in enabled]
    else:
        brokers_to_process = list(registry.all())

    for broker in brokers_to_process:
        record = store.get(broker.id)
        cycle_final_status = record.status if record is not None else None

        # Check if a completed broker is due for re-request
        if record is not None and _check_rerequest(
            record, settings.rerequest_interval_days
        ):
            log.info(
                "rerequest_due",
                broker=broker.id,
                last_completed=str(record.last_completed_at),
            )
            now = utc_now()
            transition_record_status(
                record,
                BrokerStatus.PENDING,
                reason="re-request after interval",
                transitioned_at=now,
            )
            record.retries = 0
            record.last_message_id = None
            record.notes = "Re-request after interval"
            record.updated_at = now
            store.upsert(record)

        # Only process brokers in PENDING state (or not yet tracked)
        if record is not None and record.status != BrokerStatus.PENDING:
            continue

        if record is None:
            record = OptOutRecord(broker_id=broker.id)
            store.upsert(record)

        log.info("outreach_sending", broker=broker.id, email=broker.privacy_email)

        reference_code = generate_reference_code()
        body = render_initial_opt_out(
            broker_name=broker.name,
            sender_name=settings.sender_name,
            sender_email=settings.sender_email,
            reference_code=reference_code,
        )
        subject = (
            f"Personal Data Deletion Request - {settings.sender_name}"
            f" [Ref {reference_code}]"
        )

        if settings.dry_run:
            log.info("dry_run_skip", broker=broker.id, subject=subject)
            thread_id = f"dry-run-thread-{broker.id}"
            message_id = f"dry-run-message-{broker.id}"
        else:
            if gmail is None:
                log.error("no_gmail_client", broker=broker.id)
                continue

            sent = gmail.send(
                to=broker.privacy_email,
                subject=subject,
                body=body,
                sender=settings.sender_email,
                sender_name=settings.sender_name,
            )
            thread_id = sent.thread_id
            message_id = sent.message_id
            _label_outbound_thread(
                settings,
                gmail,
                broker_id=broker.id,
                thread_id=thread_id,
            )

        now = utc_now()
        snapshot_current_cycle(
            record,
            ended_at=now,
            final_status=cycle_final_status,
        )
        set_current_thread(record, thread_id)
        record.reference_code = reference_code
        if not settings.dry_run and gmail is not None:
            capture_message_id(gmail, record, message_id)
        record.last_message_id = message_id
        transition_record_status(
            record,
            BrokerStatus.INITIAL_SENT,
            reason="initial opt-out request sent",
            message_id=message_id,
            transitioned_at=now,
        )
        record.updated_at = now
        store.upsert(record)

        processed.append(broker.id)
        if settings.dry_run:
            log.info("dry_run_outreach_recorded", broker=broker.id, thread_id=thread_id)
        else:
            log.info("outreach_sent", broker=broker.id, thread_id=thread_id)

    return processed
