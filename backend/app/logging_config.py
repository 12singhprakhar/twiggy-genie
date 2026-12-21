import json
import logging
from datetime import UTC, datetime


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(
            {
                "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
                "level": record.levelname,
                "event": record.getMessage(),
                "method": getattr(record, "method", None),
                "status": getattr(record, "status", None),
                "error_type": getattr(record, "error_type", None),
            }
        )


def configure_logging(level: str) -> logging.Logger:
    logger = logging.getLogger("twiggy")
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(level)
    return logger
