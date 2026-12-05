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
from ..output_types import SentenceOutput, DisplayText, Actions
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
        emotion_reminder: bool = True,
        state_expressions: Optional[dict] = None,
    ):
        super().__init__()
        self.live2d_model = live2d_model
        self.emotion_reminder = emotion_reminder
        # Expressions d'état : thinking (début du tour), tool (Claude travaille
        # avec un outil), error. Clés de l'emotionMap du modèle Live2D.
        self.state_expressions = {
            k: str(v).lower() for k, v in (state_expressions or {}).items() if v
        }
        # Le prompt d'Open-LLM-VTuber (persona + balises d'expression Live2D)
        # passe derrière le prompt système de Claude Code, qu'on garde entier.
        if system_prompt:
            extra = session_config.append_system_prompt
            session_config.append_system_prompt = (
                system_prompt + ("\n\n" + extra if extra else "")
            )
        self.session = ClaudeSession(session_config)
        self._interrupted_note: Optional[str] = None

        self._pipeline = tts_filter(tts_preprocessor_config)(
            display_processor()(
                actions_extractor(live2d_model)(
                    sentence_divider(
                        faster_first_response=faster_first_response,
                        segment_method=segment_method,
                        valid_tags=["think"],
                    )(self._raw_chat)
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
        if self.emotion_reminder and self._emotion_keys():
            # Claude Code a un très long prompt système : sans rappel, il oublie
            # les balises et l'avatar garde la même tête.
            tags = " ".join(f"[{k}]" for k in self._emotion_keys())
            parts.append(
                "[Système : commence ta réponse par une balise d'émotion parmi "
                f"{tags}, et changes-en quand ton émotion change. "
                "Elles ne sont pas lues à voix haute.]"
            )
        return "\n".join(parts)

    # ------------------------------------------------------------ émotions
    def _emotion_keys(self) -> list[str]:
        return list(getattr(self.live2d_model, "emo_map", {}) or {})

    def _state_marker(self, state: str) -> Optional[dict]:
        """Marqueur d'expression d'état, transformé en paquet muet par chat()."""
        key = self.state_expressions.get(state)
        emo_map = getattr(self.live2d_model, "emo_map", {}) or {}
        if key and key in emo_map:
            return {"type": "waifu_expression", "state": state, "expression": emo_map[key]}
        return None

    def _silent_expression(self, expression) -> SentenceOutput:
        return SentenceOutput(
            display_text=DisplayText(text=""),
            tts_text="",
            actions=Actions(expressions=[expression]),
        )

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

    async def _raw_chat(self, input_data: BatchInput) -> AsyncIterator[str | dict]:
        prompt = self._to_prompt(input_data)
        marker = self._state_marker("thinking")
        if marker:
            yield marker
        working = False
        async for ev in self.session.ask(prompt, self._images(input_data)):
            if ev.kind == "text":
                yield ev.text
            elif ev.kind == "tool":
                logger.info(f"[claude] outil : {ev.text}")
                if not working:
                    working = True
                    marker = self._state_marker("tool")
                    if marker:
                        yield marker
            elif ev.kind == "error":
                logger.error(f"[claude] {ev.text}")
                marker = self._state_marker("error")
                if marker:
                    yield marker
                yield "Oups, Claude Code a un souci, regarde les logs."

    async def chat(self, input_data: BatchInput) -> AsyncIterator[SentenceOutput | dict]:
        """Pipeline d'Open-LLM-VTuber, plus les expressions d'état en paquets muets."""
        tagged = False
        async for item in self._pipeline(input_data):
            if isinstance(item, dict) and item.get("type") == "waifu_expression":
                logger.debug(f"[claude] expression d'état {item['state']} -> {item['expression']}")
                yield self._silent_expression(item["expression"])
                continue
            if isinstance(item, SentenceOutput) and item.actions and item.actions.expressions:
                tagged = True
                logger.info(f"[claude] expressions : {item.actions.expressions}")
                # Les balises pilotent l'avatar : on ne les affiche pas dans la bulle.
                item.display_text.text = self.live2d_model.remove_emotion_keywords(
                    item.display_text.text
                ).strip()
            yield item
        if not tagged:
            logger.info("[claude] réponse sans balise d'émotion")
