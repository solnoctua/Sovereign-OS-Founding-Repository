# ADR-0020 — Backups contain saved conversations (backup formats 4 and 5)

- Status: **PROPOSED.** Tier 2 (backup format, restore, deletion): it needs founder approval and an independent review
  before merge.
- Date: 2026-12-31.
- Decision owner: founder.
- **This changes an earlier founder decision.** On 2026-11-29 the founder decided that a trusted restore clears every
  conversation, and ADR-0014 added "backups never contain conversations". Both were made when a conversation lived in a
  tab or was a side record. Used every day, they mean that losing this Mac, or restoring any backup, loses every chat.
- Amends: ADR-0014 (*Export and restore*, *Backups never contain conversations*) and ADR-0003 (backup format, size
  policy). Unchanged: ADR-0008's rule that the **tab** drops the conversations it holds on any restore (F-4).

## Decision

1. **Format 4 is format 3 plus `conversations`** (`sovereign.v0.records.4`). Each conversation holds its turns in order,
   and each turn its vault references, every column as stored. Export then restore into an empty vault gives back every
   row of every table that existed then (see decision 10 for format 5) but `restores`, a local counter (ADR-0014, repair 5). Formats 1 to 3 restore as before.
   No schema change came with it.
2. **Tombstones dominate.** A turn that uses an item the target does not hold after the merge (forgotten in the backup,
   forgotten here, not restored, or here under the same id with another identity) stays out, and so does everything that
   rests on it: later turns of that conversation, turns that quote any of these, and so on (ADR-0015, decision 6). Those
   conversations lose their manual title, and `cleared` counts the turns, so the conversation says so. "Identity" is the
   record's evidence fingerprint, or the claim's text, evidence links and predecessor, and the identity of everything it
   follows or cites, as far back as the backup lists it.
   - A record or claim that follows or cites one whose identity differs here is not restored either, nor is what follows it
     (`_bound_elsewhere`). So a file imported earlier cannot plant a harmless predecessor that makes a restored correction
     cloud-eligible. They are counted in `records_skipped` and `claims_skipped_conflict`, and the interface shows both.
     Forgetting the planted record and restoring again brings its corrections back, restricted to this device.
   - One exception, as before: a claim that pins another version of a record held here is restored, visibly as a mismatch,
     without authority and restricted.
   - References are written and restored as stored, with one addition (decision 4).
3. **Conversations already in the target are kept.** The backup's tombstones still remove every turn
   that rests on what they name. Founder decision 2026-11-29 cleared everything because a restore's effect could not be traced
   through conversation text; since ADR-0014 every saved reply names what it was compiled with, so it can be traced as
   far as Forget itself traces it. This applies to every format.
4. **Local wins.** A conversation id (or turn id) already here leaves the local conversation as it is; two versions are
   never merged. So restoring twice changes nothing, and an exchange removed from a conversation that still exists stays
   removed. A restored turn that quotes such an exchange is restricted to this device, because its link leads nowhere, and
   takes over the references of everything the backup says is behind it, so a later Forget still reaches it. A restored turn
   can also quote an exchange held here that rests on less than the same exchange does in the backup. It then takes over
   the references that are missing here, and is restricted to this device if the backup's exchange rests on a link that
   leads nowhere. So it neither becomes cloud-eligible nor escapes a Forget. When the exchange it quotes is absent here and was itself restricted
   for good, the restriction is written on the restored turn, so it stays when that exchange returns later. **A restore never frees an exchange** (2027-01-02):
   one that was restricted, here or in the backup, because something behind it could not be followed stays restricted when a later
   restore brings an exchange of that id. An exchange that was here all along is judged by what this vault knows. If the turn
   id it quotes belongs to a different exchange here, it is withheld. The result reports `conversations_restored`, `conversation_turns_restored`,
   `conversations_skipped_existing`, `conversation_turns_withheld` and `conversation_turns_cleared` (local).
5. **Untrusted import ignores conversations**, and the interface says so.
6. **Counters.** Positions and `cleared` counts above 2³¹ are accepted and brought back into range (ADR-0014, repair 6).
   **Validation** is as strict as storage and the interface together: exact fields, types, bounds, ids the API can
   address, order, duplicates, readable `items` and `usage`, and references that name an item in the backup. The first
   problem refuses the whole restore, with nothing written. The same check runs on every export. Transcript text may
   contain a NUL (a model can write one, and storage keeps it); ids may not.
7. **Size.** `MAX_BACKUP_BYTES` goes from 128 to **384 MiB**, still one limit for export, import and restore. The export
   is written as UTF-8 instead of `\u` escapes, which tripled non-Latin text.

   | Use | Assumption | Backup after one year | Export | Restore | Peak memory |
   | --- | --- | --- | --- | --- | --- |
   | Typical | 40 exchanges a day, 4,000 characters each | 75 MiB | 3 s | 2 s | 0.3 GiB |
   | Heavy | 100 exchanges a day, 9,000 characters each | **360 MiB** | 6 s | 5 s | 1.4 GiB |

   Measured on a Linux machine with synthetic Latin text, 14,600 and 36,500 exchanges, three memory items and up to four
   quotations each; quotation across topics makes no difference to the typical row, because references are not copied
   (ADR-0015, decision 6). The vault files were 71 and 462 MiB. Heavy use reaches the limit after about a year, sooner
   with text that is not Latin. 384 MiB also stays under the longest string a browser can hold (about 512 MiB in
   Chrome), which the Restore button needs.
   Attached files (decision 10) add up to 1,000,000 characters each and are not in this table.
   Over the limit, `/api/export?conversations=false` (and `encrypted_backup.sh backup --without-conversations`) still
   exports everything else as format 3; the refusal says so. Conversations are then not backed up, so a vault that
   approaches the limit needs a segmented backup, not a higher number.
8. **Backup script.** `encrypted_backup.sh` accepts formats 3, 4 and 5, records conversation counts and a content digest in
   the manifest, and now checks the manifest on `restore` as well as on `verify`. It never uses a proxy.
   `--header-file` is unchanged.
9. **Drill.** `scripts/backup_drill.py` backs up the running vault, restores it into a throwaway vault and process,
   compares counts and content digests, prints counts and PASS or FAIL, and removes what it made. It is a rehearsal. The
   Security Gate still needs the fresh-account drill, which alone proves that a kept image, its passphrase and another
   account are enough.

10. **Format 5 (addition of 2026-12-31, with ADR-0025).** `sovereign.v0.records.5` is format 4 plus, for each turn, its attached
   files (name, kind, extracted text, note) and its web lines (tasks, queries, pages). They are validated like the rest, and an
   address must be one the interface would accept as a link. Format 4 still restores. **Pictures of file pages are left out**: at up
   to 1.5 MB each, a few hundred would fill the size limit and stop every backup. The restored file says so, and the person can attach
   it again. The interface says this before an export and before a restore. Older software refuses a format 5 file.

## Why there is no HMAC or signature

- AES-256 disk images hide content but do not authenticate it. Someone without the passphrase can damage an image, not
  write chosen content into it, and damage to the export fails the SHA-256 in the manifest inside the image.
- An HMAC keyed from the passphrase adds nothing: whoever can write a valid image has the key.
- Neither would detect an older genuine image put in place of a newer one. Reading the export date that `verify` prints
  does.
- A key kept elsewhere (Keychain, another device) would detect a forger who knows the passphrase, but the fresh-account
  recovery would then need that key too: a second secret whose loss loses the backup. Signed backups stay deferred
  with key custody, as in ADR-0003.
- The `.sha256` beside the image stays what it is: a check for accidental damage in copying.

## Limits

- **A conversation deleted after the backup comes back** when that backup is restored, as does an exchange removed from
  it if the conversation is gone here. Deleting a conversation leaves no tombstone, and none is added: a ledger would sit
  in the vault being replaced, so it could not help the main case, recovery into an empty vault, and would record that a
  deleted conversation existed. To make a deletion final, take a new backup and destroy the older ones.
- **Forget does not reach backups already made.** This was true of memory and now covers conversations too. Restoring an
  old image into an *empty* vault brings back what was forgotten after it was made.
- **Backups are now more sensitive.** They hold full transcripts, and so does the plain file the Export button downloads.
- If a conversation here is older than the one in the backup, the local one still wins; the count says it was skipped.
- What rests on a withheld or forgotten turn is found through the quotations and order in the file and in the vault. A turn
  whose quoted exchange is in neither keeps its own references and is restricted to this device; Forget cannot reach it
  through what it quoted.
- A backup says nothing about the identity of an item it only names. If a record in it follows a record that it neither
  lists nor marks as forgotten, and one with that id is here, the restore attaches it, as it always has. An export of
  this application holds such a record only if it was imported, or kept from before the claims schema, without its predecessor.
- **Memory.** Export, import and restore hold the whole file in memory. A real backup needs a few times its size. A file
  made of tiny values needs about 24 times (measured: 48 MiB took 1.1 GiB), so a hostile 384 MiB file could take about 9
  GiB and end the process. Nothing is written in that case. Import only files whose origin you know.
- When many quoted exchanges are gone here, a restore gives each exchange that quoted them their references, which can
  multiply. Results stay correct. Removing 100 exchanges and deleting 400 conversations before a restore took 0.7 s and
  a 23 MiB next backup; an extreme state forced by SQL took 14 s and 92 MiB (review finding F-12, deferred).
- Provider usage counts, preferences, model choices and sign-ins are not in the backup, as before.
- The drill's throwaway vault is unencrypted on this disk while it runs, like the live one. Removing it is not secure
  erasure.

## Founder decisions requested

- D-1: backups contain saved conversations (replaces ADR-0014's rule).
- D-2: a trusted restore keeps the conversations already in the target (replaces the decision of 2026-11-29).
- D-3: accept that a conversation deleted after a backup returns with it, rather than recording deletions.

## Validation

- `tests/test_backup_conversations.py`: every row of every table round-trips; formats 1 to 3; Forget before, in and after
  the backup, directly and through recall; a non-empty target, items planted under a backup's ids or as predecessors included; an exchange removed here and quoted in the backup; references written out by an earlier version; about 50 malformed inputs refused with nothing written;
  the size limit.
- `tests/test_conversation_recall.py`: the same round trip for turns the application itself saved.
- `tests/test_backup_scripts.py`: both scripts end to end between real local instances, with stand-ins for `hdiutil`,
  `uname` and `stat -f`. **Not tested:** a real encrypted image, and the scripts on macOS (bash 3.2, its curl and
  Python).
- `tests/browser/test_chat_ui.py`: a restore brings conversations back and keeps the ones here.

**Rollback.** Older software refuses a format 4 or 5 file. `/api/export?conversations=false` writes the format 3 file it
accepts; note that a trusted restore in older software deletes the conversations in its target.
