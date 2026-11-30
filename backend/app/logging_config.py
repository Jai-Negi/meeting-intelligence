import json
import logging
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.request_context import get_request_id
from app.tracing import current_trace_ids

# Attributes every LogRecord has. Anything else on a record came from
# logger.info(..., extra={...}) and is written out as its own JSON field.
_STANDARD_RECORD_FIELDS = set(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {"message", "asctime"}

# Third party loggers that are too chatty to be useful. urllib3 is used by the
# trace exporter. httpx and httpcore at
# DEBUG print full HTTP headers, including cookies, so they are held at WARNING.
NOISY_LOGGERS = ("httpx", "httpcore", "multipart", "uvicorn.access", "urllib3")

# Loggers whose records below WARNING are always dropped, even if LOG_LEVELS asks
# for more. This keeps request and response headers out of our logs for good.
HEADER_LEAKING_LOGGERS = ("httpx", "httpcore")


class JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            # Use the time the event happened, not the time it was formatted
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        for key, value in record.__dict__.items():
            if key not in _STANDARD_RECORD_FIELDS:
                log_entry[key] = value

        if record.exc_info:
            log_entry["exception"] = self.formatException(record.exc_info)

        # default=str stops one odd value (a Path, a datetime) from crashing the log call
        return json.dumps(log_entry, default=str)


class DropHeaderLeakingRecords(logging.Filter):
    """Drops records below WARNING from the HTTP client libraries."""

    def filter(self, record: logging.LogRecord) -> bool:
        from_http_client = any(
            record.name == name or record.name.startswith(name + ".") for name in HEADER_LEAKING_LOGGERS
        )
        return not (from_http_client and record.levelno < logging.WARNING)


class AddRequestId(logging.Filter):
    """Puts the current request id on every record, or None outside a request."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id"):
            record.request_id = get_request_id()
        return True


class AddTraceIds(logging.Filter):
    """Puts the active trace and span ids on every record, so a log line can be found in its trace."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "trace_id"):
            record.trace_id, record.span_id = current_trace_ids()
        return True


def parse_level(name: str) -> int:
    """Turns a level name such as "debug" into its number, or raises a clear error."""
    level = logging.getLevelName(name.strip().upper())
    if not isinstance(level, int):
        raise ValueError(f"unknown log level: {name!r}")
    return level


def parse_module_levels(spec: str) -> dict[str, int]:
    """Parses "app.agents=DEBUG,app.tools=WARNING" into {logger name: level}."""
    levels: dict[str, int] = {}
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        name, sep, level = part.partition("=")
        if not sep or not name.strip():
            raise ValueError(f"LOG_LEVELS entry must look like module=LEVEL, got {part!r}")
        levels[name.strip()] = parse_level(level)
    return levels


def setup_logging(
    level: str = "INFO",
    module_levels: str = "",
    log_file: str = "",
    max_bytes: int = 5_000_000,
    backup_count: int = 5,
) -> None:
    formatter = JSONFormatter()
    header_filter = DropHeaderLeakingRecords()
    request_id_filter = AddRequestId()
    trace_ids_filter = AddTraceIds()

    console = logging.StreamHandler(sys.stdout)
    handlers: list[logging.Handler] = [console]

    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(
            RotatingFileHandler(log_file, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8")
        )

    for handler in handlers:
        handler.setFormatter(formatter)
        handler.addFilter(header_filter)
        handler.addFilter(request_id_filter)
        handler.addFilter(trace_ids_filter)

    root_logger = logging.getLogger()
    for old_handler in root_logger.handlers:
        old_handler.close()
    root_logger.handlers.clear()
    for handler in handlers:
        root_logger.addHandler(handler)
    root_logger.setLevel(parse_level(level))

    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)

    # Per module settings come last so they win over the defaults above
    for name, module_level in parse_module_levels(module_levels).items():
        logging.getLogger(name).setLevel(module_level)
