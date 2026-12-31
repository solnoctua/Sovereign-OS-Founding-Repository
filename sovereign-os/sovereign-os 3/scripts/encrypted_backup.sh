#!/bin/bash
# Encrypted backup of a Sovereign/VELA vault export (backup format 5, or 3) into an AES-256 encrypted disk image.
# macOS only. Uses stock tools: hdiutil, curl, shasum and python3. It never reads or writes the SQLite vault file.
#
#   scripts/encrypted_backup.sh backup  --image /path/NAME.sparseimage [--url http://127.0.0.1:8765] [--header-file FILE]
#                                       [--without-conversations]
#   scripts/encrypted_backup.sh backup  --image /path/NAME.sparseimage --from-file /path/export.json     (synthetic tests)
#   scripts/encrypted_backup.sh verify  --image /path/NAME.sparseimage [--json]   (--json: the summary on stdout)
#   scripts/encrypted_backup.sh restore --image /path/NAME.sparseimage --url http://127.0.0.1:PORT [--header-file FILE] \
#                                       --confirm-trusted-restore
#   scripts/encrypted_backup.sh summary --from-file /path/export.json       (counts and digests as JSON on stdout)
#
# scripts/backup_drill.py rehearses all of this against a running instance and a throwaway one.
#
# Passphrase: typed at a hidden prompt (twice for `backup`), or, when stdin is not a terminal, read as the first
# line of stdin (tests, and the drill's one-time passphrase). It is passed to hdiutil through stdin (-stdinpass), never in argv, a file or the
# environment. Keep it in a password manager that does not live only on this Mac. Never tick "remember password".
#
# --header-file names a file holding extra HTTP header lines for curl (for example a future
# "Authorization: Bearer ..." line). curl reads it with -H @FILE, so the token never appears in argv.
#
# What a backup contains: the canonical export only, as of one snapshot: records, tombstones, claims, claim
# tombstones and, from format 4 on, saved conversations (ADR-0020, PROPOSED). Format 3 has no conversations: an older
# instance writes it, and so does --without-conversations (for a vault over the export size limit). A trusted restore
# keeps the conversations already in the target, except what the backup's tombstones reach. The script never copies
# the SQLite file: a stale raw copy could bring back forgotten items.
#
# Integrity: AES-256 keeps the content secret but does not authenticate it. manifest.json, inside the image, holds the
# export's SHA-256; verify and restore both check it. The .sha256 beside the image detects accidental damage only.
#
# This script passes no gate. It is a tool for the procedure in docs/engineering/THRESHOLD3-READINESS.md.
set -euo pipefail
umask 077

die() { printf 'encrypted_backup: %s\n' "$*" >&2; exit 1; }
say() { printf 'encrypted_backup: %s\n' "$*" >&2; }

[ "$(uname -s)" = Darwin ] || die "macOS only."
for tool in hdiutil curl shasum python3; do command -v "$tool" >/dev/null || die "$tool not found."; done

CMD="${1:-}"; shift || true
IMAGE="" URL="" HEADER_FILE="" FROM_FILE="" CONFIRM=0 JSON=0 QUERY="" SIZE="${ENCRYPTED_BACKUP_SIZE:-2g}"   # a sparse image: the maximum, not the space used
while [ $# -gt 0 ]; do
  case "$1" in
    --image) IMAGE="${2:-}"; shift 2 ;;
    --url) URL="${2:-}"; shift 2 ;;
    --header-file) HEADER_FILE="${2:-}"; shift 2 ;;
    --from-file) FROM_FILE="${2:-}"; shift 2 ;;
    --confirm-trusted-restore) CONFIRM=1; shift ;;
    --json) JSON=1; shift ;;
    --without-conversations) QUERY="?conversations=false"; shift ;;
    *) die "unknown argument: $1" ;;
  esac
done
if [ "$CMD" != summary ]; then
  [ -n "$IMAGE" ] || die "--image is required."
  case "$IMAGE" in /*) ;; *) die "--image must be an absolute path." ;; esac
  case "$IMAGE" in *.sparseimage) ;; *) die "--image must end in .sparseimage." ;; esac
fi
if [ -n "$URL" ]; then
  # The whole string, so that nothing after the port can name another host ("http://127.0.0.1:8765@other-host/").
  LOOPBACK='^http://(127\.0\.0\.1|localhost):[0-9]{1,5}/?$'   # in a variable: bash 3.2 and later then agree on quoting
  [[ "$URL" =~ $LOOPBACK ]] || die "--url must be http://127.0.0.1:PORT (loopback only)."
  URL="${URL%/}"
fi
# The vault's content goes to this machine only: never through a proxy named in the environment.
CURL_LOCAL=(-sS --fail --proto =http --noproxy 127.0.0.1,localhost)
CURL_HEADERS=()
if [ -n "$HEADER_FILE" ]; then
  [ -f "$HEADER_FILE" ] || die "--header-file not found."
  [ "$(stat -f '%Lp' "$HEADER_FILE")" = 600 ] || die "--header-file must have mode 0600."
  CURL_HEADERS=(-H "@$HEADER_FILE")
fi

# Refuse destinations that would put the image in Git or in a synchronised folder ("no sync", Threshold 3).
refuse_location() {
  local dir; dir="$(cd "$(dirname "$1")" && pwd -P)" || die "destination folder does not exist."
  if git -C "$dir" rev-parse --is-inside-work-tree >/dev/null 2>&1; then die "destination is inside a Git work tree."; fi
  case "$dir/" in
    "$HOME/Library/Mobile Documents/"*|"$HOME/Library/CloudStorage/"*|*/Dropbox/*|*/OneDrive*/*|*"/Google Drive/"*)
      die "destination is inside a synchronised folder." ;;
  esac
}

read_passphrase() {   # $1 = 1 to ask twice
  local p1 p2
  if [ -t 0 ]; then
    read -r -s -p "Backup passphrase: " p1 </dev/tty; printf '\n' >&2
    if [ "$1" = 1 ]; then
      read -r -s -p "Repeat passphrase: " p2 </dev/tty; printf '\n' >&2
      [ "$p1" = "$p2" ] || die "passphrases differ."
    fi
  else
    IFS= read -r p1 || true
  fi
  [ "${#p1}" -ge 12 ] || die "passphrase must be at least 12 characters."
  PASSPHRASE="$p1"
}

MNT="" ATTACHED=0 CREATED=0 COMPLETE=0
cleanup() {
  if [ "$ATTACHED" = 1 ]; then hdiutil detach "$MNT" -quiet 2>/dev/null || hdiutil detach "$MNT" -force -quiet 2>/dev/null || true; fi
  if [ -n "$MNT" ] && [ -d "$MNT" ]; then rmdir "$MNT" 2>/dev/null || true; fi
  # A backup that failed after this run created its image leaves nothing behind (and does not block a retry).
  if [ "$CREATED" = 1 ] && [ "$COMPLETE" = 0 ]; then rm -f "$IMAGE" "$IMAGE.sha256"; say "incomplete image removed."; fi
  PASSPHRASE=""
}
trap cleanup EXIT
trap 'exit 130' INT TERM   # leave through the EXIT trap, never continue after it

attach() {   # $1 = extra flag (-readonly or empty)
  MNT="$(mktemp -d "${TMPDIR:-/tmp}/vela-backup-mnt.XXXXXX")"
  chmod 700 "$MNT"
  # printf is a shell builtin: the passphrase is not visible in any process's argv.
  printf '%s' "$PASSPHRASE" | hdiutil attach -stdinpass -nobrowse -noautoopen -owners on ${1:+"$1"} \
    -mountpoint "$MNT" "$IMAGE" -quiet || die "could not open the image (wrong passphrase or damaged image)."
  ATTACHED=1
}

# Validates a format 3 or 4 export and prints a JSON summary {sha256, content_sha256, schema, exported_at, counts}.
# content_sha256 ignores the export time and JSON layout: two exports of the same content have the same one. Never
# prints content.
summarise() {
  python3 -I - "$1" <<'PY'
import hashlib, json, sys
raw = open(sys.argv[1], "rb").read()
try:
    data = json.loads(raw)
except ValueError:
    sys.exit("not JSON")   # the parser's own error can carry the text
lists = ["records", "tombstones", "claims", "claim_tombstones"]
if not isinstance(data, dict) or data.get("schema") not in ("sovereign.v0.records.3", "sovereign.v0.records.4", "sovereign.v0.records.5"):
    sys.exit("not a backup format 3, 4 or 5 export")
if data["schema"] in ("sovereign.v0.records.4", "sovereign.v0.records.5"):
    lists.append("conversations")
if any(not isinstance(data.get(k), list) for k in lists):
    sys.exit("export lists missing")
counts = {k: len(data[k]) for k in lists}
if "conversations" in counts:
    try:
        turns = [t for c in data["conversations"] for t in c["turns"]]
        counts["conversation_turns"] = len(turns)
        counts["conversation_turn_refs"] = sum(len(t["refs"]) for t in turns)
        if data["schema"] == "sovereign.v0.records.5":
            counts["conversation_turn_files"] = sum(len(t["files"]) for t in turns)
    except (KeyError, TypeError):
        sys.exit("malformed conversations")
content = json.dumps({k: v for k, v in data.items() if k != "exported_at"}, sort_keys=True).encode()
print(json.dumps({"sha256": hashlib.sha256(raw).hexdigest(), "content_sha256": hashlib.sha256(content).hexdigest(),
                  "schema": data["schema"], "exported_at": data.get("exported_at"), "counts": counts}, sort_keys=True))
PY
}

# Checks the export in the mounted image against the manifest written with it, and prints counts. Sets SUMMARY.
check_manifest() {
  SUMMARY="$(summarise "$MNT/sovereign-export.json")" || die "the export inside the image is not a valid format 3, 4 or 5 backup."
  python3 -I - "$SUMMARY" "$MNT/manifest.json" <<'PY' || exit 1
import json, sys
now = json.loads(sys.argv[1])
try:
    manifest = json.load(open(sys.argv[2]))
    # content_sha256 is absent from a manifest written before format 4
    bad = [k for k in ("sha256", "schema", "counts") if now[k] != manifest[k]]
    bad += ["content_sha256"] if manifest.get("content_sha256", now["content_sha256"]) != now["content_sha256"] else []
except (OSError, ValueError, KeyError, TypeError, AttributeError):
    sys.exit("encrypted_backup: manifest missing or unreadable")
if bad:
    sys.exit(f"encrypted_backup: manifest mismatch on {', '.join(bad)}")
print("encrypted_backup: verified", json.dumps({k: now[k] for k in ("exported_at", "schema", "counts")}), file=sys.stderr)
if now["schema"].endswith(".3"):
    print("encrypted_backup: this backup does not contain saved conversations.", file=sys.stderr)
PY
}

case "$CMD" in
backup)
  [ ! -e "$IMAGE" ] || die "image already exists; choose a new name (backups are never overwritten)."
  refuse_location "$IMAGE"
  [ -n "$URL" ] || [ -n "$FROM_FILE" ] || die "give --url (running instance) or --from-file (synthetic tests)."
  [ -z "$URL" ] || [ -z "$FROM_FILE" ] || die "give only one of --url and --from-file."
  read_passphrase 1
  printf '%s' "$PASSPHRASE" | hdiutil create -quiet -stdinpass -encryption AES-256 -size "$SIZE" -fs APFS \
    -volname VELA-BACKUP -type SPARSE "$IMAGE" || die "hdiutil create failed."
  CREATED=1
  chmod 600 "$IMAGE"
  attach ""
  touch "$MNT/.metadata_never_index" 2>/dev/null || true   # best effort; not a verified Spotlight control
  if [ -n "$URL" ]; then
    # Streams straight into the encrypted volume: no plaintext copy outside it.
    curl "${CURL_LOCAL[@]}" --max-time 600 "${CURL_HEADERS[@]+"${CURL_HEADERS[@]}"}" \
      -o "$MNT/sovereign-export.json" "$URL/api/export$QUERY" \
      || die "export request failed. (HTTP 413: over the export size limit; --without-conversations still backs up everything else. HTTP 409: the vault holds something no backup could restore; the app's Export shows which kind.)"
    SOURCE="url"
  else
    cp "$FROM_FILE" "$MNT/sovereign-export.json"
    SOURCE="file"
  fi
  SUMMARY="$(summarise "$MNT/sovereign-export.json")" || die "the export is not a valid format 3, 4 or 5 backup."
  python3 -I -c 'import json,sys; s=json.loads(sys.argv[1]); s["source"]=sys.argv[2]; s["note"]="Saved conversations are "+("included (ADR-0020)." if "conversations" in s["counts"] else "NOT included (backup format 3)."); print(json.dumps(s, indent=2, sort_keys=True))' \
    "$SUMMARY" "$SOURCE" >"$MNT/manifest.json"
  sync
  hdiutil detach "$MNT" -quiet; ATTACHED=0
  shasum -a 256 "$IMAGE" | awk '{print $1}' >"$IMAGE.sha256"
  chmod 600 "$IMAGE.sha256"
  COMPLETE=1
  say "backup written: $(basename "$IMAGE"), counts $(python3 -I -c 'import json,sys;print(json.loads(sys.argv[1])["counts"])' "$SUMMARY")"
  say "run 'verify' now, then copy the .sparseimage and .sha256 to the offline backup disk."
  ;;
verify)
  [ -f "$IMAGE" ] || die "image not found."
  if [ -f "$IMAGE.sha256" ]; then
    [ "$(shasum -a 256 "$IMAGE" | awk '{print $1}')" = "$(cat "$IMAGE.sha256")" ] || die "image checksum differs from $IMAGE.sha256."
    say "image checksum matches."
  else
    say "no .sha256 sidecar; skipping the image checksum."
  fi
  read_passphrase 0
  attach -readonly
  check_manifest
  if [ "$JSON" = 1 ]; then printf '%s\n' "$SUMMARY"; fi
  ;;
restore)
  [ "$CONFIRM" = 1 ] || die "restore needs --confirm-trusted-restore. It applies the backup's tombstones to the target vault, including to its saved conversations."
  [ -n "$URL" ] || die "--url is required for restore."
  [ -f "$IMAGE" ] || die "image not found."
  read_passphrase 0
  attach -readonly
  check_manifest
  curl "${CURL_LOCAL[@]}" --max-time 30 "${CURL_HEADERS[@]+"${CURL_HEADERS[@]}"}" "$URL/api/health" >/dev/null \
    || die "target instance is not ready."
  # The request body is streamed through a pipe, the export byte for byte (rewriting it as JSON could push it over the
  # size limit): no plaintext copy is written outside the image.
  { printf '{"confirm_trusted_restore":true,"backup":'; cat "$MNT/sovereign-export.json"; printf '}'; } \
    | curl "${CURL_LOCAL[@]}" --max-time 600 "${CURL_HEADERS[@]+"${CURL_HEADERS[@]}"}" \
        -H "Content-Type: application/json" --data-binary @- "$URL/api/restore" \
    | python3 -I -c 'import json,sys; r=json.load(sys.stdin); print("encrypted_backup: restore result", json.dumps({k: v for k, v in r.items() if isinstance(v, int)}, sort_keys=True), file=sys.stderr)' \
    || die "restore request failed."
  ;;
summary)
  [ -f "$FROM_FILE" ] || die "summary needs --from-file."
  summarise "$FROM_FILE" || die "not a valid format 3 or 4 export."
  ;;
*)
  die "usage: encrypted_backup.sh backup|verify|restore|summary --image /abs/path.sparseimage [...] (see the header of this file)"
  ;;
esac
