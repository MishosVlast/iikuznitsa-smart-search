"""Optional bounded model calls for the local showroom, reusing the protected transport."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from pathlib import Path
from threading import Lock
import logging
import sqlite3

from night_ten_live import parse
from night_ten_live_v2 import SYSTEM, packet
from role_gate_provider import SHOWROOM_MAX_CALLS, send_checked


class ShowroomProvider:
    def __init__(self, folder: Path, limit: int, *, wait=3.0, transport=send_checked):
        if not 1 <= limit <= SHOWROOM_MAX_CALLS:
            raise ValueError(f"Model call limit must be in 1..{SHOWROOM_MAX_CALLS}")
        folder.mkdir(parents=True, exist_ok=True)
        self.folder = folder
        self.limit = limit
        self.wait = wait
        self.transport = transport
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.lock = Lock()
        self.pending = None
        self.pending_sha = None

    def __call__(self, query):
        try:
            body, sha, phrases = packet(query)
        except ValueError:
            return None, "local"
        with self.lock:
            if self.pending is not None and self.pending_sha != sha and not self.pending.done():
                return None, "busy"
            if self.pending is None or self.pending_sha != sha or self.pending.done():
                self.pending_sha = sha
                self.pending = self.executor.submit(self.transport, SYSTEM, body, sha, True,
                                                    out=self.folder, call_limit=self.limit)
            future = self.pending
        try:
            payload, origin, _ = future.result(timeout=self.wait)
        except TimeoutError:
            return None, "timeout"
        except (OSError, ValueError, sqlite3.Error) as exc:
            logging.warning("Showroom model transport failed (%s)", type(exc).__name__)
            return None, "error"
        verified = parse(payload, phrases) if isinstance(payload, dict) else None
        if verified is None:
            return None, origin if origin in {"budget","size"} else "invalid"
        return verified, "live" if origin == "api" else "cached"
