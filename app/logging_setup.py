from __future__ import annotations

import logging
import sys
from collections import deque
from datetime import datetime, timezone

ERROR_BUFFER: deque = deque(maxlen=50)


class ErrorBufferHandler(logging.Handler):
    """Oxirgi xatolarni xotirada saqlaydi (monitoring uchun)."""

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno >= logging.ERROR:
            ERROR_BUFFER.append(
                {
                    "time": datetime.fromtimestamp(record.created, timezone.utc),
                    "logger": record.name,
                    "message": record.getMessage()[:500],
                }
            )


def setup_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level)
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"))
    root.addHandler(stream)
    root.addHandler(ErrorBufferHandler())
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
