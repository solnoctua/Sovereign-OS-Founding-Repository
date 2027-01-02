"""Replies that finish without the page that asked for them (ADR-0032, PROPOSED).

An approved, saveable streamed request runs as a task of the server. Pages only read it: when a phone locks or a tab
closes, the reply goes on and is saved. It ends early only when the person stops it, or the server stops.

Text is held in memory while a reply runs and is dropped when it ends; the vault is then the only place it is kept.
Used only from the server's event loop.
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict
import json

MAX_RUNNING = 8                         # one person; a page that loops cannot start unbounded paid work
REMEMBERED_STOPS = 256
END_WAIT = 5                            # seconds
STOPPED = {"type": "error", "code": "stopped", "message": "Stopped.", "disclosure_status": "unknown"}
DELETED = {**STOPPED, "code": "deleted", "message": "This conversation was deleted, so nothing was sent. Start a new one.",
           "disclosure_status": "not_sent"}


class Refused(Exception):
    pass


class Reply:
    def __init__(self, about: dict, fence: dict):
        self.about, self.fence = about, fence       # what a page needs to show it, and what the vault must still hold
        self.lines: list[str] = []
        self.ended = False
        self.task: asyncio.Task | None = None
        self._changed = asyncio.Event()

    def add(self, line: str) -> None:
        self.lines.append(line)
        self._wake()

    def _wake(self) -> None:
        self._changed.set()
        self._changed = asyncio.Event()

    def end(self) -> None:
        self.ended = True
        self._wake()

    async def read(self, opening=lambda line: line):
        """Every line from the first one, which passes through `opening` when it is sent. Leaving stops this reader only."""
        at = 0
        while True:
            while at < len(self.lines):
                at += 1
                yield opening(self.lines[0]) if at == 1 else self.lines[at - 1]
            if self.ended:
                return
            await self._changed.wait()


class Replies:
    def __init__(self):
        self.running: dict[str, Reply] = {}
        self._stops: OrderedDict[str, None] = OrderedDict()     # a stop can arrive before the reply it is for
        self._deleted: OrderedDict[str, None] = OrderedDict()   # and so can the deletion of its conversation

    async def start(self, turn_id: str, lines, about: dict, fence: dict) -> Reply:
        """Run `lines` (an async generator of NDJSON lines) to its end, whoever is reading."""
        if turn_id in self.running:
            raise Refused("This message is already being answered.")
        if len(self.running) >= MAX_RUNNING:
            raise Refused("Too many replies are being written. Wait for one to finish, or stop one.")
        reply = Reply(about, fence)
        if turn_id in self._stops or about["conversation_id"] in self._deleted:   # never started, so nothing is sent
            ending = DELETED if about["conversation_id"] in self._deleted else STOPPED
            await lines.aclose()
            reply.add(json.dumps(ending) + "\n")
            reply.end()
            return reply
        self.running[turn_id] = reply
        reply.task = asyncio.create_task(self._run(lines, reply))
        # Not a `finally` in the task: one that is cancelled before its first step never runs any of its code.
        reply.task.add_done_callback(lambda task: self._ended(turn_id, reply, task))
        return reply

    async def _run(self, lines, reply: Reply) -> None:
        try:
            async for line in lines:
                reply.add(line)
        finally:
            await lines.aclose()

    def _ended(self, turn_id: str, reply: Reply, task: asyncio.Task) -> None:
        if task.cancelled() or task.exception() is not None:    # reading the exception keeps it out of the log
            reply.add(json.dumps(STOPPED) + "\n")
        self.running.pop(turn_id, None)
        reply.end()

    def stopped(self, turn_id: str) -> bool:
        return turn_id in self._stops

    def stop_replacing(self, turn_id: str) -> None:
        """This saved exchange is being removed: end what is being written to take its place."""
        for running_id, reply in list(self.running.items()):
            if reply.about.get("replaces") == turn_id:
                self.stop(running_id)

    async def close(self) -> None:
        """The server is stopping: end every reply and wait until each has cleaned up after itself."""
        tasks = [reply.task for reply in self.running.values() if reply.task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def end(self, turn_ids: list[str]) -> None:
        """Stop these replies and wait until they have ended, so that none of them can make another call. A program that
        is slow to end does not hold the caller: it was told, and it is sent nothing more."""
        tasks = [self.running[t].task for t in turn_ids if t in self.running and self.running[t].task is not None]
        for turn_id in turn_ids:
            self.stop(turn_id)
        if tasks:
            await asyncio.wait(tasks, timeout=END_WAIT)

    def stop(self, turn_id: str) -> bool:
        """True when a running reply was told to stop. Otherwise a later start of the same turn is refused."""
        self._remember(self._stops, turn_id)
        reply = self.running.get(turn_id)
        if reply is None or reply.task is None:
            return False
        reply.task.cancel()
        return True

    def stop_conversation(self, conversation_id: str) -> None:
        """The conversation is being deleted: end what is being written for it, and what is only about to start."""
        self._remember(self._deleted, conversation_id)
        for turn_id, reply in list(self.running.items()):
            if reply.about["conversation_id"] == conversation_id:
                self.stop(turn_id)

    def kept(self, conversation_id: str) -> None:
        """The deletion failed, so the conversation is still there and must be usable."""
        self._deleted.pop(conversation_id, None)

    def restored(self) -> None:
        """A backup can bring a deleted conversation back under its own id, and it must be usable again."""
        self._deleted.clear()

    @staticmethod
    def _remember(marks: OrderedDict, key: str) -> None:
        marks[key] = None
        while len(marks) > REMEMBERED_STOPS:
            marks.popitem(last=False)
