import logging


_logger = logging.getLogger("launch")
if not any(isinstance(handler, logging.NullHandler) for handler in _logger.handlers):
    _logger.addHandler(logging.NullHandler())

from .launch import Launch

__all__ = ["Launch"]
