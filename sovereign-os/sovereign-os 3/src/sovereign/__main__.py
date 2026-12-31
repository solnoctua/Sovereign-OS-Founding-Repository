"""Run Sovereign on this computer only, for its owner only (ADR-0019, PROPOSED).

    python -m sovereign          start, and open the interface with a one-time link
    python -m sovereign open     open it again (after a reload, or in another browser) without restarting
    python -m sovereign phone    use it from your iPhone through Tailscale: on, pair, list, remove <code>, off
    python -m sovereign service  let macOS start it by itself: install, restart, remove
"""
from __future__ import annotations

import argparse
import contextlib
import os
import signal
import sys
import threading
import webbrowser

from . import access, phone, private_files

PORT = 8765


def new_link(secret: str, port: int) -> str:
    url = access.link(secret, port)
    print(f"Open within {access.CODE_SECONDS} seconds (works once):\n  {url}", flush=True)
    return url


def open_page(secret: str, port: int, browser: bool) -> None:
    url = new_link(secret, port)
    if browser:
        # In a thread: a text-mode browser on Linux would otherwise block the server.
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()


def reopen_on_enter(secret: str, port: int, browser: bool) -> None:
    """Enter in this terminal opens a fresh link, so a reload costs one key press."""
    signal.signal(signal.SIGTTIN, signal.SIG_IGN)       # in the background, reading fails instead of stopping the server
    def wait():
        try:
            while os.read(0, 1024):                     # not sys.stdin: its lock can abort interpreter shutdown
                open_page(secret, port, browser)
        except OSError:
            pass
    threading.Thread(target=wait, daemon=True).start()


def start(args) -> int:
    import uvicorn
    from .app import create_app
    secret = access.new_secret()

    class Server(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets)
            if self.started:
                private_files.write_run(args.port, secret)
                if args.background:                     # nobody reads this output, and a link in it could be used
                    print("Sovereign is running.", flush=True)
                    return
                print(f"Sovereign is running on http://127.0.0.1:{args.port}/  (Ctrl-C stops it)")
                open_page(secret, args.port, args.browser)
                if sys.stdin and sys.stdin.isatty():
                    print("Page locked after a reload? Press Enter here for a new link.", flush=True)
                    reopen_on_enter(secret, args.port, args.browser)

        async def shutdown(self, sockets=None):
            with contextlib.suppress(private_files.Refused, OSError):
                private_files.clear_run()
            await config.app.state.replies.close()      # or it would wait until every reply being read has ended
            await super().shutdown(sockets)

    # No access log: it would print search words, which are part of a request's address.
    config = uvicorn.Config("", host="127.0.0.1", port=args.port, access_log=False, log_level="critical")
    try:
        # First, so an older Sovereign that still uses this port cannot keep writing to a vault that is being copied.
        listener = config.bind_socket()
        listener.listen(config.backlog)                 # now, or a second start could still bind the same port
    except (SystemExit, OSError):
        raise private_files.Refused(f"Port {args.port} is in use. If Sovereign is already running, open it with: "
                                    "python -m sovereign open\nIf that is an older Sovereign, stop it first (Ctrl-C in "
                                    "its terminal).") from None
    with listener:
        vault = private_files.prepare_vault(args.copy_existing, args.start_fresh, serve=True)
        if args.copy_existing:
            print(f"Copied to {vault}\nThe original is unchanged. Forget does not reach it: once you have checked the "
                  "copy, delete the original yourself.")
        phones = phone.Phones(private_files.state_folder() / phone.FILE) if phone.available() else None
        config.app = create_app(str(vault), secret=secret, phones=phones)
        if args.keep_awake:
            from . import service
            service.keep_awake()
        server = Server(config)
        if signal.getsignal(signal.SIGHUP) is not signal.SIG_IGN:       # ignored under nohup, on purpose
            # Closing the terminal stops the server the ordinary way, so its private run files are removed too.
            signal.signal(signal.SIGHUP, lambda *_: setattr(server, "should_exit", True))
        server.run(sockets=[listener])
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sovereign", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", choices=("start", "open", "phone", "service"), default="start")
    parser.add_argument("action", nargs="?", help="for phone and service")
    parser.add_argument("code", nargs="?", help="for phone remove")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--copy-existing", action="store_true", help="copy ./data/sovereign.db to the private folder, then start")
    choice.add_argument("--start-fresh", action="store_true", help="start with an empty vault although ./data/sovereign.db exists")
    parser.add_argument("--no-browser", dest="browser", action="store_false", help="print the link only")
    parser.add_argument("--keep-awake", action="store_true",
                        help="while it runs, a plugged-in Mac does not go to sleep by itself")
    parser.add_argument("--background", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--port", type=int, default=PORT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if (args.action and args.command in ("start", "open")) or (args.code and args.command != "phone"):
        parser.error("unexpected argument")
    os.umask(0o077)
    try:
        if args.command == "start":
            return start(args)
        if args.command == "phone":
            from . import tailnet
            return tailnet.main(args.action, args.code)
        if args.command == "service":
            from . import service
            return service.main(args.action, args.keep_awake)
        run = private_files.read_run()
        if run is None:
            raise private_files.Refused("Sovereign is not running. Start it with: python -m sovereign")
        url = new_link(run["secret"], run["port"])
        if args.browser:
            webbrowser.open(url)
        return 0
    except private_files.Refused as exc:
        print(f"Sovereign: {exc}", file=sys.stderr)
        return 1
    except OSError:
        print("Sovereign: a private file or folder could not be used; check its permissions and free space.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
