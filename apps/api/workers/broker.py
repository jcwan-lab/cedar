"""Shared Taskiq broker and scheduler for both API producers and Worker/Scheduler consumers."""

from taskiq import AsyncBroker, InMemoryBroker, TaskiqScheduler
from taskiq.schedule_sources import LabelScheduleSource
from taskiq_aio_pika import AioPikaBroker

from apps.api.core.settings import get_settings


def create_broker() -> AsyncBroker:
    broker_url = get_settings().broker.url
    if broker_url:
        return AioPikaBroker(broker_url)
    return InMemoryBroker()


broker: AsyncBroker = create_broker()
scheduler = TaskiqScheduler(broker=broker, sources=[LabelScheduleSource(broker)])


def load_all_job_tasks() -> None:
    """Import async and scheduled task modules so every @broker.task registers on the broker."""
    from apps.api.workers import async_tasks as _async_tasks  # noqa: F401
    from apps.api.workers import scheduled as _scheduled  # noqa: F401
