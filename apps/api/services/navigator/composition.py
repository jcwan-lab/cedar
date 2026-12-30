"""Generate prose from reviewed context and authorized, public tool projections."""

from dataclasses import replace

from apps.api.schemas.navigator import Evidence
from apps.api.schemas.navigator_tools import Decision
from apps.api.services.navigator.catalog import documents, get_feature_guide
from apps.api.services.navigator.gateway import (
    COMPOSE,
    Answer,
    encoded,
    sentences,
    FactAnswer,
    ResponseText,
    Unavailable,
)
from apps.api.services.navigator.structured import StructuredTurn
from apps.api.services.navigator.tools import Result


def compose(turn: StructuredTurn, result: Result, *, private: bool) -> Result:
    """Keep local display values, links and executable controls out of model output."""
    turn.validate("assembling")
    turn.instruction = COMPOSE
    document = {
        key: value
        for key, value in turn.document.items()
        if key
        in (
            "question",
            "page",
            "view",
            "references",
            "preferences",
            "history",
            "recent",
            "knowledge",
            "incomplete_history",
        )
    }
    guides: dict[str, str] = {}
    for feature in result.evidence.features:
        guide = get_feature_guide(turn.scope.allowed, "en", feature.id)
        if not guide:
            raise Unavailable("stale")
        guides[guide.id] = guide.guide
    # An outside-product proposal is only the planner's hypothesis. Let the
    # writer independently compare it with actual visible page documentation.
    alternatives: list[str] = []
    page = turn.ask.page
    if (
        page
        and not private
        and not guides
        and result.tool == "search_capabilities"
        and result.evidence.decision in (Decision.UNSUPPORTED, Decision.UNKNOWN)
    ):
        for doc in documents("en"):
            card = doc.feature
            if (
                card.id in turn.document["features"]
                and card.destination == page.page
                and card.destination in turn.scope.allowed
            ):
                guides[card.id] = card.guide
                alternatives.append(card.id)
        if alternatives:
            document["candidate_sources"] = alternatives
    if result.tool == "get_feature_guide":
        if len(guides) != 1 or private:
            raise Unavailable("invalid_source")
        source, guide_text = next(iter(guides.items()))
        steps = sentences(guide_text)
        if not 1 <= len(steps) <= 12:
            raise Unavailable("invalid_source")
        indices = list(range(len(steps)))
        schema = Answer.model_json_schema()
        schema["properties"]["source"]["enum"] = [source]
        schema["properties"]["steps"].update(
            minItems=len(steps),
            maxItems=len(steps),
            items={"type": "integer", "minimum": 0, "maximum": len(steps) - 1},
        )
        if turn.scope.emit:
            # Check the citation and complete ordered step list before previewing prose.
            fields = schema["properties"]
            schema["properties"] = {
                key: fields[key] for key in ("source", "steps", "markdown")
            }
            schema["required"] = list(schema["properties"])
        turn.schema = schema
        turn.purpose = "answer"
        schema["properties"]["steps"]["description"] = (
            f"All source indices in order: {encoded(indices)}."
        )
        schema["properties"]["markdown"]["description"] = (
            "Answer only what was asked using this guide. Choose a natural structure and level of detail. "
            "Keep all required steps in order. For a short procedure use "
            "the guide's exact sentences when already in the requested language, otherwise translate "
            "each step faithfully. Preserve UI labels and cover relevant alternatives if needed. "
            "Source indices are internal citations, not a mandatory outline."
        )
        turn.document = {
            **document,
            "language": turn.ask.language,
            "source": source,
            "guides": guides,
        }
        response = Answer.model_validate_json(turn.complete(), strict=True)
        turn.validate("assembling")
        if response.steps != indices:
            raise Unavailable("invalid_source")
        return replace(
            result, text=response.explanation(source, turn.ask.language == "zh-CN")
        )
    if guides:
        document["guides"] = guides
    document["language"] = turn.ask.language
    document["source"] = result.tool
    turn.document = document
    turn.purpose = "answer"
    contract = FactAnswer if private else ResponseText
    schema = contract.model_json_schema()
    source_field = schema["properties"]["source"]
    source_field["enum"] = [result.tool, *alternatives]
    if alternatives:
        source_field["description"] = (
            "The proposed unsupported classification is unverified. Check visible guides. "
            "Use a guide ID if it answers the question, otherwise retain the original source."
        )
    if private:
        schema["properties"]["placement"]["description"] = (
            "Position of verified local facts relative to markdown."
        )
        description = (
            "Local facts already answer the question. Return empty markdown for a simple question "
            "or a short heading for multiple results. Never supply instructions, placeholders, "
            "values, names, numbers, links or HTML."
        )
        if result.evidence.decision == Decision.AMBIGUOUS:
            description += " Facts are partial. Ask which unresolved target to use."
    elif result.tool == "get_domain_knowledge":
        description = (
            "Explain the requested idea in the user's language using the supplied knowledge. "
            "Follow the conversation: deepen or rephrase prior explanations as requested. "
            "Use examples when helpful. Do not turn explanations into instructions or invent workspace facts."
        )
    else:
        description = (
            "Use guides for requested UI actions. Include only relevant "
            "alternatives. WEB_ONLY limits execution, not guidance. Observation count measures references, "
            "not population. For confirmation_required explain missing inputs and the preview in "
            "the provided form before manual confirmation."
        )
        if result.tool == "propose_memory":
            description += (
                " Only the user can accept a suggestion. Never imply memory was saved."
            )
    schema["properties"]["markdown"]["description"] = description
    turn.schema = schema
    response = contract.model_validate_json(turn.complete(), strict=True)
    turn.validate("assembling")
    source = result.tool
    if response.source in alternatives:
        guide = get_feature_guide(
            turn.scope.allowed, turn.ask.language, response.source
        )
        if not guide or guide.guide != guides[response.source]:
            raise Unavailable("stale")
        source = guide.id
        result = replace(
            result,
            evidence=Evidence(
                features=[guide],
                requires=[guide.destination],
                concise=True,
            ),
        )
    chinese = turn.ask.language == "zh-CN"
    markdown = (
        response.render(source, chinese, result.text)
        if isinstance(response, FactAnswer)
        else response.checked(source, chinese=chinese)
    )
    return replace(result, text=markdown)
