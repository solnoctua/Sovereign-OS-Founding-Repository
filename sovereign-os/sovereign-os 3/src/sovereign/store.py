"""Local source record vault.

Source records are evidence. Memory claims are separate, source-linked
interpretations governed by `claims.py` (ADR-0003): created `proposed` and changed
only by explicit, recorded human decisions. A claim reaches a model only through
the Context Compiler (`context.py`, ADR-0004), and only when approved with intact
evidence. Claim support is derived at read time from current evidence, so
correcting a source record immediately stops dependent claims presenting as supported.

Deleting a source record means *forget*: the record, its earlier revisions and
every claim derived from them are removed from the active DB and replaced by
content-free identifier tombstones that block resurrection. Full secure erasure
including backups/WAL is NOT provided.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from typing import Iterable, Iterator, Mapping
import unicodedata
from uuid import UUID, uuid4, uuid5

from . import attachments
from . import claims as rules
from . import context
from . import web as websearch

# PRAGMA user_version. 0 = records-only vaults (ADR-0002). 1, 2, 3 = unreleased drafts (c847f9d, 708e9de, 36c9bbc).
# 4 = ADR-0003 schema. 5 = the same tables, triggers and rules with the canonical tables below rebuilt
# WITHOUT ROWID (ADR-0006, Issue #6), plus write-once evidence-set commitments (D-A) and the storage rejection
# of embedded NUL in current canonical text and identifiers (D-C): SCHEMA5_ADDITIONS. 6 = schema 5 plus saved
# conversations (ADR-0014, PROPOSED; founder decision 2026-12-05): SCHEMA6_ADDITIONS, purely additive. 7 = schema 6 plus
# what a saved turn attached and which web pages it used (ADR-0025, PROPOSED): SCHEMA7_ADDITIONS, purely additive.
# 8 = schema 7 plus the local vectors of conversation recall (ADR-0022, PROPOSED): SCHEMA8_ADDITIONS, purely additive.
SCHEMA_VERSION = 8
# A hidden rowid let INSERT OR REPLACE / REPLACE naming an existing rowid, and UPDATE OR REPLACE ... SET rowid,
# delete a row without firing its DELETE trigger whenever recursive_triggers is off (SQLite's default). Without a
# rowid the only uniqueness constraint left is each table's primary key, which the BEFORE triggers guard.
# claim_events keeps INTEGER PRIMARY KEY AUTOINCREMENT: its rowid *is* `seq`, guarded by claim_events_no_replace.
ROWID_FREE_TABLES = ("records", "tombstones", "claims", "claim_sources", "claim_tombstones")
EXPORT_SCHEMAS = ("sovereign.v0.records.1", "sovereign.v0.records.2", "sovereign.v0.records.3", "sovereign.v0.records.4",
                  "sovereign.v0.records.5")
# Version 3 of the backup format adds each claim's evidence-set commitment (`evidence_set`, null when the claim has
# none). Backups in versions 1 and 2 predate commitments, so every claim they carry restores as `unconfirmed`.
# Version 4 = version 3 plus saved conversations (ADR-0020, PROPOSED). Version 3 is still written on request, for a
# backup without conversations. Version 5 = version 4 plus each exchange's attached files, as text, and its web searches
# and pages (ADR-0025, PROPOSED). Pictures of file pages stay out: a few hundred would fill MAX_BACKUP_BYTES.
MEMORY_EXPORT_SCHEMA, EXPORT_SCHEMA = EXPORT_SCHEMAS[2], EXPORT_SCHEMAS[4]
# One explicit size policy shared by export, import and restore: anything export produces is restorable. 384 MiB is
# about a year of heavy daily use, and a browser can still hold the file as one string (ADR-0020).
MAX_BACKUP_BYTES = 384 * 1024 * 1024
MAX_ID, MAX_CONTENT, MAX_SOURCE = 200, 10000, 200
MAX_TIME = 64    # characters of a time in a file that is not the person's own backup (Issue #17)
HISTORY_SHOWN = 50   # latest decisions a claim carries where many are listed; the stored history is never limited
MAX_PAGE = 200   # claims per listing page (pages are complete via the cursor, not capped)
# Ordinary import gives claims deterministic ids in this namespace, so a file can never occupy
# (squat) the id of a genuine claim and block its later trusted restore.
IMPORT_NAMESPACE = UUID("8a6c9a1e-5b7d-4f3e-9d2a-0c1b2e3f4a5b")
# What a claim link pins: everything that identifies the evidence except its revision status.
EVIDENCE_FIELDS = ("id", "content", "source", "sensitivity", "created_at", "supersedes_id")

BASE_SCHEMA = """
    CREATE TABLE IF NOT EXISTS records (
        id TEXT PRIMARY KEY,
        content TEXT NOT NULL,
        source TEXT NOT NULL DEFAULT 'manual',
        sensitivity TEXT NOT NULL CHECK(sensitivity IN ('private', 'sensitive')),
        status TEXT NOT NULL CHECK(status IN ('active', 'superseded')),
        created_at TEXT NOT NULL,
        supersedes_id TEXT
    );
    CREATE TABLE IF NOT EXISTS tombstones (
        id TEXT PRIMARY KEY,
        deleted_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS ix_records_status ON records(status,created_at);
"""


def _abort(message: str) -> str:
    return f"BEGIN SELECT RAISE(ABORT, '{message}'); END;"


# Records that existed before the claims era (migrated from an ADR-0002 vault, or restored from a
# backup of one) carry legacy = 1. They are preserved exactly as the ADR-0002 restore accepted them:
# within the bounds below, and exempt from the newer lineage rules. Everything written now is
# legacy = 0 and must meet the current bounds. Ordinary import never creates legacy rows.
LEGACY_SCHEMA = """
    ALTER TABLE records ADD COLUMN legacy INTEGER NOT NULL DEFAULT 0 CHECK(legacy IN (0, 1));
    UPDATE records SET legacy = 1;
"""

_ALLOWED = ", ".join(f"'{key}'" for key in rules.transition_keys())
_TERMINAL = ", ".join(f"'{s}'" for s, targets in rules.TRANSITIONS.items() if not targets)
_CLAIM_FORGOTTEN = "EXISTS (SELECT 1 FROM claim_tombstones WHERE id = {})"
_RECORD_FORGOTTEN = "EXISTS (SELECT 1 FROM tombstones WHERE id = {})"

# Version 3: additive only. Existing `records`/`tombstones` rows are untouched.
# These triggers are the storage contract (ADR-0003). They hold for any connection issuing
# INSERT/UPDATE/DELETE, including OR REPLACE / upsert forms, with or without
# PRAGMA foreign_keys/recursive_triggers: every insert path is checked by a BEFORE INSERT trigger,
# which runs before SQLite's REPLACE deletes, and from schema 5 the canonical tables have no hidden
# rowid, so no statement can collide with a row except through its guarded primary key (ADR-0006;
# before schema 5 a rowid collision deleted rows unguarded, Issue #6). They do not hold against
# schema changes (DROP TRIGGER) or direct file edits by a process that already controls the vault file.
CLAIMS_SCHEMA = f"""
    CREATE TABLE claims (
        id TEXT PRIMARY KEY CHECK(typeof(id) = 'text' AND length(id) BETWEEN 1 AND {MAX_ID}),
        text TEXT NOT NULL CHECK(typeof(text) = 'text' AND length(text) BETWEEN 1 AND {rules.MAX_TEXT}),
        origin TEXT NOT NULL CHECK(origin IN ('human', 'model', 'imported')),
        status TEXT NOT NULL CHECK(status IN ('proposed', 'approved', 'rejected', 'contested', 'superseded')),
        created_at TEXT NOT NULL CHECK(typeof(created_at) = 'text'),
        supersedes_id TEXT,
        CHECK(supersedes_id IS NULL OR (typeof(supersedes_id) = 'text' AND length(supersedes_id) BETWEEN 1 AND {MAX_ID}
                                        AND supersedes_id <> id))
    );
    -- No foreign key to records: the link must survive so support can derive as orphaned.
    -- evidence_sha256 pins the exact evidence the claim was made from (NULL = never seen).
    -- No ON DELETE CASCADE anywhere: claim rows are removed only by the forget trigger below.
    CREATE TABLE claim_sources (
        claim_id TEXT NOT NULL REFERENCES claims(id),
        record_id TEXT NOT NULL CHECK(typeof(record_id) = 'text' AND length(record_id) BETWEEN 1 AND {MAX_ID}),
        evidence_sha256 TEXT CHECK(evidence_sha256 IS NULL OR (typeof(evidence_sha256) = 'text' AND length(evidence_sha256) = 64)),
        PRIMARY KEY (claim_id, record_id)
    );
    -- Append-only decision history (the V0 form of MemoryPromotionDecision).
    CREATE TABLE claim_events (
        seq INTEGER PRIMARY KEY AUTOINCREMENT CHECK(seq > 0),
        claim_id TEXT NOT NULL REFERENCES claims(id),
        from_status TEXT,
        to_status TEXT NOT NULL,
        actor TEXT NOT NULL CHECK(actor IN ('human', 'model', 'imported')),
        note TEXT CHECK(note IS NULL OR (typeof(note) = 'text' AND length(note) <= {rules.MAX_NOTE})),
        at TEXT NOT NULL CHECK(typeof(at) = 'text'),
        CHECK((from_status IS NULL) = (to_status = 'proposed')),
        CHECK(from_status IS NULL OR actor = 'human')
    );
    CREATE TABLE claim_tombstones (
        id TEXT PRIMARY KEY CHECK(typeof(id) = 'text' AND length(id) BETWEEN 1 AND {MAX_ID}),
        deleted_at TEXT NOT NULL CHECK(typeof(deleted_at) = 'text')
    );
    CREATE INDEX ix_claims_supersedes ON claims(supersedes_id);
    CREATE INDEX ix_claim_events_claim ON claim_events(claim_id, seq);
    CREATE INDEX ix_claim_sources_record ON claim_sources(record_id);
    CREATE INDEX IF NOT EXISTS ix_records_supersedes ON records(supersedes_id);

    -- Claims: born proposed, never replaced, immutable, never reusing a forgotten id, linear
    -- supersession (a replacement needs an already-superseded or absent predecessor; a claim
    -- cannot appear after its replacement, which also rules out cycles), removed only by forgetting.
    CREATE TRIGGER claims_no_replace BEFORE INSERT ON claims WHEN EXISTS (SELECT 1 FROM claims WHERE id = NEW.id)
    {_abort('claim id already exists; claims are never replaced')}
    CREATE TRIGGER claims_created_proposed BEFORE INSERT ON claims WHEN NEW.status <> 'proposed'
    {_abort('claims must be created as proposed')}
    CREATE TRIGGER claims_not_resurrected BEFORE INSERT ON claims WHEN {_CLAIM_FORGOTTEN.format('NEW.id')}
    {_abort('claim id was forgotten')}
    CREATE TRIGGER claims_linear_supersession BEFORE INSERT ON claims WHEN
        EXISTS (SELECT 1 FROM claims WHERE supersedes_id = NEW.id)
        OR (NEW.supersedes_id IS NOT NULL AND (
            EXISTS (SELECT 1 FROM claims WHERE supersedes_id = NEW.supersedes_id)
            OR EXISTS (SELECT 1 FROM claims WHERE id = NEW.supersedes_id AND status <> 'superseded')))
    {_abort('invalid claim supersession')}
    CREATE TRIGGER claims_immutable BEFORE UPDATE OF id, text, origin, created_at, supersedes_id ON claims
    {_abort('claims are immutable; supersede instead')}
    CREATE TRIGGER claims_status_recorded BEFORE UPDATE OF status ON claims
    WHEN NEW.status IS NOT (SELECT to_status FROM claim_events WHERE claim_id = NEW.id ORDER BY seq DESC LIMIT 1)
      OR (OLD.status IN ({_TERMINAL}) AND NEW.status IS NOT OLD.status)
    {_abort('claim status changes only through a recorded legal event')}
    CREATE TRIGGER claims_removed_only_by_forgetting BEFORE DELETE ON claims WHEN NOT {_CLAIM_FORGOTTEN.format('OLD.id')}
    {_abort('claims are removed only by forgetting (claim tombstone)')}

    -- Evidence links are fixed when the claim's creation event is written, and never cite forgotten evidence.
    CREATE TRIGGER claim_sources_no_replace BEFORE INSERT ON claim_sources
    WHEN EXISTS (SELECT 1 FROM claim_sources WHERE claim_id = NEW.claim_id AND record_id = NEW.record_id)
    {_abort('claim evidence links are never replaced')}
    CREATE TRIGGER claim_sources_fixed_insert BEFORE INSERT ON claim_sources
    WHEN NOT EXISTS (SELECT 1 FROM claims WHERE id = NEW.claim_id)
      OR EXISTS (SELECT 1 FROM claim_events WHERE claim_id = NEW.claim_id)
      OR (SELECT count(*) FROM claim_sources WHERE claim_id = NEW.claim_id) >= {rules.MAX_SOURCES}
      OR {_RECORD_FORGOTTEN.format('NEW.record_id')}
    {_abort('claim evidence links are fixed at creation and cannot cite forgotten evidence')}
    CREATE TRIGGER claim_sources_fixed_update BEFORE UPDATE ON claim_sources
    {_abort('claim evidence links are fixed at creation')}
    CREATE TRIGGER claim_sources_fixed_delete BEFORE DELETE ON claim_sources WHEN NOT {_CLAIM_FORGOTTEN.format('OLD.claim_id')}
    {_abort('claim evidence links are fixed at creation')}

    -- History: one creation event by the claim's origin, then legal human transitions from the
    -- *current* status (compare-and-set: a stale concurrent decision aborts). Inserting an event is
    -- the only way to change a claim's status; events are never replaced, edited or deleted.
    CREATE TRIGGER claim_events_no_replace BEFORE INSERT ON claim_events WHEN EXISTS (SELECT 1 FROM claim_events WHERE seq = NEW.seq)
    {_abort('claim history is never replaced')}
    CREATE TRIGGER claim_events_creation BEFORE INSERT ON claim_events WHEN NEW.from_status IS NULL AND (
        NOT EXISTS (SELECT 1 FROM claims WHERE id = NEW.claim_id AND status = 'proposed' AND origin = NEW.actor)
        OR EXISTS (SELECT 1 FROM claim_events WHERE claim_id = NEW.claim_id)
        OR NOT EXISTS (SELECT 1 FROM claim_sources WHERE claim_id = NEW.claim_id))
    {_abort('invalid claim creation event')}
    CREATE TRIGGER claim_events_transition BEFORE INSERT ON claim_events WHEN NEW.from_status IS NOT NULL AND (
        NEW.actor <> 'human'
        OR (NEW.from_status || '>' || NEW.to_status) NOT IN ({_ALLOWED})
        OR NEW.from_status IS NOT (SELECT status FROM claims WHERE id = NEW.claim_id)
        OR NEW.from_status IS NOT (SELECT to_status FROM claim_events WHERE claim_id = NEW.claim_id ORDER BY seq DESC LIMIT 1))
    {_abort('illegal or stale claim transition')}
    CREATE TRIGGER claim_events_apply AFTER INSERT ON claim_events WHEN NEW.from_status IS NOT NULL
    BEGIN UPDATE claims SET status = NEW.to_status WHERE id = NEW.claim_id; END;
    CREATE TRIGGER claim_events_no_update BEFORE UPDATE ON claim_events {_abort('claim history is append-only')}
    CREATE TRIGGER claim_events_no_delete BEFORE DELETE ON claim_events WHEN NOT {_CLAIM_FORGOTTEN.format('OLD.claim_id')}
    {_abort('claim history is append-only')}

    -- Forgetting a claim = writing its tombstone; the claim, links and history go with it.
    CREATE TRIGGER claim_tombstones_idempotent BEFORE INSERT ON claim_tombstones WHEN {_CLAIM_FORGOTTEN.format('NEW.id')}
    BEGIN SELECT RAISE(IGNORE); END;
    CREATE TRIGGER claim_tombstones_forget AFTER INSERT ON claim_tombstones BEGIN
        DELETE FROM claim_events WHERE claim_id = NEW.id;
        DELETE FROM claim_sources WHERE claim_id = NEW.id;
        DELETE FROM claims WHERE id = NEW.id;
    END;
    CREATE TRIGGER claim_tombstones_no_update BEFORE UPDATE ON claim_tombstones {_abort('tombstones are permanent')}
    CREATE TRIGGER claim_tombstones_no_delete BEFORE DELETE ON claim_tombstones {_abort('tombstones are permanent')}

    -- Evidence: insert-only identity (never replaced or resurrected, never introduced under an id that
    -- claims already cite or after its own correction), immutable apart from being superseded by an
    -- inserted correction, strictly linear lineage, removed only by forgetting. Legacy rows keep the
    -- ADR-0002 bounds and are exempt from the lineage rules (they are preserved, never re-shaped).
    CREATE TRIGGER records_well_formed BEFORE INSERT ON records WHEN
        typeof(NEW.id) <> 'text' OR typeof(NEW.content) <> 'text' OR length(NEW.content) > {MAX_CONTENT}
        OR typeof(NEW.source) <> 'text' OR typeof(NEW.created_at) <> 'text'
        OR (NEW.supersedes_id IS NOT NULL AND typeof(NEW.supersedes_id) <> 'text')
        OR (NEW.legacy = 0 AND (length(NEW.id) NOT BETWEEN 1 AND {MAX_ID} OR length(NEW.content) < 1
                                OR length(NEW.source) NOT BETWEEN 1 AND {MAX_SOURCE}
                                OR (NEW.supersedes_id IS NOT NULL AND length(NEW.supersedes_id) NOT BETWEEN 1 AND {MAX_ID})))
    {_abort('malformed source record')}
    CREATE TRIGGER records_no_replace BEFORE INSERT ON records WHEN EXISTS (SELECT 1 FROM records WHERE id = NEW.id)
    {_abort('record id already exists; evidence is never replaced')}
    CREATE TRIGGER records_not_resurrected BEFORE INSERT ON records WHEN {_RECORD_FORGOTTEN.format('NEW.id')}
    {_abort('record id was forgotten')}
    CREATE TRIGGER records_not_after_claims BEFORE INSERT ON records
    WHEN EXISTS (SELECT 1 FROM claim_sources WHERE record_id = NEW.id)
    {_abort('evidence cannot appear after claims that cite it')}
    -- Current rows: strictly linear and built oldest-first. Legacy rows may keep ADR-0002 lineage
    -- anomalies, but only among legacy rows: a legacy row never supersedes a current row, never joins
    -- a lineage that already has a current correction, and never appears after a current correction.
    CREATE TRIGGER records_not_after_correction BEFORE INSERT ON records
    WHEN EXISTS (SELECT 1 FROM records s WHERE s.supersedes_id = NEW.id AND (NEW.legacy = 0 OR s.legacy = 0))
    {_abort('a record cannot appear after its correction')}
    CREATE TRIGGER records_linear_lineage BEFORE INSERT ON records WHEN NEW.supersedes_id IS NOT NULL AND (
        (NEW.legacy = 0 AND (NEW.supersedes_id = NEW.id
                             OR EXISTS (SELECT 1 FROM records s WHERE s.supersedes_id = NEW.supersedes_id)))
        OR (NEW.legacy = 1 AND (EXISTS (SELECT 1 FROM records s WHERE s.supersedes_id = NEW.supersedes_id AND s.legacy = 0)
                                OR EXISTS (SELECT 1 FROM records p WHERE p.id = NEW.supersedes_id AND p.legacy = 0))))
    {_abort('a record is corrected at most once and never by itself')}
    CREATE TRIGGER records_correction_supersedes AFTER INSERT ON records WHEN NEW.legacy = 0 AND NEW.supersedes_id IS NOT NULL
    BEGIN UPDATE records SET status = 'superseded' WHERE id = NEW.supersedes_id AND status = 'active'; END;
    CREATE TRIGGER records_immutable BEFORE UPDATE OF id, content, source, sensitivity, created_at, supersedes_id, legacy ON records
    {_abort('source records are immutable evidence')}
    CREATE TRIGGER records_superseded_only_by_correction BEFORE UPDATE OF status ON records
    WHEN NOT (OLD.status = 'active' AND NEW.status = 'superseded'
              AND EXISTS (SELECT 1 FROM records WHERE supersedes_id = OLD.id))
    {_abort('evidence is superseded only by inserting its correction')}
    CREATE TRIGGER records_removed_only_by_forgetting BEFORE DELETE ON records WHEN NOT {_RECORD_FORGOTTEN.format('OLD.id')}
    {_abort('records are removed only by forgetting (tombstone)')}

    -- Forgetting evidence = writing its tombstone: the record and every claim citing it go with it.
    CREATE TRIGGER tombstones_well_formed BEFORE INSERT ON tombstones
    WHEN typeof(NEW.id) <> 'text' OR typeof(NEW.deleted_at) <> 'text'
    {_abort('malformed tombstone')}
    CREATE TRIGGER tombstones_idempotent BEFORE INSERT ON tombstones WHEN {_RECORD_FORGOTTEN.format('NEW.id')}
    BEGIN SELECT RAISE(IGNORE); END;
    CREATE TRIGGER tombstones_forget AFTER INSERT ON tombstones BEGIN
        INSERT INTO claim_tombstones(id, deleted_at)
            SELECT DISTINCT claim_id, NEW.deleted_at FROM claim_sources WHERE record_id = NEW.id;
        DELETE FROM records WHERE id = NEW.id;
    END;
    CREATE TRIGGER tombstones_no_update BEFORE UPDATE ON tombstones {_abort('tombstones are permanent')}
    CREATE TRIGGER tombstones_no_delete BEFORE DELETE ON tombstones {_abort('tombstones are permanent')}
"""


def _no_nul(*columns: str) -> str:
    return " OR ".join(f"instr(coalesce({c}, ''), char(0)) > 0" for c in columns)


# Schema 5 additions (ADR-0006), applied in the migration transaction: the table before the validity scan (empty,
# so every claim created before schema 5 is `unconfirmed`), the rules after the rowid rebuild. A fresh vault takes
# the same path, so fresh and migrated vaults have identical schemas.
EVIDENCE_SETS_TABLE = f"""
    -- D-A: a write-once commitment to a claim's complete evidence set: how many links it has and a digest binding
    -- the claim id to every (record id, pinned evidence hash). Written in the creation transaction, after the links
    -- and before the creation event (`creation`), or, for a claim created before schema 5, by an explicit human
    -- revalidation of the surviving links (`revalidation`). Removed only with the claim, by forgetting it.
    CREATE TABLE claim_evidence_sets (
        claim_id TEXT PRIMARY KEY REFERENCES claims(id),
        link_count INTEGER NOT NULL CHECK(typeof(link_count) = 'integer' AND link_count BETWEEN 1 AND {rules.MAX_SOURCES}),
        digest TEXT NOT NULL CHECK(typeof(digest) = 'text' AND length(digest) = 64),
        basis TEXT NOT NULL CHECK(basis IN ('creation', 'revalidation')),
        note TEXT CHECK(note IS NULL OR (typeof(note) = 'text' AND length(note) <= {rules.MAX_NOTE})),
        at TEXT NOT NULL CHECK(typeof(at) = 'text')
    ) WITHOUT ROWID;
"""
SCHEMA5_ADDITIONS = f"""
    -- The commitment's own rules are triggers, which hold even for a connection that disables CHECK constraints. A
    -- creation commitment precedes the creation event. A revalidation is refused by the application for a claim
    -- in a terminal status, but storage accepts it at any point, so a backup of a claim revalidated and later
    -- rejected restores (its commitment is written after the history is replayed).
    CREATE TRIGGER claim_evidence_sets_write_once BEFORE INSERT ON claim_evidence_sets WHEN
        EXISTS (SELECT 1 FROM claim_evidence_sets WHERE claim_id = NEW.claim_id)
        OR NOT EXISTS (SELECT 1 FROM claims WHERE id = NEW.claim_id)
        OR NEW.link_count IS NOT (SELECT count(*) FROM claim_sources WHERE claim_id = NEW.claim_id)
        OR typeof(NEW.digest) <> 'text' OR length(NEW.digest) <> 64 OR NEW.basis NOT IN ('creation', 'revalidation')
        OR (NEW.basis = 'creation' AND EXISTS (SELECT 1 FROM claim_events WHERE claim_id = NEW.claim_id))
        OR {_no_nul('NEW.digest', 'NEW.note', 'NEW.at')}
    {_abort('an evidence-set commitment is written once: at creation, or by revalidating a claim created before schema 5')}
    CREATE TRIGGER claim_evidence_sets_no_update BEFORE UPDATE ON claim_evidence_sets
    {_abort('evidence-set commitments are write-once')}
    CREATE TRIGGER claim_evidence_sets_no_delete BEFORE DELETE ON claim_evidence_sets WHEN NOT {_CLAIM_FORGOTTEN.format('OLD.claim_id')}
    {_abort('evidence-set commitments are removed only by forgetting their claim')}
    -- Forgetting a claim also removes its commitment (this replaces the schema 4 trigger of the same name).
    DROP TRIGGER claim_tombstones_forget;
    CREATE TRIGGER claim_tombstones_forget AFTER INSERT ON claim_tombstones BEGIN
        DELETE FROM claim_evidence_sets WHERE claim_id = NEW.id;
        DELETE FROM claim_events WHERE claim_id = NEW.id;
        DELETE FROM claim_sources WHERE claim_id = NEW.id;
        DELETE FROM claims WHERE id = NEW.id;
    END;

    -- D-C: no embedded NUL in current canonical text or identifiers, so SQLite's length() (which stops at a NUL)
    -- and Python count the same characters. Triggers, because a connection can switch CHECK constraints off.
    -- Legacy (ADR-0002) records keep theirs; record tombstones accept any record id, so such a record can always
    -- be forgotten, and their times are written by Sovereign.
    CREATE TRIGGER records_no_nul BEFORE INSERT ON records
    WHEN NEW.legacy = 0 AND ({_no_nul('NEW.id', 'NEW.content', 'NEW.source', 'NEW.created_at', 'NEW.supersedes_id')})
    {_abort('embedded NUL in a source record')}
    CREATE TRIGGER claims_no_nul BEFORE INSERT ON claims WHEN {_no_nul('NEW.id', 'NEW.text', 'NEW.created_at', 'NEW.supersedes_id')}
    {_abort('embedded NUL in a claim')}
    CREATE TRIGGER claim_sources_no_nul BEFORE INSERT ON claim_sources WHEN {_no_nul('NEW.record_id', 'NEW.evidence_sha256')}
    {_abort('embedded NUL in an evidence link')}
    CREATE TRIGGER claim_events_no_nul BEFORE INSERT ON claim_events WHEN {_no_nul('NEW.note', 'NEW.at')}
    {_abort('embedded NUL in claim history')}
    CREATE TRIGGER claim_tombstones_no_nul BEFORE INSERT ON claim_tombstones WHEN {_no_nul('NEW.id')}
    {_abort('embedded NUL in a claim tombstone')}
"""


# Saved conversations (ADR-0014). Transcript content, never memory or authority (ADR-0015, PROPOSED, lets another
# conversation quote an exchange as labelled earlier discussion, nothing more). Backup format 4 carries them
# (ADR-0020, PROPOSED). `conversation_turn_refs` names the vault items a turn's reply was compiled with (`included` only). The
# triggers make every tombstone remove in the same transaction the earliest turn of each conversation that used the
# forgotten item and every later turn (ADR-0008 §6.2's suffix rule), clear that conversation's manual title and count what
# was cleared. They see direct references only. Forget, claim deletion and a trusted restore first delete the exchanges that
# used or repeat the item and drop its references (`Vault._forget_exchanges`), so these triggers then find none.
MAX_MESSAGE, MAX_REPLY, MAX_TITLE, MAX_ITEMS = 16_000, 400_000, 120, 20_000
LINK_LOST = "(link not recorded)"   # a `recall` entry that names no exchange: no id the API accepts holds these characters
ITEMS_LOST = "(used items not recorded)"   # the same, for a turn whose own entries did not fit: it may have used anything it refers to
# Far above any real conversation, far below what a backup can carry (2**53). A backup may hold any number up to that:
# such positions are numbered again and such counts are cut, so the vault can always go on and be backed up again.
MAX_COUNTER = 2**31
SAVE_WAIT = 180     # seconds a finished reply waits for the vault before it is given up
HISTORY_MATCH = 1_000   # leading characters that identify a reply too long to be sent back whole as history


def _purge_conversations(kind: str, table: str) -> str:
    affected = f"""SELECT t.conversation_id, min(t.seq) AS first FROM conversation_turns t
                   JOIN conversation_turn_refs r ON r.turn_id = t.id
                   WHERE r.item_kind = '{kind}' AND r.item_id = NEW.id GROUP BY t.conversation_id"""
    return f"""
    CREATE TRIGGER conversations_forget_{kind} AFTER INSERT ON {table} BEGIN
        UPDATE conversations SET custom_title = NULL,
            cleared = cleared + (SELECT count(*) FROM conversation_turns c, ({affected}) a
                                 WHERE a.conversation_id = conversations.id AND c.conversation_id = a.conversation_id
                                 AND c.seq >= a.first)
        WHERE id IN (SELECT conversation_id FROM ({affected}));
        DELETE FROM conversation_turns WHERE EXISTS (
            SELECT 1 FROM ({affected}) a WHERE a.conversation_id = conversation_turns.conversation_id
            AND conversation_turns.seq >= a.first);
    END;"""


SCHEMA6_ADDITIONS = f"""
    CREATE TABLE conversations (
        id TEXT PRIMARY KEY CHECK(typeof(id) = 'text' AND length(id) BETWEEN 1 AND 64),
        custom_title TEXT CHECK(custom_title IS NULL OR (typeof(custom_title) = 'text'
                                AND length(custom_title) BETWEEN 1 AND {MAX_TITLE})),
        cleared INTEGER NOT NULL DEFAULT 0 CHECK(typeof(cleared) = 'integer' AND cleared >= 0),
        created_at TEXT NOT NULL CHECK(typeof(created_at) = 'text'),
        updated_at TEXT NOT NULL CHECK(typeof(updated_at) = 'text'),
        archived_at TEXT CHECK(archived_at IS NULL OR typeof(archived_at) = 'text')
    ) WITHOUT ROWID;
    CREATE TABLE conversation_turns (
        id TEXT PRIMARY KEY CHECK(typeof(id) = 'text' AND length(id) BETWEEN 1 AND 64),
        conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        seq INTEGER NOT NULL CHECK(typeof(seq) = 'integer' AND seq >= 1),
        kind TEXT NOT NULL CHECK(kind IN ('cloud', 'local')),
        message TEXT NOT NULL CHECK(typeof(message) = 'text' AND length(message) BETWEEN 1 AND {MAX_MESSAGE}),
        reply TEXT NOT NULL CHECK(typeof(reply) = 'text' AND length(reply) <= {MAX_REPLY}),
        provider TEXT NOT NULL CHECK(typeof(provider) = 'text' AND length(provider) BETWEEN 1 AND 40),
        model TEXT CHECK(model IS NULL OR (typeof(model) = 'text' AND length(model) <= 200)),
        reported_model TEXT CHECK(reported_model IS NULL OR (typeof(reported_model) = 'text' AND length(reported_model) <= 200)),
        usage TEXT CHECK(usage IS NULL OR (typeof(usage) = 'text' AND length(usage) <= 2000)),
        items TEXT NOT NULL CHECK(typeof(items) = 'text' AND length(items) <= {MAX_ITEMS}),
        created_at TEXT NOT NULL CHECK(typeof(created_at) = 'text'),
        UNIQUE(conversation_id, seq)
    ) WITHOUT ROWID;
    CREATE TABLE conversation_turn_refs (
        turn_id TEXT NOT NULL REFERENCES conversation_turns(id) ON DELETE CASCADE,
        item_kind TEXT NOT NULL CHECK(item_kind IN ('record', 'claim')),
        item_id TEXT NOT NULL CHECK(typeof(item_id) = 'text' AND length(item_id) BETWEEN 1 AND 200),
        PRIMARY KEY (turn_id, item_kind, item_id)
    ) WITHOUT ROWID;
    CREATE INDEX conversation_turn_refs_item ON conversation_turn_refs(item_kind, item_id);
    {_purge_conversations('record', 'tombstones')}
    {_purge_conversations('claim', 'claim_tombstones')}
"""
# How many trusted restores this vault has had (`Vault._revision`). Part of schema 6 since 2026-12-31; a vault made by an
# earlier draft of schema 6 gets it when it is opened. Local state: never exported.
RESTORES_TABLE = "CREATE TABLE IF NOT EXISTS restores (id INTEGER PRIMARY KEY CHECK(id = 1), count INTEGER NOT NULL CHECK(count >= 1))"

# How many times something was removed here, and for an exchange that a Forget kept although it rests on what went, which of
# those removals it was (`Vault._fallen`, `Vault.changes`). In the vault, so that every process and every open page sees it.
# Ids and counts only. Local state like `restores`: never exported.
# The numbers of the removals that one request made, for its answer: the page that asked knows about those already.
OWN_REMOVALS: ContextVar[list[int] | None] = ContextVar("own_removals", default=None)
REMOVALS_TABLES = ("CREATE TABLE IF NOT EXISTS removals (id INTEGER PRIMARY KEY CHECK(id = 1), count INTEGER NOT NULL CHECK(count >= 1))",
                   "CREATE TABLE IF NOT EXISTS kept_by_forget (turn_id TEXT PRIMARY KEY REFERENCES conversation_turns(id) "
                   "ON DELETE CASCADE, removal INTEGER NOT NULL) WITHOUT ROWID")

# Attached files and web sources of a saved turn (ADR-0025). Both hang off the turn, so whatever removes a turn (Forget's
# suffix rule, Remove, deleting the conversation, a trusted restore) removes them in the same statement, by cascade.
SCHEMA7_ADDITIONS = f"""
    CREATE TABLE conversation_turn_files (
        turn_id TEXT NOT NULL REFERENCES conversation_turns(id) ON DELETE CASCADE,
        position INTEGER NOT NULL CHECK(typeof(position) = 'integer' AND position >= 1),
        name TEXT NOT NULL CHECK(typeof(name) = 'text' AND length(name) BETWEEN 1 AND {attachments.MAX_NAME}),
        kind TEXT NOT NULL CHECK(typeof(kind) = 'text' AND length(kind) BETWEEN 1 AND 20),
        text TEXT NOT NULL CHECK(typeof(text) = 'text' AND length(text) BETWEEN 1 AND {attachments.MAX_FILE_CHARS}),
        note TEXT NOT NULL CHECK(typeof(note) = 'text' AND length(note) <= {attachments.MAX_NOTE}),
        PRIMARY KEY (turn_id, position)
    ) WITHOUT ROWID;
    CREATE TABLE conversation_turn_file_pages (
        turn_id TEXT NOT NULL,
        position INTEGER NOT NULL,
        page INTEGER NOT NULL CHECK(typeof(page) = 'integer' AND page >= 1),
        image BLOB NOT NULL CHECK(typeof(image) = 'blob' AND length(image) BETWEEN 1 AND {attachments.MAX_PAGE_BYTES}),
        PRIMARY KEY (turn_id, position, page),
        FOREIGN KEY (turn_id, position) REFERENCES conversation_turn_files(turn_id, position) ON DELETE CASCADE
    ) WITHOUT ROWID;
    CREATE TABLE conversation_turn_web (
        turn_id TEXT NOT NULL REFERENCES conversation_turns(id) ON DELETE CASCADE,
        position INTEGER NOT NULL CHECK(typeof(position) = 'integer' AND position >= 1),
        kind TEXT NOT NULL CHECK(kind IN ('query', 'source')),
        title TEXT NOT NULL CHECK(typeof(title) = 'text' AND length(title) <= 500),
        url TEXT CHECK((kind = 'query' AND url IS NULL) OR (kind = 'source' AND typeof(url) = 'text'
                       AND length(url) <= 2000 AND (url LIKE 'https://%' OR url LIKE 'http://%'))),
        PRIMARY KEY (turn_id, position)
    ) WITHOUT ROWID;
"""
ATTACHMENT_TABLES = frozenset({"conversation_turn_files", "conversation_turn_file_pages", "conversation_turn_web"})

# --- Schema 8 (ADR-0022): local vectors for conversation recall -----------------
# Derived from one saved exchange and disposable: rebuilt from it at any time, never exported, never authority. A vector
# still says something about the text it came from, so it may not outlive it: the trigger removes it with its turn in
# the same transaction, whatever deleted the turn (Forget, a restore's tombstone, a conversation, a raw connection
# without foreign keys). Two more triggers drop it when its turn's id or text is replaced underneath it. 1536 = 384 numbers of 4 bytes; 128 = recall.MAX_CHUNKS.
# The lineage triggers ask whether a predecessor has a current (legacy = 0) successor. Without `legacy` in the index they
# read every legacy sibling for each insert, so restoring many records of one predecessor was quadratic (Issue #16).
LINEAGE_INDEX = "CREATE INDEX IF NOT EXISTS ix_records_lineage ON records(supersedes_id, legacy);"
SCHEMA8_ADDITIONS = f"""
    CREATE TABLE conversation_turn_vectors (
        turn_id TEXT PRIMARY KEY REFERENCES conversation_turns(id) ON DELETE CASCADE,
        index_version TEXT NOT NULL CHECK(typeof(index_version) = 'text' AND length(index_version) BETWEEN 1 AND 100),
        vectors BLOB NOT NULL CHECK(typeof(vectors) = 'blob' AND length(vectors) BETWEEN 1536 AND 1536 * 128
                                    AND length(vectors) % 1536 = 0)
    ) WITHOUT ROWID;
    CREATE TRIGGER conversation_turn_vectors_forget AFTER DELETE ON conversation_turns BEGIN
        DELETE FROM conversation_turn_vectors WHERE turn_id = OLD.id;
    END;
    CREATE TRIGGER conversation_turn_vectors_new_turn AFTER INSERT ON conversation_turns BEGIN
        DELETE FROM conversation_turn_vectors WHERE turn_id = NEW.id;
    END;
    CREATE TRIGGER conversation_turn_vectors_new_text AFTER UPDATE OF id, message, reply ON conversation_turns BEGIN
        DELETE FROM conversation_turn_vectors WHERE turn_id IN (OLD.id, NEW.id);
    END;
    {LINEAGE_INDEX}
"""


class ForgetImpactChanged(Exception):
    """The effect of a Forget changed between its preview and its execution."""


class VaultTextUnreadable(sqlite3.DatabaseError):
    """Stored text is not valid UTF-8; never carry the offending value in the error."""


UNREADABLE_TEXT = "Vault contains unreadable text. The operation was refused; no data was repaired."


def _decode_text(value: bytes) -> str:
    # SQLite accepts invalid UTF-8 TEXT. Its default decoder includes the row's text in an
    # OperationalError, which can reach server logs (Issue #15). Decode strictly without
    # carrying a UnicodeDecodeError (or its bytes) as this exception's cause or context.
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        pass
    raise VaultTextUnreadable(UNREADABLE_TEXT) from None


class VaultStateInvalid(RuntimeError):
    """The vault holds canonical states that no backup could restore exactly (ADR-0006).

    Raised before a migration commits or an export is handed out, so Sovereign never reports a migration
    or a backup as successful for such a vault. `findings` maps a finding class to a count and never
    carries row contents. Nothing is changed when it is raised.
    """

    def __init__(self, findings: dict[str, int], action: str):
        self.findings = dict(findings)
        summary = ", ".join(f"{kind} ({count})" for kind, count in sorted(self.findings.items()))
        super().__init__(f"{action} refused: the vault holds states no backup could restore exactly: {summary}. "
                         "Nothing was changed. See ADR-0006, recovery of invalid vault states.")


def evidence_hash(record: Mapping) -> str:
    """Fingerprint of a record's identity: id, content, provenance, sensitivity, time and lineage."""
    canonical = json.dumps([record[k] for k in EVIDENCE_FIELDS], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def evidence_set_digest(claim_id: str, source_hashes: Mapping[str, str | None]) -> str:
    """Commitment digest of a claim's complete evidence set: the claim id and every (record id, pinned hash) link."""
    links = sorted([rid, digest] for rid, digest in source_hashes.items())
    canonical = json.dumps([claim_id, links], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _has_nul(*values) -> bool:
    return any(isinstance(v, str) and "\x00" in v for v in values)


def _record_retrieval_state(record: Mapping, score: int, effective: tuple[str, str | None]) -> list:
    """Policy projection of a relevant record for the retrieval fingerprint (ADR-0004, ADR-0007 §7.3).

    A record is immutable apart from its status (ADR-0003 triggers); its evidence hash pins the rest of
    its identity (content, source, sensitivity, time, lineage) without carrying raw content. Its effective
    sensitivity and basis bind the policy-relevant state of every predecessor.
    """
    return [record["id"], score, record["created_at"], record["status"], record["sensitivity"], evidence_hash(record),
            *effective]


def _claim_retrieval_state(claim: Mapping, score: int, effective: tuple[str, str | None], sources: Mapping) -> list:
    """Policy projection of a relevant claim for the retrieval fingerprint (ADR-0004, ADR-0007 §7.3): every
    independent input of the Context Compiler's decisions about it, derived from current evidence and never from
    stored authority: lifecycle status, support, effective sensitivity and basis, evidence-set integrity, authority,
    and each source's current state, stored label, effective sensitivity and the evidence hash its link pins."""
    return [claim["id"], score, claim["created_at"], claim["status"], claim["support"], *effective, claim["integrity"],
            claim["authoritative"],
            [[s["id"], s["state"], s["sensitivity"], sources[s["id"]][0], claim["source_hashes"][s["id"]]]
             for s in claim["sources"]]]


def _evidence_state(record: Mapping | None, pinned: str | None, digest: str | None) -> str:
    """The state of one evidence link: its record's status only if the record is the one the link pinned."""
    if record is None:
        return "missing"
    return record["status"] if pinned == digest else "unverified"   # a different identity, or never seen at link time


class _Sensitivity:
    """Effective sensitivity (ADR-0007) of records and claims in ONE open read snapshot.

    SQL here only fetches rows; `context.SensitivityResolver` and `context.evidence_sensitivity` decide, for the
    compiler, the library, the correction check, saved conversations and recall alike. With `rows` and
    `claim_pointers` (the compiler's own full scans) no lineage query is made at all. Otherwise only the rows within
    `limit` predecessors of what is asked are read, in batches. No claim text, note or decision history is read.
    """
    BATCH = 500

    def __init__(self, db: sqlite3.Connection, limit: int, rows: list | None = None,
                 claim_pointers: dict[str, object] | None = None):
        self.db, self.limit = db, limit
        self.complete = rows is not None
        self.rows = {row["id"]: row for row in rows or ()}
        self.nodes = {i: context.LineageNode.record(row["sensitivity"], row["status"], row["supersedes_id"])
                      for i, row in self.rows.items()}
        self.claim_pointers = dict(claim_pointers or {})
        self.evidence: dict[str, str] = {}
        self.hashes: dict[str, str] = {}
        if self.complete:
            corrected = {node.pointer for i, node in self.nodes.items() if isinstance(node.pointer, str) and node.pointer != i}
            self.resolver = context.SensitivityResolver("own", self.nodes.get, corrected, limit)

    def _select(self, sql: str, ids) -> Iterator[sqlite3.Row]:
        ids = list(ids)
        for start in range(0, len(ids), self.BATCH):
            batch = ids[start:start + self.BATCH]
            yield from self.db.execute(sql.format(",".join("?" * len(batch))), batch).fetchall()

    def _reach(self, starts, pointer_of, load) -> set[str]:
        """Every id within `limit` predecessors of a start, loading rows a level at a time. An id already seen was
        reached with at least as many steps left, so shared ancestors are read once and cycles end."""
        seen: set[str] = set()
        level = set(starts)
        for _ in range(self.limit + 1):
            level -= seen
            if not level:
                break
            seen |= level
            load(level)
            level = {p for p in map(pointer_of, level) if isinstance(p, str)}
        return seen

    def records(self, ids) -> dict[str, tuple[str, str | None]]:
        ids = set(ids)
        if self.complete:
            return {i: self.resolver.resolve(i) for i in ids}

        def load(level):
            for row in self._select("SELECT id, supersedes_id, sensitivity, status FROM records WHERE id IN ({})",
                                    level - self.nodes.keys()):
                self.nodes[row["id"]] = context.LineageNode.record(row["sensitivity"], row["status"], row["supersedes_id"])
        self._reach(ids, lambda i: self.nodes[i].pointer if i in self.nodes else None, load)
        corrected = {row["supersedes_id"] for row in self._select(
            "SELECT supersedes_id FROM records WHERE supersedes_id IN ({}) AND supersedes_id <> id", ids)}
        # A new resolver per call: what it remembers holds only for walks that start where the rows were loaded.
        resolver = context.SensitivityResolver("own", self.nodes.get, corrected, self.limit)
        return {i: resolver.resolve(i) for i in ids}

    def claims(self, ids, hydrated: Mapping[str, Mapping] | None = None) -> dict[str, tuple[str, str | None]]:
        ids = set(ids)

        def load(level):
            if not self.complete:
                self.claim_pointers.update((row["id"], row["supersedes_id"]) for row in self._select(
                    "SELECT id, supersedes_id FROM claims WHERE id IN ({})", level - self.claim_pointers.keys()))
        reached = self._reach(ids, self.claim_pointers.get, load)
        self._derive_evidence({i for i in reached if i in self.claim_pointers}, hydrated or {})

        def lookup(i):
            return (context.LineageNode(self.evidence[i] == "private", self.claim_pointers[i])
                    if i in self.evidence else None)
        resolver = context.SensitivityResolver("evidence", lookup, limit=self.limit)
        return {i: resolver.resolve(i) for i in ids}

    def _derive_evidence(self, ids: set[str], hydrated: Mapping[str, Mapping]) -> None:
        """Evidence-derived sensitivity of these claims, set-oriented; a claim already hydrated is not read again."""
        ids = ids - self.evidence.keys()
        state: dict[str, tuple[list[tuple[str, str]], str]] = {
            i: ([(s["id"], s["state"]) for s in hydrated[i]["sources"]], hydrated[i]["integrity"]) for i in ids if i in hydrated}
        rest = ids - state.keys()
        links: dict[str, dict[str, str | None]] = {i: {} for i in rest}
        for row in self._select("SELECT claim_id, record_id, evidence_sha256 FROM claim_sources WHERE claim_id IN ({})", rest):
            links[row["claim_id"]][row["record_id"]] = row["evidence_sha256"]
        committed = {row["claim_id"]: (row["link_count"], row["digest"]) for row in self._select(
            "SELECT claim_id, link_count, digest FROM claim_evidence_sets WHERE claim_id IN ({})", rest)}
        cited = {rid for hashes in links.values() for rid in hashes}
        if not self.complete:
            self.rows.update((row["id"], row) for row in self._select(
                "SELECT * FROM records WHERE id IN ({})", cited - self.rows.keys()))
        for rid in cited:
            if rid in self.rows and rid not in self.hashes:
                self.hashes[rid] = evidence_hash(self.rows[rid])
        for i, hashes in links.items():
            state[i] = ([(rid, _evidence_state(self.rows.get(rid), pinned, self.hashes.get(rid)))
                         for rid, pinned in hashes.items()],
                        rules.integrity_of(committed.get(i), (len(hashes), evidence_set_digest(i, hashes))))
        effective = self.records({rid for sources, _ in state.values() for rid, _ in sources})
        for i, (sources, integrity) in state.items():
            self.evidence[i] = context.evidence_sensitivity([(st, effective[rid][0]) for rid, st in sources], integrity)


def _encode_cursor(created_at: str, claim_id: str) -> str:
    return base64.urlsafe_b64encode(json.dumps([created_at, claim_id]).encode("utf-8")).decode("ascii")


def _decode_cursor(cursor: str) -> tuple[str, str]:
    try:
        key = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")))
    except (ValueError, UnicodeError):
        raise ValueError("Invalid cursor.") from None
    if not (isinstance(key, list) and len(key) == 2 and all(isinstance(k, str) for k in key)):
        raise ValueError("Invalid cursor.")
    return key[0], key[1]


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _is_text(value, low: int = 0, high: int | None = None) -> bool:
    return isinstance(value, str) and low <= len(value) and (high is None or len(value) <= high)


def _lineage_order(items: list[dict], final_status) -> list[dict]:
    """Validate a payload's supersession lineage and order it predecessors-first.

    V0 lineage is linear: no self-supersession, at most one successor per item, no cycles,
    and an item superseded by another item in the same payload must itself be `superseded`.
    """
    by_id: dict[str, dict] = {}
    for item in items:
        if item["id"] in by_id:
            raise ValueError("Duplicate id in import.")
        by_id[item["id"]] = item
    successor: dict[str, str] = {}
    for item in items:
        predecessor = item["supersedes_id"]
        if predecessor is None:
            continue
        if predecessor == item["id"]:
            raise ValueError("Self-supersession in import.")
        if predecessor in successor:
            raise ValueError("Multiple successors for one item in import.")
        successor[predecessor] = item["id"]
        if predecessor in by_id and final_status(by_id[predecessor]) != "superseded":
            raise ValueError("An item with a successor in the import must be superseded.")
    ordered = []
    for item in items:
        if item["supersedes_id"] in by_id:
            continue  # not a chain start
        node = item
        while node is not None:
            ordered.append(node)
            node = by_id.get(successor.get(node["id"]))
    if len(ordered) != len(items):
        raise ValueError("Cyclic supersession in import.")
    return ordered


# Fixed text: it names no record, no predecessor and no reason (ADR-0007 §5).
CORRECTION_RESTRICTED = ("This record is restricted to this device, directly or through an earlier version, so its correction "
                         "cannot be marked private. Omit the classification or choose sensitive.")


# --- Conversations in a backup (ADR-0020, PROPOSED) ------------------------------------------------------------

CONVERSATION_COLUMNS = ("id", "custom_title", "cleared", "created_at", "updated_at", "archived_at")
TURN_COLUMNS = ("id", "seq", "kind", "message", "reply", "provider", "model", "reported_model", "usage", "items", "created_at")
_CONVERSATION_ID = re.compile(r"[A-Za-z0-9-]{1,64}")   # what the API accepts: any other id could not be opened or deleted
FILE_COLUMNS, WEB_COLUMNS = ("position", "name", "kind", "text", "note"), ("position", "kind", "title", "url")
MAX_POSITION = 9999                     # the largest [F<number>] a request may carry
PICTURES_LEFT_OUT = "Page pictures are not in backups. "
_ITEM_KEYS = {"id", "type", "role", "label", "pinned"}


def _storable(value, low: int, high: int) -> bool:
    """Text a conversation column holds. Transcripts may contain a NUL (a model can write one), so both lengths must
    fit: Python's, and SQLite's `length()`, which stops at the NUL and is what the column's CHECK measures."""
    if not isinstance(value, str) or len(value) > high or len(value.split("\x00", 1)[0]) < low:
        return False
    try:
        value.encode("utf-8")   # an unpaired surrogate cannot be stored
    except UnicodeEncodeError:
        return False
    return True


def _stored_json(text: str):
    """JSON text as stored, or ValueError for anything the interface could not send back to the browser."""
    try:
        value = json.loads(text)
        json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        return value
    except (ValueError, RecursionError):
        raise ValueError("Invalid conversation in backup.") from None


def _parse_conversations(payload: dict) -> list[dict]:
    """Validate a format 4 or 5 backup's conversations as strictly as storage and the interface need; `[]` for formats 1-3.

    Call after `Vault._parse` accepted the payload. Unlike an unknown key in a record, one here is refused: only
    Sovereign writes this section. A reference must name an item the backup holds, or one it says was forgotten.
    """
    if payload["schema"] not in EXPORT_SCHEMAS[3:]:
        return []
    extra = {"files", "web"} if payload["schema"] == EXPORT_SCHEMA else set()
    refused = ValueError("Invalid conversation in backup.")   # never quotes the text
    conversations = payload.get("conversations")
    if not isinstance(conversations, list):
        raise refused
    known = {("record", r["id"]) for r in payload["records"] + payload["tombstones"]}
    known |= {("claim", c["id"]) for c in payload.get("claims", []) + payload.get("claim_tombstones", [])}
    counter = lambda v, low: type(v) is int and low <= v < 2**53   # noqa: E731
    optional = lambda v, low, high: v is None or _storable(v, low, high)   # noqa: E731
    seen_conversations, seen_turns = set(), set()
    parsed = []
    for conv in conversations:
        if (not isinstance(conv, dict) or set(conv) != {*CONVERSATION_COLUMNS, "turns"}
                or not isinstance(conv["id"], str) or not _CONVERSATION_ID.fullmatch(conv["id"])
                or conv["id"] in seen_conversations or not optional(conv["custom_title"], 1, MAX_TITLE)
                or not counter(conv["cleared"], 0)
                or not all(_storable(conv[k], 1, 64) for k in ("created_at", "updated_at"))
                or not optional(conv["archived_at"], 1, 64) or not isinstance(conv["turns"], list)):
            raise refused
        seen_conversations.add(conv["id"])
        turns, last = [], 0
        for turn in conv["turns"]:
            if (not isinstance(turn, dict) or set(turn) != {*TURN_COLUMNS, "refs", *extra}
                    or not isinstance(turn["id"], str) or not _CONVERSATION_ID.fullmatch(turn["id"])
                    or turn["id"] in seen_turns or not counter(turn["seq"], last + 1)
                    or turn["kind"] not in ("cloud", "local")
                    or not _storable(turn["message"], 1, MAX_MESSAGE) or not _storable(turn["reply"], 0, MAX_REPLY)
                    or not _storable(turn["provider"], 1, 40)
                    or not all(optional(turn[k], 0, 200) for k in ("model", "reported_model"))
                    or not optional(turn["usage"], 1, 2000) or not _storable(turn["items"], 2, MAX_ITEMS)
                    or not _storable(turn["created_at"], 1, 64) or not isinstance(turn["refs"], list)):
                raise refused
            seen_turns.add(turn["id"])
            last = turn["seq"]
            refs = [tuple(r) for r in turn["refs"] if isinstance(r, list) and len(r) == 2
                    and all(isinstance(part, str) for part in r)]
            if len(refs) != len(turn["refs"]) or len(set(refs)) != len(refs) or not set(refs) <= known:
                raise refused
            if turn["usage"] is not None and not isinstance(_stored_json(turn["usage"]), dict):
                raise refused
            items = _stored_json(turn["items"])
            if not isinstance(items, list):
                raise refused
            for item in items:
                if (not isinstance(item, dict) or not {"id", "type"} <= set(item) <= _ITEM_KEYS
                        or not isinstance(item["id"], str) or item["type"] not in ("source", "claim", "recall")   # the compiler's types
                        or not all(item.get(k) is None or isinstance(item[k], str) for k in ("role", "label"))
                        or item.get("pinned") not in (None, True, False)):
                    raise refused
                # A `recall` entry may name an exchange its owner deleted since (ADR-0015, decision 7).
                if item["type"] != "recall" and ("claim" if item["type"] == "claim" else "record", item["id"]) not in refs:
                    raise refused   # Forget could not reach this turn through an item it says it used
            files, web = turn.get("files", []), turn.get("web", [])
            if not isinstance(files, list) or not isinstance(web, list):
                raise refused
            for rows, columns in ((files, FILE_COLUMNS), (web, WEB_COLUMNS)):
                if (any(not isinstance(r, dict) or set(r) != set(columns) or not counter(r["position"], 1) or r["position"] > MAX_POSITION for r in rows)
                        or len({r["position"] for r in rows}) != len(rows)):
                    raise refused
            if (any(not _storable(f["name"], 1, attachments.MAX_NAME) or f["kind"] not in attachments.KINDS or not _storable(f["note"], 0, attachments.MAX_NOTE)
                    or not _storable(f["text"], 1, attachments.MAX_FILE_CHARS) for f in files)
                    or any(not _storable(w["title"], 0, 500) or w["kind"] not in ("query", "source")
                           or (w["url"] is not None if w["kind"] == "query" else websearch.address(w["url"]) is None) for w in web)):
                raise refused          # an address becomes a link in the interface, so it is checked as when it was found
            turns.append({**turn, "refs": set(refs), "files": files, "web": web})
        parsed.append({**conv, "turns": turns})
    return parsed


def _stored_items(text: str) -> list[dict] | None:
    """A turn's stored `items`, or None if any entry cannot be read (only a raw write can store one)."""
    try:
        items = json.loads(text)
        for item in items:
            item["id"].encode()     # text that SQLite can hold: AttributeError or UnicodeEncodeError if not
            if not isinstance(item["type"], str):
                return None
        return list(items)
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return None


def _recall_links(items: str) -> list[str] | None:
    """The saved exchanges a turn quotes or otherwise rests on, from its stored `items`; None if they cannot be read."""
    entries = _stored_items(items)
    return None if entries is None else [item["id"] for item in entries if item["type"] == "recall"]


def _walk(start, links: Mapping[str, list[str]]) -> set[str]:
    """`start` and everything `links` leads to from it. Visits each link once, so it is linear and a cycle ends."""
    found = set(start)
    queue = list(found)
    while queue:
        for name in links.get(queue.pop(), ()):
            if name not in found:
                found.add(name)
                queue.append(name)
    return found


# How Forget tells that a later exchange repeats what is forgotten (ADR-0015, decision 6). A word found in this many other
# places of the vault says nothing about where an exchange got it. Scripts written without spaces, and Korean, whose words
# carry their particles, cannot be compared word by word.
COMMON, COMPARED, LONG_NUMBER = 3, 2_000, 5
_NO_SPACES = re.compile("[\u0e00-\u0eff\u1000-\u109f\u1100-\u11ff\u1780-\u17ff\u3040-\u30ff\u3130-\u318f\u3400-\u9fff"
                        "\uac00-\ud7af\uf900-\ufaff\U00020000-\U0003ffff]")
_WORDS, _LETTERS, _DIGITS = re.compile(r"[^\W_]+"), re.compile(r"[^\W\d_]+"), re.compile(r"\d+")
# One number written in groups: 4,417 or 555 - 867 - 5309. Possessive, so a long run of digits is read once.
_NUMBER = re.compile(r"(?<!\d)\d++(?:[^\w\n]{1,3}+\d++)+")
_SYMBOLS = re.compile(r"[^\w\s]{3,}")                     # a password or a row of emoji; needs three different ones
_LETTER = re.compile(r"(?<![\w'\u2019])[B-HJ-Z](?!\w)")      # "Vitamin K"; "A" and "I" are words
_PLAIN = str.maketrans({"\u0131": "i", "\u00f8": "o", "\u0142": "l", "\u00e6": "ae", "\u0153": "oe", "\u0111": "d", "\u00f0": "d", "\u00fe": "th"})


def _comparable(text: str, terms: dict[str, tuple[str, ...]]) -> tuple[set[str], set[str]]:
    """The words and the numbers of a text, however they are written: case, accents, width, invisible characters, `_` and
    the marks inside a number make no difference. `terms` keeps the form of each word seen, for this comparison only."""
    text = text.replace("_", " ")
    marks = {f"={letter}" for letter in _LETTER.findall(text)} | {"".join(m.split()) for m in _SYMBOLS.findall(text) if len(set(m)) >= 3}
    if not text.isascii():
        text = unicodedata.normalize("NFKD", _NO_SPACES.sub(" ", unicodedata.normalize("NFKC", text)).casefold())
        text = "".join(c for c in text if unicodedata.category(c) not in ("Mn", "Mc", "Me", "Cf")).translate(_PLAIN)
        text = re.sub(r"\d", lambda digit: str(int(digit[0])), text)
    text = text.lower()
    words = set(_WORDS.findall(text))
    words = {w for w in words if not w.isdigit()}.union(*(_LETTERS.findall(w) for w in words))
    numbers = set(_DIGITS.findall(text)) | {re.sub(r"\D", "", n) for n in _NUMBER.findall(text)}
    for word in words:
        if word not in terms:
            terms[word] = context.terms_of(word)
    return marks.union(*(terms[w] for w in words)), numbers


def _literal(text: str) -> tuple[str, str]:
    """A text as written, apart from case, width and spacing; and the same without the marks inside its numbers."""
    text = " ".join(unicodedata.normalize("NFKC", text).casefold().split())
    return text, re.sub(r"(?<=\d)[^\w\s](?=\d)", "", text)


def _holds(text: tuple[str, str], item: tuple[str, str]) -> bool:
    """Whether a text holds the whole item, not as a part of a longer word or number."""
    def edge(char: str) -> str:
        return r"\d" if char.isdigit() else r"[^\W\d_]" if char.isalpha() else r"(?!)"
    return any(i and i in t and re.search(f"(?<!{edge(i[0])}){re.escape(i)}(?!{edge(i[-1])})", t) for t, i in zip(text, item))


def _repeating(forgotten: list[str], elsewhere: Iterable[str], candidates: dict) -> tuple[set, set]:
    """The keys of the `candidates` whose text repeats one of the `forgotten` ones, by its words; and of those that only
    share something telling with one, which is less than repeating it. Errs towards yes.

    A text repeats one if it holds it literally, or all its words and numbers, however common they are, or any number of `LONG_NUMBER` digits
    or more. Otherwise it repeats it if it holds a word (in a long text, two; in a very long one, four) that hardly occurs in
    the rest of the vault, any such number, or half of all its words. A word also counts inside a longer one. Nothing here
    sees a paraphrase, a translation or another form of a word. So the person is told how many exchanges are kept, and how
    many of those share a rare word or a number with what is forgotten, and can remove them too. If a forgotten text cannot
    be compared, everything repeats it."""
    terms: dict[str, tuple[str, ...]] = {}
    wanted = [_comparable(text, terms) for text in forgotten]
    if any(not (words or numbers) or _NO_SPACES.search(unicodedata.normalize("NFKC", text))
           for (words, numbers), text in zip(wanted, forgotten)):
        return set(candidates), set()
    counts = dict.fromkeys(set().union(*(words | numbers for words, numbers in wanted)), 0)
    for text in elsewhere:
        words, numbers = _comparable(text, terms)
        for term in counts.keys() & (words | numbers):
            counts[term] += 1
    found = {key: _comparable(text, terms) for key, text in candidates.items()}
    # Every distinct word of the candidates once, to find those that hold a wanted one inside.
    within: tuple[dict[str, set[str]], ...] = ({}, {})
    for kind in (0, 1):
        page = "\n" + "\n".join(sorted(set().union(*(f[kind] for f in found.values())))) + "\n"
        for term in set().union(*(w[kind] for w in wanted)):
            inside = len(term) >= 4 or (kind == 0 and len(term) == 3 and not term.isascii())
            at = page.find(term if inside else f"\n{term}\n")
            while at >= 0:
                start = page.rfind("\n", 0, at + 1) + 1
                end = page.index("\n", start)
                within[kind].setdefault(page[start:end], set()).add(term)
                at = page.find(term, end) if inside else -1
    out, near = set(), set()
    whole = [_literal(text) for text in forgotten]
    for key, (words, numbers) in found.items():
        literal = _literal(candidates[key])
        if any(_holds(literal, item) for item in whole):
            out.add(key)
            continue
        held = set().union(*(within[0].get(w, ()) for w in words))
        said = set().union(*(within[1].get(n, ()) for n in numbers))
        told = {n for n in said if counts[n] < COMMON or len(n) >= LONG_NUMBER}
        for own, digits in wanted:
            telling = {w for w in own if counts[w] < COMMON}
            if (told & digits or own <= held and digits <= said or len(telling & held) >= (1 if len(telling) <= 12 else 2 if len(telling) <= 60 else 4)
                    or own and 2 * len(own & held) >= len(own)):
                out.add(key)
                break
            if telling & held or digits & said:
                near.add(key)
    return out, near - out


class _Lineage:
    """What each saved exchange was written from (ADR-0007 §20): the cloud exchange before it in its conversation, and
    every exchange its stored `recall` entries name. `turns` are (id, conversation_id, kind, items) in conversation
    order. For disclosure, local turns are in no exchange's past: their answer is a fixed sentence and never becomes
    history. For `forget`, every turn rests on the one before it, local or not (the suffix rule of ADR-0008 §6.2).

    `reach` is the one definition of "rests on, however indirectly": recall, history, Forget and restore all use it."""

    def __init__(self, turns, forget: bool = False):
        turns = [tuple(t) for t in turns]
        self.ids = {t[0] for t in turns}
        self.dependents: dict[str, list[str]] = {}
        self.broken: set[str] = set()       # names an exchange that no longer exists, or cannot be read
        before: dict[str, str] = {}
        for turn_id, conversation, kind, items in turns:
            links = _recall_links(items)
            if links is None or not self.ids.issuperset(links):
                self.broken.add(turn_id)
            links = list(links or ())
            if kind == "cloud" or forget:
                if conversation in before:
                    links.append(before[conversation])
                before[conversation] = turn_id
            for source in links:
                self.dependents.setdefault(source, []).append(turn_id)

    def reach(self, start) -> set[str]:
        """`start` and every exchange that rests on one of them."""
        return _walk(start, self.dependents)

    def sources(self) -> dict[str, list[str]]:
        """The same links the other way: for each exchange, those it rests on directly."""
        found: dict[str, list[str]] = {}
        for source, dependents in self.dependents.items():
            for turn_id in dependents:
                found.setdefault(turn_id, []).append(source)
        return found


def _unfollowable(lineage: _Lineage) -> set[str]:
    """Restricted for a reason that no reference shows: a link behind the exchange leads nowhere."""
    return lineage.reach(lineage.broken)


def _outdated(db: sqlite3.Connection, lineage: _Lineage) -> set[str]:
    """Exchanges written before the correction of something they rest on, however indirectly: a record or claim that has
    a successor made since, or a claim whose evidence has one. What they say about it is the old version. A correction of a
    claim counts until the person rejects it."""
    corrected = db.execute("""WITH newer AS (SELECT supersedes_id AS id, created_at FROM records WHERE supersedes_id IS NOT NULL)
        SELECT r.turn_id, max(s.created_at) AS at FROM conversation_turn_refs r JOIN (
            SELECT 'record' AS kind, id, created_at FROM newer
            UNION ALL SELECT 'claim', c.claim_id, n.created_at FROM claim_sources c JOIN newer n ON n.id = c.record_id
            UNION ALL SELECT 'claim', supersedes_id, created_at FROM claims WHERE supersedes_id IS NOT NULL AND status <> 'rejected') s
        ON s.kind = r.item_kind AND s.id = r.item_id GROUP BY r.turn_id ORDER BY at DESC""").fetchall()
    if not corrected:
        return set()
    written = dict(db.execute("SELECT id, created_at FROM conversation_turns"))
    seen: set[str] = set()
    found: set[str] = set()
    for start, at in corrected:             # the newest correction first, so the first visit decides for an exchange
        queue = [start]
        while queue:
            turn_id = queue.pop()
            if turn_id not in seen:
                seen.add(turn_id)
                queue += lineage.dependents.get(turn_id, ())
                if written.get(turn_id, at) <= at:
                    found.add(turn_id)
    return found


def _bound_elsewhere(db: sqlite3.Connection, records: list[dict], claims: list[dict]) -> set[tuple[str, str]]:
    """The backup's items that would rest here on something the backup does not mean (F-4, F-9). Read before anything of
    the backup is added:
    - an item this vault holds under the same id with another identity: a different record fingerprint, or a claim with
      other text, evidence or predecessor, or whose evidence set the backup did not confirm;
    - everything that follows or cites one of these, however indirectly.

    An item that names one the backup does not list is not covered: the backup says nothing about that one's identity."""
    differ: set[tuple[str, str]] = set()
    dependents: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for record in records:
        item = ("record", record["id"])
        row = db.execute("SELECT * FROM records WHERE id=?", (record["id"],)).fetchone()
        if row is not None and evidence_hash(row) != evidence_hash(record):
            differ.add(item)
        if record["supersedes_id"] is not None:
            dependents.setdefault(("record", record["supersedes_id"]), []).append(item)
    for claim in claims:
        item = ("claim", claim["id"])
        for source in claim["source_hashes"]:
            dependents.setdefault(("record", source), []).append(item)
        if claim["supersedes_id"] is not None:
            dependents.setdefault(("claim", claim["supersedes_id"]), []).append(item)
        row = db.execute("SELECT text, supersedes_id FROM claims WHERE id=?", (claim["id"],)).fetchone()
        if row is None:
            continue
        links = {r["record_id"]: r["evidence_sha256"] for r in db.execute(
            "SELECT record_id, evidence_sha256 FROM claim_sources WHERE claim_id=?", (claim["id"],))}
        if ((row["text"], row["supersedes_id"], links) != (claim["text"], claim["supersedes_id"], dict(claim["source_hashes"]))
                or (claim["evidence_set"] is None
                    and Vault._exists(db, "SELECT 1 FROM claim_evidence_sets WHERE claim_id=?", claim["id"]))):
            differ.add(item)
    return _walk(differ, dependents)


def _behind(lineage: _Lineage, refs: Mapping, bits: dict) -> dict[str, int]:
    """For each exchange, everything it rests on as one number: a bit for every reference on the way back, and bit 0 if a
    link there leads nowhere. `bits` gives each reference its bit. Linear, except that a cycle takes some more passes."""
    sources, order, seen = lineage.sources(), [], set()
    for start in lineage.ids:
        stack = [(start, False)]
        while stack:
            name, done = stack.pop()
            if done:
                order.append(name)
            elif name not in seen:
                seen.add(name)
                stack.append((name, True))
                stack += [(source, False) for source in sources.get(name, ()) if source not in seen]
    found = {name: int(name in lineage.broken) for name in order}
    for name in order:
        for ref in refs.get(name, ()):
            found[name] |= 1 << bits.setdefault(ref, len(bits) + 1)
    changed = True
    while changed:                          # what an exchange rests on comes before it, so the second pass changes nothing
        changed = False
        for name in order:
            value = found[name]
            for source in sources.get(name, ()):
                value |= found[source]
            if value != found[name]:
                found[name], changed = value, True
    return found


def _decoded(address: str) -> str:
    """A page address as a person reads it: `caf%C3%A9` is `café`. This file imports no network module, urllib included."""
    raw = re.sub(rb"%([0-9A-Fa-f]{2})", lambda m: bytes.fromhex(m[1].decode()), address.encode("utf-8", "replace"))
    return raw.decode("utf-8", "replace")


def _missing_here(db: sqlite3.Connection, turn_ids: set[str], backup_turns: list[tuple], backup_refs: dict) -> dict[str, tuple[set, bool]]:
    """For these exchanges, held both here and in the backup: the references behind the backup's one that are not behind
    this one, and whether only the backup's one rests on a link that leads nowhere. Compared once for what disclosure
    follows and once for what Forget follows, because only Forget counts the local exchanges in between."""
    missing: dict[str, tuple[set, bool]] = {}
    if not turn_ids:
        return missing
    turns_here = db.execute("SELECT id, conversation_id, kind, items FROM conversation_turns ORDER BY conversation_id, seq").fetchall()
    refs_here: dict[str, set] = {}
    for turn_id, kind, item in db.execute("SELECT turn_id, item_kind, item_id FROM conversation_turn_refs"):
        refs_here.setdefault(turn_id, set()).add((kind, item))
    bits: dict[tuple[str, str], int] = {}
    less: dict[str, int] = {}
    for forget in (False, True):
        here = _behind(_Lineage(turns_here, forget), refs_here, bits)
        there = _behind(_Lineage(backup_turns, forget), backup_refs, bits)
        for turn_id in turn_ids:
            lost = there[turn_id] & ~here[turn_id]
            less[turn_id] = less.get(turn_id, 0) | (lost & ~1 if forget else lost)     # a lost link only limits disclosure
    ref_of = {bit: ref for ref, bit in bits.items()}
    for turn_id, lost in less.items():
        if lost:
            missing[turn_id] = {ref_of[n] for n, digit in enumerate(reversed(bin(lost)[2:])) if digit == "1" and n}, bool(lost & 1)
    return missing


def _restrict_for_good(db: sqlite3.Connection, turn_id: str) -> None:
    """Mark an exchange so that it never leaves this device, whatever happens to what it refers to."""
    entries = _stored_items(db.execute("SELECT items FROM conversation_turns WHERE id=?", (turn_id,)).fetchone()[0])
    if entries is None or any(e["id"] in (LINK_LOST, ITEMS_LOST) for e in entries):
        return                              # restricted for good already
    text = json.dumps(entries + [{"id": LINK_LOST, "type": "recall"}])
    if len(text) > MAX_ITEMS:               # its own items no longer show that it used them: say so
        # Its links go too, so it takes the references behind them: Forget still reaches it.
        turns = db.execute("SELECT id, conversation_id, kind, items FROM conversation_turns ORDER BY conversation_id, seq").fetchall()
        behind = _walk([e["id"] for e in entries if e["type"] == "recall"], _Lineage(turns, forget=True).sources())
        for source in behind:
            db.execute("INSERT OR IGNORE INTO conversation_turn_refs(turn_id, item_kind, item_id) "
                       "SELECT ?, item_kind, item_id FROM conversation_turn_refs WHERE turn_id=?", (turn_id, source))
        text = json.dumps([{"id": ITEMS_LOST, "type": "recall"}])
    db.execute("UPDATE conversation_turns SET items=? WHERE id=?", (text, turn_id))


def _merge_conversations(db: sqlite3.Connection, conversations: list[dict], elsewhere: set[tuple[str, str]]) -> dict:
    """Add a backup's conversations after its records, claims and tombstones were merged, in the same transaction.

    - Local state wins: a conversation already here (or sharing a turn id with one) is left as it is, never merged.
    - Tombstones dominate: a turn that uses an item this vault does not hold now (forgotten here or in the backup, not
      restored, or `elsewhere`: resting here on another item than in the backup) stays out with everything that rests on
      it, and with the manual title, counted in `cleared`: what Forget would have left. So does a turn that quotes one
      whose id belongs to another exchange here.
    - A restored turn can quote an exchange that rests here on less than in the backup. It takes over what is missing
      (`_missing_here`), so it loses no restriction and no reference Forget needs.
    - A restored turn can quote one that is in the backup but not here, because its conversation is here without it. The
      link leads nowhere, so the turn is restricted; it takes over the references of everything behind that link, so a
      later Forget still reaches it (F-8).
    """
    turns_in = [(turn["id"], conv["id"], turn["kind"], turn["items"]) for conv in conversations for turn in conv["turns"]]
    lineage = _Lineage(turns_in, forget=True)
    # An exchange that is here already is judged by what is known here, not by what the backup lacks.
    unfollowable = _unfollowable(Vault._lineage(db)) | (_unfollowable(_Lineage(turns_in)) - Vault._lineage(db).ids)
    refs_of, existing, replaced = {turn["id"]: turn["refs"] for conv in conversations for turn in conv["turns"]}, set(), set()
    for turn in (turn for conv in conversations for turn in conv["turns"]):
        row = db.execute("SELECT message, reply FROM conversation_turns WHERE id=?", (turn["id"],)).fetchone()
        if row is not None:
            existing.add(turn["id"])
            if tuple(row) != (turn["message"], turn["reply"]):
                replaced.add(turn["id"])
    live = {("record", r[0]) for r in db.execute("SELECT id FROM records")}
    live |= {("claim", r[0]) for r in db.execute("SELECT id FROM claims")}
    live -= elsewhere
    withheld_ids = lineage.reach({t for t, refs in refs_of.items() if not refs <= live}
                                 | {t for source in replaced for t in lineage.dependents.get(source, ())})
    counts = dict.fromkeys(("conversations_restored", "conversation_turns_restored", "conversations_skipped_existing",
                            "conversation_turns_withheld"), 0)
    restored: list[dict] = []
    insert_turn = (f"INSERT INTO conversation_turns(conversation_id, {', '.join(TURN_COLUMNS)}) "
                   f"VALUES ({', '.join('?' * (len(TURN_COLUMNS) + 1))})")
    for conv in conversations:
        turns = conv["turns"]
        if (Vault._exists(db, "SELECT 1 FROM conversations WHERE id=?", conv["id"])
                or any(turn["id"] in existing for turn in turns)):
            counts["conversations_skipped_existing"] += 1
            continue
        kept = next((n for n, turn in enumerate(turns) if turn["id"] in withheld_ids), len(turns))
        withheld = len(turns) - kept
        db.execute(f"INSERT INTO conversations({', '.join(CONVERSATION_COLUMNS)}) VALUES (?,?,?,?,?,?)",
                   (conv["id"], None if withheld else conv["custom_title"], min(conv["cleared"], MAX_COUNTER) + withheld,
                    conv["created_at"], conv["updated_at"], conv["archived_at"]))
        renumber = bool(turns) and turns[-1]["seq"] > MAX_COUNTER
        for n, turn in enumerate(turns[:kept], 1):
            row = {**turn, "seq": n} if renumber else turn
            db.execute(insert_turn, (conv["id"], *(row[k] for k in TURN_COLUMNS)))
            db.executemany("INSERT INTO conversation_turn_refs(turn_id, item_kind, item_id) VALUES (?,?,?)",
                           [(turn["id"], *ref) for ref in sorted(turn["refs"])])
            for table, columns, rows in (("files", FILE_COLUMNS, turn["files"]), ("web", WEB_COLUMNS, turn["web"])):
                db.executemany(f"INSERT INTO conversation_turn_{table}(turn_id, {', '.join(columns)}) VALUES (?{',?' * len(columns)})",
                               [(turn["id"], *(row[k] for k in columns)) for row in rows])
        restored += turns[:kept]
        counts["conversations_restored"] += 1
        counts["conversation_turns_restored"] += kept
        counts["conversation_turns_withheld"] += withheld
    # After the turns are in, because a link of an exchange here may have led to one of them.
    quotes = {turn["id"]: existing.intersection(_recall_links(turn["items"]) or ()) for turn in restored}
    missing = _missing_here(db, set().union(*quotes.values()), turns_in, refs_of)
    for turn_id, names in quotes.items() if missing else ():
        for refs, lost in (missing[name] for name in names if name in missing):
            db.executemany("INSERT OR IGNORE INTO conversation_turn_refs(turn_id, item_kind, item_id) VALUES (?,?,?)",
                           [(turn_id, *ref) for ref in sorted(refs)])
            if lost:
                _restrict_for_good(db, turn_id)
    absent = lineage.ids - existing - {turn["id"] for turn in restored}
    behind: dict[str, set] = {}
    sources = lineage.sources() if absent else {}
    disclosed = _Lineage(turns_in) if absent else None
    lost = disclosed.reach(disclosed.broken) if absent else set()       # restricted there for a reason no reference shows
    for turn in restored if absent else ():
        for name in absent.intersection(_recall_links(turn["items"]) or ()):
            if name not in behind:
                behind[name] = set().union(*(refs_of[t] for t in _walk([name], sources) if t in refs_of))
            db.executemany("INSERT OR IGNORE INTO conversation_turn_refs(turn_id, item_kind, item_id) VALUES (?,?,?)",
                           [(turn["id"], *ref) for ref in sorted(behind[name])])
            if name in lost:                # the link may lead somewhere again after a later restore
                _restrict_for_good(db, turn["id"])
    # A restore never frees an exchange. One that was restricted, here or in the backup, because something behind it could
    # not be followed stays restricted when that link now leads to an exchange of the same id.
    for turn_id in sorted((unfollowable & Vault._lineage(db).ids) - _unfollowable(Vault._lineage(db))):
        _restrict_for_good(db, turn_id)
    return counts


class Vault:
    def __init__(self, path: str):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._migrate()

    def _migrate(self) -> None:
        db = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        db.row_factory = sqlite3.Row
        db.text_factory = _decode_text
        try:
            # Table rebuilds must not cascade or be checked half-way (SQLite's documented ALTER TABLE procedure).
            # Foreign keys are never enforced by this connection; operation connections enable them.
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("BEGIN IMMEDIATE")  # serialise concurrent first opens
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(f"Vault schema {version} is newer than this software supports ({SCHEMA_VERSION}).")
            if version >= 6:
                if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='conversation_turn_refs'").fetchone():
                    raise RuntimeError(f"Vault reports schema {version} but lacks its conversation tables; refusing rather than guessing.")
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'conversation_turn_%'")}
                if version == 6:
                    self._migrate_to_7(db)                                                      # 6 -> 7
                elif version == 8 and "conversation_turn_vectors" not in tables:
                    raise RuntimeError(f"Vault reports schema {version} but lacks its recall vectors table; refusing rather than guessing.")
                elif version == 8 and not tables & ATTACHMENT_TABLES:
                    # A test vault of PR 38 before it was put on top of schema 7: the attachment tables are only missing.
                    self._add_attachments(db)
                elif ATTACHMENT_TABLES - tables == {"conversation_turn_file_pages"}:
                    # A test vault of the first draft of schema 7 (PR 39 before page pictures): the table is only missing.
                    db.execute(next(s for s in _statements(SCHEMA7_ADDITIONS) if "conversation_turn_file_pages" in s))
                elif ATTACHMENT_TABLES - tables:
                    raise RuntimeError(f"Vault reports schema {version} but lacks its attachment tables; refusing rather than guessing.")
                if version < 8:
                    self._migrate_to_8(db)                                                      # 7 -> 8
                db.execute(LINEAGE_INDEX)                       # a test vault of a draft of schema 8 may lack only this
                for statement in (RESTORES_TABLE, *REMOVALS_TABLES):
                    db.execute(statement)
                # Only a backup restored by an earlier draft can have left numbers no later backup could carry.
                db.execute("UPDATE conversations SET cleared=? WHERE cleared>?", (MAX_COUNTER, MAX_COUNTER))
                for (conversation,) in db.execute("SELECT DISTINCT conversation_id FROM conversation_turns WHERE seq>?",
                                                  (MAX_COUNTER,)).fetchall():
                    held = db.execute("SELECT id FROM conversation_turns WHERE conversation_id=? ORDER BY seq", (conversation,)).fetchall()
                    db.executemany("UPDATE conversation_turns SET seq=? WHERE id=?", [(n, t[0]) for n, t in enumerate(held, 1)])
                db.execute("COMMIT")
                return
            if version == 5:
                if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='claim_evidence_sets'").fetchone():
                    # Only a pre-release draft of schema 5 (before D-A) lacks it; refuse rather than guess.
                    raise RuntimeError("Vault was created by a pre-release schema 5 draft; export records and restore into a new vault.")
                self._migrate_to_6(db)                                                          # 5 -> 6
                self._migrate_to_7(db)                                                          # 6 -> 7
                self._migrate_to_8(db)                                                          # 7 -> 8
                db.execute("COMMIT")
                return
            has_claims = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='claims'").fetchone()
            if version == 0 and not has_claims:
                for statement in _statements(BASE_SCHEMA + LEGACY_SCHEMA + CLAIMS_SCHEMA):   # 0 -> 4
                    db.execute(statement)
            elif version != 4:
                # Only unreleased benchmark drafts created these; refuse rather than guess.
                raise RuntimeError("Vault was created by a pre-release claims build; export records and restore into a new vault.")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='claim_evidence_sets'").fetchone():
                raise RuntimeError("Vault reports an older schema but already holds schema 5 tables (was its user_version "
                                   "changed?); refusing rather than guessing.")
            for statement in _statements(EVIDENCE_SETS_TABLE):   # empty: no claim made before schema 5 is committed
                db.execute(statement)
            # Never carry forward, as a successful migration, a state no backup could restore exactly
            # (ADR-0006, F-2): refuse before any destructive DDL; the rollback leaves the vault at its version.
            self._checked_payload(db, "Migration to schema 5")
            _rebuild_without_rowid(db)                                                          # 4 -> 5
            for statement in _statements(SCHEMA5_ADDITIONS):
                db.execute(statement)
            # One transaction: either the vault is fully at the new version or unchanged.
            self._migrate_to_6(db)                                                              # 5 -> 6
            self._migrate_to_7(db)                                                              # 6 -> 7
            self._migrate_to_8(db)                                                              # 7 -> 8
            db.execute("COMMIT")
        except Exception:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    @staticmethod
    def _migrate_to_6(db: sqlite3.Connection) -> None:
        """Schema 5 -> 6 (ADR-0014): add the conversation tables and their Forget triggers. Purely additive: no
        existing table, trigger or row changes, so it runs inside the caller's transaction and a failure leaves the
        vault at its previous version."""
        if db.execute("SELECT 1 FROM sqlite_master WHERE name LIKE 'conversation%'").fetchone():
            raise RuntimeError("Vault reports an older schema but already holds conversation tables; refusing rather than guessing.")
        for statement in _statements(SCHEMA6_ADDITIONS):
            db.execute(statement)
        for statement in (RESTORES_TABLE, *REMOVALS_TABLES):
            db.execute(statement)
        db.execute("PRAGMA user_version = 6")

    @staticmethod
    def _migrate_to_7(db: sqlite3.Connection) -> None:
        """Schema 6 -> 7 (ADR-0025): add the tables of what a saved turn attached and which web pages it used.
        Purely additive, inside the caller's transaction, like the step before it."""
        if db.execute("SELECT 1 FROM sqlite_master WHERE name IN ('conversation_turn_files', 'conversation_turn_file_pages', 'conversation_turn_web')").fetchone():
            raise RuntimeError("Vault reports an older schema but already holds attachment tables; refusing rather than guessing.")
        Vault._add_attachments(db)
        db.execute("PRAGMA user_version = 7")

    @staticmethod
    def _add_attachments(db: sqlite3.Connection) -> None:
        for statement in _statements(SCHEMA7_ADDITIONS):
            db.execute(statement)

    @staticmethod
    def _migrate_to_8(db: sqlite3.Connection) -> None:
        """Schema 7 -> 8 (ADR-0022): add the recall vectors table and its trigger. Purely additive and empty: vectors are
        made later, from the saved exchanges. Runs inside the caller's transaction."""
        for statement in _statements(SCHEMA8_ADDITIONS):
            db.execute(statement)
        db.execute("PRAGMA user_version = 8")

    @contextmanager
    def connection(self, write: bool = False, wait: float = 10) -> Iterator[sqlite3.Connection]:
        """One SQLite transaction per operation.

        Writes take the write lock up front (BEGIN IMMEDIATE) so read-check-write is atomic
        across processes; reads run in one read transaction, so a multi-query read such as an
        export observes a single consistent snapshot rather than a mixture of states. `wait` is how many seconds a
        write waits for one that is already running.
        """
        db = sqlite3.connect(self.path, timeout=wait, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.text_factory = _decode_text
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    @staticmethod
    def _exists(db: sqlite3.Connection, sql: str, *args) -> bool:
        return db.execute(sql, args).fetchone() is not None

    @staticmethod
    def _record(row: sqlite3.Row) -> dict:
        return dict(row)

    def _effective(self, db: sqlite3.Connection, limit: int = context.POLICY.max_lineage_depth) -> _Sensitivity:
        return _Sensitivity(db, limit)

    def add(self, content: str, sensitivity: str | None = None, supersedes_id: str | None = None) -> dict:
        """A new source record, or with `supersedes_id` the correction of one. An omitted `sensitivity` is `private` for
        a new record; a correction inherits its predecessor's effective sensitivity and may never lower it (ADR-0007 §5)."""
        content = content.strip()
        if not content or len(content) > MAX_CONTENT:
            raise ValueError("Text must be between 1 and 10,000 characters.")
        if _has_nul(content, supersedes_id):
            raise ValueError("Text and record ids cannot contain a NUL character (ADR-0006, D-C).")
        if sensitivity not in {None, "private", "sensitive"}:
            raise ValueError("Invalid sensitivity.")
        record_id = str(uuid4())
        with self.connection(write=True) as db:
            correction = supersedes_id is not None   # an empty id is a (legacy) id too, never "no predecessor"
            if correction and not self._exists(db, "SELECT 1 FROM records WHERE id=? AND status='active'", supersedes_id):
                raise KeyError("Record to correct was not found or is already superseded.")
            if correction and (not 1 <= len(supersedes_id) <= MAX_ID
                               or self._exists(db, "SELECT 1 FROM records WHERE supersedes_id=?", supersedes_id)):
                # A new correction obeys the current rules even for a legacy predecessor.
                raise ValueError("This record cannot be corrected: its legacy id or lineage is outside current V0 rules.")
            inherited = self._effective(db).records([supersedes_id])[supersedes_id][0] if correction else "private"
            if correction and sensitivity == "private" and inherited != "private":
                raise ValueError(CORRECTION_RESTRICTED)
            # Inserting the correction is what supersedes its predecessor (storage trigger).
            db.execute("INSERT INTO records(id,content,sensitivity,status,created_at,supersedes_id) VALUES(?,?,?,?,?,?)",
                       (record_id, content, sensitivity or inherited, "active", stamp(), supersedes_id))
            return self._record(db.execute("SELECT * FROM records WHERE id=?", (record_id,)).fetchone())

    def get(self, record_id: str) -> dict | None:
        with self.connection() as db:
            row = db.execute("SELECT * FROM records WHERE id=? AND status='active'", (record_id,)).fetchone()
            return self._record(row) if row else None

    def search(self, q: str = "", limit: int = 50) -> list[dict]:
        """Active records, newest first. `sensitivity` stays the stored label; `effective_sensitivity` and
        `sensitivity_basis` are what the cloud boundary uses (ADR-0007)."""
        with self.connection() as db:
            if q.strip():
                # Local substring retrieval only; first milestone favors inspectability.
                rows = db.execute(
                    "SELECT * FROM records WHERE status='active' AND instr(lower(content),lower(?))>0 ORDER BY created_at DESC,id DESC LIMIT ?",
                    (q.strip(), min(limit, 100)),
                ).fetchall()
            else:
                rows = db.execute("SELECT * FROM records WHERE status='active' ORDER BY created_at DESC,id DESC LIMIT ?", (min(limit, 100),)).fetchall()
            effective = self._effective(db).records(row["id"] for row in rows)
            return [{**self._record(row), "effective_sensitivity": effective[row["id"]][0],
                     "sensitivity_basis": effective[row["id"]][1]} for row in rows]

    def context_candidates(self, score, pinned_ids: list[str], limit: int,
                           lineage_limit: int = context.POLICY.max_lineage_depth) -> dict:
        """Local candidate retrieval for the Context Compiler (ADR-0004), in ONE read snapshot.

        `score(text) -> (score, matched_terms)` is the compiler's lexical relevance. Returns how each
        pinned id resolves (record | forgotten | claim | unknown); candidate records (the pinned ones,
        plus the `limit` best-matching active or superseded records); and candidate claims (the `limit`
        best-matching claims, plus up to `limit` that cite a candidate record), each with its derived
        support and the state of every source, and each item with its effective sensitivity and basis (ADR-0007),
        derived from its whole lineage in this same snapshot. Facts only: the compiler decides.
        `retrieval_state` describes the complete relevant retrieval behind any truncation (match counts
        and an opaque fingerprint) so an approval also binds what lay below the cutoff.
        Read-only. Forgotten content cannot appear: Forget removes it and tombstones hold ids only.
        """
        def best(rows: list[dict]) -> list[dict]:
            rows.sort(key=lambda r: r["id"])
            rows.sort(key=lambda r: r["created_at"], reverse=True)
            rows.sort(key=lambda r: -r["score"])
            return rows[:limit]

        with self.connection() as db:
            pinned = []
            for pid in pinned_ids:
                if self._exists(db, "SELECT 1 FROM records WHERE id=?", pid):
                    kind = "record"
                elif self._exists(db, "SELECT 1 FROM tombstones WHERE id=?", pid):
                    kind = "forgotten"
                elif (self._exists(db, "SELECT 1 FROM claims WHERE id=?", pid)
                      or self._exists(db, "SELECT 1 FROM claim_tombstones WHERE id=?", pid)):
                    kind = "claim"
                else:
                    kind = "unknown"
                pinned.append({"id": pid, "kind": kind})
            pinned_records = [p["id"] for p in pinned if p["kind"] == "record"]

            rows = db.execute("SELECT * FROM records").fetchall()
            claim_rows = db.execute("SELECT id, text, created_at, supersedes_id FROM claims").fetchall()
            sensitivity = _Sensitivity(db, lineage_limit, rows, {row["id"]: row["supersedes_id"] for row in claim_rows})
            effective = sensitivity.records(row["id"] for row in rows)
            matches, record_state = [], []
            for row in rows:
                points, _ = score(row["content"])
                if points:
                    matches.append({"id": row["id"], "created_at": row["created_at"], "score": points})
                    record_state.append(_record_retrieval_state(row, points, effective[row["id"]]))
            records = []
            for rid in dict.fromkeys(pinned_records + [m["id"] for m in best(matches)]):
                row = db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
                points, terms = score(row["content"])
                records.append({**{k: row[k] for k in ("id", "content", "sensitivity", "status", "created_at")},
                                "effective_sensitivity": effective[rid][0], "sensitivity_basis": effective[rid][1],
                                "score": points, "matched_terms": terms, "pinned": rid in pinned_records})

            derived: dict[str, dict] = {}

            def claim_of(cid: str) -> dict:   # derived from current evidence once per claim, in this snapshot
                if cid not in derived:
                    derived[cid] = self._get_claim(db, cid)
                return derived[cid]

            claim_matches = []
            for row in claim_rows:
                points, _ = score(row["text"])
                if points:
                    claim_matches.append({"id": row["id"], "created_at": row["created_at"], "score": points})
            linked = []
            if records:
                marks = ",".join("?" * len(records))
                linked = [{"id": r["id"], "created_at": r["created_at"], "score": 0} for r in db.execute(
                    f"""SELECT DISTINCT c.id, c.created_at FROM claims c JOIN claim_sources s ON s.claim_id = c.id
                        WHERE s.record_id IN ({marks})""", [r["id"] for r in records])]
            relevant = {m["id"]: claim_of(m["id"]) for m in claim_matches + linked}
            effective_claims = sensitivity.claims(relevant, relevant)

            def cited(claim: dict) -> dict:
                return sensitivity.records(s["id"] for s in claim["sources"])

            def project(found: list[dict]) -> list[list]:
                return [_claim_retrieval_state(relevant[m["id"]], m["score"], effective_claims[m["id"]],
                                               cited(relevant[m["id"]])) for m in found]
            claim_state, linked_state = project(claim_matches), project(linked)
            claims = []
            for cid in dict.fromkeys([m["id"] for m in best(claim_matches)] + [m["id"] for m in best(linked)]):
                claim = claim_of(cid)
                points, terms = score(claim["text"])
                claims.append({**{k: claim[k] for k in ("id", "text", "origin", "status", "created_at", "support", "integrity",
                                                        "source_ids")},
                               "effective_sensitivity": effective_claims[cid][0],
                               "sensitivity_basis": effective_claims[cid][1],
                               "score": points, "matched_terms": terms})
            # The complete relevant retrieval state before truncation, in this same snapshot: the policy
            # projection (not only membership and ranking) of every matching record and claim and of every
            # provenance-linked claim. Local only: it is bound into the context token and never sent anywhere.
            state = {"records": sorted(record_state), "claims": sorted(claim_state), "linked": sorted(linked_state)}
            fingerprint = hashlib.sha256(json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
            return {"pinned": pinned, "records": records, "claims": claims,
                    "retrieval_state": {"records_matched": len(matches), "claims_matched": len(claim_matches),
                                        "claims_linked": len(linked), "fingerprint": fingerprint}}

    def _forget_plan(self, db: sqlite3.Connection, record_id: str, everything: bool = False) -> tuple[dict | None, tuple]:
        """The exact effect of forgetting `record_id` in the current state, None if it does not exist; and the exchanges it
        reaches, for `_forget_exchanges`.

        This is the single source of truth for Forget: the preview returns it and `delete` executes
        it, so what the user confirms and what the vault does cannot drift apart. Forget covers the
        record, every earlier revision still present (lineage walks backward), and every claim that
        cites any of them (the storage trigger forgets exactly those claims).
        """
        if not self._exists(db, "SELECT 1 FROM records WHERE id=?", record_id):
            return None, ()
        ids = [record_id]
        while True:
            previous = db.execute("SELECT r.id FROM records r JOIN records s ON s.supersedes_id = r.id WHERE s.id=?",
                                  (ids[-1],)).fetchone()
            if previous is None or previous["id"] in ids:
                break
            ids.append(previous["id"])
        marks = ",".join("?" * len(ids))
        claim_rows = db.execute(f"""SELECT * FROM claims WHERE id IN (SELECT claim_id FROM claim_sources WHERE record_id IN ({marks}))
                                    ORDER BY created_at DESC, id DESC""", ids).fetchall()
        claims = [self._claim(db, row) for row in claim_rows]
        impact_on_chats, effect = self._exchange_plan(db, [("record", i) for i in ids] + [("claim", c["id"]) for c in claims], everything)
        # The token covers what is removed *and* its authority: a decision taken after the preview
        # (e.g. approving a listed claim, or a reply saved meanwhile) also invalidates the confirmation.
        impact = hashlib.sha256(json.dumps([sorted(ids), sorted([c["id"], c["status"], c["authoritative"]] for c in claims),
                                            impact_on_chats, self._effect_state(db, effect, everything)]).encode()).hexdigest()
        return {"record_id": record_id, "impact_token": impact,
                "records_forgotten": len(ids), "claims_forgotten": len(claims),
                **impact_on_chats,
                "records": [self._record(db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()) for rid in ids],
                "claims": [{k: c[k] for k in ("id", "text", "status", "origin", "authoritative", "source_ids")} for c in claims]}, effect

    def _direct(self, db, items: list[tuple[str, str]]) -> tuple[set[str], set[str]]:
        """The exchanges that hold a reference to one of `items`: those that used it, and those that took the reference
        over from an exchange that was removed (`_remove_turns`), which never had the text in view themselves."""
        used, inherited = set(), set()
        for kind, item in items:
            for turn_id, stored in db.execute("""SELECT t.id, t.items FROM conversation_turn_refs r JOIN conversation_turns t
                                                 ON t.id = r.turn_id WHERE r.item_kind=? AND r.item_id=?""", (kind, item)):
                entries = _stored_items(stored)
                own = entries is None or any(e["id"] == ITEMS_LOST or e["type"] != "recall" and e["id"] == item for e in entries)
                (used if own else inherited).add(turn_id)
        return used, inherited - used

    def _exchanges_to_forget(self, db, items: list[tuple[str, str]],
                             everything: bool = False) -> tuple[set[str], set[str], set[str], set[str]]:
        """The saved exchanges that go with `items`; those that rest on one of these, however indirectly, and stay; the
        conversations of the latter whose manual title repeats an item, so it goes; and the exchanges that stay but share
        a rare word or a number with an item (founder's direction of 2026-12-31:
        delete only what is necessary; ADR-0015, decision 6).

        What goes: every exchange that used an item, because its reply was written with the text in view; and every exchange
        resting on such a one (it quotes it, or comes after it in its conversation, to any depth) whose own text repeats the
        item (`_repeating`). With `everything`, or if the text of an item is not here to compare with, all of them go."""
        direct, inherited = self._direct(db, items)
        if not direct and not inherited:
            return set(), set(), set(), set()
        reached = self._lineage(db, forget=True).reach(direct | inherited)
        later = reached - direct
        if everything or not later:
            return reached, set(), set(), set()
        texts, gone = [], set(items)
        for kind, item in gone:
            row = db.execute("SELECT text FROM claims WHERE id=?" if kind == "claim" else "SELECT content FROM records WHERE id=?",
                             (item,)).fetchone()
            if row is not None:
                texts.append(row[0])
            elif any(self._direct(db, [(kind, item)])):
                return reached, set(), set(), set()
        if any(not isinstance(text, str) for text in texts):
            return reached, set(), set(), set()
        def elsewhere():
            for kind, sql in (("record", "SELECT id, content FROM records ORDER BY created_at DESC, id LIMIT ?"),
                              ("claim", "SELECT id, text FROM claims ORDER BY created_at DESC, id LIMIT ?")):
                yield from (row[1] for row in db.execute(sql, (COMPARED,)) if (kind, row[0]) not in gone and isinstance(row[1], str))
            for row in db.execute("SELECT id, message, reply FROM conversation_turns ORDER BY created_at DESC, id LIMIT ?", (COMPARED,)):
                if row[0] not in reached:
                    yield f"{row[1]}\n{row[2]}"
        candidates = {}
        for turn_id in later:
            message, reply, conversation, title = db.execute(
                """SELECT t.message, t.reply, c.id, c.custom_title FROM conversation_turns t
                   JOIN conversations c ON c.id = t.conversation_id WHERE t.id=?""", (turn_id,)).fetchone()
            # What the person attached and what was searched for belong to the exchange as much as its words (ADR-0025).
            held = [f"{r[0]}\n{r[1]}" for r in db.execute("SELECT name, text FROM conversation_turn_files WHERE turn_id=?", (turn_id,))]
            lines = [r[0] for r in db.execute("SELECT title || ' ' || coalesce(url, '') FROM conversation_turn_web WHERE turn_id=?", (turn_id,))]
            held += [*lines, *(_decoded(line) for line in lines if '%' in line)]     # as written, and as an address reads
            candidates[turn_id, None] = "\n".join([message, reply, *held])
            if title:
                candidates[None, conversation] = str(title)
        repeating, near = _repeating(texts, elsewhere(), candidates)
        telling = {turn_id for turn_id, _ in repeating if turn_id is not None}
        return (direct | telling, later - telling, {c for _, c in repeating if c is not None},
                {turn_id for turn_id, _ in near if turn_id is not None})

    def _exchange_plan(self, db, items: list[tuple[str, str]], everything: bool) -> tuple[dict, tuple]:
        """What Forget does to saved conversations, for the preview and the result; and the sets themselves, for the token
        and for `_forget_exchanges`."""
        effect = gone, kept, titles, near = self._exchanges_to_forget(db, items, everything)
        touched = titles | {db.execute("SELECT conversation_id FROM conversation_turns WHERE id=?", (t,)).fetchone()[0] for t in gone}
        named = [c for c in touched if self._exists(db, "SELECT 1 FROM conversations WHERE id=? AND custom_title IS NOT NULL", c)]
        return {"exchanges_forgotten": len(gone), "conversations_affected": len(touched), "exchange_ids": sorted(gone),
                "exchanges_kept": len(kept), "exchanges_kept_similar": len(near), "titles_cleared": len(named)}, effect

    @staticmethod
    def _effect_state(db, effect: tuple, everything: bool) -> list:
        """What a confirmation covers beyond the plan's numbers: which exchanges stay, the choice made, and every manual title
        that goes, as it reads now."""
        gone, kept, titles, near = effect
        touched = titles | {db.execute("SELECT conversation_id FROM conversation_turns WHERE id=?", (t,)).fetchone()[0] for t in gone}
        return [everything, sorted(kept), sorted(near),
                sorted([c, db.execute("SELECT custom_title FROM conversations WHERE id=?", (c,)).fetchone()[0]] for c in touched)]

    def _forget_exchanges(self, db, items: list[tuple[str, str]], effect: tuple | None = None) -> int:
        """Delete what `_exchanges_to_forget` finds, before the tombstones of `items` are written in the same transaction.

        What stays keeps every other rule that reached it (`_remove_turns`), but no reference to `items`: the storage
        triggers delete by reference, everything later in the conversation included, and stay as that layer's own guard.
        An exchange that was restricted to this device before stays restricted for good, though the item that caused it is
        gone: every one of them is marked, because a second reason that holds now can end later (a repeated restore).
        `effect` is what a plan made in this transaction found."""
        gone, kept, titles, _ = effect or self._exchanges_to_forget(db, items)
        if not gone and not kept:
            return 0
        if kept:
            # A reply being written from one of these may repeat the item, and only saved ones were compared (`_fallen`).
            removal = self._removal(db)
            db.executemany("INSERT INTO kept_by_forget(turn_id, removal) VALUES (?,?) ON CONFLICT(turn_id) DO UPDATE SET removal = excluded.removal",
                           [(t, removal) for t in sorted(kept)])
        restricted = self._restricted(db, context.POLICY.max_lineage_depth) & kept if kept else set()
        conversations: dict[str, set[str]] = {}
        for turn_id in gone:
            conversations.setdefault(db.execute("SELECT conversation_id FROM conversation_turns WHERE id=?", (turn_id,)).fetchone()[0],
                                     set()).add(turn_id)
        removed = self._remove_turns(db, conversations, rested_on=bool(kept))
        db.executemany("UPDATE conversations SET custom_title=NULL, cleared=cleared+? WHERE id=?",
                       [(len(turns), conversation) for conversation, turns in conversations.items()])
        db.executemany("UPDATE conversations SET custom_title=NULL WHERE id=?", [(c,) for c in titles])
        db.executemany("DELETE FROM conversation_turn_refs WHERE item_kind=? AND item_id=?", items)
        for turn_id in restricted:
            _restrict_for_good(db, turn_id)
        if removed != len(gone):
            raise RuntimeError("Forget effect diverged from its plan; nothing was changed.")   # rolls back
        return removed

    def forget_preview(self, record_id: str, everything: bool = False) -> dict | None:
        """What Forget would remove right now (read-only)."""
        with self.connection() as db:
            return self._forget_plan(db, record_id, everything)[0]

    def delete(self, record_id: str, expected_impact: str | None = None, everything: bool = False) -> dict | None:
        """Forget a source record, its earlier revisions, all dependent claims, and the saved exchanges that used
        or repeat any of them (`_exchanges_to_forget`, ADR-0015); with `everything`, all that rest on them.

        With `expected_impact` (the preview's token) the operation refuses to run if its effect has
        changed since the preview, so a confirmation can never understate what is removed.
        """
        with self.connection(write=True) as db:
            plan, effect = self._forget_plan(db, record_id, everything)
            if plan is None:
                return None
            if expected_impact is not None and expected_impact != plan["impact_token"]:
                raise ForgetImpactChanged("What Forget would remove changed since the preview; review it again.")
            def held(table: str) -> int:
                return db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            claims_before, turns_before = held("claims"), held("conversation_turns")
            ids = [r["id"] for r in plan["records"]]
            self._removal(db)
            self._forget_exchanges(db, [("record", i) for i in ids] + [("claim", c["id"]) for c in plan["claims"]], effect)
            # The storage trigger removes each record and forgets every claim citing it.
            db.executemany("INSERT INTO tombstones (id,deleted_at) VALUES (?,?)", [(rid, stamp()) for rid in ids])
            removed, exchanges = claims_before - held("claims"), turns_before - held("conversation_turns")
            survivors = [c["id"] for c in plan["claims"] if self._exists(db, "SELECT 1 FROM claims WHERE id=?", c["id"])]
            if removed != plan["claims_forgotten"] or survivors or exchanges != plan["exchanges_forgotten"]:
                raise RuntimeError("Forget effect diverged from its plan; nothing was changed.")   # rolls back
            # Do not claim backup/WAL/forensic secure deletion here.
            return {"records_forgotten": len(ids), "claims_forgotten": removed,
                    "record_ids": ids, "claim_ids": [c["id"] for c in plan["claims"]],
                    **{k: plan[k] for k in ("exchanges_forgotten", "conversations_affected", "exchange_ids", "exchanges_kept",
                                              "exchanges_kept_similar", "titles_cleared")}}

    # --- Memory claims -----------------------------------------------------

    def _claim(self, db: sqlite3.Connection, row: sqlite3.Row, history_limit: int | None = None) -> dict:
        """A claim with its live support and authority. With `history_limit`, only the most recent events are
        read (a bounded view for navigation, with `history_complete`); the stored history is never limited."""
        claim = dict(row)
        links = db.execute("SELECT record_id, evidence_sha256 FROM claim_sources WHERE claim_id=? ORDER BY record_id",
                           (claim["id"],)).fetchall()
        claim["source_ids"] = [link["record_id"] for link in links]
        claim["source_hashes"] = {link["record_id"]: link["evidence_sha256"] for link in links}
        sources = []
        for link in links:
            rid = link["record_id"]
            rec = db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
            state = _evidence_state(rec, link["evidence_sha256"], None if rec is None else evidence_hash(rec))
            sources.append({"id": rid, "state": state, "content": None if rec is None else rec["content"],
                            "sensitivity": None if rec is None else rec["sensitivity"]})
        claim["sources"] = sources
        # Support is derived from current evidence, never stored, so it cannot drift.
        claim["support"] = rules.support_of([s["state"] for s in sources])
        # Integrity: do the current links match the claim's write-once evidence-set commitment (ADR-0006, D-A)?
        committed = db.execute("SELECT link_count, digest, basis, note, at FROM claim_evidence_sets WHERE claim_id=?",
                               (claim["id"],)).fetchone()
        claim["evidence_set"] = dict(committed) if committed else None
        claim["integrity"] = rules.integrity_of((committed["link_count"], committed["digest"]) if committed else None,
                                                (len(links), evidence_set_digest(claim["id"], claim["source_hashes"])))
        claim["authoritative"] = rules.is_authoritative(claim["status"], claim["support"], claim["integrity"])
        if history_limit is None:
            claim["history"] = [dict(e) for e in db.execute(
                "SELECT from_status,to_status,actor,note,at FROM claim_events WHERE claim_id=? ORDER BY seq", (claim["id"],))]
        else:
            recent = db.execute("SELECT from_status,to_status,actor,note,at FROM claim_events WHERE claim_id=? "
                                "ORDER BY seq DESC LIMIT ?", (claim["id"], history_limit + 1)).fetchall()
            claim["history"] = [dict(e) for e in reversed(recent[:history_limit])]
            claim["history_complete"] = len(recent) <= history_limit
        claim["superseded_by"] = next((r["id"] for r in db.execute(
            "SELECT id FROM claims WHERE supersedes_id=?", (claim["id"],))), None)
        return claim

    def _get_claim(self, db: sqlite3.Connection, claim_id: str) -> dict:
        row = db.execute("SELECT * FROM claims WHERE id=?", (claim_id,)).fetchone()
        if row is None:
            raise KeyError("Claim not found.")
        return self._claim(db, row)

    @staticmethod
    def _validate_new(text: str, source_ids: list[str], origin: str) -> str:
        text = text.strip()
        if not text or len(text) > rules.MAX_TEXT:
            raise ValueError("Claim text must be between 1 and 2,000 characters.")
        if origin not in rules.ORIGINS:
            raise ValueError("Invalid claim origin.")
        if not source_ids or len(source_ids) > rules.MAX_SOURCES or len(set(source_ids)) != len(source_ids):
            raise ValueError("A claim needs 1-8 distinct source record IDs.")
        if not all(1 <= len(rid) <= MAX_ID for rid in source_ids):
            raise ValueError("A claim cannot cite a record whose (legacy) id is outside current V0 bounds.")
        if _has_nul(text, *source_ids):
            raise ValueError("Claim text and evidence ids cannot contain a NUL character.")
        return text

    @staticmethod
    def _creation_set(claim_id: str, source_hashes: dict[str, str | None], at: str) -> dict:
        return {"link_count": len(source_hashes), "digest": evidence_set_digest(claim_id, source_hashes),
                "basis": "creation", "note": None, "at": at}

    @staticmethod
    def _commit_set(db, claim_id: str, evidence_set: dict) -> None:
        db.execute("INSERT INTO claim_evidence_sets(claim_id,link_count,digest,basis,note,at) VALUES (?,?,?,?,?,?)",
                   (claim_id, *(evidence_set[k] for k in ("link_count", "digest", "basis", "note", "at"))))

    def _insert_claim(self, db, claim_id: str, text: str, source_hashes: dict[str, str | None], origin: str,
                      supersedes_id: str | None, created_at: str, history: list[dict], evidence_set: dict | None) -> None:
        """Insert a claim, its fixed links and its evidence-set commitment, then write its history through the
        lifecycle triggers. A commitment from creation precedes the history; one from a revalidation follows it."""
        db.execute("INSERT INTO claims(id,text,origin,status,created_at,supersedes_id) VALUES (?,?,?,'proposed',?,?)",
                   (claim_id, text, origin, created_at, supersedes_id))
        db.executemany("INSERT INTO claim_sources(claim_id,record_id,evidence_sha256) VALUES (?,?,?)",
                       [(claim_id, rid, digest) for rid, digest in source_hashes.items()])
        if evidence_set is not None and evidence_set["basis"] == "creation":
            self._commit_set(db, claim_id, evidence_set)
        if history:
            first = history[0]
            db.execute("INSERT INTO claim_events(claim_id,from_status,to_status,actor,note,at) VALUES (?,NULL,'proposed',?,?,?)",
                       (claim_id, origin, first.get("note"), first["at"]))
            for event in history[1:]:
                self._record_transition(db, claim_id, event["from_status"], event["to_status"], event.get("note"), event["at"])
        if evidence_set is not None and evidence_set["basis"] == "revalidation":
            self._commit_set(db, claim_id, evidence_set)

    def _new_claim(self, db, text: str, source_ids: list[str], origin: str, supersedes_id: str | None) -> str:
        hashes = {}
        for rid in source_ids:
            rec = db.execute("SELECT * FROM records WHERE id=? AND status='active'", (rid,)).fetchone()
            if rec is None:
                raise ValueError(f"Source record missing or superseded: {rid}")
            hashes[rid] = evidence_hash(rec)
        claim_id, now = str(uuid4()), stamp()
        self._insert_claim(db, claim_id, text, hashes, origin, supersedes_id, now, [{"at": now}],
                           self._creation_set(claim_id, hashes, now))
        return claim_id

    @staticmethod
    def _record_transition(db, claim_id: str, current: str, target: str, note: str | None, at: str) -> None:
        """Append a human decision. The storage trigger applies it only if `current` is still current."""
        try:
            db.execute("INSERT INTO claim_events(claim_id,from_status,to_status,actor,note,at) VALUES (?,?,?,'human',?,?)",
                       (claim_id, current, target, note, at))
        except sqlite3.IntegrityError as exc:
            raise rules.TransitionError(f"Claim changed or transition not allowed: {exc}") from None

    def add_claim(self, text: str, source_ids: list[str], origin: str = "human") -> dict:
        """Create a claim. Always `proposed`; there is deliberately no status argument.

        `origin` is set by the caller inside the server: the HTTP API always passes
        `human`; a future internal model-extraction path would pass `model`.
        """
        text = self._validate_new(text, source_ids, origin)
        with self.connection(write=True) as db:
            return self._get_claim(db, self._new_claim(db, text, source_ids, origin, None))

    def claims_page(self, status: str | None = None, limit: int = 100, cursor: str | None = None) -> dict:
        """One page of claims, newest first, with an opaque keyset cursor for the next page.

        The order (created_at DESC, id DESC) is total and deterministic, and the cursor is the last
        row's key, so paging never repeats a claim and reaches every claim that exists throughout
        the paging. Claims added meanwhile appear at their own place in the order (new ones before
        the first page) and are seen on refresh. Each claim carries its latest HISTORY_SHOWN decisions and says with
        `history_complete` whether those are all (Issue #14); the vault and every backup keep the whole history.
        """
        if not 1 <= limit <= MAX_PAGE:
            raise ValueError(f"limit must be between 1 and {MAX_PAGE}.")
        where, args = [], []
        if status:
            where.append("status = ?"); args.append(status)
        if cursor:
            where.append("(created_at, id) < (?, ?)"); args.extend(_decode_cursor(cursor))
        sql = ("SELECT * FROM claims" + (" WHERE " + " AND ".join(where) if where else "")
               + " ORDER BY created_at DESC, id DESC LIMIT ?")
        with self.connection() as db:
            rows = db.execute(sql, (*args, limit + 1)).fetchall()
            page = rows[:limit]
            more = len(rows) > limit
            return {"claims": [self._claim(db, row, history_limit=HISTORY_SHOWN) for row in page],
                    "next_cursor": _encode_cursor(page[-1]["created_at"], page[-1]["id"]) if more else None}

    def list_claims(self, status: str | None = None, limit: int | None = None) -> list[dict]:
        """Every claim (or the newest `limit`), newest first. HTTP clients page with `claims_page`."""
        with self.connection() as db:
            where, args = ("WHERE status=?", [status]) if status else ("", [])
            tail, extra = ("LIMIT ?", [limit]) if limit is not None else ("", [])
            rows = db.execute(f"SELECT * FROM claims {where} ORDER BY created_at DESC,id DESC {tail}", (*args, *extra))
            return [self._claim(db, row) for row in rows.fetchall()]

    def transition_claim(self, claim_id: str, target: str, note: str | None = None,
                         expected_status: str | None = None) -> dict:
        """Explicit human decision: approve, reject or contest. Recorded in claim history.

        `expected_status` (optional) makes the caller's view part of the compare-and-set.
        """
        if target not in ("approved", "rejected", "contested"):
            raise ValueError("Use supersede to replace a claim.")
        if note is not None and (len(note) > rules.MAX_NOTE or _has_nul(note)):
            raise ValueError("Note too long or contains a NUL character.")
        with self.connection(write=True) as db:
            claim = self._get_claim(db, claim_id)
            if expected_status is not None and claim["status"] != expected_status:
                raise rules.TransitionError(f"Claim is now {claim['status']}, not {expected_status}.")
            rules.check_transition(claim["status"], target, claim["support"])
            self._record_transition(db, claim_id, claim["status"], target, note, stamp())
            return self._get_claim(db, claim_id)

    def supersede_claim(self, claim_id: str, text: str, source_ids: list[str], note: str | None = None,
                        expected_status: str | None = None) -> dict:
        """Human correction: the old claim becomes `superseded`; its replacement starts `proposed`."""
        text = self._validate_new(text, source_ids, "human")
        if note is not None and (len(note) > rules.MAX_NOTE or _has_nul(note)):
            raise ValueError("Note too long or contains a NUL character.")
        with self.connection(write=True) as db:
            old = self._get_claim(db, claim_id)
            if expected_status is not None and old["status"] != expected_status:
                raise rules.TransitionError(f"Claim is now {old['status']}, not {expected_status}.")
            rules.check_transition(old["status"], "superseded")
            # Supersede first: storage only accepts a replacement whose predecessor is already superseded.
            self._record_transition(db, claim_id, old["status"], "superseded", note, stamp())
            new_id = self._new_claim(db, text, source_ids, "human", claim_id)
            return {"superseded": self._get_claim(db, claim_id), "replacement": self._get_claim(db, new_id)}

    def revalidate_claim(self, claim_id: str, reviewed: list[dict], note: str | None = None,
                         expected_status: str | None = None) -> dict:
        """Governed revalidation of a claim created before schema 5 (ADR-0006, D-A).

        Its original evidence set cannot be proven complete, so it is never authoritative until a human who was
        shown the surviving evidence confirms that exactly those links adequately support it; that confirmation
        commits the set, write-once, and is recorded with its note and time. `reviewed` is the list of links the
        person reviewed (`id`, `evidence_sha256`) and must equal the surviving links: a compare-and-set on what
        was displayed, so a confirmation never covers evidence nobody saw. Refused when any surviving link is not
        current, verified evidence: the owner then reconstructs the claim by superseding it with evidence they
        choose. Status and history are unchanged; the claim keeps whatever decisions it had.
        """
        if note is not None and (not isinstance(note, str) or len(note) > rules.MAX_NOTE or _has_nul(note)):
            raise ValueError("Note too long or contains a NUL character.")
        if (not isinstance(reviewed, list) or not 1 <= len(reviewed) <= rules.MAX_SOURCES
                or not all(isinstance(r, dict) and set(r) == {"id", "evidence_sha256"} and _is_text(r["id"], 1, MAX_ID)
                           and (r["evidence_sha256"] is None or _is_text(r["evidence_sha256"], 64, 64)) for r in reviewed)):
            raise ValueError("List the evidence you reviewed: 1-8 links, each an id and its evidence hash.")
        shown = {r["id"]: r["evidence_sha256"] for r in reviewed}
        if len(shown) != len(reviewed):
            raise ValueError("Duplicate evidence in the review.")
        with self.connection(write=True) as db:
            claim = self._get_claim(db, claim_id)
            if expected_status is not None and claim["status"] != expected_status:
                raise rules.TransitionError(f"Claim is now {claim['status']}, not {expected_status}.")
            if claim["integrity"] == "committed":
                raise rules.TransitionError("This claim's evidence set is already committed; there is nothing to revalidate.")
            if claim["integrity"] == "mismatch":
                raise rules.TransitionError("This claim's evidence links no longer match their commitment; reconstruct it instead.")
            if not rules.TRANSITIONS[claim["status"]]:
                raise rules.TransitionError(f"A {claim['status']} claim cannot be revalidated.")
            if claim["support"] != "supported":
                raise rules.TransitionError(f"Its surviving evidence is {claim['support']}, so it cannot be confirmed as it "
                                            "stands; reconstruct it by superseding it with evidence you choose.")
            if shown != claim["source_hashes"]:
                raise rules.TransitionError("The surviving evidence differs from what you reviewed; review it again.")
            self._commit_set(db, claim_id, {"link_count": len(shown), "digest": evidence_set_digest(claim_id, shown),
                                            "basis": "revalidation", "note": note, "at": stamp()})
            return self._get_claim(db, claim_id)

    def _claim_plan(self, db, claim_id: str, everything: bool = False) -> tuple[dict | None, tuple]:
        """The exact effect of deleting a claim on saved conversations, as `_forget_plan` is for a record."""
        if not self._exists(db, "SELECT 1 FROM claims WHERE id=?", claim_id):
            return None, ()
        plan, effect = self._exchange_plan(db, [("claim", claim_id)], everything)
        token = hashlib.sha256(json.dumps([claim_id, plan, self._effect_state(db, effect, everything)]).encode()).hexdigest()
        return {"claim_id": claim_id, "impact_token": token, **plan}, effect

    def claim_forget_preview(self, claim_id: str, everything: bool = False) -> dict | None:
        """What deleting this claim would remove from saved conversations right now (read-only)."""
        with self.connection() as db:
            return self._claim_plan(db, claim_id, everything)[0]

    def delete_claim(self, claim_id: str, expected_impact: str | None = None, everything: bool = False) -> bool:
        """Forget a claim: its tombstone removes the claim, its links and its history. Saved exchanges go
        with it as they do for a record. With `expected_impact`, refused if that effect changed since the preview."""
        with self.connection(write=True) as db:
            plan, effect = self._claim_plan(db, claim_id, everything)
            if plan is None:
                return False
            if expected_impact is not None and expected_impact != plan["impact_token"]:
                raise ForgetImpactChanged("What this deletion would remove changed since the preview; review it again.")
            self._removal(db)
            self._forget_exchanges(db, [("claim", claim_id)], effect)
            db.execute("INSERT INTO claim_tombstones(id,deleted_at) VALUES (?,?)", (claim_id, stamp()))
            return True

    # --- Saved conversations (ADR-0014) --------------------------------------------
    # Only the server records a turn, from the bundle it actually compiled (`items` = what the reply was compiled with),
    # so a client cannot omit a dependency that Forget must later reach. Nothing pending, under review or interrupted
    # is stored. Conversation text never becomes memory or authority; ADR-0015 only lets it be quoted, labelled as such.

    @staticmethod
    def _item_gone(db, item: Mapping) -> bool:
        table = "claims" if item["type"] == "claim" else "records"
        return not Vault._exists(db, f"SELECT 1 FROM {table} WHERE id=?", item["id"])

    def record_turn(self, conversation_id: str, turn_id: str, *, kind: str, message: str, reply: str, provider: str,
                    model: str | None, reported_model: str | None, usage: dict | None, items: list[dict],
                    replaces: str | None = None, recalled: list[dict] | None = None,
                    rests_on: tuple[str, ...] | list[str] = (), files: list[dict] | None = None, web: dict | None = None,
                    revision: str | None = None, wanted=lambda: True) -> dict:
        """Store one completed turn. Refused, storing nothing, when something it was written from no longer exists
        (forgotten or removed while the reply was being written): the fence of ADR-0008 §6.2. It covers:
        - every item it was compiled with and every earlier exchange it quotes (`recalled`, ADR-0015);
        - the conversation: `revision` is `conversation_revision` as read before anything was compiled, so a Forget that
          cleared part of it, its deletion, or a trusted restore refuses the save even when nothing travelled as history;
        - every exchange of it that did travel as history (`rests_on`, from `history_state`), which also covers one
          removed alone. A saved exchange's text never changes;
        - the exchange it `replaces`: one removed meanwhile must not come back as its own regeneration;
        - `wanted`, asked once this holds the write lock: a reply stopped while it waited is not saved.

        It keeps references to its own items only. What it rests on otherwise (the exchanges before it and those it quotes)
        is followed through `_Lineage`, for disclosure and for Forget alike.

        `files` are the files attached with this message (never those of earlier turns, which keep their own) and `web`
        the searches and pages the reply used (ADR-0025). Both are deleted with the turn."""
        recalled = recalled or []
        refs = {("claim" if i["type"] == "claim" else "record", i["id"]) for i in items}
        kept = [{k: i.get(k) for k in ("id", "type", "role", "label", "pinned")} for i in items]
        kept += [{"id": r["turn_id"], "type": "recall", "label": r["label"]} for r in recalled]
        at = stamp()
        # A large Forget can hold the vault for longer than other writes wait, and this reply exists nowhere else.
        with self.connection(write=True, wait=SAVE_WAIT) as db:
            if not wanted():
                return {"stored": False, "reason": "stopped"}
            reason = self._fallen(db, conversation_id, items, recalled, rests_on, revision)
            if reason:
                return {"stored": False, "reason": reason}
            refs = sorted(refs)
            if self._exists(db, "SELECT 1 FROM conversation_turns WHERE id=?", turn_id):
                return {"stored": False, "reason": "duplicate"}
            if replaces and not self._exists(db, "SELECT 1 FROM conversation_turns WHERE id=? AND conversation_id=?", replaces, conversation_id):
                return {"stored": False, "reason": "history_changed"}
            if not self._exists(db, "SELECT 1 FROM conversations WHERE id=?", conversation_id):
                db.execute("INSERT INTO conversations(id, created_at, updated_at) VALUES (?,?,?)", (conversation_id, at, at))
            if replaces:
                self._remove_turns(db, {conversation_id: {replaces}})
            seq = db.execute("SELECT coalesce(max(seq), 0) + 1 FROM conversation_turns WHERE conversation_id=?",
                             (conversation_id,)).fetchone()[0]
            db.execute("""INSERT INTO conversation_turns(id, conversation_id, seq, kind, message, reply, provider, model,
                          reported_model, usage, items, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (turn_id, conversation_id, seq, kind, message, reply, provider, model, reported_model,
                        json.dumps(usage) if usage else None, json.dumps(kept), at))
            db.executemany("INSERT INTO conversation_turn_refs(turn_id, item_kind, item_id) VALUES (?,?,?)",
                           [(turn_id, k, i) for k, i in refs])
            db.executemany("INSERT INTO conversation_turn_files(turn_id, position, name, kind, text, note) VALUES (?,?,?,?,?,?)",
                           [(turn_id, f.get("number") or n, f["name"], f["kind"], f["text"], f["note"]) for n, f in enumerate(files or [], 1)])
            db.executemany("INSERT INTO conversation_turn_file_pages(turn_id, position, page, image) VALUES (?,?,?,?)",
                           [(turn_id, f.get("number") or n, p["page"], attachments.picture(p["data"]))
                            for n, f in enumerate(files or [], 1) for p in f.get("pages") or []])
            pages = [("query", q, None) for q in (web or {}).get("queries", [])]
            pages += [("source", s["title"], s["url"]) for s in (web or {}).get("sources", [])]
            db.executemany("INSERT INTO conversation_turn_web(turn_id, position, kind, title, url) VALUES (?,?,?,?,?)",
                           [(turn_id, n, *page) for n, page in enumerate(pages, 1)])
            db.execute("UPDATE conversations SET updated_at=? WHERE id=?", (at, conversation_id))
        return {"stored": True, "seq": seq}

    def _fallen(self, db, conversation_id: str, items, recalled, rests_on, revision: str | None) -> str | None:
        """Why a reply compiled from these may no longer be kept or shown, or None while all of it still stands."""
        if any(self._item_gone(db, i) for i in items):
            return "forgotten"
        if any(not self._exists(db, "SELECT 1 FROM conversation_turns WHERE id=?", r["turn_id"]) for r in recalled):
            return "forgotten"
        if revision is not None:
            cleared, _, forgets = revision.partition("@")
            if self._revision(db, conversation_id) != cleared:
                return "forgotten"
            # Written from an exchange that a Forget has kept since: the text is gone, so nothing can tell whether the
            # reply repeats it.
            if any(self._exists(db, "SELECT 1 FROM kept_by_forget WHERE turn_id=? AND removal>?", t, int(forgets))
                   for t in [*rests_on, *(r["turn_id"] for r in recalled)]):
                return "forgotten"
        if any(not self._exists(db, "SELECT 1 FROM conversation_turns WHERE id=? AND conversation_id=?", t, conversation_id)
               for t in rests_on):
            return "history_changed"
        return None

    def has_turn(self, turn_id: str) -> bool:
        with self.connection() as db:
            return self._exists(db, "SELECT 1 FROM conversation_turns WHERE id=?", turn_id)

    def reply_stands(self, *, conversation_id: str, items, recalled, rests_on, revision: str | None) -> bool:
        """Whether a reply of a cloud model that is still being written may go on, be sent more or be shown: the rule of its
        save, and nothing it was written from may have become restricted to this device since."""
        earlier = [*rests_on, *(r["turn_id"] for r in recalled)]
        with self.connection() as db:
            return (self._fallen(db, conversation_id, items, recalled, rests_on, revision) is None
                    and not (earlier and self._restricted(db, context.POLICY.max_lineage_depth).intersection(earlier)))

    def without_forgotten(self, described: dict) -> dict:
        """A bundle's description for a page that asks for it again. What was considered but not used does not decide
        whether the reply stands, so what was forgotten since is taken out here: this would be a new copy of it."""
        with self.connection() as db:
            excluded = [e for e in described["excluded"] if not self._item_gone(db, e)]
            out = {**described, "excluded": excluded,
                   "removed": described.get("removed", 0) + len(described["excluded"]) - len(excluded)}
            if described.get("recall"):
                def named_as_now(exchanges):                # a name is a first message, and that can be removed too
                    rows = [(r, db.execute(f"SELECT {self._TITLE} AS title FROM conversation_turns t "
                                           "JOIN conversations c ON c.id = t.conversation_id WHERE t.id=?",
                                           (r["turn_id"],)).fetchone()) for r in exchanges]
                    return [{**r, "title": row["title"]} for r, row in rows if row is not None]
                out["recall"] = {**described["recall"], **{k: named_as_now(described["recall"][k])
                                                           for k in ("included", "excluded")}}
        return out

    def _revision(self, db, conversation_id: str) -> str:
        # A restore can change what a reply being written rests on without clearing its conversation. The count is in the
        # vault, written by the restore's own transaction, so another process that restores is seen too.
        row = db.execute("SELECT cleared FROM conversations WHERE id=?", (conversation_id,)).fetchone()
        restores = db.execute("SELECT coalesce(max(count), 0) FROM restores").fetchone()[0]
        return f"{restores}:{'none' if row is None else row[0]}"

    def conversation_revision(self, conversation_id: str) -> str:
        """Changes whenever Forget clears any of this conversation, the conversation is deleted or created, or a
        trusted restore runs. A reply is saved only if this is what it was when the reply was requested, and no Forget
        since (the number after the @) kept an exchange it was written from."""
        with self.connection() as db:
            return f"{self._revision(db, conversation_id)}@{self._removals(db)}"

    @staticmethod
    def _removals(db) -> int:
        return db.execute("SELECT coalesce(max(count), 0) FROM removals").fetchone()[0]

    def _removal(self, db) -> int:
        """Count one removal, in the transaction that makes it."""
        db.execute("INSERT INTO removals(id, count) VALUES (1, 1) ON CONFLICT(id) DO UPDATE SET count = count + 1")
        count = self._removals(db)
        if (noted := OWN_REMOVALS.get()) is not None:
            noted.append(count)
        return count

    def changes(self) -> int:
        """Grows whenever something a page may be showing was removed, by any page or process."""
        with self.connection() as db:
            return self._removals(db)

    def usage_rows(self, since: str) -> list[tuple]:
        """Route, token counts, time, model and conversation id of saved model turns since `since`. No message, reply,
        title or item is read."""
        with self.connection() as db:
            return [tuple(r) for r in db.execute(
                """SELECT provider, usage, created_at, coalesce(reported_model, model), conversation_id
                   FROM conversation_turns WHERE kind = 'cloud' AND created_at >= ?""",
                (since,)).fetchall()]

    def list_conversations(self) -> list[dict]:
        with self.connection() as db:
            rows = db.execute("""SELECT c.*, (SELECT count(*) FROM conversation_turns t WHERE t.conversation_id = c.id) AS turns,
                                 (SELECT substr(t.message, 1, 200) FROM conversation_turns t WHERE t.conversation_id = c.id
                                  ORDER BY t.seq LIMIT 1) AS first_message
                                 FROM conversations c ORDER BY c.updated_at DESC, c.id""").fetchall()
        return [dict(r) for r in rows]

    def _hydrate(self, db, item: dict, sensitivity: _Sensitivity) -> dict | None:
        """An item as the interface shows it, read from the vault now (never from a stored copy of its text), with its
        effective sensitivity as in a context preview."""
        if item["type"] == "claim":
            row = db.execute("SELECT * FROM claims WHERE id=?", (item["id"],)).fetchone()
            if row is None:
                return None
            claim = self._claim(db, row)
            effective = sensitivity.claims([claim["id"]])[claim["id"]]
            out = {"id": claim["id"], "type": "claim", "content": claim["text"], "created_at": claim["created_at"],
                   "status": claim["status"],
                   "source_ids": claim["source_ids"], "origin": claim["origin"], "support": claim.get("support")}
        else:
            row = db.execute("SELECT * FROM records WHERE id=?", (item["id"],)).fetchone()
            if row is None:
                return None
            effective = sensitivity.records([row["id"]])[row["id"]]
            out = {"id": row["id"], "type": "record", "content": row["content"], "created_at": row["created_at"],
                   "status": row["status"]}
        return {**out, "sensitivity": effective[0], "sensitivity_basis": effective[1], "role": item.get("role"), "label": item.get("label"),
                "relevance": {"score": None, "matched_terms": [], "pinned": bool(item.get("pinned")), "via": None}}

    # How a quoted conversation is named on a recall card: by its first message, never by its manual title. A manual
    # title can repeat a later exchange, and Forget clears it with that exchange. When Forget removes the first message, the
    # next one still saved names the conversation; the tab drops the titles of its cards and reads them again.
    _TITLE = """(SELECT substr(f.message, 1, 80) FROM conversation_turns f
                WHERE f.conversation_id = c.id ORDER BY f.seq LIMIT 1)"""

    @staticmethod
    def _refs(db, turn_id: str) -> set[tuple[str, str]]:
        return {tuple(r) for r in db.execute("SELECT item_kind, item_id FROM conversation_turn_refs WHERE turn_id=?", (turn_id,))}

    @staticmethod
    def _turn_refs(db, turn_id: str) -> list[str]:
        return [f"{kind}:{item}" for kind, item in sorted(Vault._refs(db, turn_id))]

    @staticmethod
    def _lineage(db, forget: bool = False) -> _Lineage:
        return _Lineage(db.execute("SELECT id, conversation_id, kind, items FROM conversation_turns ORDER BY conversation_id, seq"),
                        forget)

    def _recalled(self, db, item: dict) -> dict | None:
        """An earlier exchange a saved reply quoted, as it exists now (never a stored copy of its text)."""
        row = db.execute(f"""SELECT t.id AS turn_id, t.conversation_id, t.created_at, t.provider, t.model,
                             substr(t.message, 1, 300) AS message, {self._TITLE} AS title
                             FROM conversation_turns t JOIN conversations c ON c.id = t.conversation_id
                             WHERE t.id=?""", (item["id"],)).fetchone()
        return None if row is None else {**dict(row), "label": item.get("label"), "refs": self._turn_refs(db, item["id"])}

    def unembedded_turns(self, index_version: str, limit: int) -> list[dict]:
        """Saved model replies with no vector of `index_version`, newest first. Archived conversations are included, so
        unarchiving one needs no work."""
        with self.connection() as db:
            return [dict(r) for r in db.execute(
                """SELECT t.id, t.message, t.reply FROM conversation_turns t WHERE t.kind = 'cloud' AND NOT EXISTS (
                   SELECT 1 FROM conversation_turn_vectors v WHERE v.turn_id = t.id AND v.index_version = ?)
                   ORDER BY t.created_at DESC, t.id LIMIT ?""", (index_version, limit)).fetchall()]

    def save_vectors(self, turn_id: str, index_version: str, message: str, reply: str, vectors: bytes) -> bool:
        """Store the vectors made from exactly this text. Refused when the exchange was deleted or forgotten while they
        were being made, or when its id now names other text: a vector never outlives or misdescribes its source."""
        with self.connection(write=True) as db:
            if not self._exists(db, "SELECT 1 FROM conversation_turns WHERE id=? AND message=? AND reply=?",
                                turn_id, message, reply):
                return False
            db.execute("DELETE FROM conversation_turn_vectors WHERE turn_id=?", (turn_id,))
            db.execute("INSERT INTO conversation_turn_vectors(turn_id, index_version, vectors) VALUES (?,?,?)",
                       (turn_id, index_version, vectors))
            return True

    def _restricted(self, db, lineage_limit: int) -> set[str]:
        """Every saved exchange whose text may not leave the device (ADR-0007): it holds a reference to an item that no
        longer exists or is not effectively private, it names an exchange that no longer exists, or it rests on such an
        exchange, however indirectly. Positive validation: whatever cannot be followed is restricted."""
        items = db.execute("SELECT DISTINCT item_kind, item_id FROM conversation_turn_refs").fetchall()
        sensitivity = self._effective(db, lineage_limit)
        effective = {"record": sensitivity.records(i for kind, i in items if kind == "record"),
                     "claim": sensitivity.claims(i for kind, i in items if kind == "claim")}
        lineage = self._lineage(db)
        start = set(lineage.broken)
        for kind, item in items:
            if effective.get(kind, {}).get(item, ("sensitive",))[0] != "private":
                start.update(r[0] for r in db.execute(
                    "SELECT turn_id FROM conversation_turn_refs WHERE item_kind=? AND item_id=?", (kind, item)))
        return lineage.reach(start)

    def recall_turns(self, exclude_conversation: str | None, limit: int,
                     lineage_limit: int = context.POLICY.max_lineage_depth, refs: bool = True,
                     index_version: str | None = None) -> list[dict]:
        """Saved exchanges another conversation may quote (ADR-0015), newest first, in ONE read snapshot.

        Only replies a model wrote (`kind = 'cloud'`), from conversations that are not archived and are not the one
        being written. `restricted` is `_restricted`: such an exchange is never quoted to a cloud model.
        `refs` are the kind-qualified items it rests on, however indirectly. Finding them is slow on a large vault, and
        the compiler does not need them, so it passes False. `vectors` are the exchange's stored vectors of `index_version`, or None. Read-only."""
        with self.connection() as db:
            rows = db.execute(f"""SELECT t.id, t.conversation_id, t.message, t.reply, t.provider, t.model, t.created_at,
                                  {self._TITLE} AS title, v.vectors
                                  FROM conversation_turns t JOIN conversations c ON c.id = t.conversation_id
                                  LEFT JOIN conversation_turn_vectors v ON v.turn_id = t.id AND v.index_version = ?
                                  WHERE t.kind = 'cloud' AND c.archived_at IS NULL AND t.conversation_id != ?
                                  ORDER BY t.created_at DESC, t.id LIMIT ?""",
                              (index_version, exclude_conversation or "", limit)).fetchall()
            restricted = self._restricted(db, lineage_limit) if rows else set()
            outdated = _outdated(db, self._lineage(db)) if rows else set()
            found = [{**dict(row), "restricted": row["id"] in restricted, "outdated": row["id"] in outdated} for row in rows]
            if refs and found:
                sources = self._lineage(db).sources()
                for row in found:
                    row["refs"] = sorted({ref for turn_id in _walk([row["id"]], sources) for ref in self._turn_refs(db, turn_id)})
            return found

    def exchange_refs(self, turn_ids: list[str]) -> dict[str, list[str]]:
        """The kind-qualified vault items each of these saved exchanges holds."""
        with self.connection() as db:
            return {turn_id: self._turn_refs(db, turn_id) for turn_id in turn_ids}

    def history_state(self, history: list[dict], conversation_id: str | None = None,
                      lineage_limit: int = context.POLICY.max_lineage_depth, files: list[dict] | None = None,
                      replaces: str | None = None) -> dict:
        """What the saved conversations say about the earlier exchanges a request would send again as history.

        The client sends them as text, so they are matched to saved cloud exchanges by the exact message and reply (by
        its opening when the reply is longer than one message may be, because the client shortens it).
        - `rests_on`: the saved exchanges matched; saving the new reply checks that they still exist.
        - `restricted`: those that may not leave the device.
        - `unsaved`: True if some exchange is not a saved one of the conversation named (removed, forgotten, altered or
          never saved), so nothing is known about what it was written from; and always without a `conversation_id`,
          because then nothing says whose history it is.
        - `outdated`: for each exchange sent, whether it was written before a correction of something it rests on.

        A file sent as new is not new when an exchange of this conversation that may not leave the device holds it: it
        would leave again through a regeneration or an edit, so that exchange counts as `restricted`. `replaces` names
        the exchange a regeneration takes the place of, which must still be saved here and counts in the same way.

        `files` marked `earlier` travel even when their exchange no longer fits the history, so each is matched by name
        and text to a saved exchange of the conversation in the same way."""
        again = [f for f in files or [] if f["earlier"]]
        fresh = [f for f in files or [] if not f["earlier"]] if conversation_id else []
        whole = context.CONVERSATION.max_message_chars
        sent = [(history[n]["content"], history[n + 1]["content"]) for n in range(0, len(history) - 1, 2)]
        if not sent and not again and not fresh and not replaces:
            return {"rests_on": [], "restricted": [], "unsaved": False, "outdated": []}
        with self.connection() as db:
            messages = sorted({message for message, _ in sent})
            where, args = (" AND conversation_id = ?", [conversation_id]) if conversation_id else ("", [])
            saved = db.execute(f"""SELECT id, message, reply FROM conversation_turns WHERE kind = 'cloud'
                                   AND message IN ({','.join('?' * len(messages))}){where} ORDER BY conversation_id, seq""",
                               [*messages, *args]).fetchall()

            def same(turn, message, reply):
                stored = turn["reply"]
                return turn["message"] == message and (
                    stored == reply or (len(stored) > whole and stored[:HISTORY_MATCH] == reply[:HISTORY_MATCH]))
            found = [[t["id"] for t in saved if same(t, *exchange)] for exchange in sent]
            rests_on = list(dict.fromkeys(i for ids in found for i in ids))
            # Every picture has the same text, so its bytes are compared: one removed is not another of the same name.
            def pictures_held(turn_id, position, pages):
                held = {p["page"]: p["image"] for p in db.execute(
                    "SELECT page, image FROM conversation_turn_file_pages WHERE turn_id=? AND position=?", (turn_id, position))}
                return all(held.get(p["page"]) == attachments.picture(p["data"]) for p in pages or [])
            def holding(f):
                return [r[0] for r in db.execute(
                    """SELECT t.id, f.position FROM conversation_turns t JOIN conversation_turn_files f ON f.turn_id = t.id
                       WHERE t.conversation_id=? AND t.kind = 'cloud' AND f.name=? AND f.text=?""",
                    (conversation_id, f["name"], f["text"])) if pictures_held(r[0], r[1], f.get("pages"))]
            brought, attached = [holding(f) for f in again], [i for f in fresh for i in holding(f)]
            found += brought
            rests_on = list(dict.fromkeys(rests_on + [i for ids in brought for i in ids]))
            # Written again by a cloud model, a reply that may not leave this device would lose that restriction.
            attached += [r[0] for r in db.execute("SELECT id FROM conversation_turns WHERE id=? AND conversation_id=? AND kind='cloud'",
                                                  (replaces, conversation_id))] if replaces else []
            restricted = self._restricted(db, lineage_limit) if rests_on or attached else set()
            outdated = _outdated(db, self._lineage(db)) if sent else set()
            gone = replaces is not None and not self._exists(
                db, "SELECT 1 FROM conversation_turns WHERE id=? AND conversation_id=?", replaces, conversation_id)
        return {"rests_on": rests_on, "restricted": [i for i in dict.fromkeys([*rests_on, *attached]) if i in restricted],
                "outdated": [bool(outdated.intersection(ids)) for ids in found[:len(sent)]],
                "unsaved": gone or bool(sent or again) and (not conversation_id or not all(found))}

    def get_conversation(self, conversation_id: str) -> dict | None:
        with self.connection() as db:
            conv = db.execute("SELECT * FROM conversations WHERE id=?", (conversation_id,)).fetchone()
            if conv is None:
                return None
            turns, sensitivity = [], self._effective(db)
            for t in db.execute("SELECT * FROM conversation_turns WHERE conversation_id=? ORDER BY seq", (conversation_id,)):
                stored = _stored_items(t["items"]) or []
                items = [h for h in (self._hydrate(db, i, sensitivity) for i in stored if i["type"] != "recall") if h is not None]
                # An entry without a label was handed on when an exchange was deleted (`_remove_turns`): never quoted here.
                recalled = [h for h in (self._recalled(db, i) for i in stored if i["type"] == "recall" and i.get("label"))
                            if h is not None]
                turns.append({k: t[k] for k in ("id", "seq", "kind", "message", "reply", "provider", "model",
                                                 "reported_model", "created_at")}
                             | {"usage": json.loads(t["usage"]) if t["usage"] else None, "included": items,
                                "recalled": recalled, "refs": self._turn_refs(db, t["id"]), "files": [{**dict(f), "pages": self._pages(db, t["id"], f["number"])} for f in db.execute(
                                    "SELECT name, kind, text, note, position AS number FROM conversation_turn_files WHERE turn_id=? ORDER BY position",
                                    (t["id"],))], "web": self._turn_web(db, t["id"], t["reply"])})
        return {**dict(conv), "turns": turns}

    @staticmethod
    def _pages(db, turn_id: str, position: int) -> list[dict]:
        return [{"page": p, "data": base64.b64encode(image).decode("ascii")} for p, image in db.execute(
            "SELECT page, image FROM conversation_turn_file_pages WHERE turn_id=? AND position=? ORDER BY page", (turn_id, position))]

    @staticmethod
    def _turn_web(db, turn_id: str, reply: str) -> dict | None:
        rows = db.execute("SELECT kind, title, url FROM conversation_turn_web WHERE turn_id=? ORDER BY position", (turn_id,)).fetchall()
        sources = [{"title": r["title"], "url": r["url"]} for r in rows if r["kind"] == "source"]
        return {"queries": [r["title"] for r in rows if r["kind"] == "query"], "sources": sources,
                "cited": websearch.cited(reply, sources)} if rows else None

    def set_conversation(self, conversation_id: str, *, title: str | None = ..., archived: bool | None = None) -> bool:
        with self.connection(write=True) as db:
            if not self._exists(db, "SELECT 1 FROM conversations WHERE id=?", conversation_id):
                return False
            if title is not ...:
                db.execute("UPDATE conversations SET custom_title=? WHERE id=?", (title, conversation_id))
            if archived is not None:
                db.execute("UPDATE conversations SET archived_at=? WHERE id=?",
                           (stamp() if archived else None, conversation_id))
            return True

    def _remove_turns(self, db, going: dict[str, set[str]], rested_on: bool = True) -> int:
        """Delete these exchanges, given by conversation, without freeing what rests on them from the rules that reached it.
        If nothing that stays rests on them (`rested_on`), there is nothing to hand on.

        Deleting removes the link through which `_Lineage` would restrict later text, and the reference through which
        Forget would reach it. So each exchange first hands on its references and the exchanges it names to the ones
        that quote it, together with the names of the exchange and the cloud exchange before it, and to those after it:
        up to the next cloud one, or, for a local exchange, only the next, which is as far as Forget needs. What was
        cloud-eligible stays so while everything behind it is (ADR-0015, decision 7). One exception fails closed: when a
        local exchange used a sensitive item, removing it restricts a cloud exchange directly after it, and removing that
        one restricts what quotes it. The same can follow when the links handed on do not fit `MAX_ITEMS`: the exchange
        then takes the references of everything behind them instead (F-10), local exchanges included."""
        gone = set().union(*going.values()) if going else set()
        if gone and rested_on:
            self._hand_on(db, going, gone)
        return sum(db.execute("DELETE FROM conversation_turns WHERE id=? AND conversation_id=?", (turn_id, conversation)).rowcount
                   for conversation, turns in going.items() for turn_id in turns)

    def _hand_on(self, db, going: dict[str, set[str]], gone: set[str]) -> None:
        turns = db.execute("SELECT id, conversation_id, kind, items FROM conversation_turns ORDER BY conversation_id, seq").fetchall()
        owned: dict[str, list] = {conversation: [] for conversation in going}
        for turn in turns:
            if turn["conversation_id"] in owned:
                owned[turn["conversation_id"]].append(turn)
        links = {t["id"]: _recall_links(t["items"]) for t in turns}
        quoted_by: dict[str, list[str]] = {}
        for turn_id, named in links.items():
            for source in named or ():
                quoted_by.setdefault(source, []).append(turn_id)

        gained, relinked = {turn_id: self._refs(db, turn_id) for turn_id in gone}, set()
        done: set[str] = set()              # handed on already; the rest of `gone` still passes on what it is given
        for own in owned.values():
            for n in range(len(own) - 1, -1, -1):
                turn, cloud = own[n], own[n]["kind"] == "cloud"
                if turn["id"] not in gone:
                    continue
                # What it named, or, if that cannot be read, itself: a name that will be missing restricts for good.
                named = [turn["id"]] if links[turn["id"]] is None else links[turn["id"]]
                named = [LINK_LOST if i == ITEMS_LOST else i for i in named]    # what this one used, its heirs did not
                before = [t["id"] for t in own[:n] if t["kind"] == "cloud"][-1:] + [t["id"] for t in own[max(n - 1, 0):n]]
                heirs = [(quoting, named + before) for quoting in quoted_by.get(turn["id"], ()) if quoting != turn["id"]]
                for later in own[n + 1:]:
                    heirs.append((later["id"], named))
                    if later["kind"] == "cloud" or not cloud:
                        break
                done.add(turn["id"])
                for heir, given in heirs:
                    if heir in done:
                        continue
                    gained.setdefault(heir, set()).update(gained[turn["id"]])
                    if links[heir] is None:
                        continue    # cannot be read: restricted already
                    kept = [i for i in links[heir] if i != turn["id"]]
                    new = [i for i in dict.fromkeys(given) if i != heir and i not in kept]
                    links[heir] = kept + new
                    relinked.add(heir)
                    for source in new:
                        quoted_by.setdefault(source, []).append(heir)
                del own[n]
        for turn_id in gained.keys() - gone:
            db.executemany("INSERT OR IGNORE INTO conversation_turn_refs(turn_id, item_kind, item_id) VALUES (?,?,?)",
                           [(turn_id, *ref) for ref in sorted(gained[turn_id])])
        items = {t["id"]: t["items"] for t in turns}
        lineage = None
        for turn_id in relinked - gone:
            quoted = [e for e in json.loads(items[turn_id]) if e["type"] != "recall" or e["id"] in links[turn_id]]
            named = {e["id"] for e in quoted if e["type"] == "recall"}
            text = json.dumps(quoted + [{"id": i, "type": "recall"} for i in links[turn_id] if i not in named])
            if len(text) > MAX_ITEMS:
                # No room for the names. The references of everything behind them say the same to Forget and to the
                # disclosure rule, unless something behind them cannot be followed: then one name that is no exchange's.
                if lineage is None:
                    lineage = _Lineage(((t["id"], t["conversation_id"], t["kind"], json.dumps(
                        [{"id": i, "type": "recall"} for i in links[t["id"]]]) if links[t["id"]] is not None else "")
                        for t in turns if t["id"] not in gone), forget=True)
                    sources = lineage.sources()
                behind = _walk(links[turn_id], sources)
                db.executemany("INSERT OR IGNORE INTO conversation_turn_refs(turn_id, item_kind, item_id) VALUES (?,?,?)",
                               [(turn_id, *ref) for ref in sorted(set().union(*(self._refs(db, t) for t in behind)))])
                lost = [] if lineage.ids >= behind and not lineage.broken & behind else [{"id": LINK_LOST, "type": "recall"}]
                shown = [e for e in quoted if e["type"] != "recall" or e.get("label") or e["id"] == ITEMS_LOST]
                text = json.dumps(shown + lost)
                if len(text) > MAX_ITEMS:       # its own items no longer show that it used them: say so, and restrict it
                    text = json.dumps([{"id": ITEMS_LOST, "type": "recall"}])
            db.execute("UPDATE conversation_turns SET items=? WHERE id=?", (text, turn_id))

    def delete_conversation(self, conversation_id: str) -> bool:
        """Delete a conversation and every turn of it (secure_delete is on for every operation connection)."""
        with self.connection(write=True) as db:
            self._remove_turns(db, {conversation_id: {r[0] for r in db.execute(
                "SELECT id FROM conversation_turns WHERE conversation_id=?", (conversation_id,))}})
            gone = db.execute("DELETE FROM conversations WHERE id=?", (conversation_id,)).rowcount == 1
            if gone:
                self._removal(db)
            return gone

    def delete_turn(self, conversation_id: str, turn_id: str) -> bool:
        """Remove one exchange. A manual title can repeat it, so the title goes too (founder decision 2026-12-04)."""
        return self.take_out_turn(conversation_id, turn_id) is not None

    def take_out_turn(self, conversation_id: str, turn_id: str) -> dict | None:
        """The same, saying whether the exchange was one that may not leave this device: nothing remembers that afterwards."""
        with self.connection(write=True) as db:
            restricted = turn_id in self._restricted(db, context.POLICY.max_lineage_depth)
            gone = self._remove_turns(db, {conversation_id: {turn_id}}) == 1
            if gone:
                self._removal(db)
                db.execute("UPDATE conversations SET custom_title=NULL WHERE id=?", (conversation_id,))
            return {"restricted": restricted} if gone else None

    # --- Portability ----------------------------------------------------------

    def export(self, conversations: bool = True) -> dict:
        """A single-snapshot export (one read transaction), restorable by this software version.

        With `conversations=False`, a format 3 backup: everything except saved conversations (ADR-0020).

        Refused with VaultStateInvalid when the snapshot holds a state that a trusted restore would reject
        or silently drop, so an export that succeeds is always a complete, restorable backup (ADR-0003, ADR-0006).
        """
        with self.connection() as db:
            return self._checked_payload(db, "Export", conversations)

    def _checked_payload(self, db: sqlite3.Connection, action: str, conversations: bool = False) -> dict:
        """This snapshot's export payload, or VaultStateInvalid if no backup could restore it exactly (ADR-0006).

        SQLite's own checks run first, so a CHECK violation or a mistyped value is found before any row is
        decoded. Text that is not valid UTF-8, and any other failure while building the payload, is a finding
        too. Every refusal names classes and counts only and is raised without its cause, so no row content
        reaches a message, a traceback or a log (D-B).
        """
        findings = self._structural_findings(db)
        if not findings:
            try:
                payload = self._export_payload(db)
                if conversations:
                    payload |= {"schema": EXPORT_SCHEMA, "conversations": self._export_conversations(db)}
            except (sqlite3.Error, TypeError, ValueError, KeyError):
                findings = {"unreadable_rows": self._undecodable_text(db) or 1}
            else:
                findings = self._validity_findings(db, payload)
        if findings:
            raise VaultStateInvalid(findings, action) from None
        return payload

    @staticmethod
    def _structural_findings(db: sqlite3.Connection) -> dict[str, int]:
        """SQLite structure and every NOT NULL and CHECK constraint (`integrity_check`, which also catches rows an
        ordinary connection wrote with `PRAGMA ignore_check_constraints`), and rows orphaned from their claim."""
        findings = {"integrity_check": sum(1 for row in db.execute("PRAGMA integrity_check") if row[0] != "ok"),
                    "orphaned_rows": len(db.execute("PRAGMA foreign_key_check").fetchall())}
        return {kind: count for kind, count in findings.items() if count}

    @staticmethod
    def _undecodable_text(db: sqlite3.Connection) -> int:
        """Text values that are not valid UTF-8, counted as bytes so that none is ever decoded into a message."""
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        columns = {t: [r[1] for r in db.execute(f'PRAGMA table_info("{t}")')] for t in tables}
        previous, db.text_factory, bad = db.text_factory, bytes, 0
        try:
            for table, names in columns.items():
                for name in names:
                    for (value,) in db.execute(f'SELECT "{name}" FROM "{table}" WHERE typeof("{name}") = \'text\''):
                        try:
                            value.decode("utf-8")
                        except UnicodeDecodeError:
                            bad += 1
        finally:
            db.text_factory = previous
        return bad

    def _export_payload(self, db: sqlite3.Connection) -> dict:
        keys = ("id", "text", "origin", "status", "created_at", "supersedes_id", "source_ids", "source_hashes", "history",
                "evidence_set")
        rows = db.execute("SELECT * FROM records ORDER BY created_at,id").fetchall()
        tombs = db.execute("SELECT * FROM tombstones ORDER BY deleted_at,id").fetchall()
        claim_rows = db.execute("SELECT * FROM claims ORDER BY created_at,id").fetchall()
        claims = [{k: c[k] for k in keys} for c in (self._claim(db, r) for r in claim_rows)]
        claim_tombs = db.execute("SELECT * FROM claim_tombstones ORDER BY deleted_at,id").fetchall()
        return {"schema": MEMORY_EXPORT_SCHEMA, "exported_at": stamp(),
                "records": [dict(r) for r in rows], "tombstones": [dict(t) for t in tombs],
                "claims": claims, "claim_tombstones": [dict(t) for t in claim_tombs]}

    @staticmethod
    def _export_conversations(db: sqlite3.Connection) -> list[dict]:
        """Every saved conversation with its turns in order, every column as stored (`items` and `usage` stay the JSON
        text the server wrote), each turn's vault references as [kind, id] pairs, its files as text and its web lines."""
        pictured = {tuple(r) for r in db.execute("SELECT DISTINCT turn_id, position FROM conversation_turn_file_pages")}
        files: dict[str, list] = {}
        web: dict[str, list] = {}
        for table, columns, found in (("files", FILE_COLUMNS, files), ("web", WEB_COLUMNS, web)):
            for row in db.execute(f"SELECT turn_id, {', '.join(columns)} FROM conversation_turn_{table} ORDER BY turn_id, position"):
                item = {k: row[k] for k in columns}
                if table == "files" and (row["turn_id"], row["position"]) in pictured:
                    note = PICTURES_LEFT_OUT + item["note"]
                    item["note"] = note if len(note) <= attachments.MAX_NOTE else note[:attachments.MAX_NOTE - 1] + "\u2026"
                found.setdefault(row["turn_id"], []).append(item)
        refs: dict[str, list] = {}
        for turn_id, kind, item in db.execute("SELECT turn_id, item_kind, item_id FROM conversation_turn_refs "
                                              "ORDER BY turn_id, item_kind, item_id"):
            refs.setdefault(turn_id, []).append([kind, item])
        turns: dict[str, list] = {}
        for row in db.execute(f"SELECT conversation_id, {', '.join(TURN_COLUMNS)} FROM conversation_turns "
                              "ORDER BY conversation_id, seq"):
            turns.setdefault(row["conversation_id"], []).append(
                {**{k: row[k] for k in TURN_COLUMNS}, "refs": refs.get(row["id"], []),
                 "files": files.get(row["id"], []), "web": web.get(row["id"], [])})
        return [{**{k: row[k] for k in CONVERSATION_COLUMNS}, "turns": turns.get(row["id"], [])}
                for row in db.execute("SELECT * FROM conversations ORDER BY created_at, id")]

    def _validity_findings(self, db: sqlite3.Connection, payload: dict) -> dict[str, int]:
        """Canonical states no backup could restore exactly, by class and count; empty for a valid vault.

        Checked in the caller's snapshot (ADR-0006, F-2 to F-4), after `_structural_findings` found nothing:
        - forgotten identities still present or still cited, which a restore would drop;
        - claims with a decision history but no evidence link, which a restore rejects;
        - embedded NUL in current canonical text (D-C): schema 5 storage refuses it, so a schema 4 vault holding it
          cannot migrate, and a live one could only hold it through a schema-level change;
        - claims whose links no longer match their evidence-set commitment (D-A), which a restore refuses;
        - everything a trusted restore validates (`_parse`), with Python's character counts, so a length that
          SQLite's `length()` stops counting at an embedded NUL (in a legacy record) is caught here.

        Findings are classes and counts only: no ids or content, so the refusal message discloses nothing more.
        `not_restorable` counts 1 for the first failure `_parse` meets; it is a lower bound, as is
        `integrity_check`, which SQLite stops reporting after 100 problems.
        """
        findings: dict[str, int] = {}

        def note(kind: str, count: int) -> None:
            if count:
                findings[kind] = findings.get(kind, 0) + count

        def count(sql: str) -> int:
            return db.execute(sql).fetchone()[0]

        note("forgotten_record_present", count("SELECT count(*) FROM records WHERE id IN (SELECT id FROM tombstones)"))
        note("forgotten_claim_present", count("SELECT count(*) FROM claims WHERE id IN (SELECT id FROM claim_tombstones)"))
        note("link_to_forgotten_record",
             count("SELECT count(*) FROM claim_sources WHERE record_id IN (SELECT id FROM tombstones)"))
        note("claim_with_history_without_evidence", count(
            """SELECT count(*) FROM claims c WHERE EXISTS (SELECT 1 FROM claim_events e WHERE e.claim_id = c.id)
               AND NOT EXISTS (SELECT 1 FROM claim_sources s WHERE s.claim_id = c.id)"""))
        note("embedded_nul", sum(count(f"SELECT count(*) FROM {table} WHERE {condition}") for table, condition in (
            ("records", f"legacy = 0 AND ({_no_nul('id', 'content', 'source', 'created_at', 'supersedes_id')})"),
            ("claims", _no_nul("id", "text", "created_at", "supersedes_id")),
            ("claim_sources", _no_nul("record_id", "evidence_sha256")),
            ("claim_events", _no_nul("note", "at")),
            ("claim_tombstones", _no_nul("id")),
            ("claim_evidence_sets", _no_nul("digest", "note", "at")))))
        note("evidence_set_mismatch", sum(
            1 for c in payload["claims"] if c["evidence_set"] is not None
            and (c["evidence_set"]["link_count"], c["evidence_set"]["digest"])
            != (len(c["source_ids"]), evidence_set_digest(c["id"], c["source_hashes"]))))
        if "conversations" in payload:
            # A restore withholds a turn whose item is missing, so such a backup would come back shorter.
            note("conversation_item_missing", count(
                """SELECT count(*) FROM conversation_turn_refs r WHERE
                   (r.item_kind = 'record' AND NOT EXISTS (SELECT 1 FROM records WHERE id = r.item_id))
                   OR (r.item_kind = 'claim' AND NOT EXISTS (SELECT 1 FROM claims WHERE id = r.item_id))"""))
        try:
            self._parse(payload, trusted=True)
            _parse_conversations(payload)
        except (ValueError, KeyError, TypeError):
            note("not_restorable", 1)
        return findings

    @staticmethod
    def _parse(payload: dict, trusted: bool) -> tuple[list, list, list, list]:
        """Validate a backup/import payload against the same rules storage enforces.

        Returns normalised records and claims ordered predecessors-first. There is no count
        limit; size is bounded once, by MAX_BACKUP_BYTES at the HTTP boundary and on export.

        Records flagged `legacy` (pre-claims ADR-0002 data) are accepted only by a *trusted*
        restore, under the ADR-0002 bounds and without the newer lineage rules, and come first so
        they are preserved exactly. Ordinary import ignores the flag: every record it accepts meets
        the current rules, so legacy compatibility cannot be used to forge new malformed state.
        """
        if not isinstance(payload, dict) or payload.get("schema") not in EXPORT_SCHEMAS:
            raise ValueError("Unsupported export schema.")
        raw_records, tombs = payload.get("records"), payload.get("tombstones")
        raw_claims, claim_tombs = payload.get("claims", []), payload.get("claim_tombstones", [])
        for items in (raw_records, tombs, raw_claims, claim_tombs):
            if not isinstance(items, list):
                raise ValueError("Invalid export lists.")
        if not trusted:
            # Every later read of an oversized time pays for it in memory (Issue #17). A trusted restore keeps what an own
            # backup holds: refusing it there would leave a vault that already has one without a usable backup.
            events = [e for c in raw_claims if isinstance(c, dict) and isinstance(c.get("history"), list)
                      for e in c["history"] if isinstance(e, dict)]
            for items, key in ((raw_records + raw_claims, "created_at"), (tombs + claim_tombs, "deleted_at"), (events, "at")):
                if any(isinstance(i, dict) and isinstance(i.get(key), str) and len(i[key]) > MAX_TIME for i in items):
                    raise ValueError("A time in this file is longer than any real one. Nothing was imported.")
        for tomb in tombs:
            # Record tombstones accept any text id, as storage does: ADR-0002 accepted record ids of any
            # length, and forgetting such a legacy record writes a tombstone with that id.
            if not isinstance(tomb, dict) or not _is_text(tomb.get("id")) or not _is_text(tomb.get("deleted_at")):
                raise ValueError("Invalid tombstone in import.")
        for tomb in claim_tombs:
            # Claim ids are always 1-MAX_ID, and so are claim tombstones (storage CHECK).
            if (not isinstance(tomb, dict) or not _is_text(tomb.get("id"), 1, MAX_ID) or not _is_text(tomb.get("deleted_at"))
                    or _has_nul(tomb["id"])):
                raise ValueError("Invalid tombstone in import.")
        records = []
        for row in raw_records:
            if not isinstance(row, dict):
                raise ValueError("Invalid record in import.")
            flagged = row.get("legacy") in (True, 1)
            record = {"id": row.get("id"), "content": row.get("content"), "source": row.get("source", "manual"),
                      "sensitivity": row.get("sensitivity"), "status": row.get("status"),
                      "created_at": row.get("created_at"), "supersedes_id": row.get("supersedes_id"),
                      "legacy": 1 if trusted and flagged else 0}
            common = (record["sensitivity"] in ("private", "sensitive") and record["status"] in ("active", "superseded")
                      and _is_text(record["created_at"]))
            if record["legacy"]:   # ADR-0002 bounds: what its restore accepted and migration preserved
                valid = (common and _is_text(record["id"]) and _is_text(record["content"], 0, MAX_CONTENT)
                         and _is_text(record["source"]) and (record["supersedes_id"] is None or _is_text(record["supersedes_id"])))
            else:
                valid = (common and _is_text(record["id"], 1, MAX_ID) and _is_text(record["content"], 1, MAX_CONTENT)
                         and _is_text(record["source"], 1, MAX_SOURCE)
                         and (record["supersedes_id"] is None or _is_text(record["supersedes_id"], 1, MAX_ID))
                         and not _has_nul(record["id"], record["content"], record["source"], record["created_at"],
                                          record["supersedes_id"]))   # D-C: only legacy rows may hold an embedded NUL
            if not valid:
                raise ValueError("Legacy record outside current V0 bounds: only a trusted restore of your own backup accepts it."
                                 if flagged and not trusted else "Invalid record in import.")
            records.append(record)
        claims = []
        for row in raw_claims:
            if not isinstance(row, dict):
                raise ValueError("Invalid claim in import.")
            claim = {k: row.get(k) for k in ("id", "text", "origin", "status", "created_at", "supersedes_id", "source_ids")}
            claim["history"] = row.get("history", [])
            source_ids, hashes = claim["source_ids"], row.get("source_hashes", {})
            if (not _is_text(claim["id"], 1, MAX_ID) or not _is_text(claim["text"], 1, rules.MAX_TEXT)
                    or claim["origin"] not in rules.ORIGINS or claim["status"] not in rules.STATUSES
                    or not _is_text(claim["created_at"])
                    or not (claim["supersedes_id"] is None or _is_text(claim["supersedes_id"], 1, MAX_ID))
                    or claim["supersedes_id"] == claim["id"]
                    or not isinstance(source_ids, list) or len(source_ids) > rules.MAX_SOURCES
                    or not all(_is_text(r, 1, MAX_ID) for r in source_ids) or len(set(source_ids)) != len(source_ids)
                    or _has_nul(claim["id"], claim["text"], claim["created_at"], claim["supersedes_id"], *source_ids)):
                raise ValueError("Invalid claim in import.")
            if (not isinstance(hashes, dict) or not set(hashes) <= set(source_ids)
                    or not all(h is None or (_is_text(h, 64, 64) and not _has_nul(h)) for h in hashes.values())):
                raise ValueError("Invalid claim evidence hashes in import.")
            claim["source_hashes"] = {rid: hashes.get(rid) for rid in source_ids}
            # A trusted backup in format 3 or 4 carries each claim's evidence-set commitment, which must match the links
            # it carries: a backup that lost part of a claim's evidence is refused, not restored as complete (D-A).
            # Earlier formats predate commitments, and an ordinary import makes new claims with their own.
            committed = row.get("evidence_set") if trusted and payload["schema"] in EXPORT_SCHEMAS[2:] else None
            if committed is not None:
                if (not isinstance(committed, dict) or set(committed) != {"link_count", "digest", "basis", "note", "at"}
                        or type(committed["link_count"]) is not int or not _is_text(committed["digest"], 64, 64)
                        or committed["basis"] not in ("creation", "revalidation") or not _is_text(committed["at"])
                        or not (committed["note"] is None or _is_text(committed["note"], 0, rules.MAX_NOTE))
                        or _has_nul(committed["digest"], committed["at"], committed["note"])):
                    raise ValueError("Invalid evidence-set commitment in import.")
                if (committed["link_count"] != len(source_ids)
                        or committed["digest"] != evidence_set_digest(claim["id"], claim["source_hashes"])):
                    raise ValueError("A claim's evidence links do not match its committed evidence set.")
            claim["evidence_set"] = dict(committed) if committed is not None else None
            if trusted:
                rules.validate_history(claim["history"], claim["origin"], claim["status"])
                if claim["history"] and not source_ids:
                    raise ValueError("A claim with a recorded history needs evidence links.")
            claims.append(claim)
        if len({r["id"] for r in records}) != len(records):
            raise ValueError("Duplicate id in import.")
        legacy_rows = [r for r in records if r["legacy"]]   # preserved exactly, in file order
        records = legacy_rows + _lineage_order([r for r in records if not r["legacy"]], lambda r: r["status"])
        if trusted:
            claims = _lineage_order(claims, lambda c: c["status"])
        elif len({c["id"] for c in claims}) != len(claims):
            raise ValueError("Duplicate id in import.")
        return records, tombs, claims, claim_tombs

    def _can_introduce(self, db, record: dict, inserted: set[str], allow_correction: bool, here: dict[str, bool]) -> bool:
        """Whether a payload record may enter this vault without changing existing epistemic state. `here` remembers, for
        the whole operation, which ids already had a successor before it: many legacy records can name one predecessor,
        and listing them again for each made a restore quadratic (Issue #16)."""
        rid, predecessor = record["id"], record["supersedes_id"]
        if (self._exists(db, "SELECT 1 FROM records WHERE id=?", rid)          # evidence is never replaced
                or self._exists(db, "SELECT 1 FROM tombstones WHERE id=?", rid)   # forgotten stays forgotten
                or self._exists(db, "SELECT 1 FROM claim_sources WHERE record_id=?", rid)):  # would change claims' support
            return False

        def blocking_successors(of: str) -> bool:
            # Current rows follow strictly linear lineage. A legacy row mirrors its backup's (possibly
            # anomalous) ADR-0002 lineage, so only evidence that was here *before* this operation blocks it.
            if not record["legacy"]:
                return self._exists(db, "SELECT 1 FROM records WHERE supersedes_id=?", of)
            if of not in here:
                here[of] = any(r["id"] not in inserted for r in db.execute("SELECT id FROM records WHERE supersedes_id=?", (of,)))
            return here[of]

        if blocking_successors(rid):
            return False   # already corrected here
        if predecessor is None:
            return True
        if blocking_successors(predecessor):
            return False   # lineage is linear: the predecessor (present or not) already has a correction here
        if record["legacy"] and self._exists(db, "SELECT 1 FROM records WHERE id=? AND legacy=0", predecessor):
            return False   # legacy lineage never reaches into current evidence
        if predecessor not in inserted and self._exists(db, "SELECT 1 FROM records WHERE id=?", predecessor):
            return allow_correction   # correcting local evidence: never from an untrusted file
        return True

    def _insert_records(self, db, records: list[dict], skip_ids: set[str], allow_correction: bool) -> tuple[int, int]:
        inserted: set[str] = set()
        here: dict[str, bool] = {}
        skipped = 0
        for record in records:
            if record["id"] in skip_ids or not self._can_introduce(db, record, inserted, allow_correction, here):
                skipped += 1
                continue
            db.execute("INSERT INTO records(id,content,source,sensitivity,status,created_at,supersedes_id,legacy) VALUES (?,?,?,?,?,?,?,?)",
                       tuple(record[k] for k in ("id", "content", "source", "sensitivity", "status", "created_at", "supersedes_id", "legacy")))
            inserted.add(record["id"])
        return len(inserted), skipped

    def _contradicted(self, db, claim: dict) -> bool:
        """Whether a record here differs from the version this backup claim pins. Such a claim can be restored even when
        what it rests on is another item here: the mismatch shows, takes its authority and keeps it on this device."""
        rows = (db.execute("SELECT * FROM records WHERE id=?", (source,)).fetchone() for source in claim["source_hashes"])
        return any(row is not None and evidence_hash(row) != claim["source_hashes"][row["id"]] for row in rows)

    def import_untrusted(self, payload: dict) -> dict:
        """Ordinary import: the file is external, untrusted content.

        It can add evidence and *proposed* claims; it can never grant authority, change or
        delete local state, or raise the support of an existing claim. Records are skipped if
        they already exist, were forgotten, are cited by an existing claim, are already
        corrected here, or would correct local evidence. Live claims (file status proposed,
        approved or contested) arrive as new `proposed` claims with origin `imported` and a
        deterministic id derived from the file's id; history/approvals in the file are noted,
        not trusted, and they attach only to evidence present in the vault. A claim that names a
        predecessor keeps that lineage as the namespaced id the predecessor would receive here (ADR-0007
        §6): it normally names nothing, so the claim stays restricted to this device. The file's
        tombstones only filter the file's own content. Conversations in the file are ignored (ADR-0020).
        """
        records, tombs, claims, claim_tombs = self._parse(payload, trusted=False)
        file_tombs = {t["id"] for t in tombs}
        file_claim_tombs = {t["id"] for t in claim_tombs}
        imported_claims = skipped_claims = 0
        with self.connection(write=True) as db:
            imported, skipped_records = self._insert_records(db, records, file_tombs, allow_correction=False)
            now = stamp()
            for claim in claims:
                original, cid = claim["id"], str(uuid5(IMPORT_NAMESPACE, claim["id"]))
                predecessor = None if claim["supersedes_id"] is None else str(uuid5(IMPORT_NAMESPACE, claim["supersedes_id"]))
                forgotten = lambda i: self._exists(db, "SELECT 1 FROM claim_tombstones WHERE id=?", i)
                if (claim["status"] in ("rejected", "superseded") or not claim["source_ids"] or original in file_claim_tombs
                        or forgotten(original) or forgotten(cid)
                        or self._exists(db, "SELECT 1 FROM claims WHERE id IN (?,?)", cid, original)   # already here, genuine or imported
                        or self._exists(db, "SELECT 1 FROM claims WHERE supersedes_id=?", cid)          # already replaced here
                        # The storage lineage rule would refuse these, and one claim must not abort the import.
                        or (predecessor is not None and (
                            self._exists(db, "SELECT 1 FROM claims WHERE id=? AND status <> 'superseded'", predecessor)
                            or self._exists(db, "SELECT 1 FROM claims WHERE supersedes_id=?", predecessor)))
                        or any(r in file_tombs for r in claim["source_ids"])):
                    skipped_claims += 1
                    continue
                # Proposals attach only to evidence present here. Linking an absent id would block that
                # record from ever being introduced later (storage rule), letting a file squat on it.
                evidence = [db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone() for rid in claim["source_ids"]]
                if any(rec is None for rec in evidence):
                    skipped_claims += 1
                    continue
                hashes = {rec["id"]: evidence_hash(rec) for rec in evidence}
                note = (f"Imported from an untrusted file (file claim {original[:64]}, stated origin {claim['origin']}, "
                        f"status {claim['status']}; not trusted).")
                self._insert_claim(db, cid, claim["text"], hashes, "imported", predecessor, now, [{"at": now, "note": note}],
                                   self._creation_set(cid, hashes, now))
                imported_claims += 1
        return {"imported": imported, "records_skipped": skipped_records,
                "claims_imported_as_proposed": imported_claims, "claims_skipped": skipped_claims}

    def restore_trusted(self, payload: dict) -> dict:
        """Trusted restore of a Sovereign-owned backup (explicitly confirmed by the user).

        Tombstones in the backup dominate: matching local records are forgotten (with their
        dependent claims) and matching local claims are forgotten. Records then claims are
        merged predecessors-first; claim histories are validated and replayed through the
        storage lifecycle triggers, so prior authority is preserved but no illegal history can
        be written. Local state is never overwritten and the support of claims already in the
        vault is never raised. An item whose predecessor or evidence is another one here than in the backup is not
        restored, nor is what follows it (`_bound_elsewhere`, `_contradicted`); it is counted as skipped. Integrity of the backup file itself (signing) is not verified in V0.

        Saved conversations already here are kept, except the turns the backup's deletions reach (the Forget
        triggers); a format 4 or 5 backup then adds its own (`_merge_conversations`, ADR-0020, PROPOSED).
        """
        records, tombs, claims, claim_tombs = self._parse(payload, trusted=True)
        conversations = _parse_conversations(payload)
        restored = approved = existing = conflicts = 0
        with self.connection(write=True) as db:
            db.execute("INSERT INTO restores(id, count) VALUES (1, 1) ON CONFLICT(id) DO UPDATE SET count = count + 1")
            self._removal(db)
            turns_before = db.execute("SELECT count(*) FROM conversation_turns").fetchone()[0]
            live_before = db.execute("SELECT count(*) FROM claims").fetchone()[0]
            items = [("record", t["id"]) for t in tombs] + [("claim", t["id"]) for t in claim_tombs]
            items += [("claim", r[0]) for t in tombs for r in db.execute(
                "SELECT claim_id FROM claim_sources WHERE record_id=?", (t["id"],))]      # forgotten with their evidence
            self._forget_exchanges(db, items)
            db.executemany("INSERT INTO tombstones(id,deleted_at) VALUES (?,?)", [(t["id"], t["deleted_at"]) for t in tombs])
            db.executemany("INSERT INTO claim_tombstones(id,deleted_at) VALUES (?,?)", [(t["id"], t["deleted_at"]) for t in claim_tombs])
            forgotten = live_before - db.execute("SELECT count(*) FROM claims").fetchone()[0]
            elsewhere = _bound_elsewhere(db, records, claims)
            imported, skipped_records = self._insert_records(db, records, {i for kind, i in elsewhere if kind == "record"},
                                                             allow_correction=True)
            for claim in claims:
                cid, predecessor = claim["id"], claim["supersedes_id"]
                if self._exists(db, "SELECT 1 FROM claim_tombstones WHERE id=?", cid):
                    continue
                if self._exists(db, "SELECT 1 FROM claims WHERE id=?", cid):
                    existing += 1   # local state wins; never forgotten or rewritten by payload content
                    continue
                if any(self._exists(db, "SELECT 1 FROM tombstones WHERE id=?", r) for r in claim["source_ids"]):
                    db.execute("INSERT INTO claim_tombstones(id,deleted_at) VALUES (?,?)", (cid, stamp()))  # derived from forgotten evidence
                    forgotten += 1
                    continue
                pred = db.execute("SELECT status FROM claims WHERE id=?", (predecessor,)).fetchone() if predecessor else None
                if ((("claim", cid) in elsewhere and not self._contradicted(db, claim))
                        or self._exists(db, "SELECT 1 FROM claims WHERE supersedes_id=?", cid)
                        or (pred is not None and pred["status"] != "superseded")
                        or (predecessor is not None and self._exists(db, "SELECT 1 FROM claims WHERE supersedes_id=?", predecessor))):
                    conflicts += 1   # supersession diverged from local state; local state wins
                    continue
                self._insert_claim(db, cid, claim["text"], claim["source_hashes"], claim["origin"], predecessor,
                                   claim["created_at"], claim["history"], claim["evidence_set"])
                restored += 1
                approved += claim["status"] == "approved"
            turns_cleared = turns_before - db.execute("SELECT count(*) FROM conversation_turns").fetchone()[0]
            merged = _merge_conversations(db, conversations, elsewhere)
        return {"imported": imported, "records_skipped": skipped_records, "claims_restored": restored,
                "approved_claims_restored": approved, "claims_skipped_existing": existing,
                "claims_skipped_conflict": conflicts, "claims_forgotten": forgotten,
                "conversation_turns_cleared": turns_cleared, **merged}


def _rebuild_without_rowid(db: sqlite3.Connection) -> None:
    """Schema 4 -> 5 (ADR-0006): rebuild ROWID_FREE_TABLES WITHOUT ROWID, preserving every row and rule.

    Runs inside the caller's BEGIN IMMEDIATE transaction, so any failure leaves the vault exactly at version 4.
    Each table keeps its exact stored definition (columns, types, defaults, CHECKs, primary key, references),
    with only `WITHOUT ROWID` appended. Trigger bodies reference several tables, so every trigger is dropped
    before the rebuild and recreated from its stored text afterwards; indexes of rebuilt tables are recreated too.
    The result is verified (row counts, trigger and index definitions, foreign-key findings, integrity) before
    the caller commits. A row whose primary key is NULL (possible only in a malformed pre-claims vault) cannot
    live in a WITHOUT ROWID table: the migration refuses rather than guess.
    """
    def objects(kind: str) -> dict[str, str]:
        rows = db.execute("SELECT name, sql FROM sqlite_master WHERE type=? AND sql IS NOT NULL", (kind,))
        return {name: sql for name, sql in rows}

    def fk_findings() -> list[tuple]:
        return sorted((row[0], row[2]) for row in db.execute("PRAGMA foreign_key_check"))

    triggers, indexes, fk_before = objects("trigger"), objects("index"), fk_findings()
    counts = {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ROWID_FREE_TABLES}
    for name in triggers:
        db.execute(f'DROP TRIGGER "{name}"')
    for table in ROWID_FREE_TABLES:
        create = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()[0]
        head = f"CREATE TABLE {table} "
        if not create.startswith(head) or not create.rstrip().endswith(")"):
            raise RuntimeError(f"Unexpected definition of table {table}; refusing to migrate.")
        info = db.execute(f"PRAGMA table_info({table})").fetchall()
        columns = ", ".join(f'"{row[1]}"' for row in info)
        for key in (row[1] for row in info if row[5]):
            if db.execute(f'SELECT 1 FROM {table} WHERE "{key}" IS NULL LIMIT 1').fetchone():
                raise RuntimeError(f"Table {table} holds a row with a NULL primary key ({key}); refusing to migrate. "
                                   "Restore an export of this vault into a new vault instead.")
        db.execute(f"CREATE TABLE {table}__v5 " + create[len(head):].rstrip() + " WITHOUT ROWID")
        db.execute(f"INSERT INTO {table}__v5 ({columns}) SELECT {columns} FROM {table}")
        db.execute(f"DROP TABLE {table}")
        db.execute(f"ALTER TABLE {table}__v5 RENAME TO {table}")
    for sql in indexes.values():
        db.execute(sql.replace("CREATE INDEX ", "CREATE INDEX IF NOT EXISTS ", 1))
    for sql in triggers.values():
        db.execute(sql)
    after = {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ROWID_FREE_TABLES}
    if (after != counts or objects("trigger") != triggers or objects("index") != indexes
            or fk_findings() != fk_before or db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"):
        raise RuntimeError("Schema 5 migration could not be verified; the vault was left unchanged.")


def _statements(script: str) -> list[str]:
    """Split a schema script into complete statements (trigger bodies contain ';')."""
    statements, buffer = [], ""
    for line in script.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            if buffer.strip():
                statements.append(buffer.strip())
            buffer = ""
    if buffer.strip():
        raise ValueError("Incomplete schema statement.")
    return statements
