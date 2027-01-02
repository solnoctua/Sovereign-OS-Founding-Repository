"""Local, deliberately constrained prototype service."""
from __future__ import annotations

from importlib.resources import files
import base64
import binascii
import contextlib
import json
import asyncio
from datetime import datetime, timezone
import secrets
import os
import sqlite3
from pathlib import Path
from typing import Annotated, Literal

import anyio
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator
from starlette._utils import get_route_path     # the router's own function: the check and the router must agree
from starlette.datastructures import Headers

from . import access, attachments, builder_view, context, embedding, local, phone, private_files, provenance, providers, replies, store, usage
from .claims import STATUSES, TransitionError
from .store import ForgetImpactChanged, Vault


class SocketGuard:
    """The HTTP middleware never sees a WebSocket, so a later-added one is checked here, by the same rule."""

    def __init__(self, app, refused):
        self.app, self.refused = app, refused

    async def __call__(self, scope, receive, send):
        if scope["type"] == "websocket" and self.refused(scope, Headers(scope=scope)):
            await receive()
            await send({"type": "websocket.close", "code": 1008})
            return
        await self.app(scope, receive, send)


class SessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^[A-Za-z0-9._-]{1,200}$")


B64 = r"^[A-Za-z0-9_-]+$"


class PairIn(SessionIn):
    # A new passkey's answer (ADR-0032). Each field is bounded; the opening routes also have a small request limit.
    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,39}$")
    client_data: str = Field(pattern=B64, max_length=2000)
    authenticator_data: str = Field(pattern=B64, max_length=2000)


class UnlockIn(SessionIn):
    credential: str = Field(pattern=B64, max_length=1400)
    client_data: str = Field(pattern=B64, max_length=2000)
    authenticator_data: str = Field(pattern=B64, max_length=400)
    signature: str = Field(pattern=B64, max_length=200)


class NoteIn(BaseModel):
    content: str = Field(min_length=1, max_length=10000)
    sensitivity: Literal["private", "sensitive"] = "private"


class CorrectionIn(BaseModel):
    # Omitted, the correction inherits the record's effective sensitivity; it can never lower it (ADR-0007 §5).
    content: str = Field(min_length=1, max_length=10000)
    sensitivity: Literal["private", "sensitive"] | None = None


class ClaimIn(BaseModel):
    # extra="forbid": a client-supplied `status` is rejected, not silently ignored.
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=2000)
    source_ids: list[str] = Field(min_length=1, max_length=8)
    # No `origin` field: provenance is assigned by the server, never by the browser.


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: Literal[True]
    note: str | None = Field(default=None, max_length=500)
    # Required compare-and-set: the decision applies only if the claim is still in the state
    # the human was looking at; otherwise 409, so two conflicting decisions never both succeed.
    expected_status: Literal[STATUSES]


class SupersedeIn(DecisionIn):
    text: str = Field(min_length=1, max_length=2000)
    source_ids: list[str] = Field(min_length=1, max_length=8)


class ReviewedEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=200)
    evidence_sha256: str | None = Field(min_length=64, max_length=64)


class RevalidateIn(DecisionIn):
    # The exact evidence the person was shown and reviewed, link by link (ADR-0006, D-A). The vault refuses the
    # revalidation unless it equals the claim's surviving links, so a confirmation never covers unseen evidence.
    evidence: list[ReviewedEvidence] = Field(min_length=1, max_length=8)


class RestoreIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm_trusted_restore: Literal[True]
    backup: dict


def _well_formed(value: str) -> str:
    # Text with an unpaired UTF-16 surrogate (for example half of a clipped emoji) is refused as a validation error,
    # never left to fail later as a server error, and the message never contains the text (ADR-0008, F-2).
    if not context.well_formed(value):
        raise ValueError("Text must be valid Unicode (no unpaired surrogate).")
    return value


Text = Annotated[str, AfterValidator(_well_formed)]


class HistoryMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: Text = Field(min_length=1, max_length=context.CONVERSATION.max_message_chars)
    # A reply names the cloud provider that wrote it; the person's own messages name none (checked by the compiler).
    provider: Literal["kimi", "openai", "anthropic", "openrouter", "ollama", "claude-subscription", "chatgpt-subscription", "grok-subscription"] | None = None


class FileIn(BaseModel):
    """A file as it arrives from the picker. Read into text on this computer; nothing is stored or sent."""
    model_config = ConfigDict(extra="forbid")
    name: Text = Field(min_length=1, max_length=1000)
    data: str = Field(min_length=1, max_length=(attachments.MAX_FILE_BYTES + 2) // 3 * 4)     # base64


class PagePicture(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(ge=1, le=attachments.MAX_PAGES)
    data: str = Field(min_length=8, max_length=attachments.MAX_PAGE_BYTES * 4 // 3 + 4)

    @field_validator("data")
    @classmethod
    def jpeg(cls, value: str) -> str:
        if attachments.picture(value) is None:
            raise ValueError("A page picture is not a readable JPEG.")
        return value


class AttachedFile(BaseModel):
    # The extracted text of an attached file (ADR-0025). Like earlier messages, the open tab holds it and sends it
    # with each request; the server shows it in the preview, binds it into the token and saves it with its turn.
    model_config = ConfigDict(extra="forbid")
    name: Text = Field(min_length=1, max_length=attachments.MAX_NAME)
    kind: Literal[attachments.KINDS]
    text: Text = Field(min_length=1, max_length=attachments.MAX_FILE_CHARS)
    note: Text = Field(default="", max_length=attachments.MAX_NOTE)
    number: int | None = Field(default=None, ge=1, le=store.MAX_POSITION)      # its [F<number>] for the life of the conversation
    pages: list[PagePicture] = Field(default=[], max_length=attachments.MAX_PAGES)
    earlier: bool = False           # attached to an earlier message of this conversation


def _bounded_files(files: list[AttachedFile]) -> list[AttachedFile]:
    if sum(len(f.text) for f in files) > attachments.MAX_REQUEST_CHARS:
        raise ValueError("The attached files hold too much text for one request. Remove one of them.")
    if sum(len(f.pages) for f in files) > attachments.MAX_REQUEST_PAGES:
        raise ValueError("The attached files hold too many pages for one request. Remove one of them.")
    if any(len({p.page for p in f.pages}) != len(f.pages) for f in files):
        raise ValueError("A file lists the same page twice.")
    if all(f.number is None for f in files):
        for n, f in enumerate(files, 1):
            f.number = n
    if len({f.number for f in files} - {None}) != len(files):
        raise ValueError("Every attached file needs its own number.")
    return files


class ConversationIn(BaseModel):
    # The active conversation's earlier cloud exchanges (ADR-0008, PROPOSED). The browser tab holds them; the
    # server stores nothing, renders them only as the preview shows, and binds every one into the token.
    model_config = ConfigDict(extra="forbid")
    history: list[HistoryMessage] = Field(default_factory=list, max_length=context.CONVERSATION.max_request_messages)


# Characters in one new message (ADR-0004 A1). Published by /api/status so the browser validates against the same
# bound and never truncates: an over-long message is refused with its text kept (VELA WP-01). It equals the bound on
# an earlier message, so a message that was accepted can always be sent back as conversation history.
MAX_QUESTION_CHARS = context.POLICY.max_question_chars
assert MAX_QUESTION_CHARS == context.CONVERSATION.max_message_chars


class PreferencesIn(BaseModel):
    # VELA appearance only (founder decision 2026-12-04). A non-personal interface preference kept beside the vault,
    # because the interface may not use browser storage (ADR-0008 §6). Nothing else may be stored this way.
    model_config = ConfigDict(extra="forbid")
    theme: Literal["system", "light", "dark"]


def _preferences_path(vault_path: str) -> Path:
    return Path(vault_path).expanduser().resolve().with_name("ui-preferences.json")


def read_preferences(vault_path: str) -> dict:
    try:
        theme = json.loads(_preferences_path(vault_path).read_text("utf-8")).get("theme")
    except (OSError, ValueError, AttributeError):
        theme = None
    return {"theme": theme if theme in ("system", "light", "dark") else "system"}


ConversationId = Annotated[str, Field(pattern=r"^[A-Za-z0-9-]{1,64}$")]


class CompileIn(BaseModel):
    # extra="forbid": a client cannot smuggle context, roles, authority or messages into a request.
    model_config = ConfigDict(extra="forbid")
    question: Text = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    provider: Literal["local", "kimi", "openai", "anthropic", "openrouter", "ollama", "claude-subscription", "chatgpt-subscription", "grok-subscription"] = "local"
    model: str | None = Field(default=None, min_length=1, max_length=200)
    options: dict = Field(default_factory=dict)
    visuals: bool = False
    stream: bool = False
    # ADR-0031: let separate searchers look things up for this message. ADR-0025: the files this conversation carries.
    web: bool = False
    # The saved exchange a regeneration takes the place of. It must still be saved, and its files keep its restriction.
    replaces: ConversationId | None = None
    files: Annotated[list[AttachedFile], AfterValidator(_bounded_files)] = Field(default_factory=list, max_length=attachments.MAX_FILES)
    # Pinned evidence: high-priority candidates that still pass every compiler policy.
    source_ids: list[Text] = Field(default_factory=list, max_length=8)
    # Present only for a conversation turn (ADR-0008). Absent, the request is ADR-0004's single question, unchanged.
    conversation: ConversationIn | None = None
    # ADR-0015: a conversation turn may quote earlier saved conversations. `conversation_id` names the one being
    # written, so its own turns (already sent as history) are not quoted twice; `recall: false` sends none.
    conversation_id: ConversationId | None = None
    recall: bool = True


class AskIn(CompileIn):
    approve_cloud_disclosure: bool = False
    # The token of the previewed bundle. Required for cloud; checked when given for local.
    context_token: str | None = Field(default=None, max_length=128)
    # Saving (ADR-0014): where a completed turn is kept (`conversation_id` above and these). Storage metadata only:
    # never sent to a provider. Absent, nothing is saved.
    turn_id: ConversationId | None = None


class ConversationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Text | None = Field(default=None, min_length=1, max_length=store.MAX_TITLE)
    archived: bool | None = None


def create_app(db_path: str | None = None, *, secret: str | None = None, phones: phone.Phones | None = None) -> FastAPI:
    """`secret` is the launcher's token for this run (ADR-0019). Without one the app makes its own, so it is never open:
    nobody can use it except code that holds this object. Without `db_path` the vault's place and permissions are
    checked before it is opened. Without `phones` no phone can connect (ADR-0032)."""
    if local.active():      # before the vault opens or a route exists
        local.activate({name: config["api_key"] for name, config in providers.PROVIDERS.items()},
                       providers.RUNTIME_CREDENTIALS)
    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        providers.remove_leftovers()
        yield
        await running.close()       # SIGTERM ends the process right after this: no program or private file may stay behind
    app = FastAPI(title="Sovereign OS — Prototype", docs_url=None, redoc_url=None, lifespan=lifespan)
    guard = app.state.access = access.Access(secret, phones=phones, local_only=local.active())
    running = app.state.replies = replies.Replies()
    vault = Vault(db_path or str(private_files.prepare_vault()))
    usage.configure(vault.path)
    app.state.vault = vault
    recall_index = app.state.recall_index = embedding.RecallIndex(vault)
    recall_index.start()

    @app.exception_handler(store.VaultTextUnreadable)
    async def unreadable_vault_text(request: Request, exc: store.VaultTextUnreadable):
        # The storage decoder refuses before an error can quote stored text (Issue #15).
        # This does not repair the vault or make an affected Forget succeed.
        return JSONResponse({"detail": store.UNREADABLE_TEXT}, status_code=409)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        # Say where and why a request is invalid, never what it contained: submitted values can be personal text or
        # model output, and the default handler echoes them (`input`, `ctx`) (ADR-0008, F-2).
        return JSONResponse({"detail": [{"type": e.get("type"), "loc": list(e.get("loc", ())), "msg": e.get("msg")}
                                        for e in exc.errors()]}, status_code=422)

    def refusal(scope, headers):
        return access.refusal(guard, scope, get_route_path(scope), headers, store.MAX_BACKUP_BYTES + 4096)
    app.add_middleware(SocketGuard, refused=refusal)

    @app.middleware("http")
    async def guarded(request: Request, call_next):
        # The one place a request is let in: address, Host, Origin, token, type and size (ADR-0019). Refusals carry the
        # same response headers as everything else.
        refused = refusal(request.scope, request.headers)
        if refused:
            response = JSONResponse({"detail": refused[1]}, status_code=refused[0])
            if refused[0] == 401:
                response.headers["WWW-Authenticate"] = "Bearer"
                if nonce := access.nonce_in(request.headers):       # lets the owner's readiness check know who refused
                    response.headers[access.PROOF_HEADER] = access.server_proof(guard.secret, nonce)
        else:
            own = []                     # a list, because a worker thread gets a copy of this context
            marker = store.OWN_REMOVALS.set(own)
            try:
                response = await call_next(request)
            finally:
                store.OWN_REMOVALS.reset(marker)
            if own and response.status_code < 400:
                response.headers["X-Sovereign-Changes"] = ",".join(map(str, own))
        path = get_route_path(request.scope)
        record = guard.phones.current() if guard.phones is not None else None
        # No picture is loaded from anywhere but this folder of icons: browsers apply this policy to a page's icon too.
        # A request that was let in has one of Sovereign's exact addresses as its Host, so it can be named here.
        host = request.headers.get("host", "")
        pictures = "'none'" if refused else f"http{'s' if record and host == record['host'] else ''}://{host}/assets/icons/"
        response.headers["Content-Security-Policy"] = ("default-src 'self'; script-src 'self'; connect-src 'self'; "
            f"img-src {pictures}; font-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        if path=="/artifact-sandbox" and not refused:
            response.headers["Content-Security-Policy"]=("default-src 'none'; connect-src 'none'; worker-src blob:; "
                "script-src 'nonce-"+request.state.artifact_nonce+"' 'unsafe-eval'; frame-ancestors 'self'; "
                "form-action 'none'; base-uri 'none'; sandbox allow-scripts")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"      # another site gets no handle on this window
        if access.in_api(path):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.mount("/assets", StaticFiles(directory=str(files("sovereign").joinpath("static"))), name="assets")

    @app.get("/", response_class=HTMLResponse)
    def home():
        return (files("sovereign").joinpath("static/index.html")).read_text(encoding="utf-8")

    @app.get("/ui.css")
    def css():
        from fastapi.responses import Response
        return Response((files("sovereign").joinpath("static/style.css")).read_text(encoding="utf-8"), media_type="text/css")

    @app.get("/ui.js")
    def js():
        from fastapi.responses import Response
        return Response((files("sovereign").joinpath("static/app.js")).read_text(encoding="utf-8"), media_type="application/javascript")

    @app.get("/artifact-sandbox", response_class=HTMLResponse)
    def artifact_sandbox(request: Request):
        nonce=secrets.token_urlsafe(24)
        request.state.artifact_nonce=nonce
        trusted=files("sovereign").joinpath("static/artifact-host.js").read_text(encoding="utf-8")
        return '<!doctype html><meta charset="utf-8"><script nonce="'+nonce+'">'+trusted+'</script>'

    @app.get("/playground", response_class=HTMLResponse)
    def playground():
        return files("sovereign").joinpath("static/playground.html").read_text(encoding="utf-8")

    @app.post(access.SESSION_PATH)
    async def open_session(body: SessionIn):
        # The only route that needs no token: it trades a one-time code for one. `async`, so a code is used once.
        token = guard.exchange(body.code)
        if token is None:
            raise HTTPException(401, "This link was already used or has expired.")
        return access.session_answer(guard.secret, body.code, token)

    def phone_record() -> dict:
        record = guard.phones.current() if guard.phones is not None else None
        if record is None:                      # turned off since the request was let in
            raise HTTPException(403, access.NOT_HERE)
        return record

    @app.post(phone.CHALLENGE_PATH)
    async def phone_challenge():
        # Reached only on the phone address, by the one Tailscale account (access.refusal). Ids are not secret.
        return {"challenge": access.one_time_code(guard.secret, guard._clock(), "unlock-phone"),
                "credentials": [d["credential"] for d in phone_record()["devices"]]}

    @app.post(phone.PAIR_PATH)
    async def pair_phone(body: PairIn):
        if not guard.genuine(body.code, "pair-phone", phone.PAIR_SECONDS):
            raise HTTPException(401, "This QR code was already used or has expired. Make a new one on your computer.")
        host = phone_record()["host"]
        try:
            made = phone.new_passkey(host, body.code, phone.decode(body.client_data), phone.decode(body.authenticator_data))
            device = guard.phones.add(host, body.name, *made)
        except phone.NotVerified:
            raise HTTPException(401, "This phone could not be paired.") from None
        guard.use(body.code)
        return access.session_answer(guard.secret, body.code, guard.open(device["id"]))

    @app.post(phone.UNLOCK_PATH)
    async def unlock_phone(body: UnlockIn):
        record = phone_record()
        try:
            device = next((d for d in record["devices"] if d["credential"] == body.credential), None)
            if device is None or not guard.genuine(body.code, "unlock-phone"):
                raise phone.NotVerified
            phone.check_unlock(record["host"], device, body.code, phone.decode(body.client_data),
                               phone.decode(body.authenticator_data), phone.decode(body.signature))
        except phone.NotVerified:
            raise HTTPException(401, "This phone was not recognised. If it was removed, pair it again.") from None
        guard.use(body.code)
        token = guard.open(device["id"])
        return {"token": token, "proof_key": access.proof_key(guard.secret, token)}

    @app.get(access.PROOF_PATH)
    async def prove(request: Request):
        # Asked before each request of the page, so nothing personal goes to another program that took the port.
        nonce = access.nonce_in(request.headers)
        if nonce is None:
            raise HTTPException(422, "A nonce is required.")
        token = request.headers["authorization"].partition(" ")[2]
        return {"proof": access.server_proof(access.proof_key(guard.secret, token), nonce)}

    @app.get("/api/ui/schema")
    def ui_schema():
        from .visuals import SCHEMA
        return SCHEMA

    @app.post("/api/models/{provider}/refresh")
    async def refresh_models(provider: str):
        try: return await providers.discover(provider)
        except ValueError as exc: raise HTTPException(422,str(exc))

    @app.get("/api/status")
    def status():
        providers.refresh_local()       # asks Ollama on this computer only, and only when that route is on
        # `conversation`: the bounds a client must respect when it sends earlier turns (ADR-0008); nothing is stored.
        return {"mode": "prototype", "local": True, "local_only": local.describe(), "build_id": os.getenv("SOVEREIGN_BUILD_ID", "unidentified"),
                "application_identity": context.identity.describe(),
                "providers": providers.available(),
                "conversation": {"policy_version": context.CONVERSATION.version,
                                 "max_message_chars": context.CONVERSATION.max_message_chars,
                                 "max_question_chars": MAX_QUESTION_CHARS,
                                 "retrieval_question_chars": context.POLICY.retrieval_question_chars,
                                 "max_request_messages": context.CONVERSATION.max_request_messages},
                "files": {"max_file_bytes": attachments.MAX_FILE_BYTES, "max_files": attachments.MAX_FILES,
                          "max_request_chars": attachments.MAX_REQUEST_CHARS, "max_request_pages": attachments.MAX_REQUEST_PAGES},
                "preferences": read_preferences(vault.path),
                "warning": "Synthetic/non-sensitive data only. No at-rest vault encryption."}

    @app.get("/api/usage")
    def usage_board():
        # Read-only and local: counts from saved turns plus what a vendor's own runtime last reported. No request is made.
        now = datetime.now(timezone.utc)
        since = (now - max(usage.WINDOWS.values())).isoformat(timespec="seconds")
        return usage.board(vault.usage_rows(since), providers.available(), now)

    @app.put("/api/preferences")
    def save_preferences(body: PreferencesIn):
        private_files.write_private(_preferences_path(vault.path), json.dumps({"theme": body.theme}))
        return read_preferences(vault.path)

    @app.get("/api/builder")
    def builder_ledger():
        # Read-only (founder decision 2026-12-04): no Builder action exists in this application.
        return builder_view.read(vault.path)

    @app.get("/api/health")
    def health():
        # A tiny local read verifies the configured disposable database is accessible.
        vault.search("", 1)
        return {"status": "ok", "local_only": local.active(), "build_id": os.getenv("SOVEREIGN_BUILD_ID", "unidentified"),
                "security_gate": "NOT PASSED"}

    @app.get("/api/memories")
    def list_memories(q: str = ""):
        return {"records": vault.search(q, 60)}

    @app.post("/api/memories", status_code=201)
    def add_memory(note: NoteIn):
        try:
            return vault.add(note.content, note.sensitivity)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

    # `:path` because ADR-0002 accepted record ids of any text, including "/"; such a legacy record
    # must still be previewable, correctable and above all forgettable.
    # Each also takes the id in the query: a browser rewrites a path segment of `.` or `..`, which an imported record
    # can have as its id, so through the path alone such a record could never be corrected or forgotten (Issue #23).
    @app.post("/api/memories/correct")
    def correct_by_id(note: CorrectionIn, id: str = Query()):
        return correct(id, note)

    @app.get("/api/memories/forget-preview")
    def forget_preview_by_id(id: str = Query(), everything: bool = False):
        return forget_preview(id, everything)

    @app.delete("/api/memories")
    def remove_by_id(id: str = Query(), expected_impact: str | None = None, everything: bool = False):
        return remove(id, expected_impact, everything)

    @app.post("/api/memories/{record_id:path}/correct")
    def correct(record_id: str, note: CorrectionIn):
        try:
            return vault.add(note.content, note.sensitivity, supersedes_id=record_id)
        except KeyError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

    @app.get("/api/memories/{record_id:path}/forget-preview")
    def forget_preview(record_id: str, everything: bool = False):
        # Server-authoritative: exactly what DELETE would remove now (same plan, same code path). `everything` also
        # removes the exchanges that rest on a removed one but do not repeat what is forgotten (ADR-0015).
        plan = vault.forget_preview(record_id, everything)
        if plan is None:
            raise HTTPException(status_code=404, detail="Record not found")
        return plan

    @app.delete("/api/memories/{record_id:path}")
    def remove(record_id: str, expected_impact: str | None = None, everything: bool = False):
        # Forget: the record, its earlier revisions and every claim derived from them. With the
        # preview's token the request fails (409) if the effect changed since it was confirmed.
        try:
            result = vault.delete(record_id, expected_impact, everything)
        except ForgetImpactChanged as e:
            raise HTTPException(status_code=409, detail=str(e))
        if result is None:
            raise HTTPException(status_code=404, detail="Record not found")
        end_fallen()
        return {"removed": True, **result,
                "note": "Forgotten from active SQLite rows with dependent claims; backups/forensic copies not covered."}

    def standing(reply: replies.Reply) -> bool:
        # Its own save can be what changed the conversation: a reply that is in the vault by now was not taken out.
        return vault.reply_stands(**reply.fence) or bool(reply.about.get("turn_id")) and vault.has_turn(reply.about["turn_id"])

    def end_fallen() -> None:
        """After something was removed, and before the person is told so: end every reply written from it. What it was
        sent cannot be taken back, but no further call is made with it and no more of its text is shown."""
        fallen = [turn_id for turn_id, reply in list(running.running.items()) if not standing(reply)]
        whole = [one for one in list(running.whole) if not vault.reply_stands(**one.fence)]
        if fallen:
            anyio.from_thread.run(running.end, fallen)
        if whole:
            running.end_whole(whole)

    def claim_errors(action):
        try:
            return action()
        except KeyError as e:
            raise HTTPException(status_code=404, detail=str(e.args[0]))
        except TransitionError as e:
            raise HTTPException(status_code=409, detail=str(e))
        except sqlite3.IntegrityError as e:
            raise HTTPException(status_code=409, detail=f"Rejected by vault integrity rules: {e}")
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

    # SB-2a (ADR-0005 §8.1): provenance computed on read for local navigation. Read-only; never feeds the
    # Context Compiler. Items are addressed by kind and id, since a record and a claim may share an id. A
    # forgotten, unknown or ineligible item is the same 404, so the endpoint reveals no tombstone.
    # The page names the item in the query: a browser rewrites a path that ends in `.` or `..`, which are possible ids
    # of imported records, so the path form could not reach them (Issue #23).
    @app.get("/api/provenance/{kind}")
    def provenance_by_id(kind: Literal[provenance.KINDS], id: str = Query(),
                         hops: int = Query(default=1, ge=1, le=provenance.MAX_HOPS)):
        return provenance_of(kind, id, hops)

    @app.get("/api/provenance/{kind}/{item_id:path}")
    def provenance_of(kind: Literal[provenance.KINDS], item_id: str,
                      hops: int = Query(default=1, ge=1, le=provenance.MAX_HOPS)):
        try:
            graph = provenance.neighborhood(vault, kind, item_id, hops)
        except provenance.ProvenanceTooLarge as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        if graph is None:
            raise HTTPException(status_code=404, detail="Item not found")
        return graph

    @app.get("/api/claims")
    def list_claims(status: Literal[STATUSES] | None = None, cursor: str | None = None,
                    limit: int = Query(default=100, ge=1, le=store.MAX_PAGE)):
        # Newest first; follow `next_cursor` until it is null to reach every claim.
        try:
            return vault.claims_page(status, limit, cursor)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

    @app.post("/api/claims", status_code=201)
    def add_claim(claim: ClaimIn):
        return claim_errors(lambda: vault.add_claim(claim.text, claim.source_ids, "human"))

    # Status changes are explicit local human actions; no model code path calls these.
    # `:path`: a trusted restore accepts any 1-200 character claim id, so every listed claim stays actionable.
    @app.post("/api/claims/{claim_id:path}/approve")
    def approve_claim(claim_id: str, body: DecisionIn):
        return claim_errors(lambda: vault.transition_claim(claim_id, "approved", body.note, body.expected_status))

    @app.post("/api/claims/{claim_id:path}/reject")
    def reject_claim(claim_id: str, body: DecisionIn):
        return claim_errors(lambda: vault.transition_claim(claim_id, "rejected", body.note, body.expected_status))

    @app.post("/api/claims/{claim_id:path}/contest")
    def contest_claim(claim_id: str, body: DecisionIn):
        return claim_errors(lambda: vault.transition_claim(claim_id, "contested", body.note, body.expected_status))

    @app.post("/api/claims/{claim_id:path}/supersede")
    def supersede_claim(claim_id: str, body: SupersedeIn):
        return claim_errors(lambda: vault.supersede_claim(claim_id, body.text, body.source_ids, body.note, body.expected_status))

    @app.post("/api/claims/{claim_id:path}/revalidate")
    def revalidate_claim(claim_id: str, body: RevalidateIn):
        reviewed = [item.model_dump() for item in body.evidence]
        return claim_errors(lambda: vault.revalidate_claim(claim_id, reviewed, body.note, body.expected_status))

    @app.get("/api/claims/{claim_id:path}/forget-preview")
    def claim_forget_preview(claim_id: str, everything: bool = False):
        # What deleting the claim would remove from saved conversations now (same plan, same code path as DELETE).
        plan = vault.claim_forget_preview(claim_id, everything)
        if plan is None:
            raise HTTPException(status_code=404, detail="Claim not found")
        return plan

    @app.delete("/api/claims/{claim_id:path}")
    def remove_claim(claim_id: str, expected_impact: str | None = None, everything: bool = False):
        try:
            removed = vault.delete_claim(claim_id, expected_impact, everything)
        except ForgetImpactChanged as e:
            raise HTTPException(status_code=409, detail=str(e))
        if not removed:
            raise HTTPException(status_code=404, detail="Claim not found")
        end_fallen()
        return {"removed": True}

    @app.get("/api/export")
    def export(conversations: bool = True):
        # `conversations=false`: a format 3 backup of everything else, for a vault over the limit or older software.
        from fastapi.responses import Response
        try:
            # UTF-8, not \u escapes: those triple the size of non-Latin text against the shared limit.
            body = json.dumps(vault.export(conversations), indent=2, ensure_ascii=False).encode("utf-8")
        except store.VaultStateInvalid as exc:
            # Never hand out a backup that a restore would reject or silently shorten (ADR-0006).
            raise HTTPException(status_code=409, detail=str(exc))
        if len(body) > store.MAX_BACKUP_BYTES:
            # Never hand out a backup that import/restore would refuse.
            raise HTTPException(status_code=413, detail="Vault exceeds the V0 single-file backup limit; nothing was exported."
                                + (" Everything except saved conversations can still be exported: /api/export?conversations=false, "
                                   "or encrypted_backup.sh backup --without-conversations."
                                   if conversations else ""))
        return Response(body, media_type="application/json",
            headers={"Content-Disposition": "attachment; filename=sovereign-export.json", "Cache-Control": "no-store"})

    @app.post("/api/import")
    def import_data(payload: dict):
        # Untrusted: evidence and *proposed* claims only; never authority, never local deletions.
        try:
            return vault.import_untrusted(payload)
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=422, detail=f"Import rejected by vault integrity rules: {exc}")

    @app.post("/api/restore")
    def restore_backup(body: RestoreIn):
        # Trusted restore of the user's own Sovereign backup: preserves authority, applies tombstones.
        try:
            report = vault.restore_trusted(body.backup)
            anyio.from_thread.run_sync(running.restored)
            end_fallen()
            return report
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=422, detail=f"Backup rejected by vault integrity rules: {exc}")

    def compiled(body: CompileIn, previewed: bool = False):
        history = None if body.conversation is None else [m.model_dump() for m in body.conversation.history]
        try:
            profile = providers.resolve_profile(body.provider, body.model, body.stream, body.options, body.visuals, research=body.web)
            # Compiling only reads the vault. Vectors still missing for saved exchanges are made just before it.
            index = recall_index if history is not None and body.recall and recall_index.ready() else None
            bundle = context.compile_context(vault, body.question, body.provider, body.source_ids, conversation=history,
                                             recall=body.recall, conversation_id=body.conversation_id, recall_index=index,
                                             files=[f.model_dump() for f in body.files] or None, replaces=body.replaces)
            wire = providers.payload(profile, [dict(m) for m in bundle.messages]) if profile else None
            return context.bind_provider(bundle, profile, wire)
        except context.PinnedSourceForgotten as exc:
            # After a preview, a pin forgotten since then means the approved plan no longer holds.
            raise HTTPException(409 if previewed else 422, context.CHANGED if previewed else str(exc))
        except UnicodeError:
            # A codec error message quotes the offending text; never echo it (F-2). Validation refuses it earlier.
            raise HTTPException(422, "Text must be valid Unicode (no unpaired surrogate).") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    @app.post("/api/context/compile")
    def compile_context(body: CompileIn):
        # Read-only preview of exactly what a request would use and, for cloud, transmit (ADR-0004).
        return compiled(body).describe()

    @app.post("/api/files/read")
    def read_file(body: FileIn):
        # Extract a file's text for the open tab. Nothing is stored, and no model or network is involved.
        try:
            return attachments.extract(body.name, base64.b64decode(body.data, validate=True))
        except binascii.Error:
            raise HTTPException(422, "The file did not arrive intact. Attach it again.") from None
        except attachments.FileError as exc:
            raise HTTPException(422, str(exc)) from None

    def save_turn(question: AskIn, bundle, *, kind, reply, provider, model, reported_model, usage, revision, web=None,
                  wanted=lambda: True) -> dict:
        """Record a completed turn from the bundle the server compiled (ADR-0014). Never raises into the reply."""
        if not (question.conversation_id and question.turn_id):
            return {"stored": False, "reason": "not_requested"}
        items = [{"id": i.candidate.id, "type": i.candidate.type, "role": i.role, "label": i.label,
                  "pinned": i.candidate.pinned} for i in bundle.included]
        try:
            saved = vault.record_turn(question.conversation_id, question.turn_id, kind=kind, message=question.question,
                                     reply=reply[:store.MAX_REPLY], provider=provider, model=model,
                                     reported_model=reported_model if isinstance(reported_model, str) else None,
                                     usage=usage if isinstance(usage, dict) else None, items=items,
                                     replaces=question.replaces,
                                     revision=revision, wanted=wanted,
                                     recalled=(bundle.recall or {}).get("included") if kind == "cloud" else None,
                                     rests_on=bundle.rests_on,
                                     files=[f.model_dump() for f in question.files if not f.earlier],
                                     web=web if isinstance(web, dict) else None)
        except (sqlite3.Error, ValueError, TypeError):
            return {"stored": False, "reason": "storage_error"}
        with contextlib.suppress(Exception):    # it is saved: a vector can be made later, and must not fail the reply
            recall_index.start()
        return saved

    @app.get("/api/conversations")
    def conversations():
        return {"conversations": vault.list_conversations()}

    @app.get("/api/conversations/{conversation_id}")
    def conversation(conversation_id: ConversationId):
        found = vault.get_conversation(conversation_id)
        if found is None:
            raise HTTPException(404, "Conversation not found.")
        return found

    @app.patch("/api/conversations/{conversation_id}")
    def update_conversation(conversation_id: ConversationId, body: ConversationPatch):
        changes = {}
        if "title" in body.model_fields_set:
            changes["title"] = body.title
        if body.archived is not None:
            changes["archived"] = body.archived
        if not vault.set_conversation(conversation_id, **changes):
            raise HTTPException(404, "Conversation not found.")
        return vault.get_conversation(conversation_id)

    @app.delete("/api/conversations/{conversation_id}")
    def delete_conversation(conversation_id: ConversationId):
        # First, so a reply being written cannot save itself after this and bring the conversation back.
        anyio.from_thread.run_sync(running.stop_conversation, conversation_id)
        try:
            deleted = vault.delete_conversation(conversation_id)
        except BaseException:
            anyio.from_thread.run_sync(running.kept, conversation_id)
            raise
        if not deleted:
            raise HTTPException(404, "Conversation not found.")
        end_fallen()
        return {"deleted": True}

    @app.delete("/api/conversations/{conversation_id}/turns/{turn_id}")
    def delete_turn(conversation_id: ConversationId, turn_id: ConversationId):
        anyio.from_thread.run_sync(running.drop, turn_id)
        anyio.from_thread.run_sync(running.stop_replacing, turn_id)
        gone = vault.take_out_turn(conversation_id, turn_id)
        if gone is None:
            raise HTTPException(404, "Message not found.")
        end_fallen()
        return {"deleted": True, **gone}

    @app.get(access.CHANGES_PATH)
    def changes():
        """A number that grows with every removal. An open page asks for it, so that what was forgotten on
        another device or in another browser leaves this one's screen too. It says nothing about what changed."""
        return {"changes": vault.changes()}

    @app.get("/api/replies")
    async def running_replies():
        """Replies being written now, for a page that was closed or locked meanwhile. One that rests on something
        forgotten since is not named: it will not be saved either."""
        return {"replies": [r.about for r in list(running.running.values()) if not r.about.get("unsaved") and await asyncio.to_thread(standing, r)]}

    @app.get("/api/replies/{turn_id}")
    async def follow_reply(turn_id: ConversationId):
        reply = running.running.get(turn_id)
        if reply is None or reply.about.get("unsaved") or not await asyncio.to_thread(standing, reply):
            raise HTTPException(404, "This reply is not being written.")

        def opening(line: str) -> str:
            event = json.loads(line)
            if "context" in event:
                event["context"] = vault.without_forgotten(event["context"])
            return json.dumps(event) + "\n"
        return StreamingResponse(reply.read(opening), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    @app.delete("/api/replies/{turn_id}")
    async def stop_reply(turn_id: ConversationId):
        return {"stopped": running.stop(turn_id)}

    @app.post("/api/ask")
    def ask(question: AskIn):
        # Every model-bound byte comes from a bundle compiled now by the same
        # code as the preview; nothing here reads the vault for a provider or writes to it.
        # Read before anything is compiled: a Forget that clears this conversation after this point refuses the save.
        revision = vault.conversation_revision(question.conversation_id) if question.conversation_id else None
        bundle = compiled(question, previewed=question.context_token is not None)
        evidence = [{"id": i.candidate.id, "content": i.candidate.content, "created_at": i.candidate.created_at}
                    for i in bundle.included if i.role == "evidence"]
        if bundle.boundary == "local":
            if question.context_token is not None and question.context_token != bundle.context_token:
                raise HTTPException(409, context.CHANGED)
            answer = ("Local evidence only — no model was called. These are the approved memories and source records "
                      "the Context Compiler selected for this question; no conclusions were inferred."
                      if bundle.included else
                      "No approved memory or source record in your vault matched this question. Rephrase it, or "
                      "select records in your library to pin them.")
            saved = save_turn(question, bundle, kind="local", reply=answer, provider="local", model=None,
                              reported_model=None, usage=None, revision=revision)
            return {"answer": answer, "provider": "local", "sources": evidence, "cloud_disclosure": False,
                    "context": bundle.describe(), "receipt": bundle.receipt(transmitted=False).describe(), "saved": saved}

        # Crucially, cloud approval is checked by the server, not only the UI, and it approves one exact plan.
        if not question.approve_cloud_disclosure:
            raise HTTPException(403, "Cloud transmission requires an explicit approval for this request.")
        if bundle.blocked:
            raise HTTPException(403, bundle.blocked["detail"])
        ready = {p["id"]: p["ready"] for p in providers.available()}
        if not ready.get(question.provider):
            raise HTTPException(503, "Provider not configured. Set the appropriate API key and model in environment.")
        if not question.context_token:
            raise HTTPException(428, "Preview the context first (POST /api/context/compile) and approve its exact "
                                     "plan: context_token is required for cloud requests.")
        if question.context_token != bundle.context_token:
            raise HTTPException(409, context.CHANGED)   # no provider call: the plan the human approved no longer holds
        if question.turn_id and vault.has_turn(question.turn_id):
            raise HTTPException(429, "This message is already answered and saved. Open the conversation again to see it.")
        disclosed = {"provider": question.provider, "model": bundle.provider_profile["model"], "question_included": True,
                     "items": [{"id": i.candidate.id, "type": i.candidate.type, "role": i.role} for i in bundle.included]}
        if bundle.conversation is not None:
            disclosed["earlier_messages"] = bundle.conversation["sent_messages"]
        if bundle.recall and bundle.recall["included"]:
            disclosed["earlier_conversations"] = [{"turn_id": r["turn_id"], "conversation_id": r["conversation_id"]}
                                                  for r in bundle.recall["included"]]
        if bundle.files:
            disclosed["files"] = [{k: f[k] for k in ("label", "name", "chars", "sent_chars", "held_pages", "pages")} for f in bundle.files["files"]]
        if question.web:
            disclosed["web_search"] = True          # searchers may run; tasks and queries come back with the reply
        common = {"provider": question.provider, "model": bundle.provider_profile["model"], "sources": evidence,
                  "cloud_disclosure": True, "context": bundle.describe(),
                  "receipt": bundle.receipt(transmitted=True).describe(), "disclosed": disclosed}
        fence = {"conversation_id": question.conversation_id, "revision": revision, "rests_on": bundle.rests_on,
                 "items": [{"id": i.candidate.id, "type": i.candidate.type} for i in bundle.included],
                 "recalled": (bundle.recall or {}).get("included") or []}
        # Asked again before each later call of a researched reply: a Forget in between must end it (ADR-0031).
        again = {"standing": lambda: vault.reply_stands(**fence)} if bundle.provider_profile.get("research") else {}
        # A reply in one piece is known to `end_fallen` before the vault is asked, so nothing falls between the two.
        whole = None if question.stream else replies.Whole(fence)
        if whole:
            running.whole.add(whole)
            runner = providers.RUNNER.set(whole.run)
        try:
            if whole and not vault.reply_stands(**fence):
                raise providers.ProviderError("withdrawn")
            # The single reviewed dispatch receives exactly the approved messages and execution profile.
            result = providers.generate(question.provider, [dict(m) for m in bundle.messages],
                                        profile=bundle.provider_profile, stream=question.stream, **again)
            if whole and whole.ended:
                raise providers.ProviderError("withdrawn")
        except asyncio.CancelledError:
            exc = providers.ProviderError("withdrawn")
            raise HTTPException(502, {"code": exc.code, "message": str(exc)}) from None
        except providers.ProviderError as exc:
            if exc.code == "rate_limit":
                usage.limit_reached(question.provider)
            raise HTTPException(502, {"code": exc.code, "message": str(exc)}) from None
        except Exception:
            raise HTTPException(502, "The model request failed. Review provider configuration.") from None
        finally:
            if whole:
                providers.RUNNER.reset(runner)
                running.whole.discard(whole)
                whole.finished.set()
        if question.stream:
            async def events():
                # A start receipt means approved/attempted disclosure, not successful generation. Only done
                # may enter history. Stopping cancels this iterator and closes the upstream socket.
                try:
                    if not await asyncio.to_thread(vault.reply_stands, **fence):        # forgotten since it was compiled
                        yield json.dumps({**providers.ProviderError("withdrawn").event(), "disclosure_status": "not_sent"}) + "\n"
                        return
                    yield json.dumps({"type": "start", **common, "receipt": bundle.receipt(transmitted=False).describe(),
                                      "disclosure_status": "approved_not_confirmed"}) + "\n"
                    completed = None
                    reply = []
                    async for event in result:
                        if completed is not None:
                            raise providers.ProviderError("protocol")
                        if event["type"] == "done":
                            completed = {**event, "receipt": bundle.receipt(transmitted=True).describe(),
                                         "disclosure_status": "transmitted"}
                        else:
                            if event["type"] == "delta":
                                reply.append(event.get("text", ""))
                            yield json.dumps(event) + "\n"
                    if completed is None:
                        raise providers.ProviderError("incomplete")
                    # Saved only once the reply is complete; an interrupted or failed reply is never stored.
                    # In a thread, because the vault can be busy for a while and other requests must go on. Once begun it
                    # is waited for even if the reply is stopped now, so what the page is told is what was saved.
                    save = asyncio.ensure_future(asyncio.to_thread(
                        save_turn, question, bundle, kind="cloud", reply="".join(reply), provider=question.provider,
                        model=bundle.provider_profile["model"], reported_model=completed.get("reported_model"),
                        usage=completed.get("usage"), revision=revision, web=completed.get("web"),
                        wanted=lambda: not running.stopped(question.turn_id)))
                    while not save.done():
                        with contextlib.suppress(asyncio.CancelledError):
                            await asyncio.shield(save)
                    completed["saved"] = save.result()
                    if completed["saved"].get("reason") == "stopped":
                        raise asyncio.CancelledError
                    # Only publish completion after upstream iteration and resource cleanup succeeded.
                    yield json.dumps(completed) + "\n"
                except asyncio.CancelledError:
                    raise
                except providers.ProviderError as exc:
                    if exc.code == "rate_limit":
                        usage.limit_reached(question.provider)
                    yield json.dumps({**exc.event(), "disclosure_status": "unknown"}) + "\n"
                except Exception:
                    yield json.dumps({**providers.ProviderError("unavailable").event(), "disclosure_status": "unknown"}) + "\n"
                finally:
                    await result.aclose()
            lines = events()
            if question.conversation_id and question.turn_id:
                # It will be saved, so it no longer needs the page (ADR-0032). The page is its first reader.
                about = {"turn_id": question.turn_id, "conversation_id": question.conversation_id,
                         "message": question.question, "provider": question.provider,
                         "model": bundle.provider_profile["model"], "replaces": question.replaces, "web": question.web,
                         "files": [f.model_dump() for f in question.files if not f.earlier]}
                try:
                    lines = anyio.from_thread.run(running.start, question.turn_id, lines, about, fence).read()
                except replies.Refused as exc:
                    raise HTTPException(429, str(exc)) from None
            else:
                try:
                    lines = anyio.from_thread.run(running.once, lines, {"conversation_id": question.conversation_id}, fence)
                except replies.Refused as exc:
                    raise HTTPException(429, str(exc)) from None
            return StreamingResponse(lines, media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})
        # Legacy non-stream callers keep their JSON response. Test doubles may return a plain string.
        answer = result.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
        metadata = getattr(result, "metadata", {})
        saved = save_turn(question, bundle, kind="cloud", reply=answer, provider=question.provider,
                          model=bundle.provider_profile["model"], reported_model=metadata.get("reported_model"),
                          usage=metadata.get("usage"), revision=revision, web=metadata.get("web"))
        if not saved["stored"] and not vault.reply_stands(**fence):        # removed while it was being saved
            exc = providers.ProviderError("withdrawn")
            raise HTTPException(502, {"code": exc.code, "message": str(exc)})
        return {"answer": answer, **common, **{k: v for k, v in metadata.items() if k != "type"}, "saved": saved}

    return app
