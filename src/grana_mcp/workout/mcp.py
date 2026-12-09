"""MCP registration of the workout tools (weekly plan, days done, score)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from grana_mcp.kitchen.store import KitchenError
from grana_mcp.workout.service import WorkoutTools
from grana_mcp.workout.store import WorkoutError

_RO = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
_RW = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)
NOTE = " Só altere quando a pessoa pedir ou confirmar."


def _safe(fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        return fn()
    except (WorkoutError, KitchenError) as exc:
        raise ToolError(str(exc)) from None
    except (ValueError, TypeError) as exc:
        raise ToolError(f"valor inválido: {exc}") from None


def register(server: MCPServer, w: WorkoutTools) -> None:
    @server.tool(
        annotations=_RW,
        description="Salva o plano de treino SEMANAL de uma pessoa da casa (person: nome), "
        "substituindo o anterior. days: lista de {weekday 0=seg..6=dom, name ('Treino A', "
        "opcional), exercises: [{exercise (nome), sets (1-12), reps_min e reps_max (faixa de "
        "reps, opcionais), note (opcional, curta)}]}. Dia fora da lista é descanso; days [] "
        "apaga o plano. O plano é um modelo que se repete toda semana. Monte junto com a "
        "pessoa, mostre o resumo e só salve depois de um 'ok'." + NOTE,
    )
    def set_workout_plan(person: str, days: list[dict[str, Any]]) -> dict[str, Any]:
        return _safe(lambda: w.set_workout_plan(person, days))

    @server.tool(
        annotations=_RO,
        description="Plano de treino salvo: dias da semana, exercícios, séries e faixa de reps "
        "(person: nome; sem person, de todos da casa).",
    )
    def workout_plan(person: str | None = None) -> dict[str, Any]:
        return _safe(lambda: w.workout_plan(person))

    @server.tool(
        annotations=_RW,
        description="Marca que alguém fez o treino do dia (done=false desmarca). person: padrão "
        "é quem está conversando; day AAAA-MM-DD (padrão hoje, até 7 dias atrás). Só dia que "
        "está no plano soma pontos: treino extra fica anotado e vale 0.",
    )
    def log_workout(
        done: bool = True, person: str | None = None, day: str | None = None
    ) -> dict[str, Any]:
        return _safe(lambda: w.log_workout(done, person, day))

    @server.tool(
        annotations=_RO,
        description="Treino da semana: placar da casa (todos somam juntos; pontos e de onde "
        "vieram, e a semana passada), e de cada pessoa a nota (% dos pontos possíveis até hoje, "
        "com o detalhamento), os dias feitos e a sequência em SEMANAS cumprindo o plano. Não "
        "compare nem ordene as pessoas.",
    )
    def workout_week() -> dict[str, Any]:
        return _safe(w.workout_week)
