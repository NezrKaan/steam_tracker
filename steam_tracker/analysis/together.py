"""Tracked profiles playing together.

Two kinds of evidence, kept apart because they are not equally strong:

* confirmed - Steam reported both profiles in the same lobby or on the same game server
  at the same time (only some games expose this);
* likely    - the two are friends and played the same game at the same time for at least
  `MIN_OVERLAP`. Playing the same popular game at the same time alone means little, so
  the friendship is required.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..database import PresenceRow
from .hidden import HIDDEN_CLIENT, merge

MIN_OVERLAP = 20 * 60
JOIN = 10 * 60  # spans of one pair this close together form one session


@dataclass
class Span:
    start: float
    end: float
    game: str | None
    basis: str  # lobby | server | game

    @property
    def seconds(self) -> float:
        return max(0.0, self.end - self.start)

    @property
    def confirmed(self) -> bool:
        return self.basis in ("lobby", "server")


@dataclass
class Partner:
    steamid: str
    name: str
    spans: list[Span] = field(default_factory=list)

    @property
    def seconds(self) -> float:
        return sum(s.seconds for s in self.spans)

    @property
    def confirmed_seconds(self) -> float:
        return sum(s.seconds for s in self.spans if s.confirmed)

    @property
    def sessions(self) -> int:
        return len(self.spans)

    @property
    def last(self) -> float | None:
        return max((s.end for s in self.spans), default=None)

    @property
    def games(self) -> list[tuple[str, float]]:
        totals: dict[str, float] = defaultdict(float)
        for s in self.spans:
            totals[s.game or "?"] += s.seconds
        return sorted(totals.items(), key=lambda kv: kv[1], reverse=True)

    @property
    def basis(self) -> str:
        return "confirmed" if any(s.confirmed for s in self.spans) else "likely"

    def to_dict(self) -> dict[str, Any]:
        return {
            "steamid": self.steamid,
            "name": self.name,
            "seconds": round(self.seconds),
            "confirmed_seconds": round(self.confirmed_seconds),
            "sessions": self.sessions,
            "last": self.last,
            "basis": self.basis,
            "games": [{"name": n, "seconds": round(v)} for n, v in self.games[:5]],
            "spans": [
                {"start": s.start, "end": s.end, "game": s.game, "basis": s.basis} for s in self.spans[-200:]
            ],
        }


def lobby_spans(sightings: Sequence[dict[str, Any]], a: str, b: str) -> list[Span]:
    """Times `a` and `b` were seen in the same lobby or on the same server."""
    mine = [s for s in sightings if s["steamid"] == a]
    theirs = [s for s in sightings if s["steamid"] == b]
    spans: list[Span] = []
    for x in mine:
        for y in theirs:
            for basis in ("lobby", "server"):
                if x[basis] and x[basis] == y[basis]:
                    start, end = max(x["start"], y["start"]), min(x["end"], y["end"])
                    # one poll in common still counts: both were seen there at that moment
                    if end >= start:
                        spans.append(Span(start, max(end, start + 1), x["game"] or y["game"], basis))
                    break
    return spans


def _game_intervals(rows: Iterable[PresenceRow]) -> dict[str, list[tuple[float, float]]]:
    out: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for r in rows:
        if r.state != 0 and r.game_id and r.client != HIDDEN_CLIENT:
            out[str(r.game_id)].append((r.started_at, r.ended_at))
    return {k: merge(v, gap=180) for k, v in out.items()}


def same_game_spans(rows_a: Sequence[PresenceRow], rows_b: Sequence[PresenceRow], names: dict[str, str] | None = None) -> list[Span]:
    """Overlapping play of the same game (only meaningful between friends)."""
    names = dict(names or {})
    for r in list(rows_a) + list(rows_b):
        if r.game_id and r.game_name:
            names.setdefault(str(r.game_id), r.game_name)
    ga, gb = _game_intervals(rows_a), _game_intervals(rows_b)
    spans: list[Span] = []
    for game in set(ga) & set(gb):
        for s, e in ga[game]:
            for c, d in gb[game]:
                lo, hi = max(s, c), min(e, d)
                if hi - lo >= MIN_OVERLAP:
                    spans.append(Span(lo, hi, names.get(game, f"App {game}"), "game"))
    return spans


def combine(spans: Iterable[Span]) -> list[Span]:
    """One session per stretch; a confirmed sighting upgrades the overlapping likely span."""
    out: list[Span] = []
    for s in sorted(spans, key=lambda x: (x.start, x.end)):
        last = out[-1] if out else None
        if last and s.start - last.end <= JOIN and (last.game == s.game or not s.game or not last.game):
            last.end = max(last.end, s.end)
            last.game = last.game or s.game
            if s.confirmed and not last.confirmed:
                last.basis = s.basis
        else:
            out.append(Span(s.start, s.end, s.game, s.basis))
    return out


def are_friends(friends: Mapping[str, set[str]], a: str, b: str) -> bool:
    return b in friends.get(a, set()) or a in friends.get(b, set())


def partners(
    steamid: str,
    others: Mapping[str, str],
    rows: Mapping[str, Sequence[PresenceRow]],
    sightings: Sequence[dict[str, Any]],
    friends: Mapping[str, set[str]],
) -> list[Partner]:
    """Tracked profiles `steamid` played with, most time together first.

    others   - {steamid: name} of the other tracked profiles
    rows     - presence per profile (observed rows; inferred hidden play is ignored)
    friends  - friend steamids per tracked profile (from the friends snapshots)
    """
    out = []
    for other, name in others.items():
        if other == steamid:
            continue
        spans = lobby_spans(sightings, steamid, other)
        if are_friends(friends, steamid, other):
            spans += same_game_spans(rows.get(steamid, ()), rows.get(other, ()))
        spans = combine(spans)
        if spans:
            out.append(Partner(other, name, spans))
    return sorted(out, key=lambda p: (p.confirmed_seconds > 0, p.seconds), reverse=True)
