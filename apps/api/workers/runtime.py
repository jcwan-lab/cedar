"""Taskiq entry points shared by the worker and the singleton scheduler."""

from apps.api.core.settings import get_settings
from apps.api.workers.broker import broker, load_all_job_tasks, scheduler

if not get_settings().broker.url:
    raise RuntimeError("Set CEDAR_BROKER_URL to a RabbitMQ connection URL.")

load_all_job_tasks()

__all__ = ["broker", "scheduler"]
