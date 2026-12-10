"""Workout tools: the weekly plan per person, the days done and the score.

Same shape as KitchenTools: compact outputs for the chat, and the web page uses the same
methods. Writes record who asked.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from grana_mcp.kitchen.store import monday, person_id
from grana_mcp.store import db
from grana_mcp.workout import (
    analysis,
    catalog,
    check,
    measures,
    model,
    plan,
    profile,
    rules,
    score,
    sets,
    store,
)
from grana_mcp.workout.store import WorkoutError

NO_PLAN = "combine um plano no chat"
BACK_DAYS = 7  # how far back a workout can be marked


def _units(exercise: str) -> dict[str, str]:
    """What each number of a set of ``exercise`` means, for the written report."""
    ex = rules.get(exercise) or {}
    w = rules.words(exercise if ex else "rosca_halter")
    phases: list[str] = list(w["phases"])
    first, turn, second = phases
    lift, track = phases[int(w["lift"])], str(w["track"])
    joint = str(w["angle"]).lower()
    return {
        "extension, flexion": (
            f"{joint} em graus (180 = reto), no ponto mais esticado e no mais dobrado"
        ),
        **{m: measures.METRICS[m].unit for m in ex.get("metrics", [])},
        "start, end, base_s, ascent_s, top_s, descent_s": (
            f"segundos; fases na ordem do movimento: base (parado na posição inicial), "
            f"{first} (ascent_s), {turn} (top_s), {second} (descent_s)"
        ),
        "ascent_deg, descent_deg": f"graus percorridos na {first} e na {second}",
        "wrist_travel_cm": (
            f"centímetros que o {track} percorreu na {lift} (linha reta); "
            "aproximado, pela altura da pessoa; vazio sem altura, sem as pernas no quadro ou "
            "sem a câmera de lado"
        ),
        "peak_velocity_ms": f"velocidade máxima do {track} na {lift}, em metros por segundo",
        "velocity_loss_pct": (
            f"quanto a última repetição foi mais lenta na {lift} que a mais rápida, em % "
            "(só informação, não é alerta)"
        ),
    }


class WorkoutTools:
    def __init__(
        self,
        db_path: Path,
        today: Callable[[], date],
        actor: Callable[[], str | None] = lambda: None,
    ) -> None:
        self.db_path = db_path
        self.today = today
        self.actor = actor

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = db.connect(self.db_path)
        try:
            yield conn
        finally:
            conn.close()

    def _who(self, person: str | None) -> str:
        who = person or self.actor()
        if not who:
            raise WorkoutError("diga de quem é (person)")
        return who

    def _day(self, day: str | None) -> date:
        today = self.today()
        try:
            d = date.fromisoformat(day) if day else today
        except ValueError:
            raise WorkoutError("day: AAAA-MM-DD") from None
        if not today - timedelta(days=BACK_DAYS) <= d <= today:
            raise WorkoutError(f"day: de hoje até {BACK_DAYS} dias atrás")
        return d

    def _people(self, conn: sqlite3.Connection) -> list[dict[str, Any]]:
        plans = plan.plans(conn)
        return [
            {
                "id": pid,
                "person": name,
                "days": plans.get(pid, []),
                "weekdays": {d["weekday"] for d in plans.get(pid, [])},
            }
            for pid, name in store.people(conn)
        ]

    # --- plan ---

    def set_workout_plan(self, person: str, days: Any) -> dict[str, Any]:
        """Save the plan. With a training profile, the validator runs first: errors refuse
        the plan, warnings come back for the model to explain."""
        parsed = plan.parse(days)
        with self._conn() as conn:
            pid = person_id(conn, person)
            prof = profile.get(conn, pid)
            result = check.check_plan(parsed, prof) if prof else None
            if result and result["errors"]:
                raise WorkoutError("Plano não salvo: " + "; ".join(result["errors"]))
            msg = plan.save(conn, pid, parsed, self.actor())
        out: dict[str, Any] = {"ok": True, "summary": msg}
        if result:
            out["warnings"] = result["warnings"]
            out["minutes_by_day"] = result["minutes_by_day"]
        return out

    def check_workout_plan(self, person: str, days: Any) -> dict[str, Any]:
        parsed = plan.parse(days)
        with self._conn() as conn:
            prof = profile.get(conn, person_id(conn, person))
        if not prof:
            raise WorkoutError("sem perfil de treino: combine antes com set_training_profile")
        return check.check_plan(parsed, prof)

    # --- profile, catalog, guidelines ---

    def set_training_profile(self, person: str, **fields: Any) -> dict[str, Any]:
        with self._conn() as conn:
            msg = profile.set_profile(conn, person, self.actor(), **fields)
        return {"ok": True, "summary": msg}

    def training_profile(self, person: str | None = None) -> dict[str, Any]:
        with self._conn() as conn:
            pid = person_id(conn, self._who(person))
            prof = profile.get(conn, pid)
        if not prof:
            return {
                "person": pid,
                "profile": None,
                "summary": f"{pid} ainda não tem perfil de treino.",
            }
        missing = prof["missing"]
        summary = f"Perfil de treino de {pid}" + (
            f"; falta {', '.join(missing)}." if missing else "."
        )
        return {"person": pid, "profile": prof, "summary": summary}

    def exercise_catalog(
        self, equipment: list[str] | None = None, muscle: str | None = None
    ) -> dict[str, Any]:
        items = list(catalog.exercises().values())
        if equipment is not None:
            have = catalog.available([str(e).strip().lower() for e in equipment])
            items = [e for e in items if catalog.can_do(e, have)]
        if muscle:
            m = muscle.strip().lower()
            muscles = set(catalog.groups().get(m, [m]))
            if not muscles & set(catalog.muscles()):
                raise WorkoutError(
                    "muscle: um grupo (" + ", ".join(catalog.groups()) + ") ou músculo do catálogo"
                )
            items = [e for e in items if muscles & set(e["primary"])]
        out = [
            {
                k: e[k]
                for k in ("key", "name", "equipment", "mechanic", "level", "primary", "secondary")
            }
            for e in items
        ]
        return {
            "exercises": out,
            "groups": catalog.groups(),
            "source": "free-exercise-db (domínio público), nomes e equipamento curados",
            "summary": f"{len(out)} exercício(s).",
        }

    def training_guidelines(self) -> dict[str, Any]:
        return {
            "text": catalog.guidelines_text(),
            "numbers": catalog.guidelines(),
            "summary": "Diretrizes para montar o plano (cite-as ao explicar).",
        }

    def workout_plan(self, person: str | None = None) -> dict[str, Any]:
        """The saved plan of one person, or of everyone in the house."""
        with self._conn() as conn:
            only = person_id(conn, person) if person else None
            people = [p for p in self._people(conn) if only in (None, p["id"])]
        out = [{"person": p["person"], "days": p["days"]} for p in people]
        with_plan = [p["person"] for p in people if p["days"]]
        summary = (
            f"Plano de treino: {', '.join(with_plan)}." if with_plan else "Sem plano de treino."
        )
        return {"people": out, "summary": summary}

    # --- done ---

    def log_workout(
        self,
        done: bool = True,
        person: str | None = None,
        day: str | None = None,
        source: str = "chat",
    ) -> dict[str, Any]:
        """Mark (or unmark) a day as trained. Days outside the plan are kept but score 0."""
        who, when = self._who(person), self._day(day)
        with self._conn() as conn:
            pid = store.set_session(conn, who, when, bool(done), source, self.actor())
            planned = when.weekday() in {d["weekday"] for d in plan.plans(conn).get(pid, [])}
        label = when.strftime("%d/%m")
        if not done:
            return {
                "ok": True,
                "planned": planned,
                "summary": f"Treino de {pid} em {label} desmarcado.",
            }
        extra = "" if planned else " Esse dia não está no plano: fica anotado, mas não soma pontos."
        return {
            "ok": True,
            "planned": planned,
            "summary": f"Treino de {pid} em {label} registrado.{extra}",
        }

    # --- score ---

    def _week(self, conn: sqlite3.Connection, today: date) -> dict[str, Any]:
        people = self._people(conn)
        mon = monday(today)
        done = store.sessions(conn, mon, today)
        runs = score.streaks(conn, people, today)
        rows = []
        for p in people:
            mine = done.get(p["id"], set())
            w = score.person_week(p["weekdays"], mine, mon, today)
            weeks, best = runs[p["id"]]
            rows.append(
                {
                    "id": p["id"],
                    "person": p["person"],
                    "plan": ", ".join(
                        f"{d['day']} {d['name'] or 'treino'} ({len(d['exercises'])} ex.)"
                        for d in p["days"]
                    )
                    or None,
                    "done_days": sorted(mine),
                    **w,
                    "note": None if p["days"] else NO_PLAN,
                    "streak_weeks": weeks,
                    "streak_best": best,
                }
            )
        return {
            "week_score": score.week_score(conn, people, mon, today),
            "last_week_points": score.week_score(
                conn, people, mon - timedelta(days=7), mon - timedelta(days=1)
            )["points"],
            "people": rows,
        }

    def workout_week(self) -> dict[str, Any]:
        """The household's score this week, each person's grade (with where the points came
        from) and streaks in weeks."""
        with self._conn() as conn:
            out = self._week(conn, self.today())
        for p in out["people"]:
            del p["id"]
        s = out["week_score"]
        out["summary"] = (
            f"Treino na semana: {s['points']} de {s['max_so_far']} pontos possíveis até hoje."
        )
        return out

    # --- filmed sets (web page only: never an MCP tool, never in the snapshot) ---

    def _me(self, conn: sqlite3.Connection) -> str:
        who = self.actor()
        if not who:
            raise WorkoutError("só quem está usando o app pode filmar")
        return person_id(conn, who)

    @staticmethod
    def _present(item: dict[str, Any]) -> dict[str, Any]:
        """A set as the person sees it: flag keys become the advice texts."""
        ex = rules.get(item["exercise"]) or {}
        return {
            **item,
            "name": ex.get("name", item["exercise"]),
            "flagged": sum(1 for r in item["reps"] if r["flags"]),
            "velocity_loss_pct": analysis.velocity_loss(item["reps"]),
            "words": rules.words(item["exercise"]) if ex else None,
            "reps": [
                {
                    **r,
                    "flags": [
                        {"key": k, "text": rules.text(item["exercise"], k)} for k in r["flags"]
                    ],
                }
                for r in item["reps"]
            ],
        }

    def preview_set(self, body: Any) -> dict[str, Any]:
        """The same analysis as analyze_set on the frames so far of a set still going on ("ao
        vivo"), for the screen: reps, alerts and ruler. Nothing is stored, no points, the day
        is not marked; the landmarks are dropped like in analyze_set."""
        exercise, frames, fps, width, height = analysis.validate(body)
        with self._conn() as conn:
            pid = self._me(conn)
            ex = rules.get(exercise) or {}
            ref = sets.extension_ref(conn, pid, exercise, int(ex["extension_ref_min_sets"]))
            person_cm = self._height(conn, pid)
        result = analysis.analyze(exercise, frames, fps, width, height, ref, person_cm)
        del frames
        item = {"exercise": exercise, "reps": result["reps"]}
        return {
            "exercise": exercise,
            "reps": self._present(item)["reps"],
            "flagged": sum(1 for r in result["reps"] if r["flags"]),
            "velocity_loss_pct": result["velocity_loss_pct"],
            "words": rules.words(exercise),
        }

    @staticmethod
    def _height(conn: sqlite3.Connection, pid: str) -> float | None:
        row = conn.execute(
            "SELECT height_cm FROM diet_people WHERE person_id = ?", (pid,)
        ).fetchone()
        return float(row[0]) if row and row[0] else None

    def analyze_set(self, body: Any) -> dict[str, Any]:
        """Analyse a set filmed by whoever is using the app (landmarks from the phone). The
        landmarks are only read here: the database gets the per-rep metrics and flags."""
        exercise, frames, fps, width, height = analysis.validate(body)
        today = self.today()
        with self._conn() as conn:
            pid = self._me(conn)
            ex = rules.get(exercise) or {}
            ref = sets.extension_ref(conn, pid, exercise, int(ex["extension_ref_min_sets"]))
            person_cm = self._height(conn, pid)
            result = analysis.analyze(exercise, frames, fps, width, height, ref, person_cm)
            del frames
            day = next(
                (d for d in plan.plans(conn).get(pid, []) if d["weekday"] == today.weekday()),
                None,
            )
            # A declared variant counts as its base exercise for the plan.
            base = rules.base_of(exercise)
            planned = day is not None and any(e["analysis"] == base for e in day["exercises"])
            set_id = sets.save(conn, pid, today, result, planned)
            if planned:
                store.set_session(conn, pid, today, True, "video", self.actor())
            counted = sets.filmed(conn, today, today).get(pid, {}).get(today.isoformat(), [])
            item = next(x for x in sets.mine(conn, pid) if x["id"] == set_id)
        bonus = planned and len(counted) <= score.FILMED_CAP
        tips = rules.next_session_tips(item["reps"], ex["rules"])
        out = {**self._present(item), "next_session": tips, "series": result["series"]}
        points = score.PTS_FILMED if bonus else 0
        if bonus and score.CLEAN_POINTS and not out["flagged"]:
            points += score.PTS_CLEAN
        if bonus:
            why = "série filmada"
        elif planned:
            why = f"já contaram {score.FILMED_CAP} séries filmadas hoje"
        else:
            why = "esse exercício não está no plano de hoje"
        return {**out, "points": points, "points_why": why}

    def delete_set(self, set_id: int) -> None:
        with self._conn() as conn:
            sets.delete(conn, self._me(conn), set_id)

    def label_set(self, set_id: int, value: str | None) -> None:
        with self._conn() as conn:
            sets.label(conn, self._me(conn), set_id, value)

    # --- the written report of a set (only when the person asks for it) ---

    def start_report(self, set_id: int) -> None:
        with self._conn() as conn:
            sets.start_report(conn, self._me(conn), set_id)

    def finish_report(self, set_id: int, text: str | None) -> None:
        with self._conn() as conn:
            sets.finish_report(conn, self._me(conn), set_id, text)

    def workout_set_detail(self, set_id: int) -> dict[str, Any]:
        """One of the person's own filmed sets, for the written report: per rep the metrics,
        the phases and the alerts, plus the rules that judged it. Never someone else's set,
        never landmarks (there are none stored)."""
        with self._conn() as conn:
            found = sets.mine(conn, self._me(conn), set_id)
        if not found:
            raise WorkoutError("série não encontrada")
        item = found[0]
        ex = rules.get(item["exercise"]) or {}
        base = rules.get(rules.base_of(item["exercise"])) or {}
        ignored = [
            {"key": r["key"], "text": r["text"]}
            for r in base.get("rules", [])
            if r["key"] in ex.get("ignores", [])
        ]
        return {
            "exercise": ex.get("name", item["exercise"]),
            "day": item["day"],
            "side": item["side"],
            "label": item["label"],
            "extension_ref": item["extension_ref"],
            "alerts_calibrating": not score.CLEAN_POINTS,
            "rules": [
                {"key": r["key"], "metric": r["metric"], "above": r["above"], "text": r["text"]}
                for r in ex.get("rules", [])
            ],
            "ignored_by_variant": ignored,
            "units": _units(item["exercise"]),
            "velocity_loss_pct": analysis.velocity_loss(item["reps"]),
            "reps": [
                {**r, "flags": [rules.text(item["exercise"], k) for k in r["flags"]]}
                for r in item["reps"]
            ],
        }

    @staticmethod
    def _next_session(
        conn: sqlite3.Connection, pid: str, days: list[dict[str, Any]], today: date
    ) -> dict[str, Any] | None:
        """The person's next planned day after today and, for each exercise with a video
        analysis, up to 3 things to fix from their own last set of it (or of a variant).
        Computed from the stored flags each time; only for the person themselves."""
        by_weekday = {d["weekday"]: d for d in days}
        ahead = next((i for i in range(1, 8) if (today.weekday() + i) % 7 in by_weekday), None)
        if ahead is None:
            return None
        day = by_weekday[(today.weekday() + ahead) % 7]
        items = []
        for e in day["exercises"]:
            if not e["analysis"]:
                continue
            last = sets.last_set(conn, pid, [e["analysis"], *rules.variants(e["analysis"])])
            ex = rules.get(last["exercise"]) if last else None
            if last is None or ex is None:
                continue
            items.append(
                {
                    "exercise": e["exercise"],
                    "set_day": last["day"],
                    "set_name": ex["name"],
                    "tips": rules.next_session_tips(last["reps"], ex["rules"]),
                }
            )
        return {"day": day["day"], "name": day["name"], "in_days": ahead, "items": items}

    # --- web page ---

    def page(self) -> dict[str, Any]:
        """Everything the Treino tab shows. People stay in sign-up order: no ranking."""
        today = self.today()
        mon = monday(today)
        actor = self.actor()
        with self._conn() as conn:
            week = self._week(conn, today)
            plans = {p["id"]: p["days"] for p in self._people(conn)}
            try:
                me = person_id(conn, actor) if actor else None
            except ValueError:  # a web user that isn't a person of the house
                me = None
            mine = [self._present(x) for x in sets.mine(conn, me)] if me else []
            film = sets.filmed(conn, mon, today)
            upcoming = self._next_session(conn, me, plans.get(me, []), today) if me else None
        people = []
        for p in week["people"]:
            days = plans[p["id"]]
            planned = {d["weekday"] for d in days}
            done = set(p["done_days"])
            people.append(
                {
                    "person": p["person"],
                    "me": p["id"] == me,
                    "days": days,
                    "today": next((d for d in days if d["weekday"] == today.weekday()), None),
                    "done_today": today.isoformat() in done,
                    "week": [
                        {
                            "day": plan.DAYS[i],
                            "planned": i in planned,
                            "done": (mon + timedelta(days=i)).isoformat() in done,
                            "today": i == today.weekday(),
                        }
                        for i in range(7)
                    ],
                    "grade": p["grade"],
                    "points": p["points"],
                    "max_so_far": p["max_so_far"],
                    "breakdown": p["breakdown"],
                    "note": p["note"],
                    "streak_weeks": p["streak_weeks"],
                    "streak_best": p["streak_best"],
                    "bonus": score.filmed_bonus(film.get(p["id"], {}))["points"],
                }
            )
        return {
            "today": today.isoformat(),
            "pose": model.status(),
            "my_sets": mine,
            "next_session": upcoming,
            "analyses": {
                key: {
                    "name": ex["name"],
                    **rules.filming(key),
                    "live": rules.live(key),
                    "variants": [
                        {"key": v, "name": rules.exercises()[v]["name"]}
                        for v in rules.variants(key)
                    ],
                }
                for key, ex in rules.exercises().items()
                if ex["base"] == key
            },
            "clean_points": score.CLEAN_POINTS,
            "week_score": week["week_score"],
            "last_week_points": week["last_week_points"],
            "people": people,
        }
