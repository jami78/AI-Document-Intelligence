from celery import Celery

from .config import REDIS_URL
from .database import SessionLocal
from .services import process_document

celery_app = Celery("document_intelligence", broker=REDIS_URL, backend=REDIS_URL)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_reject_on_worker_lost=True,
)


@celery_app.task(name="document_intelligence.process_document")
def process_document_task(document_id: str):
    process_document(document_id, SessionLocal)
