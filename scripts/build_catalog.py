"""Build src/grana_mcp/workout/catalog.json from free-exercise-db and our curation.

Usage (the downloaded file is data, never code: run with -I, from outside its folder):

    mkdir -p /tmp/fedb && curl -L -o /tmp/fedb/exercises.json \
        https://raw.githubusercontent.com/yuhonas/free-exercise-db/main/dist/exercises.json
    python3 -I scripts/build_catalog.py /tmp/fedb/exercises.json

free-exercise-db is public domain (Unlicense). Muscles and level come from there; the key,
the pt-BR name, the equipment and missing "mechanic" values come from
scripts/catalog_curation.toml, reviewed by hand.
"""

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CURATION = ROOT / "scripts" / "catalog_curation.toml"
OUT = ROOT / "src" / "grana_mcp" / "workout" / "catalog.json"
SOURCE = "https://github.com/yuhonas/free-exercise-db (Unlicense)"

EQUIPMENT = {"halteres", "barra", "banco", "polia", "maquinas", "kettlebell", "elasticos",
             "barra_fixa", "paralelas", "peso_corporal"}  # fmt: skip
MUSCLES = {
    "chest": "peito",
    "lats": "dorsais",
    "middle back": "costas_medias",
    "shoulders": "ombros",
    "biceps": "biceps",
    "triceps": "triceps",
    "quadriceps": "quadriceps",
    "hamstrings": "posteriores_coxa",
    "glutes": "gluteos",
    "calves": "panturrilhas",
    "abdominals": "abdomen",
    "lower back": "lombar",
    "traps": "trapezio",
    "forearms": "antebracos",
    "adductors": "adutores",
    "abductors": "abdutores",
    "neck": "pescoco",
}
LEVELS = {"beginner": "iniciante", "intermediate": "intermediario", "expert": "avancado"}
MECHANICS = {"compound": "multiarticular", "isolation": "isolado"}


def _equipment(raw: object, key: str) -> list[list[str]]:
    if not isinstance(raw, list) or not raw:
        raise SystemExit(f"{key}: equipment vazio")
    options = raw if all(isinstance(o, list) for o in raw) else [raw]
    out = []
    for opt in options:
        bad = set(opt) - EQUIPMENT
        if bad or not opt:
            raise SystemExit(f"{key}: equipamento desconhecido {sorted(bad)}")
        out.append(sorted(set(opt) - {"peso_corporal"}))  # body weight needs nothing
    return out


def build(
    source: list[dict[str, object]], curation: dict[str, dict[str, object]]
) -> dict[str, object]:
    by_id = {str(x["id"]): x for x in source}
    items = []
    seen = set()
    for sid, cur in curation.items():
        if sid not in by_id:
            raise SystemExit(f"id não encontrado no free-exercise-db: {sid}")
        src = by_id[sid]
        key = str(cur["key"])
        if key in seen:
            raise SystemExit(f"chave repetida: {key}")
        seen.add(key)
        mechanic = cur.get("mechanic") or src.get("mechanic")
        if mechanic not in MECHANICS:
            raise SystemExit(f"{key}: mechanic ausente (complete na curadoria)")
        primary = [MUSCLES[str(m)] for m in src["primaryMuscles"]]  # type: ignore[attr-defined]
        secondary = [
            MUSCLES[str(m)]
            for m in src["secondaryMuscles"]  # type: ignore[attr-defined]
            if MUSCLES[str(m)] not in primary
        ]
        item = {
            "key": key,
            "name": str(cur["name"]),
            "source_id": sid,
            "equipment": _equipment(cur.get("equipment"), key),
            "mechanic": MECHANICS[str(mechanic)],
            "level": LEVELS[str(src["level"])],
            "primary": primary,
            "secondary": secondary,
        }
        if cur.get("analysis"):
            item["analysis"] = str(cur["analysis"])
        items.append(item)
    items.sort(key=lambda i: str(i["key"]))
    return {"source": SOURCE, "exercises": items}


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    source = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    curation = tomllib.loads(CURATION.read_text("utf-8"))
    out = build(source, curation)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(f"{len(out['exercises'])} exercícios -> {OUT.relative_to(ROOT)}")  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
