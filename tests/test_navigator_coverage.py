"""Contracts and evidence checks independent of model wording and real API access."""

import json
from uuid import uuid4

import pytest
from pydantic import ValidationError

from apps.api.db.base import utcnow
from apps.api.enums.navigator import Target
from apps.api.schemas.navigator import EvaluationRef, Evidence
from apps.api.services.navigator.agent import Coverage
from apps.api.services.navigator.parameters import (
    READERS,
    DirectAnswer,
    References,
    Step,
    compile_reads,
    plan_schema,
)
from apps.api.services.navigator.gateway import Payload, Unavailable
from apps.api.services.navigator.natural import Reviewed
from apps.api.services.navigator.registry import TOOLS
from apps.api.services.navigator.tools import Result


def ref() -> EvaluationRef:
    return EvaluationRef(
        task_id=uuid4(),
        attempt_id=uuid4(),
        attempt_number=1,
        model="Synthetic",
        status="succeeded",
        observed_at=utcnow(),
    )


def test_contract_only_exposes_granted_outputs() -> None:
    assert all(
        t.description.strip() and t.description.isascii() for t in TOOLS.values()
    )
    assert set(READERS.values()) <= TOOLS.keys()
    assert all(TOOLS[n].effect == "read" for n in READERS.values())
    current = Reviewed("current", "find Hidden", "find [item]", (("[item]", "Hidden"),))
    schema = plan_schema(
        ["summarize_report", "search_datasets"], ["datasets.create"], current
    )
    props = schema.fields
    assert props["facts"]["items"]["enum"] == ["metrics"]
    assert props["keyword"]["enum"] == ["[item]"]
    assert "Hidden" not in str(schema)
    assert "facts" not in plan_schema(["search_capabilities"], [], current).fields


def test_discovery_contracts_survive_wire_encoding_and_memory_budget() -> None:
    from apps.api.services.navigator.context import Part
    from apps.api.services.navigator.gateway import encoded
    from apps.api.services.navigator.structured import response_hints, schema_units

    tools = ["search_capabilities", "get_feature_guide", "inspect_attempt"]
    planner = plan_schema(
        tools,
        ["datasets.create", "runners.home"],
        Reviewed("current", "example", "example"),
        References(page=True, ordered=2),
        permitted={*tools, "list_runners"},
        creations=("datasets.create",),
        allow_direct=True,
    )
    wire = planner.wire()
    hints = response_hints(wire)
    assert set(hints) == {"call.direct_answer", "finish"}
    assert "call.direct_answer" not in response_hints(
        plan_schema(tools, [], Reviewed("current", "example", "example")).wire()
    )
    definitions = wire["$defs"]
    for branch in wire["properties"]["call"]["anyOf"]:
        for key, spec in branch["properties"].items():
            if "$ref" in spec:
                spec = definitions[spec["$ref"].split("/")[-1]]
            if key in ("tool", "direct_answer"):
                continue
            assert spec["description"], key
            if key == "creation":
                assert spec["properties"]["request_quote"]["description"]
            if key == "action":
                assert spec["enum"] == ["list_runners"]

    before = schema_units(wire)
    wire["properties"]["remember"] = {"type": "object"}
    wire["properties"]["recall"] = {"type": "array"}
    after = schema_units(wire)
    assert all(unit.protected and unit.tokens > 0 for unit in after.values())
    assert sum(unit.tokens for unit in after.values()) == len(encoded(wire).encode())
    assert all(before[p] == after[p] for p in after if p != Part.MEMORY)
    assert response_hints(wire) == hints


@pytest.mark.parametrize(
    "payload",
    [
        {"facts": ["model_name", "model_name"]},
        {"facts": []},
        {"facts": ["model_name", "metrics"]},  # metrics reader not granted
        {"facts": ["inputs"], "target": "previous", "positions": [2]},
        {"facts": ["inputs"], "target": "page", "positions": [1, 2]},
        {"facts": ["inputs"], "task_status": "reserved"},
        {"facts": ["inputs"], "purpose": "test"},
        {
            "facts": ["inputs"],
            "creation": {"feature_id": "datasets.create", "request_quote": "create"},
        },
        {"facts": ["inputs"], "keyword": "literal"},
    ],
)
def test_invalid_batches_rejected_before_execution(payload: dict[str, object]) -> None:
    step = Step.model_validate({"tool": "get_evaluation_context", **payload})
    with pytest.raises(Unavailable, match="invalid_tool"):
        compile_reads(step, ["get_evaluation_context"], 3)


def test_bound_requests_and_distinct_outputs_from_one_reader() -> None:
    with pytest.raises(ValidationError):
        Step.model_validate(
            {
                "tool": "inspect_attempt",
                "facts": ["failure", "inputs", "model_name", "metrics"],
            }
        )
    with pytest.raises(ValidationError):
        Step.model_validate({"tool": "inspect_attempt", "facts": ["create_dataset"]})
    step = Step(
        tool="get_evaluation_context", facts=["model_name", "inputs"], finish=True
    )
    with pytest.raises(Unavailable):
        compile_reads(step, list(TOOLS), 1)
    first, second = compile_reads(step, list(TOOLS), 2)
    assert first.tool == second.tool and first.identity() != second.identity()
    with pytest.raises(Unavailable):
        compile_reads(
            Step(tool="search_capabilities", facts=["inputs"]), list(TOOLS), 3
        )


def test_incomplete_answer_retains_verified_facts_and_flags_missing_values() -> None:
    target = ref()
    ev = Evidence(evaluations=[target])
    plan = Step(
        tool="get_evaluation_context", facts=["model_name", "metrics"], finish=True
    )
    first, second = compile_reads(plan, list(TOOLS), 3)
    coverage = Coverage(requested=set(plan.facts))
    model = Result("Model X", ev, first.tool)
    assert coverage.record(first, model, [target], None)
    assert coverage.finish([model], False).evidence.decision == "UNAVAILABLE"
    report = Result("No values", ev, second.tool, available=False)
    assert not coverage.record(second, report, [target], None)
    partial = coverage.finish([model, report], True)
    assert (
        "Model X" in partial.text and "指标" in partial.text and not partial.available
    )
    assert partial.evidence.decision == "UNAVAILABLE" and coverage.verified == {
        "model_name"
    }


def test_each_cannot_drop_reorder_or_replace_an_attempt() -> None:
    first, second = ref(), ref()
    step = Step(
        tool="inspect_attempt", facts=["failure"], target=Target.ALL, finish=True
    )
    coverage = Coverage(requested={"failure"})
    for refs in (
        [first],
        [second, first],
        [first, second.model_copy(update={"attempt_id": uuid4()})],
    ):
        with pytest.raises(Unavailable, match="invalid_source"):
            coverage.record(
                step,
                Result("Partial", Evidence(evaluations=refs), step.tool),
                [first, second],
                None,
            )
    result = Result("Both", Evidence(evaluations=[first, second]), step.tool)
    assert coverage.record(step, result, [first, second], None)
    assert coverage.finish([result], True) == result
    with pytest.raises(Unavailable):
        coverage.record(step, result, [first, second], None)


def test_several_measures_share_one_fact_and_one_reader() -> None:
    step = Step(tool="summarize_report", facts=["metrics"], metric_keys=["WER", "CER"])
    assert compile_reads(step, list(TOOLS), 3) == [
        step.model_copy(update={"finish": True})
    ]
    with pytest.raises(Unavailable):
        compile_reads(
            Step(
                tool="summarize_report", facts=["metrics"], metric_keys=["WER", "WER"]
            ),
            list(TOOLS),
            3,
        )
    with pytest.raises(Unavailable):
        compile_reads(
            Step(tool="summarize_report", facts=["metrics", "metrics"]), list(TOOLS), 3
        )
    with pytest.raises(ValidationError):
        Step.model_validate(
            {
                "tool": "summarize_report",
                "facts": ["metrics"],
                "metric_keys": ["invented"],
            }
        )


def test_listing_survives_follow_up_clarification_and_keeps_its_filter() -> None:
    from apps.api.schemas.navigator import Search
    from apps.api.services.navigator.agent import partial_answer, combine

    refs = [ref(), ref()]
    listing = Result(
        "Runs",
        Evidence(
            ordered=True,
            search=Search(kind="evaluations", failed=True),
            evaluations=refs,
            more=True,
        ),
        "list_workflow_tasks",
    )
    answer = partial_answer(
        [listing], Result("Choose one", Evidence(), "resolve_reference")
    )
    assert (
        answer.evidence.ordered
        and answer.evidence.more
        and answer.evidence.search
        and answer.evidence.search.failed
    )
    assert answer.evidence.evaluations == refs and "Choose one" in answer.text
    details = Result("Failures", Evidence(evaluations=refs), "inspect_attempt")
    assert combine([listing, details]).evidence.evaluations == refs
    with pytest.raises(Unavailable, match="invalid_source"):
        combine(
            [
                listing,
                Result(
                    "Different run", Evidence(evaluations=[ref()]), "inspect_attempt"
                ),
            ]
        )


def test_target_choices_follow_visible_references() -> None:
    current = Reviewed("current", "query", "query", ())

    def properties(refs: References) -> Payload:
        schema = plan_schema(["inspect_attempt"], [], current, refs)
        assert "$ref" not in str(schema.fields)
        props = schema.fields
        assert "purpose" not in props and "metric_keys" not in props
        return props

    single = properties(References(previous=1))
    assert single["target"]["enum"] == ["unresolved", "previous"]
    assert "positions" not in single and "list_reference" not in single
    page = properties(References(page=True))
    assert page["target"]["enum"] == ["unresolved", "page"]
    assert "positions" not in page
    both = properties(References(page=True, previous=2, ordered=2))
    assert both["target"]["enum"] == ["unresolved", "page", "list", "all"]
    assert {
        "positions",
        "list_reference",
        "position_quote",
    } <= both.keys()
    assert "all" not in properties(References(ordered=4))["target"]["enum"]
    assert properties(References())["target"]["enum"] == ["unresolved"]


@pytest.mark.parametrize(
    "params",
    [
        {"target": "page", "positions": [2]},
        {"target": "previous", "positions": [1]},
        {"target": "all", "positions": [1]},
        {"list_reference": "list"},
        {"target": "unresolved", "positions": [1, 2]},
        {"each_result": True},
        {"yesterday": True},
    ],
)
def test_incompatible_reference_arguments(params: dict[str, object]) -> None:
    step = Step.model_validate(
        {"tool": "inspect_attempt", "facts": ["failure"], **params}
    )
    with pytest.raises(Unavailable, match="invalid_tool"):
        compile_reads(step, ["inspect_attempt"], 3)


def test_model_cannot_supply_raw_target_or_legacy_switches() -> None:
    for arg in ({"target": str(uuid4())}, {"previous": True}, {"each": True}):
        with pytest.raises(ValidationError):
            Step.model_validate(
                {"tool": "inspect_attempt", "facts": ["failure"], **arg}
            )


@pytest.mark.parametrize(
    "positions", [[], [1, 1], [0], [11], [True], ["1"], [1.0], [1, 2, 3, 4]]
)
def test_invalid_ordered_positions(positions: list[object]) -> None:
    with pytest.raises(ValidationError):
        Step.model_validate({"tool": "inspect_attempt", "positions": positions})


def test_positions_preserve_direction_and_reject_replaced_fields() -> None:
    step = Step(tool="compare_runs", positions=[2, 1], facts=["comparison"])
    assert compile_reads(step, ["compare_runs"], 3)[0].positions == [2, 1]
    assert (
        step.identity()
        != Step(tool="compare_runs", positions=[1, 2], facts=["comparison"]).identity()
    )
    for field in ("position", "second_position", "create_request"):
        with pytest.raises(ValidationError):
            Step.model_validate(
                {
                    "tool": "inspect_attempt",
                    field: 1 if field != "create_request" else "Create",
                }
            )


@pytest.mark.parametrize(
    "creation",
    [
        {},
        {"feature_id": "datasets.create"},
        {"request_quote": "create"},
        {"feature_id": "datasets.create", "request_quote": "  "},
        {"feature_id": "datasets.delete", "request_quote": "delete it"},
        {
            "feature_id": "projects.create",
            "request_quote": "create it",
            "confirm": True,
        },
    ],
)
def test_invalid_creation_arguments(creation: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Step.model_validate({"tool": "search_capabilities", "creation": creation})


def test_creation_schema_requires_visible_feature_and_operation() -> None:
    current = Reviewed("current", "create", "create", ())
    features = ["datasets.create", "evaluations.create", "datasets.freeze"]
    available = ["search_capabilities", "get_feature_guide"]
    assert "creation" not in plan_schema(available, features, current).fields
    schema = plan_schema(
        available,
        features,
        current,
        creations=("evaluations.create", "projects.create"),
    )
    creation = schema.fields["creation"]
    assert "$ref" not in str(schema)
    assert set(creation["required"]) == {"feature_id", "request_quote"}
    assert creation["properties"]["feature_id"]["enum"] == ["evaluations.create"]
    assert creation["additionalProperties"] is False
    assert schema.fields["feature_id"]["enum"] == features
    request = {"feature_id": "evaluations.create", "request_quote": "create"}
    for extra in (
        {"tool": "get_feature_guide"},
        {"feature_id": "datasets.create"},
        {"facts": ["inputs"]},
        {"target": "page"},
        {"positions": [1]},
    ):
        step = Step.model_validate(
            {"tool": "search_capabilities", "creation": request, **extra}
        )
        with pytest.raises(Unavailable):
            compile_reads(step, available, 3)


def test_per_tool_schema_and_execution_use_the_same_fields() -> None:
    current = Reviewed("current", "question", "question", ())
    planner = plan_schema(
        sorted(TOOLS),
        ["datasets.create"],
        current,
        References(page=True, ordered=2),
        creations=("datasets.create",),
    )
    schema = planner.wire()
    choice = schema["properties"]["call"]
    assert "type" not in choice
    branches = choice["anyOf"]
    seen = set()
    for branch in branches:
        assert branch["additionalProperties"] is False
        for name in branch["properties"]["tool"]["enum"]:
            signature = (
                name,
                frozenset(branch["properties"]) - {"tool"},
                frozenset(branch["required"]) - {"tool"},
            )
            assert signature not in seen
            seen.add(signature)
    assert set(planner.tools) == set(TOOLS)
    assert seen == {
        (name, frozenset(v.fields), frozenset(v.required))
        for name, spec in planner.tools.items()
        for v in spec.variants()
    }
    assert (
        "search_capabilities",
        frozenset({"creation"}),
        frozenset({"creation"}),
    ) in seen
    assert not any({"feature_id", "creation"} <= fields for _, fields, _ in seen)
    assert "failed" not in planner.tools["inspect_attempt"].fields
    assert "failed" in planner.tools["list_workflow_tasks"].fields
    assert set(planner.tools["resolve_reference"].fields).isdisjoint(
        {"facts", "failed", "outputs"}
    )
    assert set(planner.tools["search_datasets"].fields) == {
        "keyword",
        "purpose",
        "exclude",
    }
    assert not planner.tools["create_dataset"].fields

    def parse(call: Payload) -> Step:
        return planner.parse(json.dumps({"call": call, "finish": True}))

    for params in (
        {"failed": True},
        {"failed": False},
        {"yesterday": True},
        {"creation": {}},
        {"purpose": "test"},
        {"facts": ["failure"]},
    ):
        with pytest.raises(Unavailable, match="invalid_tool"):
            parse({"tool": "inspect_attempt", **params})
    assert parse({"tool": "list_workflow_tasks", "failed": True}).failed
    assert parse({"tool": "inspect_attempt", "outputs": ["inputs"]}).facts == [
        "failure",
        "inputs",
    ]
    assert parse(
        {"tool": "compare_runs", "positions": [2, 1], "outputs": ["model_name"]}
    ).facts == ["comparison", "model_name"]
    assert parse({"tool": "inspect_attempt", "outputs": ["failure"]}).facts == [
        "failure"
    ]
    assert parse({"tool": "compare_runs", "outputs": ["comparison"]}).facts == [
        "comparison"
    ]
    assert parse(
        {
            "tool": "get_evaluation_context",
            "detail": "inputs",
            "outputs": ["inputs", "model_name"],
        }
    ).facts == ["inputs", "model_name"]
    with pytest.raises(Unavailable):
        compile_reads(
            parse({"tool": "inspect_attempt", "outputs": ["failure", "failure"]}),
            list(TOOLS),
            3,
        )
    with pytest.raises(Unavailable):
        parse({"tool": "get_evaluation_context", "detail": "dataset_version"})
    with pytest.raises(Unavailable):
        parse({"tool": "resolve_reference", "facts": ["failure"]})
    with pytest.raises(Unavailable):
        parse({"tool": "get_evaluation_context"})
    with pytest.raises(Unavailable):
        parse({"tool": "fake"})
    with pytest.raises(Unavailable):
        planner.parse('{"tool":"search_datasets","finish":true}')
    with pytest.raises(Unavailable):
        parse({"tool": "get_feature_guide"})
    with pytest.raises(Unavailable):
        parse({"tool": "inspect_attempt", "outputs": "metrics"})
    with pytest.raises(Unavailable):
        parse({"tool": "inspect_attempt", "target": None})


def test_discovery_requires_a_single_explicit_selector() -> None:
    from apps.api.services.navigator.discovery import directory

    allowed = {"search_capabilities", "get_project_overview", "list_step_assignments"}
    schema = plan_schema(
        ["search_capabilities", "list_step_assignments"],
        ["projects.progress", "projects.home"],
        Reviewed("current", "question", "question"),
        permitted=allowed,
    )
    assert directory(schema.fields["action"]["enum"]) == {
        "projects": ["get_project_overview"]
    }

    def read(**options: object) -> Step:
        call = dict(tool="search_capabilities", **options)
        return schema.parse(json.dumps({"call": call, "finish": True}))

    assert read(reason="outside_product").feature_id is None
    assert read(action="get_project_overview").action == "get_project_overview"
    assert read(module="projects").module == "projects"
    for invalid in (
        {},
        {"reason": "unknown"},
        {"action": "list_step_assignments"},
        {"action": "list_runners"},
        {"reason": "outside_product", "module": "projects"},
    ):
        with pytest.raises(Unavailable):
            read(**invalid)


def test_roster_requires_a_quote_not_a_boolean() -> None:
    current = Reviewed("current", "List members", "List members")
    planner = plan_schema(["list_workspace_members"], [], current)

    def parse(**fields: object) -> Step:
        return planner.parse(
            json.dumps(
                {"call": dict(tool="list_workspace_members", **fields), "finish": True}
            )
        )

    assert parse().roster_quote is None
    assert parse(roster_quote="List members").roster_quote == "List members"
    with pytest.raises(Unavailable):
        parse(include_names=True)
    with pytest.raises(ValidationError):
        parse(roster_quote="")


def test_direct_answer_is_exclusive_and_initial_only() -> None:
    question = Reviewed("current", "Hello", "Hello")
    planner = plan_schema(["get_page_context"], [], question, allow_direct=True)
    next_step = plan_schema(["get_page_context"], [], question)
    raw = json.dumps({"call": {"direct_answer": "Welcome!"}, "finish": True})
    assert planner.parse(raw) == DirectAnswer(direct_answer="Welcome!")
    expanded = "解释" * 600
    assert planner.parse(
        json.dumps({"call": {"direct_answer": expanded}, "finish": True})
    ) == DirectAnswer(direct_answer=expanded)
    with pytest.raises(Unavailable):
        next_step.parse(raw)
    for body in (
        {"direct_answer": ""},
        {"direct_answer": " "},
        {"direct_answer": "x" * 1201},
        {"direct_answer": 4},
        {"direct_answer": "Hello", "tool": "get_page_context"},
        {"direct_answer": "Hello", "confirmed": True},
        {"direct_answer": "Hello", "feature_id": "acl.members"},
    ):
        with pytest.raises((ValidationError, Unavailable)):
            planner.parse(json.dumps({"call": body, "finish": True}))
    with pytest.raises(Unavailable):
        planner.parse(json.dumps({"call": {"direct_answer": "Hello"}, "finish": False}))


def test_domain_knowledge_is_scoped_and_not_a_write() -> None:
    from apps.api.enums.navigator import Destination as D
    from apps.api.services.navigator import knowledge

    assert set(knowledge.TOPICS) == set(D)
    assert all(t.explanation.isascii() for t in knowledge.TOPICS.values())
    name = "get_domain_knowledge"
    assert TOOLS[name].effect == "read" and TOOLS[name].origin == "navigator_native"
    visible = {D.RUNNERS, D.DATASETS}
    assert set(knowledge.index(visible)) == visible
    schema = plan_schema(
        [name], ["runners.home", "datasets.home"], Reviewed("current", "why", "why")
    )
    assert schema.fields["topics"]["items"]["enum"] == ["datasets", "runners"]

    def read(**values: object) -> Step | DirectAnswer:
        return schema.parse(
            json.dumps(dict(call=dict(tool=name, **values), finish=True))
        )

    item = read(topics=["datasets", "runners"])
    assert isinstance(item, Step)
    assert list(knowledge.lookup(visible, item.topics)) == ["datasets", "runners"]
    with pytest.raises(ValueError):
        knowledge.lookup({D.RUNNERS}, item.topics)
    for invalid in (
        {},
        {"topics": []},
        {"topics": ["runners", "acl"]},
        {"topics": ["datasets", "datasets"]},
        {"topics": "runners"},
        {"topics": ["datasets"], "feature_id": "datasets.home"},
    ):
        with pytest.raises((Unavailable, ValidationError)):
            read(**invalid)
