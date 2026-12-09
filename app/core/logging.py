"""Structured logging configuration for the application."""

import logging
import sys


def setup_logging(log_level: str = "INFO") -> None:
    """Configure root and application loggers with consistent formatting."""
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)

    # Avoid duplicate handlers when reloaded in development or tests
    if not root_logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(formatter)
        root_logger.addHandler(handler)
    else:
        for handler in root_logger.handlers:
            handler.setFormatter(formatter)
            handler.setLevel(numeric_level)

    # Quiet noisy third-party loggers unless debugging
    if numeric_level > logging.DEBUG:
        logging.getLogger("uvicorn.access").setLevel(logging.INFO)
