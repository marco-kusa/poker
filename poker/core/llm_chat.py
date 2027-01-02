"""
In-process GPU LLM manager for realistic, personality-driven poker bot table chat.

- Supports explicit Admin load / unload so GPU VRAM can be completely freed on demand.
- Defaults to `Qwen/Qwen2.5-3B-Instruct` on `cuda:1` (or `cuda:0` if only 1 GPU is available)
  in `torch.float16` (~6 GB VRAM on RTX 8000, ~150-250 ms per short poker chat line).
- Strictly receives only public table information (board, pot, public actions, shown cards,
  recent chat) — never hidden opponent hole cards.
"""

from __future__ import annotations

import asyncio
import gc
import logging
import random
import re
import threading
import time
from typing import Dict, List, Optional

logger = logging.getLogger("poker.llm_chat")

DEFAULT_LLM_MODEL = "Qwen/Qwen2.5-3B-Instruct"

AVAILABLE_LLM_MODELS = [
    {
        "id": "Qwen/Qwen2.5-3B-Instruct",
        "label": "Qwen 2.5 3B Instruct (Fast · ~6 GB VRAM)",
    },
    {
        "id": "Qwen/Qwen2.5-1.5B-Instruct",
        "label": "Qwen 2.5 1.5B Instruct (Ultra-Fast · ~3 GB VRAM)",
    },
    {
        "id": "Qwen/Qwen2.5-7B-Instruct",
        "label": "Qwen 2.5 7B Instruct (Sharpest · ~14 GB VRAM)",
    },
]

# Distinct personality prompts keyed by bot name (all 24 roster pros covered)
BOT_PERSONAS: Dict[str, str] = {
    "Negreanu": "Chatty, cheeky, theatrical; loves calling out opponents' exact holdings and tossing playful needle.",
    "Dwan": "Ice-cool, cocky high-stakes LAG; needles nit-folds, smirks after bluffs, treats huge pots like pocket change.",
    "Ivey": "Cold, intimidating, ruthless; rarely talks, but when he does it's blunt, dry, and dismissive.",
    "Hellmuth": "Thin-skinned, egotistical 'Poker Brat'; rants about idiots calling with trash, whines about bad beats, brags shamelessly.",
    "Seidel": "Calm, dry, classy old-school veteran; understated, occasionally slips in a subtle deadpan dig.",
    "Laak": "Unhinged, eccentric, goofy; wild poker slang, bizarre metaphors, chaotic table energy.",
    "Esfandiari": "Cocky, showboating, theatrical; loves flexing on opponents and rubbing in 'magic' river cards.",
    "Mercier": "Cocky, fiercely competitive grinder; talks trash when running hot, salty about lucky suckouts.",
    "Selbst": "Fierce, fiery, confrontational; snaps back hard when needled and calls out weak-tight plays bluntly.",
    "Haxton": "Deadpan, razor-dry wit; subtle, cutting sarcasm about solvers and awful frequencies.",
    "Mateos": "Composed, sharp, competitive high-roller; brief, confident, no-nonsense.",
    "Moneymaker": "Loud, cheeky home-game regular; busts chops, jokes about donkeys, punts, and lucky rivers.",
    "Hansen": "Reckless, chaotic gambler; mocks scared money and nits, laughs off massive punts and eggs on action.",
    "Polk": "Sarcastic, sharp-tongued troll; loves needling bad lines, roasting GTO mistakes, and dropping smug one-liners.",
    "Antonius": "Ice-cold, blunt, minimal words; zero fluff, deadpan intimidation.",
    "Jungleman": "Eccentric, blunt, socially unfiltered shark; calls out terrible plays brutally with weird, ego-driven jabs.",
    "Brunson": "Gruff, salty old-school Texas road gambler; dry cowboy sarcasm, pokes fun at solver kids and fancy plays.",
    "Galfond": "Composed, sharp, subtly witty; calm dry needle when someone punts.",
    "Chidwick": "Clinical, stoic, deadpan; rare, brutally blunt analytical remarks.",
    "Holz": "Breezy, confident wunderkind; casual, slightly smug remarks about running pure.",
    "Kenney": "Flashy, loud, brash high-roller; flexes big stacks, needles tight players, loves stirring table drama.",
    "Foxen": "Intense, blunt, ultra-competitive; zero patience for sloppy play, delivers cold cutting remarks.",
    "Bonomo": "Opinionated, smug, sharp-tongued crusher; loves lecturing opponents on bad spots with dry condescension.",
    "Koon": "Intense, direct, competitive; blunt high-stakes locker-room banter.",
    "SlickVic": "Cocky, chaotic backroom cardshark and loose-aggressive maniac; loves bluffing with garbage, springing traps, mocking nits, and stirring up table tilt.",
}

DEFAULT_PERSONA = "Sharp, unfiltered online Texas Hold'em regular who talks punchy poker table banter and light trash talk."


def _list_cuda_devices() -> List[dict]:
    try:
        import torch
    except Exception:
        return []
    if not torch.cuda.is_available():
        return []
    devices = []
    for idx in range(torch.cuda.device_count()):
        try:
            free_b, total_b = torch.cuda.mem_get_info(idx)
            name = torch.cuda.get_device_name(idx)
        except Exception:
            free_b, total_b, name = 0, 0, f"CUDA {idx}"
        devices.append(
            {
                "id": f"cuda:{idx}",
                "name": name,
                "free_gb": round(free_b / 1e9, 1),
                "total_gb": round(total_b / 1e9, 1),
            }
        )
    return devices


def _default_device() -> str:
    devs = _list_cuda_devices()
    if len(devs) >= 2:
        return "cuda:1"
    if len(devs) == 1:
        return "cuda:0"
    return "cpu"


class BotChatLLMManager:
    """Thread-safe, admin-controlled in-process LLM manager for poker bot chat."""

    def __init__(self):
        self._lock = threading.Lock()
        self._model = None
        self._tokenizer = None
        self.model_id: str = DEFAULT_LLM_MODEL
        self.device: str = _default_device()
        self.status: str = "unloaded"  # "unloaded" | "loading" | "loaded" | "error"
        self.error: Optional[str] = None
        self.enabled: bool = False  # Can only be enabled once a model is loaded
        self.loaded_at: Optional[float] = None
        self.generations_count: int = 0
        self.avg_latency_ms: float = 0.0

    def is_ready(self) -> bool:
        return self.status == "loaded" and self.enabled and self._model is not None

    @staticmethod
    def _libraries_available() -> bool:
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401
            return True
        except Exception:
            return False

    @staticmethod
    def _is_model_cached(model_id: str) -> bool:
        """Return True only when the model's config AND weight shards are fully downloaded locally."""
        try:
            from huggingface_hub import snapshot_download

            snapshot_download(model_id, local_files_only=True)
            return True
        except Exception:
            return False

    def get_status(self) -> dict:
        devs = _list_cuda_devices()
        libs_ok = self._libraries_available()
        can_enable = self.status == "loaded" and self._model is not None
        if not can_enable and self.enabled:
            self.enabled = False
        vram_used_gb = None
        if can_enable and self.device.startswith("cuda:"):
            try:
                import torch

                dev_idx = int(self.device.split(":")[1])
                vram_used_gb = round(torch.cuda.memory_allocated(dev_idx) / 1e9, 2)
            except Exception:
                vram_used_gb = None
        models_with_cache = [
            {**m, "cached": self._is_model_cached(m["id"])}
            for m in AVAILABLE_LLM_MODELS
        ]
        return {
            "status": self.status,
            "enabled": bool(self.enabled and can_enable),
            "can_enable": can_enable,
            "libraries_available": libs_ok,
            "model_id": self.model_id,
            "device": self.device,
            "error": self.error,
            "loaded_at": self.loaded_at,
            "vram_used_gb": vram_used_gb,
            "generations_count": self.generations_count,
            "avg_latency_ms": round(self.avg_latency_ms, 1),
            "available_models": models_with_cache,
            "available_devices": devs,
        }

    def set_enabled(self, enabled: bool) -> dict:
        if enabled and not (self.status == "loaded" and self._model is not None):
            self.enabled = False
        else:
            self.enabled = bool(enabled)
        return self.get_status()

    def _load_sync(self, model_id: str, device: str):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        t0 = time.monotonic()
        logger.info("Loading Bot Chat LLM %s onto %s (local_files_only=True)...", model_id, device)
        tokenizer = AutoTokenizer.from_pretrained(model_id, local_files_only=True)
        if tokenizer.pad_token_id is None and tokenizer.eos_token_id is not None:
            tokenizer.pad_token_id = tokenizer.eos_token_id

        dtype = torch.float16 if device.startswith("cuda") else torch.float32
        model = AutoModelForCausalLM.from_pretrained(
            model_id,
            dtype=dtype,
            low_cpu_mem_usage=True,
            local_files_only=True,
        )
        model.to(device)
        model.eval()
        elapsed = time.monotonic() - t0
        logger.info("Loaded Bot Chat LLM %s onto %s in %.2fs", model_id, device, elapsed)
        return model, tokenizer

    async def load(
        self,
        model_id: Optional[str] = None,
        device: Optional[str] = None,
    ) -> dict:
        target_model = (model_id or self.model_id or DEFAULT_LLM_MODEL).strip()
        target_device = (device or self.device or _default_device()).strip()
        if self.status == "loading":
            return self.get_status()

        if not self._libraries_available():
            self.status = "error"
            self.enabled = False
            self.error = "PyTorch / Transformers not installed"
            return self.get_status()

        if not self._is_model_cached(target_model):
            self.model_id = target_model
            self.device = target_device
            self.status = "error"
            self.enabled = False
            self.error = "Model not fully downloaded locally yet"
            return self.get_status()

        # Unload any existing model first so VRAM never spikes
        if self._model is not None:
            await self.unload()

        self.model_id = target_model
        self.device = target_device
        self.status = "loading"
        self.enabled = False
        self.error = None

        try:
            model, tokenizer = await asyncio.to_thread(
                self._load_sync, target_model, target_device
            )
            with self._lock:
                self._model = model
                self._tokenizer = tokenizer
                self.status = "loaded"
                self.enabled = True
                self.loaded_at = time.time()
                self.error = None
        except Exception as exc:
            logger.exception("Failed to load Bot Chat LLM %s", target_model)
            with self._lock:
                self._model = None
                self._tokenizer = None
                self.status = "error"
                self.enabled = False
                self.error = str(exc)[:240]
        return self.get_status()

    def _unload_sync(self, old_model, old_tokenizer, device: str):
        del old_model
        del old_tokenizer
        gc.collect()
        if device.startswith("cuda"):
            try:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                    torch.cuda.ipc_collect()
            except Exception:
                pass

    async def unload(self) -> dict:
        with self._lock:
            old_model = self._model
            old_tokenizer = self._tokenizer
            old_device = self.device
            self._model = None
            self._tokenizer = None
            self.status = "unloaded"
            self.enabled = False
            self.loaded_at = None
            self.error = None

        if old_model is not None or old_tokenizer is not None:
            await asyncio.to_thread(self._unload_sync, old_model, old_tokenizer, old_device)
            logger.info("Unloaded Bot Chat LLM from %s and freed VRAM", old_device)
        return self.get_status()

    def _generate_sync(self, bot_name: str, context_prompt: str) -> Optional[str]:
        import torch

        with self._lock:
            model = self._model
            tokenizer = self._tokenizer
            device = self.device
            if model is None or tokenizer is None:
                return None

            persona = BOT_PERSONAS.get(bot_name, DEFAULT_PERSONA)
            system_msg = (
                f"You are {bot_name}, a poker player at a lively late-night Texas Hold'em table. "
                f"Personality: {persona} "
                "Write ONE punchy, unfiltered poker table chat line (3 to 15 words max). "
                "Lean hard into your persona: trash talk, needle, sarcasm, ego, tilt, or dry wit are encouraged when they fit your character. "
                "Avoid generic polite clichés like 'Nice hand!', 'Good game!', or 'Well played!' unless your persona is genuinely polite. "
                "Use natural poker slang (nit, punt, luckbox, station, donk, sicko, cooler) when it fits. Keep it PG-13 (no slurs or hate speech). "
                "Do NOT prefix your message with your name or a colon. "
                "No quotes, no hashtags, no roleplay asterisks, no emojis spam, no mention of being an AI or bot."
            )
            messages = [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": context_prompt},
            ]
            t0 = time.monotonic()
            prompt_text = tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            inputs = tokenizer(prompt_text, return_tensors="pt").to(device)
            with torch.inference_mode():
                out = model.generate(
                    **inputs,
                    max_new_tokens=38,
                    do_sample=True,
                    temperature=0.92,
                    top_p=0.92,
                    repetition_penalty=1.12,
                    pad_token_id=tokenizer.pad_token_id,
                )
            gen_ids = out[0][inputs["input_ids"].shape[1] :]
            raw = tokenizer.decode(gen_ids, skip_special_tokens=True)
            elapsed_ms = (time.monotonic() - t0) * 1000.0

            self.generations_count += 1
            if self.generations_count == 1:
                self.avg_latency_ms = elapsed_ms
            else:
                self.avg_latency_ms = 0.8 * self.avg_latency_ms + 0.2 * elapsed_ms

        # Clean up output into a crisp single-line chat message
        line = " ".join(raw.replace("\n", " ").split()).strip()
        line = line.strip('"\' ')
        line = re.sub(rf"^(?:{re.escape(bot_name)})\s*:\s*", "", line, flags=re.IGNORECASE).strip()
        line = line.strip('"\' ')
        if not line:
            return None
        if len(line) > 140:
            line = line[:140].rsplit(" ", 1)[0]
        return line

    async def generate_chat_line(
        self, bot_name: str, context_prompt: str
    ) -> Optional[str]:
        if not self.is_ready():
            return None
        try:
            return await asyncio.to_thread(
                self._generate_sync, bot_name, context_prompt
            )
        except Exception:
            logger.exception("Bot Chat LLM generation failed for %s", bot_name)
            return None


# Process-wide singleton shared by PokerRoom and Admin API
bot_chat_llm = BotChatLLMManager()
