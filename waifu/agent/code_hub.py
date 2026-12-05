"""Canal entre la session Claude Code et la bulle de chat.

La bulle (fenêtre Electron à part) affiche tout ce que fait Claude Code :
texte en Markdown, blocs de code, diffs, cartes d'outils, réflexion repliée,
et les demandes de permission (Accepter / Refuser). La voix, elle, ne lit que
la conversation (voir claude_code_agent.py).

Transport : socket Unix locale ($XDG_RUNTIME_DIR/waifu/code.sock, droits 0600),
une ligne JSON par message. Un navigateur ne peut pas ouvrir de socket Unix :
aucune page web ne peut donc valider une commande à la place de Wire. C'est le
processus principal d'Electron (waifu-bubble.ts) qui s'y connecte et relaie à
la bulle par IPC.

Messages vers la bulle (champ « t ») :
  status, user, block, text, thinking, tool, tool_result, permission,
  permission_done, done, error, init, clear
Commandes reçues (champ « cmd ») :
  permission {id, decision: allow|allow_always|deny}, set_mode {mode},
  set_cwd {path}, new_conversation, status
"""

from __future__ import annotations

import asyncio
import json
import os
from collections import deque
from pathlib import Path
from typing import Any, Optional, Protocol

try:
    from loguru import logger
except ImportError:  # pragma: no cover
    import logging

    logger = logging.getLogger("code_hub")

MAX_RESULT_CHARS = 4000
MODE_LABELS = {
    "plan": "Lecture seule (plan)",
    "default": "Tout demander",
    "acceptEdits": "Modifs auto, commandes à valider",
}


def default_socket_path() -> str:
    # Même règle que waifu-bubble.ts : $XDG_RUNTIME_DIR, sinon /run/user/<uid>.
    base = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return os.path.join(base, "waifu", "code.sock")


def _result_text(content: Any) -> str:
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        parts = []
        for c in content:
            if isinstance(c, dict) and c.get("type") == "text":
                parts.append(c.get("text", ""))
            elif isinstance(c, dict) and c.get("type") == "image":
                parts.append("[image]")
        text = "\n".join(parts)
    else:
        text = "" if content is None else str(content)
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + f"\n… ({len(text) - MAX_RESULT_CHARS} caractères de plus)"
    return text


def translate(msg: dict) -> list[dict]:
    """Message stream-json brut de `claude` -> événements pour la bulle."""
    t = msg.get("type")
    sub = bool(msg.get("parent_tool_use_id"))
    out: list[dict] = []
    if t == "stream_event":
        if sub:
            return out  # le texte des sous-agents n'est pas affiché
        ev = msg.get("event") or {}
        et = ev.get("type")
        if et == "content_block_start":
            kind = (ev.get("content_block") or {}).get("type")
            if kind in ("text", "thinking"):
                out.append({"t": "block", "kind": kind})
        elif et == "content_block_delta":
            d = ev.get("delta") or {}
            if d.get("type") == "text_delta":
                out.append({"t": "text", "text": d.get("text", "")})
            elif d.get("type") == "thinking_delta":
                out.append({"t": "thinking", "text": d.get("thinking", "")})
    elif t == "assistant":
        for b in (msg.get("message") or {}).get("content") or []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                out.append(
                    {"t": "tool", "id": b.get("id"), "name": b.get("name"),
                     "input": b.get("input") or {}, "sub": sub}
                )
    elif t == "user":
        content = (msg.get("message") or {}).get("content")
        for b in content if isinstance(content, list) else []:
            if isinstance(b, dict) and b.get("type") == "tool_result":
                out.append(
                    {"t": "tool_result", "id": b.get("tool_use_id"),
                     "is_error": bool(b.get("is_error")),
                     "content": _result_text(b.get("content")), "sub": sub}
                )
    elif t == "result":
        out.append(
            {"t": "done", "is_error": bool(msg.get("is_error")),
             "cost": msg.get("total_cost_usd"), "duration_ms": msg.get("duration_ms"),
             "text": str(msg.get("result") or msg.get("subtype") or "") if msg.get("is_error") else ""}
        )
    elif t == "system" and msg.get("subtype") == "init":
        out.append({"t": "init", "model": msg.get("model"), "cwd": msg.get("cwd"),
                    "permission_mode": msg.get("permissionMode")})
    return out


class VoiceFilter:
    """Retire le code du texte qui part en synthèse vocale, au fil du flux.

    Les blocs ``` … ``` disparaissent (la bulle les affiche) ; à la place, une
    phrase d'annonce est dite une fois par tour. Les accents graves du code en
    ligne sont retirés. Les morceaux arrivent coupés n'importe où : on garde en
    réserve ce qui pourrait être le début d'une clôture.
    """

    def __init__(self, announcement: Optional[str] = "Je t'ai mis le code dans la bulle."):
        self.announcement = announcement
        self.reset()

    def reset(self) -> None:
        self.buf = ""
        self.in_fence = False
        self.announced = False

    def feed(self, chunk: str) -> str:
        self.buf += chunk
        out = []
        while True:
            i = self.buf.find("```")
            if not self.in_fence:
                if i < 0:
                    keep = len(self.buf) - len(self.buf.rstrip("`"))
                    out.append(self.buf[: len(self.buf) - keep])
                    self.buf = self.buf[len(self.buf) - keep:]
                    break
                out.append(self.buf[:i])
                self.buf = self.buf[i + 3:]
                self.in_fence = True
                if self.announcement and not self.announced:
                    self.announced = True
                    out.append("\n" + self.announcement + "\n")
            else:
                if i < 0:
                    self.buf = self.buf[-2:]  # peut-être le début de la clôture
                    break
                self.buf = self.buf[i + 3:]
                self.in_fence = False
                # Saute le reste de la ligne de clôture.
                nl = self.buf.find("\n")
                if nl >= 0 and not self.buf[:nl].strip():
                    self.buf = self.buf[nl:]
        return "".join(out).replace("`", "")

    def flush(self) -> str:
        rest = "" if self.in_fence else self.buf.replace("`", "")
        self.reset()
        return rest


class Controller(Protocol):
    def status(self) -> dict: ...
    async def set_mode(self, mode: str) -> None: ...
    async def set_cwd(self, path: str) -> None: ...
    async def new_conversation(self) -> None: ...


class CodeHub:
    def __init__(self) -> None:
        self.path: Optional[str] = None
        self.clients: set[asyncio.StreamWriter] = set()
        self.history: deque[dict] = deque(maxlen=600)
        self.pending: dict[str, asyncio.Future] = {}
        self.controller: Optional[Controller] = None
        self._server: Optional[asyncio.AbstractServer] = None
        self._start_lock: Optional[asyncio.Lock] = None
        self._lock_loop: Optional[asyncio.AbstractEventLoop] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self.path_hint: Optional[str] = None  # code_socket de la config
        self._ids = 0
        self.connect_grace = 15.0  # secondes d'attente d'une bulle avant de refuser

    # ------------------------------------------------------------ serveur
    async def ensure_started(self, path: Optional[str] = None) -> None:
        """Ouvre la socket dans la boucle asyncio EN COURS.

        Open-LLM-VTuber crée l'agent dans une boucle temporaire
        (asyncio.run(server.initialize())) puis sert dans celle d'uvicorn : un
        serveur ouvert dans la première meurt avec elle. On rouvre donc la
        socket dès qu'on est appelé depuis une autre boucle.
        """
        loop = asyncio.get_running_loop()
        if self._server is not None and self._loop is loop:
            return
        if self._start_lock is None or self._lock_loop is not loop:
            self._start_lock = asyncio.Lock()
            self._lock_loop = loop
        async with self._start_lock:
            if self._server is not None and self._loop is loop:
                return
            if self._server is not None:
                logger.info("[bulle] nouvelle boucle asyncio : réouverture du canal code")
                self._server = None
                self.clients.clear()
                for fut in self.pending.values():
                    fut.cancel()
                self.pending.clear()
            self.path = os.path.expandvars(os.path.expanduser(
                path or self.path_hint or default_socket_path()))
            d = Path(self.path).parent
            d.mkdir(parents=True, exist_ok=True)
            os.chmod(d, 0o700)
            Path(self.path).unlink(missing_ok=True)
            self._server = await asyncio.start_unix_server(
                self._client, path=self.path, limit=16 * 1024 * 1024
            )
            self._loop = loop
            os.chmod(self.path, 0o600)
            logger.info(f"[bulle] canal code ouvert : {self.path}")

    async def close(self) -> None:
        if self._server:
            self._server.close()
            self._server = None
        for w in list(self.clients):
            w.close()
        self.clients.clear()

    # ------------------------------------------------------------ diffusion
    def _send(self, w: asyncio.StreamWriter, ev: dict) -> None:
        try:
            w.write((json.dumps(ev, ensure_ascii=False) + "\n").encode())
        except Exception:
            self.clients.discard(w)

    def publish(self, ev: dict, keep: bool = True) -> None:
        if keep:
            self.history.append(ev)
        for w in list(self.clients):
            self._send(w, ev)

    def publish_status(self) -> None:
        if self.controller:
            self.publish({"t": "status", **self.controller.status()}, keep=False)

    def clear(self) -> None:
        self.history.clear()
        self.publish({"t": "clear"}, keep=False)

    # ------------------------------------------------------------ permissions
    async def request_permission(self, req: dict, timeout: float = 600) -> dict:
        """Montre la demande dans la bulle et attend Accepter / Refuser."""
        # La bulle peut être en train de (re)connecter : on lui laisse un moment.
        for _ in range(int(self.connect_grace * 10)):
            if self.clients:
                break
            await asyncio.sleep(0.1)
        logger.info(
            f"[bulle] demande de permission {req.get('tool_name')} "
            f"({len(self.clients)} bulle(s) connectée(s))"
        )
        if not self.clients:
            logger.warning("[bulle] aucune bulle connectée au canal code : refus")
            return {"behavior": "deny",
                    "message": "La bulle n'est pas ouverte : Wire ne peut pas valider. "
                               "Demande-lui de l'ouvrir (Super+Shift+X)."}
        self._ids += 1
        pid = f"p{self._ids}"
        fut = asyncio.get_running_loop().create_future()
        self.pending[pid] = fut
        self.publish(
            {"t": "permission", "id": pid, "tool": req.get("tool_name"),
             "input": req.get("input") or {}, "title": req.get("title"),
             "description": req.get("description") or req.get("decision_reason"),
             "blocked_path": req.get("blocked_path"),
             "can_remember": bool(req.get("permission_suggestions"))}
        )
        decision, result = "deny", None
        try:
            decision = await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            decision = "timeout"
        except asyncio.CancelledError:
            decision = "cancelled"
            raise
        finally:
            self.pending.pop(pid, None)
            self.publish({"t": "permission_done", "id": pid, "decision": decision})
        if decision in ("allow", "allow_always"):
            result = {"behavior": "allow", "updatedInput": req.get("input") or {}}
            if decision == "allow_always" and req.get("permission_suggestions"):
                result["updatedPermissions"] = req["permission_suggestions"]
            return result
        if decision == "timeout":
            return {"behavior": "deny", "message": "Pas de réponse de Wire à temps."}
        return {"behavior": "deny", "message": "Wire a refusé."}

    # ------------------------------------------------------------ clients
    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.clients.add(writer)
        logger.info(f"[bulle] bulle connectée au canal code ({len(self.clients)})")
        if self.controller:
            self._send(writer, {"t": "status", **self.controller.status()})
        for ev in list(self.history):
            self._send(writer, ev)
        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                try:
                    cmd = json.loads(line)
                    await self._command(cmd)
                except Exception as e:
                    logger.warning(f"[bulle] commande refusée : {e!r}")
                    self._send(writer, {"t": "error", "text": str(e)})
        finally:
            self.clients.discard(writer)
            writer.close()
            logger.info("[bulle] bulle déconnectée du canal code")

    async def _command(self, cmd: dict) -> None:
        c = cmd.get("cmd")
        if c == "permission":
            fut = self.pending.get(str(cmd.get("id")))
            decision = cmd.get("decision")
            if decision not in ("allow", "allow_always", "deny"):
                raise ValueError(f"décision inconnue : {decision}")
            if fut and not fut.done():
                fut.set_result(decision)
            return
        if c == "status":
            self.publish_status()
            return
        if not self.controller:
            raise RuntimeError("Claude Code n'est pas encore prêt")
        if c == "set_mode":
            await self.controller.set_mode(str(cmd.get("mode")))
        elif c == "set_cwd":
            await self.controller.set_cwd(str(cmd.get("path") or ""))
        elif c == "new_conversation":
            await self.controller.new_conversation()
        else:
            raise ValueError(f"commande inconnue : {c}")
        self.publish_status()


# Un seul canal par serveur, partagé par les agents (un par client connecté).
hub = CodeHub()
