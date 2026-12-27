"""Identifiers for outbound opt-out mail."""

import secrets

import structlog

from smokescreen.email.client import GmailClient
from smokescreen.models import OptOutRecord

log = structlog.get_logger()

REFERENCE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def generate_reference_code() -> str:
    return "SMK-" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(6))


def normalize_message_id(value: str) -> str:
    return value.strip().strip("<>;,").lower()


def capture_message_id(gmail: GmailClient, record: OptOutRecord, gmail_id: str) -> None:
    """Read the sent header without turning a successful send into a retry."""
    try:
        header = gmail.get_message(gmail_id).rfc_message_id
        message_id = normalize_message_id(header) if isinstance(header, str) else ""
    except Exception as exc:
        log.warning(
            "outbound_message_read_failed", broker=record.broker_id, error=str(exc)
        )
        return

    if not message_id:
        log.warning("outbound_message_id_missing", broker=record.broker_id)
    elif message_id not in record.outbound_rfc_message_ids:
        record.outbound_rfc_message_ids.append(message_id)
