"""SQLite implementation of StateStore for local development."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from smokescreen.models import (
    BrokerStatus,
    NeedsManualReason,
    OptOutRecord,
    PendingWhitelistEntry,
    PendingWhitelistStatus,
    ProfileGapLedgerEntry,
    StateTransition,
    ThreadHistoryEntry,
    VerificationProfile,
    WhitelistEntry,
    WhitelistSource,
    as_aware_utc,
    parse_broker_status,
    utc_now,
)


class SQLiteStore:
    """SQLite-backed state store."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._ensure_table()

    def _ensure_table(self) -> None:
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS opt_outs (
                broker_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                retries INTEGER NOT NULL DEFAULT 0,
                thread_id TEXT,
                thread_ids TEXT NOT NULL DEFAULT '[]',
                reference_code TEXT,
                outbound_rfc_message_ids TEXT NOT NULL DEFAULT '[]',
                last_message_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_completed_at TEXT,
                notes TEXT NOT NULL DEFAULT '',
                needs_manual_reason TEXT,
                previous_status TEXT,
                requested_fields TEXT NOT NULL DEFAULT '[]',
                missing_fields TEXT NOT NULL DEFAULT '[]',
                requested_other_details TEXT NOT NULL DEFAULT '',
                state_history TEXT NOT NULL DEFAULT '[]',
                thread_history TEXT NOT NULL DEFAULT '[]'
            )
        """)
        cols = [
            r[1] for r in self._conn.execute("PRAGMA table_info(opt_outs)").fetchall()
        ]
        if "last_completed_at" not in cols:
            self._conn.execute("ALTER TABLE opt_outs ADD COLUMN last_completed_at TEXT")
        if "previous_status" not in cols:
            self._conn.execute("ALTER TABLE opt_outs ADD COLUMN previous_status TEXT")
        if "needs_manual_reason" not in cols:
            self._conn.execute(
                "ALTER TABLE opt_outs ADD COLUMN needs_manual_reason TEXT"
            )
        if "requested_fields" not in cols:
            self._conn.execute(
                """
                ALTER TABLE opt_outs
                ADD COLUMN requested_fields TEXT NOT NULL DEFAULT '[]'
                """
            )
        if "missing_fields" not in cols:
            self._conn.execute(
                """
                ALTER TABLE opt_outs
                ADD COLUMN missing_fields TEXT NOT NULL DEFAULT '[]'
                """
            )
        if "requested_other_details" not in cols:
            self._conn.execute(
                """
                ALTER TABLE opt_outs
                ADD COLUMN requested_other_details TEXT NOT NULL DEFAULT ''
                """
            )
        if "state_history" not in cols:
            self._conn.execute(
                """
                ALTER TABLE opt_outs
                ADD COLUMN state_history TEXT NOT NULL DEFAULT '[]'
                """
            )
        if "thread_ids" not in cols:
            self._conn.execute(
                """
                ALTER TABLE opt_outs
                ADD COLUMN thread_ids TEXT NOT NULL DEFAULT '[]'
                """
            )
        if "reference_code" not in cols:
            self._conn.execute("ALTER TABLE opt_outs ADD COLUMN reference_code TEXT")
        if "outbound_rfc_message_ids" not in cols:
            self._conn.execute(
                """
                ALTER TABLE opt_outs
                ADD COLUMN outbound_rfc_message_ids TEXT NOT NULL DEFAULT '[]'
                """
            )
        if "thread_history" not in cols:
            self._conn.execute(
                """
                ALTER TABLE opt_outs
                ADD COLUMN thread_history TEXT NOT NULL DEFAULT '[]'
                """
            )
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS email_whitelist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                broker_id TEXT NOT NULL,
                email TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'manual',
                added_at TEXT NOT NULL,
                UNIQUE(email)
            )
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS pending_whitelist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                broker_id TEXT,
                email TEXT NOT NULL,
                message_subject TEXT NOT NULL DEFAULT '',
                message_snippet TEXT NOT NULL DEFAULT '',
                detected_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
            )
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS broker_selections (
                broker_id TEXT PRIMARY KEY,
                updated_at TEXT NOT NULL
            )
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS broker_selections_meta (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                updated_at TEXT NOT NULL
            )
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS verification_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                profile_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS profile_gap_ledger (
                broker_id TEXT NOT NULL,
                field_name TEXT NOT NULL,
                first_asked_at TEXT NOT NULL,
                last_asked_at TEXT NOT NULL,
                ask_count INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY (broker_id, field_name)
            )
        """)
        meta_exists = (
            self._conn.execute(
                "SELECT 1 FROM broker_selections_meta WHERE id = 1"
            ).fetchone()
            is not None
        )
        rows_exist = (
            self._conn.execute("SELECT 1 FROM broker_selections LIMIT 1").fetchone()
            is not None
        )
        if rows_exist and not meta_exists:
            self._conn.execute(
                "INSERT INTO broker_selections_meta (id, updated_at) VALUES (1, ?)",
                (utc_now().isoformat(),),
            )
        self._conn.commit()

    def _row_to_record(self, row: sqlite3.Row) -> OptOutRecord:
        lca = row["last_completed_at"]
        return OptOutRecord(
            broker_id=row["broker_id"],
            status=parse_broker_status(row["status"]),
            previous_status=(
                parse_broker_status(row["previous_status"])
                if row["previous_status"]
                else None
            ),
            retries=row["retries"],
            thread_id=row["thread_id"],
            thread_ids=self._json_list(row["thread_ids"]),
            reference_code=row["reference_code"],
            outbound_rfc_message_ids=self._json_list(row["outbound_rfc_message_ids"]),
            last_message_id=row["last_message_id"],
            created_at=as_aware_utc(datetime.fromisoformat(row["created_at"])),
            updated_at=as_aware_utc(datetime.fromisoformat(row["updated_at"])),
            last_completed_at=(
                as_aware_utc(datetime.fromisoformat(lca)) if lca else None
            ),
            notes=row["notes"],
            needs_manual_reason=self._needs_manual_reason(row["needs_manual_reason"]),
            requested_fields=self._json_list(row["requested_fields"]),
            missing_fields=self._json_list(row["missing_fields"]),
            requested_other_details=row["requested_other_details"],
            state_history=self._state_history(row["state_history"]),
            thread_history=self._thread_history(row["thread_history"]),
        )

    def _json_list(self, raw: str | None) -> list[str]:
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return []
        if not isinstance(parsed, list):
            return []
        return [str(item) for item in parsed if isinstance(item, str)]

    def _needs_manual_reason(self, raw: str | None) -> NeedsManualReason | None:
        if not raw:
            return None
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return None
        if not isinstance(parsed, dict):
            return None
        return NeedsManualReason.model_validate(parsed)

    def _state_history(self, raw: str | None) -> list[StateTransition]:
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return []
        if not isinstance(parsed, list):
            return []

        transitions: list[StateTransition] = []
        for item in parsed:
            if not isinstance(item, dict):
                continue
            try:
                transitions.append(StateTransition.model_validate(item))
            except ValueError:
                continue
        return transitions

    def _thread_history(self, raw: str | None) -> list[ThreadHistoryEntry]:
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return []
        if not isinstance(parsed, list):
            return []

        history: list[ThreadHistoryEntry] = []
        for item in parsed:
            if not isinstance(item, dict):
                continue
            try:
                history.append(ThreadHistoryEntry.model_validate(item))
            except ValueError:
                continue
        return history

    def get(self, broker_id: str) -> OptOutRecord | None:
        row = self._conn.execute(
            "SELECT * FROM opt_outs WHERE broker_id = ?", (broker_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row_to_record(row)

    def list_all(self) -> list[OptOutRecord]:
        rows = self._conn.execute(
            "SELECT * FROM opt_outs ORDER BY broker_id"
        ).fetchall()
        return [self._row_to_record(r) for r in rows]

    def list_by_status(self, status: BrokerStatus) -> list[OptOutRecord]:
        rows = self._conn.execute(
            "SELECT * FROM opt_outs WHERE status = ? ORDER BY broker_id",
            (status.value,),
        ).fetchall()
        return [self._row_to_record(r) for r in rows]

    def upsert(self, record: OptOutRecord) -> None:
        self._conn.execute(
            """
            INSERT INTO opt_outs (broker_id, status, retries, thread_id,
                                  thread_ids, last_message_id, created_at, updated_at,
                                  last_completed_at, notes, needs_manual_reason,
                                  previous_status, requested_fields,
                                  missing_fields, requested_other_details,
                                  state_history, thread_history, reference_code,
                                  outbound_rfc_message_ids)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(broker_id) DO UPDATE SET
                status = excluded.status,
                previous_status = excluded.previous_status,
                retries = excluded.retries,
                thread_id = excluded.thread_id,
                thread_ids = excluded.thread_ids,
                last_message_id = excluded.last_message_id,
                updated_at = excluded.updated_at,
                last_completed_at = excluded.last_completed_at,
                notes = excluded.notes,
                needs_manual_reason = excluded.needs_manual_reason,
                requested_fields = excluded.requested_fields,
                missing_fields = excluded.missing_fields,
                requested_other_details = excluded.requested_other_details,
                state_history = excluded.state_history,
                thread_history = excluded.thread_history,
                reference_code = excluded.reference_code,
                outbound_rfc_message_ids = excluded.outbound_rfc_message_ids
            """,
            (
                record.broker_id,
                record.status.value,
                record.retries,
                record.thread_id,
                json.dumps(record.thread_ids),
                record.last_message_id,
                record.created_at.isoformat(),
                record.updated_at.isoformat(),
                record.last_completed_at.isoformat()
                if record.last_completed_at
                else None,
                record.notes,
                (
                    json.dumps(record.needs_manual_reason.model_dump(mode="json"))
                    if record.needs_manual_reason
                    else None
                ),
                record.previous_status.value if record.previous_status else None,
                json.dumps(record.requested_fields),
                json.dumps(record.missing_fields),
                record.requested_other_details,
                json.dumps(
                    [
                        transition.model_dump(mode="json")
                        for transition in record.state_history
                    ]
                ),
                json.dumps(
                    [entry.model_dump(mode="json") for entry in record.thread_history]
                ),
                record.reference_code,
                json.dumps(record.outbound_rfc_message_ids),
            ),
        )
        self._conn.commit()

    def delete(self, broker_id: str) -> None:
        self._conn.execute("DELETE FROM opt_outs WHERE broker_id = ?", (broker_id,))
        self._conn.commit()

    # --- Whitelist methods ---

    def is_whitelisted(self, email: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM email_whitelist WHERE email = ?", (email,)
        ).fetchone()
        return row is not None

    def list_whitelist(self) -> list[WhitelistEntry]:
        rows = self._conn.execute(
            "SELECT * FROM email_whitelist ORDER BY added_at"
        ).fetchall()
        return [
            WhitelistEntry(
                id=r["id"],
                broker_id=r["broker_id"],
                email=r["email"],
                source=WhitelistSource(r["source"]),
                added_at=as_aware_utc(datetime.fromisoformat(r["added_at"])),
            )
            for r in rows
        ]

    def add_whitelist(self, entry: WhitelistEntry) -> WhitelistEntry:
        cur = self._conn.execute(
            """
            INSERT INTO email_whitelist (broker_id, email, source, added_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(email) DO UPDATE SET
                broker_id = excluded.broker_id,
                source = excluded.source
            """,
            (
                entry.broker_id,
                entry.email,
                entry.source.value,
                entry.added_at.isoformat(),
            ),
        )
        self._conn.commit()
        entry.id = cur.lastrowid
        return entry

    def delete_whitelist(self, entry_id: int) -> None:
        self._conn.execute("DELETE FROM email_whitelist WHERE id = ?", (entry_id,))
        self._conn.commit()

    def sync_registry_whitelist(self, brokers: list) -> None:
        """Sync broker privacy emails from registry into whitelist."""
        for broker in brokers:
            self._conn.execute(
                """
                INSERT INTO email_whitelist (broker_id, email, source, added_at)
                VALUES (?, ?, 'registry', ?)
                ON CONFLICT(email) DO NOTHING
                """,
                (broker.id, broker.privacy_email, utc_now().isoformat()),
            )
        self._conn.commit()

    # --- Pending whitelist methods ---

    def list_pending_whitelist(
        self, status: PendingWhitelistStatus | None = None
    ) -> list[PendingWhitelistEntry]:
        if status is not None:
            rows = self._conn.execute(
                "SELECT * FROM pending_whitelist WHERE status = ? ORDER BY detected_at",
                (status.value,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM pending_whitelist ORDER BY detected_at"
            ).fetchall()
        return [self._row_to_pending_whitelist_entry(r) for r in rows]

    def add_pending_whitelist(
        self, entry: PendingWhitelistEntry
    ) -> PendingWhitelistEntry:
        existing = self._conn.execute(
            """
            SELECT * FROM pending_whitelist
            WHERE email = ? AND status = ?
            ORDER BY detected_at
            LIMIT 1
            """,
            (entry.email, entry.status.value),
        ).fetchone()
        if existing is not None:
            return self._row_to_pending_whitelist_entry(existing)

        cur = self._conn.execute(
            """
            INSERT INTO pending_whitelist
                (broker_id, email, message_subject,
                 message_snippet, detected_at, status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                entry.broker_id,
                entry.email,
                entry.message_subject,
                entry.message_snippet,
                entry.detected_at.isoformat(),
                entry.status.value,
            ),
        )
        self._conn.commit()
        entry.id = cur.lastrowid
        return entry

    def _row_to_pending_whitelist_entry(
        self, row: sqlite3.Row
    ) -> PendingWhitelistEntry:
        return PendingWhitelistEntry(
            id=row["id"],
            broker_id=row["broker_id"],
            email=row["email"],
            message_subject=row["message_subject"],
            message_snippet=row["message_snippet"],
            detected_at=as_aware_utc(datetime.fromisoformat(row["detected_at"])),
            status=PendingWhitelistStatus(row["status"]),
        )

    def approve_pending(self, entry_id: int) -> WhitelistEntry | None:
        row = self._conn.execute(
            "SELECT * FROM pending_whitelist WHERE id = ?", (entry_id,)
        ).fetchone()
        if row is None:
            return None
        self._conn.execute(
            "UPDATE pending_whitelist SET status = ? WHERE id = ?",
            (PendingWhitelistStatus.APPROVED.value, entry_id),
        )
        entry = WhitelistEntry(
            broker_id=row["broker_id"] or "",
            email=row["email"],
            source=WhitelistSource.MANUAL,
        )
        result = self.add_whitelist(entry)
        return result

    def reject_pending(self, entry_id: int) -> bool:
        cur = self._conn.execute(
            "UPDATE pending_whitelist SET status = ? WHERE id = ?",
            (PendingWhitelistStatus.REJECTED.value, entry_id),
        )
        self._conn.commit()
        return cur.rowcount > 0

    # --- Broker selections ---

    def list_enabled_brokers(self) -> list[str]:
        rows = self._conn.execute(
            "SELECT broker_id FROM broker_selections ORDER BY broker_id"
        ).fetchall()
        return [r["broker_id"] for r in rows]

    def has_enabled_broker_selections(self) -> bool:
        meta_row = self._conn.execute(
            "SELECT 1 FROM broker_selections_meta WHERE id = 1"
        ).fetchone()
        if meta_row is not None:
            return True
        return (
            self._conn.execute("SELECT 1 FROM broker_selections LIMIT 1").fetchone()
            is not None
        )

    def set_enabled_brokers(self, broker_ids: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for raw in broker_ids:
            broker_id = raw.strip()
            if not broker_id or broker_id in seen:
                continue
            seen.add(broker_id)
            normalized.append(broker_id)
        normalized.sort()

        now = utc_now().isoformat()
        self._conn.execute("DELETE FROM broker_selections")
        self._conn.executemany(
            "INSERT INTO broker_selections (broker_id, updated_at) VALUES (?, ?)",
            [(broker_id, now) for broker_id in normalized],
        )
        self._conn.execute(
            """
            INSERT OR REPLACE INTO broker_selections_meta (id, updated_at)
            VALUES (1, ?)
            """,
            (now,),
        )
        self._conn.commit()
        return normalized

    # --- Verification profile ---

    def get_verification_profile(self) -> VerificationProfile:
        row = self._conn.execute(
            "SELECT profile_json FROM verification_profile WHERE id = 1"
        ).fetchone()
        if row is None:
            return VerificationProfile()
        try:
            return VerificationProfile.model_validate_json(row["profile_json"])
        except ValueError:
            return VerificationProfile()

    def set_verification_profile(
        self, profile: VerificationProfile
    ) -> VerificationProfile:
        normalized = VerificationProfile.model_validate(profile.model_dump())
        self._conn.execute(
            """
            INSERT OR REPLACE INTO verification_profile
                (id, profile_json, updated_at)
            VALUES (1, ?, ?)
            """,
            (normalized.model_dump_json(), utc_now().isoformat()),
        )
        self._conn.commit()
        return normalized

    # --- Profile gap ledger ---

    def record_profile_gap(
        self,
        broker_id: str,
        field_name: str,
        asked_at: datetime | None = None,
    ) -> ProfileGapLedgerEntry:
        normalized_broker_id = broker_id.strip()
        normalized_field_name = field_name.strip()
        if not normalized_broker_id or not normalized_field_name:
            raise ValueError("broker_id and field_name are required")

        asked = as_aware_utc(asked_at) if asked_at is not None else utc_now()
        self._conn.execute(
            """
            INSERT INTO profile_gap_ledger (
                broker_id, field_name, first_asked_at, last_asked_at, ask_count
            )
            VALUES (?, ?, ?, ?, 1)
            ON CONFLICT(broker_id, field_name) DO UPDATE SET
                last_asked_at = excluded.last_asked_at,
                ask_count = profile_gap_ledger.ask_count + 1
            """,
            (
                normalized_broker_id,
                normalized_field_name,
                asked.isoformat(),
                asked.isoformat(),
            ),
        )
        self._conn.commit()
        row = self._conn.execute(
            """
            SELECT * FROM profile_gap_ledger
            WHERE broker_id = ? AND field_name = ?
            """,
            (normalized_broker_id, normalized_field_name),
        ).fetchone()
        return self._row_to_profile_gap(row)

    def list_profile_gap_ledger(self) -> list[ProfileGapLedgerEntry]:
        rows = self._conn.execute(
            """
            SELECT * FROM profile_gap_ledger
            ORDER BY field_name, broker_id
            """
        ).fetchall()
        return [self._row_to_profile_gap(row) for row in rows]

    def _row_to_profile_gap(self, row: sqlite3.Row) -> ProfileGapLedgerEntry:
        return ProfileGapLedgerEntry(
            broker_id=row["broker_id"],
            field_name=row["field_name"],
            first_asked_at=as_aware_utc(datetime.fromisoformat(row["first_asked_at"])),
            last_asked_at=as_aware_utc(datetime.fromisoformat(row["last_asked_at"])),
            ask_count=int(row["ask_count"]),
        )

    def close(self) -> None:
        self._conn.close()
