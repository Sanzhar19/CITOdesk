"""Дорогие операции выполняются вне GUI-потока."""

from collections.abc import Callable
from dataclasses import dataclass
import logging

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from citodesk.errors import AppError

logger = logging.getLogger(__name__)


class JobSignals(QObject):
    completed = Signal(int, object, object)


class Job(QRunnable):
    def __init__(self, job_id: int, operation: Callable):
        super().__init__()
        self.job_id = job_id
        self.operation = operation
        self.signals = JobSignals()

    @Slot()
    def run(self):
        try:
            result = self.operation()
        except AppError as error:
            self.signals.completed.emit(self.job_id, None, str(error))
        except Exception as error:
            # Не записываем значения форм, пароли и параметры подключения в журнал.
            logger.error("Unexpected operation failure: %s", type(error).__name__)
            self.signals.completed.emit(
                self.job_id, None, "Не удалось завершить операцию. Попробуйте ещё раз."
            )
        else:
            self.signals.completed.emit(self.job_id, result, None)


@dataclass
class PendingJob:
    worker: Job
    success: Callable
    failure: Callable
    finished: Callable


class JobRunner(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.pending: dict[int, PendingJob] = {}
        self.counter = 0

    def submit(
        self,
        operation: Callable,
        success: Callable,
        failure: Callable,
        finished: Callable,
    ):
        self.counter += 1
        worker = Job(self.counter, operation)
        self.pending[self.counter] = PendingJob(worker, success, failure, finished)
        worker.signals.completed.connect(self._complete)
        self.pool.start(worker)

    @Slot(int, object, object)
    def _complete(self, job_id, result, error):
        pending = self.pending.pop(job_id)
        pending.finished()
        if error is None:
            pending.success(result)
        else:
            pending.failure(error)
