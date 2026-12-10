"""Calibrate the curl alerts against the labels people gave their own filmed sets.

Re-applies the rules (current thresholds, or the ones given with --set) to the per-rep
metrics stored for every labelled set and prints, per alert, how often it agrees with the
labels. Reads the database read-only; prints only counts (no names, no dates).

    uv run python scripts/workout_eval.py
    uv run python scripts/workout_eval.py --set ombro_ajudando=30 --set tronco_balancando=12

A set labelled "ruim" or "roubei" should raise at least one alert; one labelled "boa"
should raise none; "nao_sei" is left out. Labels are per set, not per alert, so an alert's
precision is "of the sets it flagged, how many were bad", and its false-alarm rate is "of
the good sets, how many it flagged". Nothing here changes a threshold: that is a decision
for a person, made in src/grana_mcp/workout/exercises.toml (bumping rules_version), and
CLEAN_POINTS stays off until Gabriel says ok.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from grana_mcp import config
from grana_mcp.workout import rules

BAD = ("ruim", "roubei")
SMALL_SAMPLE = 20  # below this many labelled sets the numbers are anecdotes


def labelled_sets(conn: sqlite3.Connection, exercise: str) -> list[dict[str, Any]]:
    """[{label, reps: [metrics]}] for the labelled sets of ``exercise`` (nao_sei left out)."""
    out = []
    for set_id, label in conn.execute(
        "SELECT id, label FROM workout_set WHERE exercise = ? AND label IN ('boa', 'ruim', "
        "'roubei') ORDER BY id",
        (exercise,),
    ):
        # Each exercise's own metrics are in the JSON since v26; before, only the curl's columns.
        reps = [
            {
                "extension": e,
                "flexion": f,
                **(
                    json.loads(m)
                    if m
                    else {"extension_gap": g, "shoulder_swing": s, "trunk_swing": t}
                ),
            }
            for e, f, g, s, t, m in conn.execute(
                "SELECT extension, flexion, extension_gap, shoulder_swing, trunk_swing, metrics "
                "FROM workout_rep WHERE set_id = ? ORDER BY n",
                (set_id,),
            )
        ]
        out.append({"label": label, "reps": reps})
    return out


def evaluate(sets: list[dict[str, Any]], rule_list: list[dict[str, Any]]) -> dict[str, Any]:
    """Per alert and overall: flagged bad/good sets, precision, recall, false alarms."""
    bad = [s for s in sets if s["label"] in BAD]
    good = [s for s in sets if s["label"] == "boa"]

    def flagged(s: dict[str, Any], keys: set[str]) -> bool:
        return any(set(rules.flags(r, rule_list)) & keys for r in s["reps"])

    def stats(keys: set[str]) -> dict[str, Any]:
        tp = sum(flagged(s, keys) for s in bad)
        fp = sum(flagged(s, keys) for s in good)
        return {
            "bad_flagged": tp,
            "good_flagged": fp,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / len(bad) if bad else None,
            "false_alarm": fp / len(good) if good else None,
        }

    keys = [r["key"] for r in rule_list]
    return {
        "sets": len(sets),
        "bad": len(bad),
        "good": len(good),
        "by_rule": {k: stats({k}) for k in keys},
        "any": stats(set(keys)),
    }


def with_thresholds(rule_list: list[dict[str, Any]], changes: list[str]) -> list[dict[str, Any]]:
    out = [dict(r) for r in rule_list]
    by_key = {r["key"]: r for r in out}
    for change in changes:
        key, _, value = change.partition("=")
        if key not in by_key:
            raise SystemExit(f"alerta desconhecido: {key} (há: {', '.join(by_key)})")
        try:
            by_key[key]["above"] = float(value)
        except ValueError:
            raise SystemExit(f"limite inválido em {change!r}: use alerta=número") from None
    return out


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{round(100 * v)}%"


def report(result: dict[str, Any], rule_list: list[dict[str, Any]]) -> str:
    lines = [
        f"Séries rotuladas: {result['sets']} (ruim/roubei: {result['bad']}, boa: {result['good']})",
    ]
    if result["sets"] < SMALL_SAMPLE:
        lines.append(f"Amostra pequena (< {SMALL_SAMPLE}): não mude limite com base nisso.")
    lines.append("alerta                 limite  precisão  recall  falso alarme")
    above = {r["key"]: r["above"] for r in rule_list}
    rows = [*result["by_rule"].items(), ("qualquer alerta", result["any"])]
    for key, s in rows:
        limit = f"{above[key]:g}" if key in above else ""
        lines.append(
            f"{key:<22} {limit:>6}  {_pct(s['precision']):>8}  {_pct(s['recall']):>6}  "
            f"{_pct(s['false_alarm']):>12}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=None, help="banco (padrão: o do grana)")
    parser.add_argument("--exercise", default="rosca_halter")
    parser.add_argument("--set", action="append", default=[], metavar="ALERTA=LIMITE")
    args = parser.parse_args(argv)
    ex = rules.get(args.exercise)
    if ex is None:
        raise SystemExit(f"exercício sem análise: {args.exercise}")
    path = args.db or config.db_path()
    if not path.exists():
        raise SystemExit(f"banco não encontrado: {path}")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        sets = labelled_sets(conn, args.exercise)
    finally:
        conn.close()
    rule_list = with_thresholds(ex["rules"], args.set)
    print(report(evaluate(sets, rule_list), rule_list))
    return 0


if __name__ == "__main__":
    sys.exit(main())
