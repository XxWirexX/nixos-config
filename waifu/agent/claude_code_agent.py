"""Agent Open-LLM-VTuber dont le cerveau est Claude Code.

À copier dans src/open_llm_vtuber/agent/agents/claude_code_agent.py
(le module Nix le fait), avec claude_session.py à côté.
"""

from __future__ import annotations

import asyncio
from typing import AsyncIterator, Optional

from loguru import logger

from .agent_interface import AgentInterface
from .claude_session import ClaudeSession, ClaudeSessionConfig
from ..output_types import SentenceOutput
from ..transformers import (
    sentence_divider,
    actions_extractor,
    tts_filter,
    display_processor,
)
from ..input_types import BatchInput, TextSource
from ...config_manager import TTSPreprocessorConfig


class ClaudeCodeAgent(AgentInterface):
    def __init__(
        self,
        live2d_model,
        system_prompt: str,
        session_config: ClaudeSessionConfig,
        tts_preprocessor_config: Optional[TTSPreprocessorConfig] = None,
        faster_first_response: bool = True,
        segment_method: str = "pysbd",
    ):
        super().__init__()
        # Le prompt d'Open-LLM-VTuber (persona + balises d'expression Live2D)
        # passe derrière le prompt système de Claude Code, qu'on garde entier.
        if system_prompt:
            extra = session_config.append_system_prompt
            session_config.append_system_prompt = (
                system_prompt + ("\n\n" + extra if extra else "")
            )
        self.session = ClaudeSession(session_config)
        self._interrupted_note: Optional[str] = None

        self.chat = tts_filter(tts_preprocessor_config)(
            display_processor()(
                actions_extractor(live2d_model)(
                    sentence_divider(
                        faster_first_response=faster_first_response,
                        segment_method=segment_method,
                        valid_tags=["think"],
                    )(self.chat)
                )
            )
        )

    # Open-LLM-VTuber garde son propre historique ; Claude Code aussi (--resume).
    def set_memory_from_history(self, conf_uid: str, history_uid: str) -> None:
        pass

    def handle_interrupt(self, heard_response: str) -> None:
        self._interrupted_note = heard_response
        try:
            asyncio.get_running_loop().create_task(self.session.interrupt())
        except RuntimeError:
            pass

    def _to_prompt(self, input_data: BatchInput) -> str:
        parts = []
        if self._interrupted_note is not None:
            parts.append(
                "[Système : Wire t'a coupé la parole. Il a seulement entendu : "
                f"« {self._interrupted_note} »]"
            )
            self._interrupted_note = None
        for t in input_data.texts:
            if t.source == TextSource.INPUT:
                parts.append(t.content)
            elif t.source == TextSource.CLIPBOARD:
                parts.append(f"[Presse-papiers : {t.content}]")
        if (input_data.metadata or {}).get("proactive_speak"):
            parts.append("[Système : prends la parole de toi-même, une phrase courte.]")
        return "\n".join(parts)

    @staticmethod
    def _images(input_data: BatchInput) -> list[dict]:
        out = []
        for img in input_data.images or []:
            data = img.data
            if data.startswith("data:"):
                data = data.split(",", 1)[1]
            elif data.startswith("http"):
                continue  # Claude Code n'accepte ici que du base64
            out.append({"data": data, "mime_type": img.mime_type})
        return out

    async def chat(self, input_data: BatchInput) -> AsyncIterator[str]:
        prompt = self._to_prompt(input_data)
        async for ev in self.session.ask(prompt, self._images(input_data)):
            if ev.kind == "text":
                yield ev.text
            elif ev.kind == "tool":
                logger.info(f"[claude] outil : {ev.text}")
            elif ev.kind == "error":
                logger.error(f"[claude] {ev.text}")
                yield "Oups, Claude Code a un souci, regarde les logs."
