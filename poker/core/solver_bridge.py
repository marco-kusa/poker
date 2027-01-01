"""
Thread-safe persistent bridge to the Rust Discounted-CFR `poker-solver` binary
(powered by `b-inary/postflop-solver`).

Solves heads-up Flop, Turn, and River spots to exact GTO mixed strategies in
real time:
- River: ~10 ms
- Turn:  ~150–250 ms
- Flop:  ~1.5–4.5 s (runs off the asyncio event loop inside bot think time)

Falls back cleanly (`returns None`) if the binary isn't built or is disabled.
"""

import atexit
import json
import logging
import os
import subprocess
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger("poker.solver")

DEFAULT_SOLVER_BIN = (
    Path(__file__).resolve().parents[2] / "solver" / "target" / "release" / "poker-solver"
)


class PostflopSolverBridge:
    """Persistent JSON-lines worker wrapping `solver/target/release/poker-solver`."""

    def __init__(self, binary_path: Optional[Path] = None, cache_size: int = 256):
        env_bin = os.environ.get("POKER_SOLVER_BIN")
        self.binary_path = Path(env_bin) if env_bin else (binary_path or DEFAULT_SOLVER_BIN)
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._cache: "OrderedDict[str, List[dict]]" = OrderedDict()
        self._cache_size = cache_size
        self.calls = 0
        self.cache_hits = 0
        self.total_ms = 0.0
        atexit.register(self.close)

    def is_available(self) -> bool:
        if os.environ.get("POKER_DISABLE_SOLVER") == "1":
            return False
        return self.binary_path.is_file() and os.access(self.binary_path, os.X_OK)

    def _ensure_proc(self) -> Optional[subprocess.Popen]:
        if not self.is_available():
            return None
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        try:
            self._proc = subprocess.Popen(
                [str(self.binary_path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
            return self._proc
        except Exception as exc:
            logger.warning("Failed to launch poker-solver binary: %s", exc)
            self._proc = None
            return None

    def close(self):
        with self._lock:
            if self._proc is not None:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=1.0)
                except Exception:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
                self._proc = None

    def ping(self) -> bool:
        with self._lock:
            proc = self._ensure_proc()
            if proc is None or proc.stdin is None or proc.stdout is None:
                return False
            try:
                proc.stdin.write('{"cmd":"ping"}\n')
                proc.stdin.flush()
                line = proc.stdout.readline()
                if not line:
                    return False
                data = json.loads(line)
                return bool(data.get("ok") and data.get("pong"))
            except Exception:
                self._restart_locked()
                return False

    def _restart_locked(self):
        if self._proc is not None:
            try:
                self._proc.kill()
            except Exception:
                pass
            self._proc = None

    def solve(
        self,
        *,
        street: str,
        flop: str,
        turn: Optional[str],
        river: Optional[str],
        oop_range: str,
        ip_range: str,
        starting_pot: int,
        effective_stack: int,
        hero_is_ip: bool,
        hero_hand: str,
        facing_bet: int = 0,
        checked_to: bool = False,
        max_iterations: Optional[int] = None,
        target_exploitability_pct: float = 0.012,
    ) -> Optional[List[dict]]:
        """
        Solve a heads-up postflop spot and return a list of
        `{"action": str, "amount": int, "prob": float}` entries, or `None` on failure.
        """
        if street not in ("Flop", "Turn", "River"):
            return None
        if max_iterations is None:
            max_iterations = {"Flop": 24, "Turn": 80, "River": 160}[street]

        req: Dict[str, object] = {
            "street": street,
            "flop": flop,
            "turn": turn,
            "river": river,
            "oop_range": oop_range,
            "ip_range": ip_range,
            "starting_pot": max(2, int(starting_pot)),
            "effective_stack": max(1, int(effective_stack)),
            "hero_is_ip": bool(hero_is_ip),
            "hero_hand": hero_hand,
            "facing_bet": max(0, int(facing_bet)),
            "checked_to": bool(checked_to),
            "max_iterations": int(max_iterations),
            "target_exploitability_pct": float(target_exploitability_pct),
        }

        cache_key = json.dumps(req, sort_keys=True)
        with self._lock:
            cached = self._cache.get(cache_key)
            if cached is not None:
                self._cache.move_to_end(cache_key)
                self.cache_hits += 1
                return cached

            proc = self._ensure_proc()
            if proc is None or proc.stdin is None or proc.stdout is None:
                return None

            t0 = time.perf_counter()
            try:
                proc.stdin.write(json.dumps(req) + "\n")
                proc.stdin.flush()
                line = proc.stdout.readline()
                if not line:
                    self._restart_locked()
                    return None
                resp = json.loads(line)
            except Exception as exc:
                logger.warning("poker-solver request failed: %s", exc)
                self._restart_locked()
                return None

            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.calls += 1
            self.total_ms += elapsed_ms

            if not resp.get("ok") or not resp.get("actions"):
                return None

            actions = resp["actions"]
            self._cache[cache_key] = actions
            if len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)
            return actions


# Shared process-wide solver instance
_GLOBAL_SOLVER: Optional[PostflopSolverBridge] = None


def get_postflop_solver() -> PostflopSolverBridge:
    global _GLOBAL_SOLVER
    if _GLOBAL_SOLVER is None:
        _GLOBAL_SOLVER = PostflopSolverBridge()
    return _GLOBAL_SOLVER
