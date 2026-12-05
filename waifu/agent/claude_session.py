"""Session Claude Code persistante, pilotée en stream-json.

Lance le binaire `claude` officiel (non modifié, connecté avec TON compte) une
seule fois, garde le processus vivant entre les tours de parole et parle avec
lui en JSON ligne par ligne :

    claude -p --input-format stream-json --output-format stream-json \
           --verbose --include-partial-messages ...

Aucune dépendance à Open-LLM-VTuber : ce module se teste seul
(voir tests/test_claude_session.py).

Notes de conformité (abonnement Pro/Max) :
- on n'utilise PAS --bare (il ignore la connexion OAuth et exige une clé API) ;
- on ne lit ni ne copie jamais le jeton OAuth : c'est `claude` qui s'authentifie ;
- usage personnel, processus local, rien n'est exposé sur le réseau.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator, Optional

try:  # loguru est présent dans Open-LLM-VTuber ; repli sur logging sinon.
    from loguru import logger
except ImportError:  # pragma: no cover
    import logging

    logger = logging.getLogger("claude_session")


@dataclass
class ClaudeSessionConfig:
    claude_bin: str = "claude"
    cwd: str = "~"
    model: str = "sonnet"
    fallback_model: Optional[str] = "haiku"
    permission_mode: str = "default"  # default | acceptEdits | auto | plan | dontAsk
    allowed_tools: list[str] = field(
        default_factory=lambda: ["Read", "Grep", "Glob", "WebSearch", "WebFetch"]
    )
    disallowed_tools: list[str] = field(default_factory=list)
    add_dirs: list[str] = field(default_factory=list)
    mcp_config: Optional[str] = None
    append_system_prompt: str = ""
    resume: bool = True
    state_file: str = "~/.local/state/waifu/claude-session-id"
    session_name: str = "waifu"
    extra_args: list[str] = field(default_factory=list)
    # Phrase dite une fois par tour quand Claude commence à utiliser un outil.
    tool_announcement: Optional[str] = "Attends, je regarde ça."


@dataclass
class TurnEvent:
    """Événement remonté à l'appelant pendant un tour."""

    kind: str  # "text" | "tool" | "done" | "error"
    text: str = ""
    data: Optional[dict] = None


class ClaudeSession:
    def __init__(self, config: ClaudeSessionConfig):
        self.cfg = config
        self.proc: Optional[asyncio.subprocess.Process] = None
        self.session_id: Optional[str] = None
        self._events: asyncio.Queue[dict] = asyncio.Queue()
        self._reader: Optional[asyncio.Task] = None
        self._stderr_task: Optional[asyncio.Task] = None
        self._turn_lock = asyncio.Lock()
        self._req_ids = itertools.count(1)
        self._prompt_file: Optional[str] = None
        self._state_path = Path(os.path.expanduser(config.state_file))

    # ------------------------------------------------------------------ cycle
    def _command(self) -> list[str]:
        c = self.cfg
        # claude_bin peut valoir '${WAIFU_CLAUDE_BIN}' (posé par le service systemd).
        bin_ = os.path.expandvars(os.path.expanduser(c.claude_bin))
        if "$" in bin_:
            bin_ = "claude"
        exe = shutil.which(bin_) or bin_
        cmd = [
            exe,
            "-p",
            "--input-format", "stream-json",
            "--output-format", "stream-json",
            "--verbose",
            "--include-partial-messages",
            "--model", c.model,
            "--permission-mode", c.permission_mode,
            "--name", c.session_name,
        ]
        if c.fallback_model:
            cmd += ["--fallback-model", c.fallback_model]
        if c.allowed_tools:
            cmd += ["--allowedTools", ",".join(c.allowed_tools)]
        if c.disallowed_tools:
            cmd += ["--disallowedTools", ",".join(c.disallowed_tools)]
        for d in c.add_dirs:
            cmd += ["--add-dir", os.path.expanduser(d)]
        if c.mcp_config:
            cmd += ["--mcp-config", os.path.expanduser(c.mcp_config)]
        if c.append_system_prompt:
            # Passé par fichier : le prompt de persona peut être long.
            fd, path = tempfile.mkstemp(prefix="waifu-prompt-", suffix=".md")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(c.append_system_prompt)
            self._prompt_file = path
            cmd += ["--append-system-prompt-file", path]
        previous = self._load_session_id() if c.resume else None
        if previous:
            cmd += ["--resume", previous]
        cmd += c.extra_args
        return cmd

    async def start(self) -> None:
        if self.proc and self.proc.returncode is None:
            return
        cmd = self._command()
        logger.info(f"[claude] démarrage : {' '.join(cmd)}")
        self.proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=os.path.expanduser(self.cfg.cwd),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=16 * 1024 * 1024,  # une ligne stream-json peut être grosse
        )
        self._reader = asyncio.create_task(self._read_stdout())
        self._stderr_task = asyncio.create_task(self._read_stderr())

    async def stop(self) -> None:
        if not self.proc or self.proc.returncode is not None:
            return
        try:
            assert self.proc.stdin
            self.proc.stdin.close()
            await asyncio.wait_for(self.proc.wait(), timeout=10)
        except (asyncio.TimeoutError, BrokenPipeError):
            self.proc.send_signal(2)  # SIGINT : termine le tour proprement
            try:
                await asyncio.wait_for(self.proc.wait(), timeout=5)
            except asyncio.TimeoutError:
                self.proc.kill()
        finally:
            if self._prompt_file:
                Path(self._prompt_file).unlink(missing_ok=True)

    # -------------------------------------------------------------- lectures
    async def _read_stdout(self) -> None:
        assert self.proc and self.proc.stdout
        while True:
            line = await self.proc.stdout.readline()
            if not line:
                await self._events.put({"type": "__eof__"})
                return
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                logger.debug(f"[claude] ligne non JSON : {line[:200]!r}")
                continue
            if msg.get("type") == "system" and msg.get("subtype") == "init":
                self.session_id = msg.get("session_id")
                self._save_session_id()
            await self._events.put(msg)

    async def _read_stderr(self) -> None:
        assert self.proc and self.proc.stderr
        async for line in self.proc.stderr:
            logger.debug(f"[claude:stderr] {line.decode(errors='replace').rstrip()}")

    def _load_session_id(self) -> Optional[str]:
        try:
            return self._state_path.read_text().strip() or None
        except FileNotFoundError:
            return None

    def _save_session_id(self) -> None:
        if not self.session_id:
            return
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        self._state_path.write_text(self.session_id)

    async def _write(self, obj: dict) -> None:
        assert self.proc and self.proc.stdin
        self.proc.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode())
        await self.proc.stdin.drain()

    # ------------------------------------------------------------------ API
    async def ask(self, text: str, images: Optional[list[dict]] = None) -> AsyncIterator[TurnEvent]:
        """Envoie un message et produit le texte au fil de l'eau jusqu'à la fin du tour."""
        async with self._turn_lock:
            if not self.proc or self.proc.returncode is not None:
                await self.start()
            # Vide les restes d'un tour interrompu.
            while not self._events.empty():
                self._events.get_nowait()

            content: list[dict] = [{"type": "text", "text": text}]
            for img in images or []:
                content.append(
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": img["mime_type"], "data": img["data"]},
                    }
                )
            await self._write(
                {
                    "type": "user",
                    "message": {"role": "user", "content": content},
                    "parent_tool_use_id": None,
                    "session_id": self.session_id or "default",
                }
            )

            announced = False
            streamed_any_text = False
            while True:
                msg = await self._events.get()
                t = msg.get("type")
                if t == "__eof__":
                    code = await self.proc.wait() if self.proc else None
                    yield TurnEvent("error", f"Claude Code s'est arrêté (code {code}).")
                    self.proc = None
                    return
                if t == "stream_event":
                    # Seuls les messages de la conversation principale sont dits à voix haute.
                    if msg.get("parent_tool_use_id"):
                        continue
                    ev = msg.get("event", {})
                    et = ev.get("type")
                    if et == "content_block_delta" and ev.get("delta", {}).get("type") == "text_delta":
                        streamed_any_text = True
                        yield TurnEvent("text", ev["delta"]["text"])
                    elif et == "content_block_start" and ev.get("content_block", {}).get("type") == "tool_use":
                        name = ev["content_block"].get("name", "?")
                        if not announced and self.cfg.tool_announcement:
                            announced = True
                            # Coupe la phrase en cours puis annonce l'outil.
                            yield TurnEvent("text", "\n" + self.cfg.tool_announcement + "\n")
                        yield TurnEvent("tool", name, ev["content_block"])
                elif t == "system" and msg.get("subtype") == "permission_denied":
                    yield TurnEvent("tool", "permission_denied", msg)
                elif t == "result":
                    # Si la version de claude n'émet pas de stream_event, on se rabat sur le résultat.
                    if not streamed_any_text and msg.get("result") and not msg.get("is_error"):
                        yield TurnEvent("text", msg["result"])
                    if msg.get("is_error"):
                        yield TurnEvent("error", str(msg.get("result") or msg.get("subtype")), msg)
                    yield TurnEvent("done", "", msg)
                    return

    async def interrupt(self) -> None:
        """Demande à Claude Code d'arrêter le tour en cours (protocole de contrôle du SDK)."""
        if not self.proc or self.proc.returncode is not None:
            return
        try:
            await self._write(
                {
                    "type": "control_request",
                    "request_id": f"waifu_{next(self._req_ids)}",
                    "request": {"subtype": "interrupt"},
                }
            )
        except (BrokenPipeError, ConnectionResetError):
            pass

    async def new_conversation(self) -> None:
        """Oublie la session sauvegardée et relance un processus vierge."""
        await self.stop()
        self._state_path.unlink(missing_ok=True)
        self.session_id = None
        self.proc = None
