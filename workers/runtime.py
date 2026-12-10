"""Taskiq entry points shared by the worker and the singleton scheduler."""

import logging
import os

from taskiq import TaskiqScheduler
from taskiq.schedule_sources import LabelScheduleSource
from taskiq_aio_pika import AioPikaBroker

broker_url = os.environ.get("CEDAR_BROKER_URL")
if not broker_url:
    raise RuntimeError("Set CEDAR_BROKER_URL to a RabbitMQ connection URL.")

broker = AioPikaBroker(broker_url)
scheduler = TaskiqScheduler(broker=broker, sources=[LabelScheduleSource(broker)])


@broker.task(
    task_name="cedar.health.probe",
    schedule=[{"cron": "* * * * *"}] if os.getenv("CEDAR_SCHEDULER_PROBE") == "1" else [],
)
async def health_probe() -> None:
    """Confirm delivery without writing business data."""
    logging.getLogger(__name__).info("CEDAR scheduler probe received by worker")
