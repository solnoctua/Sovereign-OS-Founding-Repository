#!/bin/bash
# Encrypted backup of a Sovereign/VELA vault export (backup format 3) into an AES-256 encrypted disk image.
# macOS only. Uses stock tools: hdiutil, curl, shasum and python3. It never reads or writes the SQLite vault file.
#
#   scripts/encrypted_backup.sh backup  --image /path/NAME.sparseimage [--url http://127.0.0.1:8765] [--header-file FILE]
#   scripts/encrypted_backup.sh backup  --image /path/NAME.sparseimage --from-file /path/export.json     (synthetic tests)
#   scripts/encrypted_backup.sh verify  --image /path/NAME.sparseimage
#   scripts/encrypted_backup.sh restore --image /path/NAME.sparseimage --url http://127.0.0.1:PORT [--header-file FILE] \
#                                       --confirm-trusted-restore
#
# Passphrase: typed at a hidden prompt (twice for `backup`), or, when stdin is not a terminal, read as the first
# line of stdin (tests only). It is passed to hdiutil through stdin (-stdinpass), never in argv, a file or the
# environment. Keep it in a password manager that does not live only on this Mac. Never tick "remember password".
#
# --header-file names a file holding extra HTTP header lines for curl (for example a future
# "Authorization: Bearer ..." line). curl reads it with -H @FILE, so the token never appears in argv.
#
# What a backup contains: the canonical export only (records, tombstones, claims, claim tombstones, as of one
# snapshot). Saved conversations are NOT in backup format 3 (ADR-0014), and a trusted restore DELETES every saved
# conversation in the target vault. The script never copies the SQLite file: a stale raw copy could bring back
# forgotten items.
#
# This script passes no gate. It is a tool for the procedure in docs/engineering/THRESHOLD3-READINESS.md.
set -euo pipefail
umask 077

die() { printf 'encrypted_backup: %s\n' "$*" >&2; exit 1; }
say() { printf 'encrypted_backup: %s\n' "$*" >&2; }

[ "$(uname -s)" = Darwin ] || die "macOS only."
for tool in hdiutil curl shasum python3; do command -v "$tool" >/dev/null || die "$tool not found."; done

CMD="${1:-}"; shift || true
IMAGE="" URL="" HEADER_FILE="" FROM_FILE="" CONFIRM=0 SIZE="${ENCRYPTED_BACKUP_SIZE:-300m}"
while [ $# -gt 0 ]; do
  case "$1" in
    --image) IMAGE="${2:-}"; shift 2 ;;
    --url) URL="${2:-}"; shift 2 ;;
    --header-file) HEADER_FILE="${2:-}"; shift 2 ;;
    --from-file) FROM_FILE="${2:-}"; shift 2 ;;
    --confirm-trusted-restore) CONFIRM=1; shift ;;
    *) die "unknown argument: $1" ;;
  esac
done
[ -n "$IMAGE" ] || die "--image is required."
case "$IMAGE" in /*) ;; *) die "--image must be an absolute path." ;; esac
case "$IMAGE" in *.sparseimage) ;; *) die "--image must end in .sparseimage." ;; esac
if [ -n "$URL" ]; then
  case "$URL" in http://127.0.0.1:[0-9]*|http://localhost:[0-9]*) ;; *) die "--url must be http://127.0.0.1:PORT (loopback only)." ;; esac
  URL="${URL%/}"
fi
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
trap cleanup EXIT INT TERM

attach() {   # $1 = extra flag (-readonly or empty)
  MNT="$(mktemp -d "${TMPDIR:-/tmp}/vela-backup-mnt.XXXXXX")"
  chmod 700 "$MNT"
  # printf is a shell builtin: the passphrase is not visible in any process's argv.
  printf '%s' "$PASSPHRASE" | hdiutil attach -stdinpass -nobrowse -noautoopen -owners on ${1:+"$1"} \
    -mountpoint "$MNT" "$IMAGE" -quiet || die "could not open the image (wrong passphrase or damaged image)."
  ATTACHED=1
}

# Validates a format 3 export and prints a JSON summary {sha256, schema, exported_at, counts}. Never prints content.
summarise() {
  python3 -I - "$1" <<'PY'
import hashlib, json, sys
path = sys.argv[1]
raw = open(path, "rb").read()
data = json.loads(raw)
if not isinstance(data, dict) or data.get("schema") != "sovereign.v0.records.3":
    sys.exit("not a backup format 3 export")
lists = ("records", "tombstones", "claims", "claim_tombstones")
if any(not isinstance(data.get(k), list) for k in lists):
    sys.exit("export lists missing")
print(json.dumps({"sha256": hashlib.sha256(raw).hexdigest(), "schema": data["schema"],
                  "exported_at": data.get("exported_at"), "counts": {k: len(data[k]) for k in lists}}, sort_keys=True))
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
    curl -sS --fail --max-time 300 --proto =http "${CURL_HEADERS[@]+"${CURL_HEADERS[@]}"}" \
      -o "$MNT/sovereign-export.json" "$URL/api/export" || die "export request failed."
    SOURCE="url"
  else
    cp "$FROM_FILE" "$MNT/sovereign-export.json"
    SOURCE="file"
  fi
  SUMMARY="$(summarise "$MNT/sovereign-export.json")" || die "the export is not a valid format 3 backup."
  python3 -I -c 'import json,sys; s=json.loads(sys.argv[1]); s["source"]=sys.argv[2]; s["note"]="Saved conversations are not included (ADR-0014)."; print(json.dumps(s, indent=2, sort_keys=True))' \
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
  SUMMARY="$(summarise "$MNT/sovereign-export.json")" || die "the export inside the image is not a valid format 3 backup."
  python3 -I - "$SUMMARY" "$MNT/manifest.json" <<'PY' || exit 1
import json, sys
now, manifest = json.loads(sys.argv[1]), json.load(open(sys.argv[2]))
for key in ("sha256", "schema", "counts"):
    if now[key] != manifest[key]:
        sys.exit(f"encrypted_backup: manifest mismatch on {key}")
print("encrypted_backup: verified", json.dumps({"exported_at": now["exported_at"], "counts": now["counts"]}), file=sys.stderr)
PY
  ;;
restore)
  [ "$CONFIRM" = 1 ] || die "restore needs --confirm-trusted-restore. It applies the backup's tombstones and DELETES every saved conversation in the target vault."
  [ -n "$URL" ] || die "--url is required for restore."
  [ -f "$IMAGE" ] || die "image not found."
  read_passphrase 0
  attach -readonly
  summarise "$MNT/sovereign-export.json" >/dev/null || die "the export inside the image is not a valid format 3 backup."
  curl -sS --fail --max-time 30 --proto =http "${CURL_HEADERS[@]+"${CURL_HEADERS[@]}"}" "$URL/api/health" >/dev/null \
    || die "target instance is not ready."
  # The request body is built and streamed through a pipe: no plaintext copy is written outside the image.
  python3 -I -c 'import json,sys; sys.stdout.write(json.dumps({"confirm_trusted_restore": True, "backup": json.load(open(sys.argv[1]))}))' \
    "$MNT/sovereign-export.json" \
    | curl -sS --fail --max-time 300 --proto =http "${CURL_HEADERS[@]+"${CURL_HEADERS[@]}"}" \
        -H "Content-Type: application/json" --data-binary @- "$URL/api/restore" \
    | python3 -I -c 'import json,sys; r=json.load(sys.stdin); print("encrypted_backup: restore result", json.dumps({k: v for k, v in r.items() if isinstance(v, int)}, sort_keys=True), file=sys.stderr)' \
    || die "restore request failed."
  ;;
*)
  die "usage: encrypted_backup.sh backup|verify|restore --image /abs/path.sparseimage [...] (see the header of this file)"
  ;;
esac
