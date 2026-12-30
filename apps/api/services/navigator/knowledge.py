"""Reviewed English product concepts. Never index workspace records or developer files."""

from dataclasses import dataclass

from apps.api.enums.navigator import Destination as D


@dataclass(frozen=True)
class Topic:
    title: str
    explanation: str


TOPICS: dict[D, Topic] = {
    D.RUNNERS: Topic(
        "Runner, DAG, model version",
        "A Runner is a reusable workflow definition for running an evaluation. A published Runner "
        "version fixes the pipeline: container images, inputs, outputs and node dependencies. "
        "A DAG is a directed acyclic graph: dependent nodes wait for upstream results and independent "
        "branches can run in parallel. The model version is what is tested; the Runner defines how. "
        "An evaluation task binds a Runner version to a model version and a frozen test dataset version. "
        "For example, a speech recognition pipeline prepares audio and reference transcripts, runs "
        "inference to produce predicted transcripts, then compares predictions with references to "
        "compute word error rate (WER). Another model can use the same pipeline and test set for a fair "
        "comparison. A new Runner version changes future configurations, not earlier attempts.",
    ),
    D.EVALUATIONS: Topic(
        "Evaluation task, attempt, prediction, score",
        "An evaluation task specifies what to test and how: a frozen test set, model version and "
        "published Runner version. An attempt is one execution of that task. A rerun adds a new "
        "attempt under the same task and preserves earlier results. Predictions are per-sample model "
        "outputs; metrics summarize quality for an attempt. For speech recognition, word error rate "
        "(WER) divides substitutions, deletions and insertions by reference word count. A missing score "
        "is not zero. Missing predictions or an unfinished scoring stage are possible causes, not a diagnosis.",
    ),
    D.DATASETS: Topic(
        "Dataset, draft, regression, frozen version, lineage",
        "A dataset groups samples for training or testing. Data regression in CEDAR means bringing "
        "approved annotation revisions into a compatible dataset. A draft can change; a frozen dataset "
        "version pins both the member samples and their exact revisions. Later corrections do not rewrite "
        "old versions. This makes exports and evaluations reproducible. For example, correcting a "
        "transcript in a new draft leaves an earlier test result tied to its original reference. "
        "Lineage explains which source projects and revisions contributed to the data.",
    ),
    D.PROJECTS: Topic(
        "Annotation project, batch, step, assignment",
        "A project organizes annotation work. A batch groups samples under a specific published "
        "template version and workflow. Steps divide work such as annotation, review and acceptance. "
        "Eligibility is assigned to members or groups per step in each batch. For example, a transcript "
        "can be annotated by one group and reviewed by another; a later batch can use different "
        "assignments. By default annotators cannot review their own submissions. Progress depends on "
        "work items reaching their required steps, not just how many drafts have been saved.",
    ),
    D.TASKS: Topic(
        "Annotation tasks: reservations, leases, saving a draft versus submitting for review",
        "A personal task concerns a sample at an eligible workflow step. A reservation holds work "
        "for a member; opening it starts active work. A lease limits who can edit at a given time. "
        "Saving a draft preserves progress without submitting it. Submission passes work to the "
        "next applicable step. Reviewers may approve or return work for correction.",
    ),
    D.TEMPLATES: Topic(
        "Template, version, schema, Dialogue",
        "An annotation template defines the input data, annotation fields, constraints and editor. "
        "A draft is editable. Publishing fixes a version so existing batches keep interpreting their "
        "samples consistently. New batches can use another version. Dialogue is a built-in template "
        "with a dedicated conversation graph editor. A template describes the shape of data, while "
        "a dataset contains actual samples.",
    ),
    D.EXPORTS: Topic(
        "Dataset export, file format, attachments",
        "An export produces a downloadable artifact from a frozen dataset version. The version "
        "determines which sample revisions are included. The format determines how they are encoded "
        "and attachment options control whether associated files are packaged. Generating an export "
        "is an asynchronous job; downloading a finished file does not create a new dataset version.",
    ),
    D.ACL: Topic(
        "Platform account, workspace membership, group, module grant",
        "A platform account identifies a person. Workspace membership connects that account to a "
        "specific workspace. A group organizes members for shared assignments. Module grants govern "
        "access to features; resource scope and per-step assignments can further limit available work. "
        "An account alone does not confer membership, administrative rights or access to every project.",
    ),
    D.JOBS: Topic(
        "Background job, timeline, events",
        "A background job tracks asynchronous processing such as an export. Its timeline records "
        "progress and events so the user can inspect what happened after submission. A job status "
        "describes processing, not model quality or annotation progress. Checking the timeline does "
        "not retry or cancel a job.",
    ),
}


def index(allowed: set[D]) -> dict[str, str]:
    return {key.value: topic.title for key, topic in TOPICS.items() if key in allowed}


def lookup(allowed: set[D], topics: list[D]) -> dict[str, str]:
    """Fail closed on mixed permissions instead of giving an incomplete comparison."""
    if not 1 <= len(topics) <= 3 or len(set(topics)) != len(topics):
        raise ValueError("Invalid knowledge selection")
    if not set(topics).issubset(allowed):
        raise ValueError("Unavailable knowledge topic")
    return {key.value: TOPICS[key].explanation for key in topics}
