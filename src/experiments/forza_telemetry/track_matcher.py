"""Canonical track name normalization and fuzzy matching against SQLite tracks catalog."""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass

from src.persistence.repositories import TrackRepository

INVALID_RAW_TRACKS = {"", "desconhecido", "n/a", "unknown"}

GENERIC_TRACK_PREFIXES = (
    "circuito cross country de ",
    "circuito cross country no ",
    "circuito cross country da ",
    "cross country de ",
    "cross country no ",
    "cross country da ",
    "corrida mista de ",
    "corrida mista do ",
    "corrida mista da ",
    "circuito de ",
    "circuito da ",
    "circuito do ",
    "sprint de ",
    "sprint da ",
    "sprint do ",
    "trilha de ",
    "trilha da ",
    "trilha do ",
    "investida de ",
    "investida do ",
    "investida da ",
    "perseguicao de ",
    "perseguicao no ",
    "perseguicao na ",
)


def _split_generic_prefix(norm: str) -> tuple[str, str]:
    for prefix in GENERIC_TRACK_PREFIXES:
        if norm.startswith(prefix):
            return prefix.strip(), norm[len(prefix) :].strip()
    return "", norm


def normalize_track_text(text: str) -> str:
    """Normalize track text by stripping accents, lowercasing, and collapsing punctuation."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9]+", " ", ascii_only.lower()).strip()
    return cleaned


def slugify_track_name(name: str) -> str:
    """Generate a stable snake_case slug from a canonical track name."""
    return normalize_track_text(name).replace(" ", "_")


@dataclass
class TrackMatchResult:
    matched: bool
    track_id: int | None = None
    canonical_name: str | None = None
    slug: str | None = None
    confidence: float = 0.0
    match_type: str = "none"


class TrackMatcher:
    """Matches raw OCR track strings against canonical tracks and learned OCR aliases."""

    def __init__(self, track_repo: TrackRepository, fuzzy_threshold: float = 0.78) -> None:
        self.track_repo = track_repo
        self.fuzzy_threshold = fuzzy_threshold
        self._canonical_map: dict[str, dict] = {}
        self._alias_map: dict[str, dict] = {}
        self.reload()

    def reload(self) -> None:
        """Reload canonical tracks and aliases from SQLite."""
        self._canonical_map.clear()
        self._alias_map.clear()

        tracks_by_id: dict[int, dict] = {}
        for track in self.track_repo.list_tracks():
            tracks_by_id[track["id"]] = track
            norm = normalize_track_text(track["name"])
            if norm:
                self._canonical_map[norm] = track

        for alias in self.track_repo.list_aliases():
            track = tracks_by_id.get(alias["track_id"])
            if track:
                self._alias_map[alias["alias_normalized"]] = track

    def match(self, raw_track_name: str | None) -> TrackMatchResult:
        """Resolve a raw OCR track name against canonical names, aliases, and fuzzy matching."""
        norm = normalize_track_text(raw_track_name or "")
        if not norm or norm in INVALID_RAW_TRACKS or len(norm) < 4:
            return TrackMatchResult(matched=False)

        if norm in self._canonical_map:
            track = self._canonical_map[norm]
            return TrackMatchResult(
                matched=True,
                track_id=int(track["id"]),
                canonical_name=track["name"],
                slug=track["slug"],
                confidence=1.0,
                match_type="exact",
            )

        if norm in self._alias_map:
            track = self._alias_map[norm]
            return TrackMatchResult(
                matched=True,
                track_id=int(track["id"]),
                canonical_name=track["name"],
                slug=track["slug"],
                confidence=0.99,
                match_type="alias",
            )

        best_ratio = 0.0
        best_track: dict | None = None
        norm_prefix, norm_core = _split_generic_prefix(norm)
        candidates = list(self._canonical_map.items()) + list(self._alias_map.items())
        for candidate_norm, track in candidates:
            full_ratio = difflib.SequenceMatcher(None, norm, candidate_norm).ratio()
            cand_prefix, cand_core = _split_generic_prefix(candidate_norm)
            if norm_prefix and norm_prefix == cand_prefix and norm_core and cand_core:
                core_ratio = difflib.SequenceMatcher(None, norm_core, cand_core).ratio()
                # Avoid false matches between tracks that only share "Circuito de ..."
                ratio = min(full_ratio, core_ratio)
            else:
                ratio = full_ratio
            if ratio > best_ratio:
                best_ratio = ratio
                best_track = track

        if best_track is not None and best_ratio >= self.fuzzy_threshold:
            return TrackMatchResult(
                matched=True,
                track_id=int(best_track["id"]),
                canonical_name=best_track["name"],
                slug=best_track["slug"],
                confidence=round(best_ratio, 4),
                match_type="fuzzy",
            )

        return TrackMatchResult(matched=False, confidence=round(best_ratio, 4))
