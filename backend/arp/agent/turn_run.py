"""The code route of an agent turn and the params of the `agent_turn` job that runs it (spec job-engine-completion,
slice 2). The API stores a `code` or `plan` turn `running` and queues the job; `arp.runtime.job_handlers.agent_turn`
runs it in `arp worker run` and writes the outcome into the stored turn."""
from __future__ import annotations

from arp.agent import quant_loop
from arp.agent.explorations import ExplorationStore, explore
from arp.agent.router import failed
from arp.agent.skills import Skill
from arp.config import Settings
from arp.core.auth import Principal
from arp.core.errors import NotConfigured


async def run_code(question: str, store: ExplorationStore, settings: Settings, principal: Principal, *,
                   max_turns: int = 1, skill: Skill | None = None) -> dict:
    try:
        if max_turns > 1:
            found = await quant_loop.explore(store, settings, question, principal, max_turns=max_turns, skill=skill)
        else:
            found = await explore(store, settings, question, principal, skill=skill)
    except NotConfigured:
        raise
    except Exception as exc:  # noqa: BLE001 - a model error such as ValidationError or a gateway ClientError is a failed turn
        return failed(f"no code was written for this question: {exc}")
    if found["status"] != "done":
        return {**failed(found["error"]), "exploration_id": found["id"]}
    return {
        "status": "done",
        "result": found["result"],
        "exploration_id": found["id"],
        "narrative": found.get("narrative"),
        "narrative_unverified": list(found.get("narrative_unverified") or []),
    }


def job_params(route: str, turn_id: str, question: str, principal: Principal, settings: Settings, *, max_turns: int,
               skill: Skill | None) -> dict:
    """Everything `run_turn` needs; the settings are the patch `restore_settings` takes."""
    from arp.job_runtime.jobs import settings_patch

    return {"route": route, "turn_id": turn_id, "question": question, "principal": principal.model_dump(mode="json"),
            "settings": settings_patch(settings), "max_turns": max_turns, "skill": skill.id if skill else None,
            "skill_advisory": bool(skill and skill.advisory)}
