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
DAYS_HELP = (
    "days: lista de {weekday 0=seg..6=dom, name ('Treino A', opcional), exercises: [{key "
    "(chave de exercise_catalog), exercise (nome; opcional com key), sets (1-12), reps_min e "
    "reps_max (faixa de reps), note (curta, opcional), superset (mesmo rótulo = feitos em "
    "sequência, dividindo o descanso)}]}."
)
FLOW = (
    "Para montar um plano: 1) training_profile; 2) pergunte o que faltar e salve com "
    "set_training_profile; 3) leia training_guidelines e exercise_catalog filtrado pelo "
    "equipamento; 4) proponha; 5) rode check_workout_plan e corrija os erros; 6) mostre o "
    "plano, o tempo estimado e o porquê de cada escolha citando a diretriz; 7) só grave com "
    "set_workout_plan depois de um 'ok' explícito. Com dor, lesão ou condição de saúde: "
    "exclua os exercícios, sugira procurar um profissional e nunca monte plano 'terapêutico'."
)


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
        "substituindo o anterior. " + DAYS_HELP + " Dia fora da lista é descanso; days [] "
        "apaga o plano. Se a pessoa tem perfil de treino, o plano passa antes pelo mesmo "
        "validador de check_workout_plan: com erro não salva; os avisos voltam na resposta. "
        "Só salve depois de um 'ok' explícito da pessoa ao plano mostrado." + NOTE,
    )
    def set_workout_plan(person: str, days: list[dict[str, Any]]) -> dict[str, Any]:
        return _safe(lambda: w.set_workout_plan(person, days))

    @server.tool(
        annotations=_RO,
        description="Confere um plano proposto contra o perfil de treino da pessoa e as "
        "diretrizes, sem salvar. " + DAYS_HELP + " Devolve errors (exercício fora do catálogo "
        "ou sem o equipamento, dia indisponível, tempo acima do combinado), warnings (volume e "
        "frequência por grupo, exercício evitado, volume alto para iniciante), minutos "
        "estimados por dia e séries por grupo na semana. " + FLOW,
    )
    def check_workout_plan(person: str, days: list[dict[str, Any]]) -> dict[str, Any]:
        return _safe(lambda: w.check_workout_plan(person, days))

    @server.tool(
        annotations=_RW,
        description="Cria/atualiza o perfil de treino de uma pessoa (person: nome); mande só o "
        "que mudar. goal: hipertrofia, forca ou saude; days: dias disponíveis (0=seg..6=dom); "
        "minutes: minutos por sessão (10-240); equipment: chaves (academia = tudo; halteres, "
        "barra, banco, polia, maquinas, kettlebell, elasticos, barra_fixa, paralelas, "
        "peso_corporal); level: iniciante, intermediario ou avancado; likes e avoid: chaves de "
        "exercise_catalog; priorities: grupos (peito, costas, ombros, biceps, triceps, "
        "quadriceps, posteriores_coxa, gluteos); restrictions: texto curto (dado de saúde: só "
        "o necessário). Pergunte o que faltar." + NOTE,
    )
    def set_training_profile(
        person: str,
        goal: str | None = None,
        days: list[int] | None = None,
        minutes: int | None = None,
        equipment: list[str] | None = None,
        level: str | None = None,
        likes: list[str] | None = None,
        avoid: list[str] | None = None,
        priorities: list[str] | None = None,
        restrictions: str | None = None,
    ) -> dict[str, Any]:
        return _safe(
            lambda: w.set_training_profile(
                person,
                goal=goal,
                days=days,
                minutes=minutes,
                equipment=equipment,
                level=level,
                likes=likes,
                avoid=avoid,
                priorities=priorities,
                restrictions=restrictions,
            )
        )

    @server.tool(
        annotations=_RO,
        description="Perfil de treino de uma pessoa (padrão: quem está conversando): objetivo, "
        "dias e minutos disponíveis, equipamento, nível, preferências, exercícios evitados, "
        "prioridades e restrições (dado de saúde: use só para montar ou revisar o plano), e "
        "'missing' com o que falta perguntar. " + FLOW,
    )
    def training_profile(person: str | None = None) -> dict[str, Any]:
        return _safe(lambda: w.training_profile(person))

    @server.tool(
        annotations=_RO,
        description="Catálogo de exercícios (nomes em pt-BR) com a key, o equipamento "
        "(alternativas; [] = peso corporal), multiarticular/isolado, nível e músculos. "
        "equipment: lista de chaves que a pessoa tem (filtra o que ela consegue fazer); "
        "muscle: grupo ou músculo principal. Use só exercícios daqui no plano.",
    )
    def exercise_catalog(
        equipment: list[str] | None = None, muscle: str | None = None
    ) -> dict[str, Any]:
        return _safe(lambda: w.exercise_catalog(equipment, muscle))

    @server.tool(
        annotations=_RO,
        description="Diretrizes baseadas em evidência para montar o plano (texto com as "
        "referências e os números que o validador usa). Leia antes de propor um plano e cite a "
        "diretriz ao explicar cada escolha. Não acrescente regra que não esteja aqui.",
    )
    def training_guidelines() -> dict[str, Any]:
        return _safe(w.training_guidelines)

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


def register_report(server: MCPServer, w: WorkoutTools) -> None:
    """The only tools of a set-report run (web app, when the person asks for the written
    report of one of their own filmed sets): read-only, scoped to that person."""

    @server.tool(
        annotations=_RO,
        description="Uma série filmada da própria pessoa (set_id): exercício, lado, rótulo, "
        "as regras que julgaram a série e, por repetição, as medidas (graus), as fases "
        "(segundos e graus) e os alertas. 'units' explica cada medida. Só séries de quem "
        "pediu o relatório.",
    )
    def workout_set_detail(set_id: int) -> dict[str, Any]:
        return _safe(lambda: w.workout_set_detail(set_id))

    @server.tool(
        annotations=_RO,
        description="Diretrizes baseadas em evidência do treino (com referências), inclusive "
        "o que não vira alerta nem tira ponto. Não acrescente regra que não esteja aqui.",
    )
    def training_guidelines() -> dict[str, Any]:
        return _safe(w.training_guidelines)
