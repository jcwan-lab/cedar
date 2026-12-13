from __future__ import annotations

import sys

if sys.version_info < (3, 9):
    sys.stderr.write(
        "CEDAR CLI requires Python 3.9+ "
        f"(detected {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}).\n"
    )
    raise SystemExit(1)

import argparse
from urllib.request import urlopen

from apps.cli import CLI_VERSION
from apps.cli.client import api_download, api_request
from apps.cli.commands import (
    auth,
    datasets,
    dialogue,
    evaluations,
    health,
    jobs,
    projects,
    runners,
    tasks,
    templates,
    workspace,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cedar", description="CEDAR command-line client")
    parser.add_argument("--version", action="version", version=f"%(prog)s {CLI_VERSION}")
    commands = parser.add_subparsers(dest="command", required=True)

    health.register(commands)
    auth.register(commands)
    workspace.register(commands)
    templates.register(commands)
    projects.register(commands)
    tasks.register(commands)
    dialogue.register(commands)
    datasets.register(commands)
    jobs.register(commands)
    runners.register(commands)
    evaluations.register(commands)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "health":
        return health.run(args, open_url=urlopen)
    if args.command == "login":
        return auth.run_login(args, request_fn=api_request)
    if args.command == "whoami":
        return auth.run_whoami(args, request_fn=api_request)
    if args.command == "logout":
        return auth.run_logout(args, request_fn=api_request)
    if args.command == "workspace":
        if args.workspace_command == "list":
            return workspace.run_list(args, request_fn=api_request)
        if args.workspace_command == "use":
            return workspace.run_use(args, request_fn=api_request)
    if args.command == "template":
        if args.template_command == "list":
            return templates.run_list(args, request_fn=api_request)
        if args.template_command == "publish":
            return templates.run_publish(args, request_fn=api_request)
        if args.template_command == "validate":
            return templates.run_validate(args, request_fn=api_request)
    if args.command == "project":
        if args.project_command == "list":
            return projects.run_list(args, request_fn=api_request)
        if args.project_command == "batches":
            return projects.run_batches(args, request_fn=api_request)
        if args.project_command == "queues":
            return projects.run_queues(args, request_fn=api_request)
        if args.project_command == "overview":
            return projects.run_overview(args, request_fn=api_request)
        if args.project_command == "details":
            return projects.run_details(args, request_fn=api_request)
        if args.project_command == "metrics":
            return projects.run_metrics(args, request_fn=api_request)
        if args.project_command == "exports":
            return projects.run_exports(args, request_fn=api_request)
        if args.project_command == "export":
            return projects.run_export(args, request_fn=api_request, download_fn=api_download)
    if args.command == "task":
        if args.task_command == "claim":
            return tasks.run_claim(args, request_fn=api_request)
        if args.task_command == "submit":
            return tasks.run_submit(args, request_fn=api_request)
        if args.task_command == "review":
            return tasks.run_review(args, request_fn=api_request)
    if args.command == "dialogue":
        if args.dialogue_command == "validate":
            return dialogue.run_validate(args, request_fn=api_request)
        if args.dialogue_command == "diff":
            return dialogue.run_diff(args, request_fn=api_request)
        if args.dialogue_command == "export":
            return dialogue.run_export(args, request_fn=api_request)
    if args.command == "dataset":
        if args.dataset_command == "list":
            return datasets.run_list(args, request_fn=api_request)
        if args.dataset_command == "folders":
            return datasets.run_folders(args, request_fn=api_request)
        if args.dataset_command == "versions":
            return datasets.run_versions(args, request_fn=api_request)
        if args.dataset_command == "version-members":
            return datasets.run_version_members(args, request_fn=api_request)
        if args.dataset_command == "lineage":
            return datasets.run_lineage(args, request_fn=api_request)
        if args.dataset_command == "publish":
            return datasets.run_publish(args, request_fn=api_request)
        if args.dataset_command == "export":
            return datasets.run_export(args, request_fn=api_request, download_fn=api_download)
        if args.dataset_command == "exports":
            return datasets.run_exports(args, request_fn=api_request)
        if args.dataset_command == "export-status":
            return datasets.run_export_status(args, request_fn=api_request, download_fn=api_download)
    if args.command == "job":
        if args.job_command == "list":
            return jobs.run_list(args, request_fn=api_request)
        if args.job_command == "status":
            return jobs.run_status(args, request_fn=api_request)
    if args.command == "runner":
        if args.runner_command == "list":
            return runners.run_runner_list(args, request_fn=api_request)
    if args.command == "model":
        if args.model_command == "list":
            return runners.run_model_list(args, request_fn=api_request)
    if args.command == "eval":
        if args.eval_command == "list":
            return evaluations.run_list(args, request_fn=api_request)
        if args.eval_command == "run":
            return evaluations.run_submit(args, request_fn=api_request)
        if args.eval_command == "status":
            return evaluations.run_status(args, request_fn=api_request)
        if args.eval_command == "report":
            return evaluations.run_report(args, request_fn=api_request)
        if args.eval_command == "report-export":
            return evaluations.run_report_export(args, download_fn=api_download)
        if args.eval_command == "trigger":
            return evaluations.run_trigger(args, request_fn=api_request)
        if args.eval_command == "rerun":
            return evaluations.run_rerun(args, request_fn=api_request)
        if args.eval_command == "cancel":
            return evaluations.run_cancel(args, request_fn=api_request)
        if args.eval_command == "compare":
            return evaluations.run_compare(args, request_fn=api_request)
        if args.eval_command == "pipeline":
            return evaluations.run_pipeline(args, request_fn=api_request)
        if args.eval_command == "logs":
            return evaluations.run_logs(args, request_fn=api_request)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
