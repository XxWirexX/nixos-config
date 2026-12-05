"""Teste les expressions de ClaudeCodeAgent dans un arbre Open-LLM-VTuber patché.

Usage : PYTHONPATH=<arbre olv>/src python tests/test_agent_emotions.py
(l'agent doit avoir été copié dans open_llm_vtuber/agent/agents/).
"""
import asyncio

from open_llm_vtuber.agent.agents import claude_code_agent as cca
from open_llm_vtuber.agent.agents.claude_session import ClaudeSessionConfig, TurnEvent
from open_llm_vtuber.agent.input_types import BatchInput, TextData, TextSource
from open_llm_vtuber.agent.output_types import SentenceOutput
from open_llm_vtuber.config_manager import TTSPreprocessorConfig, TranslatorConfig

TTS_CFG = TTSPreprocessorConfig(
    remove_special_char=True,
    translator_config=TranslatorConfig(translate_audio=False, translate_provider="deeplx"),
)


class FakeModel:
    emo_map = {"neutral": 0, "joy": 3, "smirk": 1, "pensive": 2, "sadness": 4}

    def extract_emotion(self, s):
        out, s = [], s.lower()
        for k, v in self.emo_map.items():
            if f"[{k}]" in s:
                out.append(v)
        return out

    def remove_emotion_keywords(self, s):
        for k in self.emo_map:
            s = s.replace(f"[{k}]", "")
        return s.strip()


class FakeSession:
    def __init__(self, events):
        self.events, self.prompts = events, []

    async def ask(self, prompt, images=None):
        self.prompts.append(prompt)
        for e in self.events:
            yield e


async def run(events, **kw):
    agent = cca.ClaudeCodeAgent(
        live2d_model=FakeModel(), system_prompt="", session_config=ClaudeSessionConfig(),
        segment_method="regex", tts_preprocessor_config=TTS_CFG, **kw,
    )
    agent.session = FakeSession(events)
    batch = BatchInput(texts=[TextData(source=TextSource.INPUT, content="salut")])
    outs = []
    async for item in agent.chat(batch):
        assert isinstance(item, SentenceOutput), item
        async for disp, tts, actions in item:
            outs.append((disp.text, tts, actions.expressions if actions else None))
    return agent, outs


async def main():
    states = {"thinking": "pensive", "tool": "smirk", "error": "sadness"}
    agent, outs = await run([
        TurnEvent("text", "[joy] Coucou "), TurnEvent("text", "Wire !"),
        TurnEvent("text", "\nAttends, je regarde ça.\n"), TurnEvent("tool", "Read", {}),
        TurnEvent("text", "C'est bon."), TurnEvent("done", ""),
    ], state_expressions=states)
    print(outs)
    assert outs[0] == ("", "", [2]), outs[0]                     # réfléchit
    assert outs[1][2] == [3] and "joy" not in outs[1][1]         # balise appliquée, pas lue
    assert outs[1][0] == "Coucou Wire !", outs[1]                # ni affichée
    smirk = [i for i, o in enumerate(outs) if o == ("", "", [1])]
    look = [i for i, o in enumerate(outs) if "regarde" in o[1]]
    assert smirk and look and look[0] < smirk[0], outs          # annonce puis tête « au travail »
    p = agent.session.prompts[0]
    assert "salut" in p and "[joy]" in p and "[pensive]" in p, p  # rappel des balises

    _, outs = await run([TurnEvent("error", "boom")], state_expressions=states)
    assert ("", "", [4]) in outs and any("souci" in o[1] for o in outs), outs

    agent, outs = await run([TurnEvent("text", "Bonjour.")], emotion_reminder=False)
    assert all(o[0] for o in outs), outs                         # pas d'état sans config
    assert "[joy]" not in agent.session.prompts[0]
    print("OK")


asyncio.run(main())
