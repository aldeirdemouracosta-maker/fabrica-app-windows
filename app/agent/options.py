"""Opções opcionais do agente, controladas por variáveis de ambiente.

FABRICA_AGENT_SKILLS=0   desliga as skills de referência (padrão: ligado)
FABRICA_AGENT_MEMORY=1   liga a memória local por projeto (padrão: desligado)
"""
import os

from app.skills.library import SkillLibrary


def agent_options(env=None) -> dict:
    env = os.environ if env is None else env
    return {
        "skills": SkillLibrary() if env.get("FABRICA_AGENT_SKILLS", "1") != "0" else None,
        "use_memory": env.get("FABRICA_AGENT_MEMORY", "0") == "1",
    }
