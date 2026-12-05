"""python -I tests/test_code_hub.py : permissions, dossier de travail, canal bulle, voix sans code."""
import asyncio, json, os, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "..", "agent"))
from claude_session import ClaudeSession, ClaudeSessionConfig
from code_hub import CodeHub, VoiceFilter, translate


def test_voice_filter():
    v = VoiceFilter("Code dans la bulle.")
    chunks = ["Voici :\n``", "`python\nprint(1)\n`", "``\nVoilà, `x` vaut 1."]
    said = "".join(v.feed(c) for c in chunks) + v.flush()
    assert "print" not in said and "`" not in said, said
    assert said.count("Code dans la bulle.") == 1, said
    assert said.startswith("Voici :") and said.rstrip().endswith("Voilà, x vaut 1."), said


async def test_session_and_hub():
    tmp = tempfile.mkdtemp()
    os.environ["XDG_RUNTIME_DIR"] = tmp
    hub = CodeHub()
    hub.connect_grace = 0.3
    await hub.ensure_started()
    assert oct(os.stat(hub.path).st_mode & 0o777) == "0o600"

    cfg = ClaudeSessionConfig(
        claude_bin=os.path.join(here, "fake_claude.py"), cwd=here,
        state_file=os.path.join(tmp, "sid"), cwd_state_file=os.path.join(tmp, "cwd"),
        mode_state_file=os.path.join(tmp, "mode"),
    )
    s = ClaudeSession(cfg)
    s.listeners.append(lambda m: [hub.publish(e) for e in translate(m)])
    s.on_permission = lambda req: hub.request_permission(req, timeout=5)
    assert "--permission-prompt-tool" in s._command()

    # Sans bulle connectée : refus immédiat, Claude continue.
    t = "".join([e.text async for e in s.ask("modifie le fichier") if e.kind == "text"])
    assert t.endswith("Refusé."), t

    # Bulle connectée (comme waifu-bubble.ts) : on accepte « toujours ».
    r, w = await asyncio.open_unix_connection(hub.path)
    seen = []

    async def bubble():
        while True:
            line = await r.readline()
            if not line:
                return
            ev = json.loads(line)
            seen.append(ev)
            if ev["t"] == "permission" and not any(
                e["t"] == "permission_done" and e["id"] == ev["id"] for e in seen
            ):
                assert ev["tool"] == "Edit" and ev["input"]["new_string"] == "x = 2\n"
                w.write((json.dumps({"cmd": "permission", "id": ev["id"], "decision": "allow_always"}) + "\n").encode())
                await w.drain()

    task = asyncio.create_task(bubble())
    await asyncio.sleep(0.1)
    evs = [e async for e in s.ask("modifie le fichier")]
    t = "".join(e.text for e in evs if e.kind == "text")
    assert t.endswith("Modif faite (retenue)."), t
    assert any(e.kind == "permission" for e in evs)
    await asyncio.sleep(0.2)  # laisse la « bulle » lire la socket
    kinds = [e["t"] for e in seen]
    for k in ("tool", "permission", "permission_done", "tool_result", "text", "done"):
        assert k in kinds, (k, kinds)

    # Niveau de permission à chaud (control_request set_permission_mode).
    await s.set_permission_mode("acceptEdits")
    assert open(os.path.join(tmp, "mode")).read() == "acceptEdits"
    try:
        await s.set_permission_mode("bypassPermissions")
        raise AssertionError("mode non autorisé accepté")
    except ValueError:
        pass

    # Changement de dossier : relance dans le nouveau dossier, conversation à part.
    first_sid = s.session_id
    other = tempfile.mkdtemp()
    await s.set_cwd(other)
    assert s.proc is None and s.cwd == other
    [e async for e in s.ask("bonjour")]
    assert s.session_id != first_sid
    assert "--resume" not in s._command() or first_sid not in s._command()
    assert open(os.path.join(tmp, "cwd")).read() == other
    await asyncio.sleep(0.2)
    init = [e for e in seen if e["t"] == "init"]
    assert init[-1]["cwd"] == os.path.realpath(other), init[-1]
    # Au redémarrage du serveur : dossier et niveau retrouvés.
    s2 = ClaudeSession(ClaudeSessionConfig(
        claude_bin=cfg.claude_bin, cwd=here, state_file=cfg.state_file,
        cwd_state_file=cfg.cwd_state_file, mode_state_file=cfg.mode_state_file))
    assert s2.cwd == other and s2.cfg.permission_mode == "acceptEdits"
    assert "--resume" in s2._command()

    await s.stop()
    w.close()
    task.cancel()
    await hub.close()


test_voice_filter()
asyncio.run(test_session_and_hub())
print("OK code_hub")
