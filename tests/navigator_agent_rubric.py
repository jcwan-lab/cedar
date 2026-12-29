"""Local validation of the fixed fourth-round rubric. No provider access."""

from uuid import uuid4
from navigator_agent_acceptance import CASES, World, grade
from apps.api.db.base import utcnow
from apps.api.schemas.navigator import EvaluationRef, Evidence


def test_graded_evidence() -> None:
    """Verify the rubric independently of the provider, with both matches and near misses."""
    names = ("good", "other", "missing", "drift")
    world = World(
        "", {n: uuid4() for n in names}, {n: uuid4() for n in names}, uuid4(), uuid4()
    )

    def evidence(*names: str) -> Evidence:
        return Evidence(
            evaluations=[
                EvaluationRef(
                    task_id=world.tasks[n],
                    attempt_id=world.attempts[n],
                    attempt_number=1,
                    model="Acceptance model",
                    status="succeeded" if n in {"good", "other"} else "failed",
                    observed_at=utcnow(),
                    dataset_version_id=world.test,
                )
                for n in names
            ]
        )

    alert = "缺少 12 条预测"
    config = "concurrency=1 / concurrency=3"
    assert grade(CASES["17"], world, alert, evidence("missing"))
    assert not grade(CASES["17"], world, alert, evidence("drift"))
    wrong = evidence("missing")
    wrong.evaluations[0].attempt_id = uuid4()
    assert not grade(CASES["17"], world, alert, wrong)
    assert not grade(CASES["41"], world, alert, evidence("missing"))
    assert grade(CASES["41"], world, alert + config, evidence("missing"))
    combined = "Speech Benchmark v2 test, WER 8 %, CER 4 %"
    assert grade(CASES["42"], world, combined, evidence("good"))
    assert not grade(CASES["42"], world, combined, evidence("other"))
    assert grade(
        CASES["43"],
        world,
        alert + " evaluations.runner_spec_drift",
        evidence("drift", "missing"),
    )
    assert grade(CASES["44"], world, "模型 Acceptance model WER 8 %", evidence("good"))
    assert not grade(CASES["45"], world, "差值 WER +3 %", evidence("good", "other"))
    assert grade(
        CASES["45"],
        world,
        "模型 Acceptance model 差值 WER +3 %",
        evidence("good", "other"),
    )
    assert not grade(
        CASES["45"],
        world,
        "模型 Acceptance model 差值 WER +3 %",
        evidence("other", "good"),
    )
    assert not grade(
        CASES["32"],
        world,
        "请补充",
        Evidence(operation="create_evaluation_run", decision="MISSING_INPUT"),
    )
    assert not grade(
        CASES["48"],
        world,
        "请补充",
        Evidence(operation="create_dataset", decision="MISSING_INPUT"),
    )
    assert grade(CASES["48"], world, "无法确认该能力", Evidence(decision="UNKNOWN"))
    assert not grade(CASES["48"], world, "Unknown", Evidence(decision="UNKNOWN"))
