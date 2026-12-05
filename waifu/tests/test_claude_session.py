"""python -I tests/test_claude_session.py : teste ClaudeSession avec le faux claude."""
import asyncio, os, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "..", "agent"))
from claude_session import ClaudeSession, ClaudeSessionConfig

async def main():
    state = os.path.join(tempfile.mkdtemp(), "sid")
    cfg = ClaudeSessionConfig(claude_bin=os.path.join(here, "fake_claude.py"), cwd=here,
                              state_file=state, append_system_prompt="Tu es Aiko.")
    s = ClaudeSession(cfg)
    t1 = "".join([e.text async for e in s.ask("bonjour") if e.kind == "text"])
    assert t1 == "[joy] Coucou Wire, tu as dit : bonjour.", t1
    evs = [e async for e in s.ask("utilise un outil")]
    t2 = "".join(e.text for e in evs if e.kind == "text")
    assert "Attends, je regarde ça." in t2 and "SOUS-AGENT" not in t2, t2
    assert any(e.kind == "tool" and e.text == "Read" for e in evs)
    assert evs[-1].kind == "done"
    sid = open(state).read()
    await s.interrupt(); await s.stop()
    s2 = ClaudeSession(cfg)
    assert "--resume" in s2._command() and sid in s2._command()
    assert "--bare" not in s2._command()
    print("OK", t1, "|", t2.replace("\n", " / "))

asyncio.run(main())
