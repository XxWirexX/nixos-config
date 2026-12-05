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
import hashlib
import itertools
import json
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Awaitable, Callable, Optional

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
    # Demandes de permission (modifier un fichier, lancer une commande…)
    # renvoyées à l'appelant au lieu d'être refusées d'office : le CLI les
    # envoie en control_request « can_use_tool » (--permission-prompt-tool stdio,
    # le même mécanisme que le SDK Agent officiel).
    permission_prompt: bool = True
    # Dossier de travail choisi depuis la bulle, gardé entre deux redémarrages.
    cwd_state_file: str = "~/.local/state/waifu/claude-cwd"
    # Niveau de permission choisi depuis la bulle, idem.
    mode_state_file: str = "~/.local/state/waifu/claude-permission-mode"
    # --- Bulle (lus par claude_code_agent.py / code_hub.py) ---
    # Socket du canal vers la bulle ; "" = $XDG_RUNTIME_DIR/waifu/code.sock,
    # "off" = pas de bulle (les demandes de permission sont alors refusées).
    code_socket: str = ""
    permission_timeout: float = 600
    # Phrase dite quand Claude attend un Accepter / Refuser dans la bulle.
    permission_announcement: Optional[str] = "J'ai besoin de ton accord, regarde la bulle."
    # Phrase dite (une fois par tour) à la place d'un bloc de code.
    code_announcement: Optional[str] = "Je t'ai mis le code dans la bulle."


PERMISSION_MODES = ("plan", "default", "acceptEdits")

PermissionHandler = Callable[[dict], Awaitable[dict]]
MessageListener = Callable[[dict], Any]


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
        # Répond aux demandes de permission ; None = tout refuser.
        self.on_permission: Optional[PermissionHandler] = None
        # Reçoivent chaque message stream-json brut (affichage dans la bulle).
        self.listeners: list[MessageListener] = []
        self._control_tasks: dict[str, asyncio.Task] = {}
        self._pending: dict[str, asyncio.Future] = {}
        self._default_cwd = os.path.abspath(os.path.expanduser(config.cwd))
        self._cwd_path = Path(os.path.expanduser(config.cwd_state_file))
        saved = self._load_cwd()
        if saved:
            config.cwd = saved
        self._mode_path = Path(os.path.expanduser(config.mode_state_file))
        try:
            mode = self._mode_path.read_text().strip()
            if mode in PERMISSION_MODES:
                config.permission_mode = mode
        except OSError:
            pass
        self.busy = False

    @property
    def cwd(self) -> str:
        return os.path.abspath(os.path.expanduser(self.cfg.cwd))

    def _session_file(self) -> Path:
        """Une conversation sauvegardée par dossier (Claude Code les range par projet)."""
        if self.cwd == self._default_cwd:
            return self._state_path
        h = hashlib.sha1(self.cwd.encode()).hexdigest()[:12]
        return self._state_path.with_name(f"{self._state_path.name}-{h}")

    def _load_cwd(self) -> Optional[str]:
        try:
            p = self._cwd_path.read_text().strip()
        except (FileNotFoundError, OSError):
            return None
        return p if p and os.path.isdir(p) else None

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
        if c.permission_prompt:
            cmd += ["--permission-prompt-tool", "stdio"]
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
        logger.info(
            f"[claude] permissions : niveau {self.cfg.permission_mode}, "
            + ("demandes envoyées à la bulle" if self.cfg.permission_prompt else "refus automatique")
        )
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
        # Ouvre le protocole de contrôle comme le SDK (sans attendre la réponse).
        await self._write(
            {
                "type": "control_request",
                "request_id": f"waifu_{next(self._req_ids)}",
                "request": {"subtype": "initialize", "hooks": None},
            }
        )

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
            for t in self._control_tasks.values():
                t.cancel()
            self._control_tasks.clear()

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
            t = msg.get("type")
            if t == "system" and msg.get("subtype") == "init":
                self.session_id = msg.get("session_id")
                self._save_session_id()
            for cb in list(self.listeners):
                try:
                    cb(msg)
                except Exception as e:  # un affichage cassé ne doit pas couper Claude
                    logger.warning(f"[claude] écouteur : {e!r}")
            if t == "control_request":
                rid = msg.get("request_id", "")
                task = asyncio.create_task(self._answer_control(rid, msg.get("request") or {}))
                self._control_tasks[rid] = task
                task.add_done_callback(lambda _t, rid=rid: self._control_tasks.pop(rid, None))
            elif t == "control_cancel_request":
                task = self._control_tasks.pop(msg.get("request_id", ""), None)
                if task:
                    task.cancel()
                continue
            elif t == "control_response":
                resp = msg.get("response") or {}
                fut = self._pending.pop(resp.get("request_id", ""), None)
                if fut and not fut.done():
                    fut.set_result(resp)
                continue
            await self._events.put(msg)

    async def _answer_control(self, request_id: str, req: dict) -> None:
        """Répond à une control_request du CLI (surtout can_use_tool)."""
        try:
            if req.get("subtype") != "can_use_tool":
                raise ValueError(f"requête non gérée : {req.get('subtype')}")
            if self.on_permission is None:
                result = {"behavior": "deny", "message": "Aucune interface pour valider."}
            else:
                result = await self.on_permission(req)
            if result.get("behavior") == "allow":
                result.setdefault("updatedInput", req.get("input") or {})
            response = {"subtype": "success", "request_id": request_id, "response": result}
        except asyncio.CancelledError:
            return  # le CLI a abandonné la demande (interruption)
        except Exception as e:
            response = {"subtype": "error", "request_id": request_id, "error": str(e)}
        try:
            await self._write({"type": "control_response", "response": response})
        except (BrokenPipeError, ConnectionResetError, AssertionError):
            pass

    async def _control(self, request: dict, timeout: float = 10) -> dict:
        """Envoie une control_request et attend la réponse du CLI."""
        if not self.proc or self.proc.returncode is not None:
            raise RuntimeError("Claude Code ne tourne pas")
        rid = f"waifu_{next(self._req_ids)}"
        fut = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        await self._write({"type": "control_request", "request_id": rid, "request": request})
        try:
            resp = await asyncio.wait_for(fut, timeout)
        finally:
            self._pending.pop(rid, None)
        if resp.get("subtype") == "error":
            raise RuntimeError(resp.get("error") or "erreur")
        return resp.get("response") or {}

    async def _read_stderr(self) -> None:
        assert self.proc and self.proc.stderr
        async for line in self.proc.stderr:
            logger.debug(f"[claude:stderr] {line.decode(errors='replace').rstrip()}")

    def _load_session_id(self) -> Optional[str]:
        try:
            return self._session_file().read_text().strip() or None
        except FileNotFoundError:
            return None

    def _save_session_id(self) -> None:
        if not self.session_id:
            return
        f = self._session_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(self.session_id)

    async def _write(self, obj: dict) -> None:
        assert self.proc and self.proc.stdin
        self.proc.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode())
        await self.proc.stdin.drain()

    # ------------------------------------------------------------------ API
    async def ask(self, text: str, images: Optional[list[dict]] = None) -> AsyncIterator[TurnEvent]:
        """Envoie un message et produit le texte au fil de l'eau jusqu'à la fin du tour."""
        async with self._turn_lock:
            self.busy = True
            try:
                async for ev in self._ask(text, images):
                    yield ev
            finally:
                self.busy = False

    async def _ask(self, text: str, images: Optional[list[dict]]) -> AsyncIterator[TurnEvent]:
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
            elif t == "control_request":
                req = msg.get("request") or {}
                if req.get("subtype") == "can_use_tool":
                    yield TurnEvent("permission", req.get("tool_name", "?"), req)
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
        async with self._turn_lock:
            await self.stop()
            self._session_file().unlink(missing_ok=True)
            self.session_id = None
            self.proc = None

    async def set_permission_mode(self, mode: str) -> None:
        """Change le niveau de permission, à chaud si Claude Code tourne."""
        if mode not in PERMISSION_MODES:
            raise ValueError(f"mode inconnu : {mode}")
        self.cfg.permission_mode = mode
        self._mode_path.parent.mkdir(parents=True, exist_ok=True)
        self._mode_path.write_text(mode)
        if self.proc and self.proc.returncode is None:
            await self._control({"subtype": "set_permission_mode", "mode": mode})

    async def set_cwd(self, path: str) -> str:
        """Change de dossier de travail : relance Claude Code (après le tour en cours)
        et reprend la dernière conversation de ce dossier."""
        p = os.path.abspath(os.path.expanduser(path))
        if not os.path.isdir(p):
            raise ValueError(f"dossier introuvable : {p}")
        async with self._turn_lock:
            if p == self.cwd:
                return p
            await self.stop()
            self.proc = None
            self.session_id = None
            self.cfg.cwd = p
            self._cwd_path.parent.mkdir(parents=True, exist_ok=True)
            self._cwd_path.write_text(p)
        return p
