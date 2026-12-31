import json
import logging
import os
import pickle
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("poker.room")


def configure_backend_logging(log_file: Optional[Path] = None):
    """Configure structured backend logging for the poker room."""
    root = logging.getLogger("poker")
    if root.handlers:
        return root

    root.setLevel(logging.INFO)
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(fmt)
    root.addHandler(stream_handler)

    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(fmt)
        root.addHandler(file_handler)

    return root


class StateStore(object):
    """
    Atomic on-disk state persistence and append-only JSONL audit logging.

    Snapshots are serialized to bytes in memory, written to a temp file in the
    same directory, fsynced, and atomically swapped via `os.replace()`.
    """

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.data_dir / "room_state.pkl"
        self.events_log_path = self.data_dir / "events.jsonl"
        self.backend_log_path = self.data_dir / "backend.log"
        self._io_lock = threading.Lock()
        configure_backend_logging(self.backend_log_path)

    def save_atomic(self, snapshot: dict) -> None:
        payload = pickle.dumps(snapshot, protocol=pickle.HIGHEST_PROTOCOL)
        with self._io_lock:
            fd, tmp_name = tempfile.mkstemp(
                dir=str(self.data_dir), prefix=".room_state_", suffix=".tmp"
            )
            try:
                with os.fdopen(fd, "wb") as tmp_file:
                    tmp_file.write(payload)
                    tmp_file.flush()
                    os.fsync(tmp_file.fileno())
                os.replace(tmp_name, self.state_path)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise

    def load(self) -> Optional[dict]:
        with self._io_lock:
            if not self.state_path.exists():
                return None
            with open(self.state_path, "rb") as f:
                return pickle.load(f)

    def log_event(self, category: str, **fields: Any) -> None:
        record = {
            "ts": round(time.time(), 3),
            "category": category,
            **fields,
        }
        line = json.dumps(record, default=str)
        with self._io_lock:
            with open(self.events_log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
                f.flush()
        logger.info("%s %s", category, line)
