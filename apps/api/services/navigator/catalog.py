"""Versioned local product guides. No user data or developer documents are indexed."""

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pydantic import Field, TypeAdapter

from apps.api.core.settings import CEDAR_VERSION
from apps.api.db.serialization import CedarInputSchema
from apps.api.enums.navigator import Destination
from apps.api.schemas.navigator import Feature, Language

ROOT = Path(__file__).parent
VERSION = CEDAR_VERSION


class Entry(CedarInputSchema):
    id: str = Field(pattern=r"^[a-z]+\.[a-z]+$")
    zh: str = Field(min_length=1)
    en: str = Field(min_length=1)
    aliases: list[str] = Field(min_length=1)
    purpose: str | None = Field(
        default=None, min_length=1, max_length=100, pattern=r"^[ -~]+$"
    )


@dataclass(frozen=True)
class Document:
    feature: Feature
    aliases: frozenset[str]
    purpose: str


def normalize(text: str) -> str:
    value = unicodedata.normalize("NFKC", text).casefold()
    value = re.sub(r"\b(a|an|the|my|please|how|can|i|to)\b|一个|一下|这个|的", "", value)
    value = re.sub(r"\b(new|create)\s+annotation\s+(project|template)\b", r"\1 \2", value)
    value = re.sub(r"(创建|新建)标注(模板|项目)", r"\1\2", value)
    return re.sub(r"[^a-z0-9\u3400-\u9fff]", "", value)


@lru_cache(maxsize=2)
def documents(language: Language) -> tuple[Document, ...]:
    # Restrict YAML to its JSON subset so constructors and external references are impossible.
    entries = TypeAdapter(list[Entry]).validate_json((ROOT / "catalog.yaml").read_bytes())
    # Localize navigation labels only. All citations reference one English document.
    header, *sections = (ROOT / "guides" / "en.md").read_text().split("\n## ")
    if header.strip() != f"# CEDAR {VERSION}":
        raise ValueError("Guide version mismatch")
    guides: dict[str, str] = {}
    for section in sections:
        key, _, body = section.partition("\n")
        if (
            key in guides
            or not body.strip()
            or re.search(
                r"[<>]|https?:|\]\(|ignore (all |the )?(previous|prior)|忽略.{0,8}(指令|规则)|javascript:",
                body,
                re.I,
            )
        ):
            raise ValueError("Invalid product guide")
        guides[key] = body.strip()
    if not entries or len(entries) != len(guides) or {e.id for e in entries} != guides.keys():
        raise ValueError("Catalog and guides disagree")
    return tuple(
        Document(
            feature=Feature(
                id=e.id,
                title=e.zh if language == "zh-CN" else e.en,
                guide=guides[e.id],
                destination=Destination(e.id.split(".")[0]),
                related=[
                    item.id
                    for item in entries
                    if item.id != e.id and item.id.split(".")[0] == e.id.split(".")[0]
                ],
                source=f"{VERSION}/en#{e.id}",
            ),
            purpose=e.purpose or e.en,
            aliases=frozenset(filter(None, map(normalize, (e.zh, e.en, *e.aliases)))),
        )
        for e in entries
    )


def search_features(
    allowed: set[Destination], language: Language, query: str, page: Destination | None = None
) -> list[Feature]:
    needle = normalize(query)
    ranked: list[tuple[int, Feature]] = []
    for doc in documents(language):
        target = doc.feature.destination
        if target not in allowed:
            continue
        if not query:
            score = 10 if target == page else 1
        else:
            hits = [term for term in doc.aliases if term in needle]
            if not hits:
                continue
            score = max(len(term) for term in hits) * 5 + int(target == page)
            if needle.startswith(("compare", "比较", "对比")) and needle.startswith(tuple(hits)):
                score += 50
            if needle in hits:
                score += 100
        ranked.append((score, doc.feature))
    ranked.sort(key=lambda item: -item[0])
    if ranked and ranked[0][0] >= 100 and needle:
        return [ranked[0][1]]
    return [feature for _, feature in ranked[:3]]


def get_feature_guide(allowed: set[Destination], language: Language, feature_id: str) -> Feature | None:
    return next(
        (
            doc.feature
            for doc in documents(language)
            if doc.feature.destination in allowed and doc.feature.id == feature_id
        ),
        None,
    )


def history_feature(allowed: set[Destination], card: Feature) -> Feature:
    """Rebuild a legacy Chinese card for display only, before normal access checks."""
    if card.source != f"{VERSION}/zh-CN#{card.id}":
        return card
    current = get_feature_guide(allowed, "zh-CN", card.id)
    if (
        current is None
        or current.destination != card.destination
        or current.title != card.title
        or not set(card.related).issubset(current.related)
    ):
        # Leave unmatched cards for the standard visibility check to reject.
        return card
    return current
