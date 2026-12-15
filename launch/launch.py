import logging

from .probe import Probe


logger = logging.getLogger(__name__)


class Launch:
    def __init__(self, api_key, ui: bool = False, logging_file: bool = False):
        self.api_key = api_key
        self.ui = ui
        self.logging_file = logging_file
        logger.info(
            "Launch initialized | ui=%s, logging_file=%s",
            self.ui, self.logging_file,
        )

    def init_probe(self, protocol: dict) -> Probe:
        logger.info("Probe initialization started | operation=init_probe")
        try:
            probe = Probe(
                self.api_key,
                protocol,
                ui=self.ui,
                logging_file=self.logging_file,
            )
        except Exception as exc:
            logger.error(
                "Probe initialization failed | operation=init_probe, outcome=error, error_type=%s",
                type(exc).__name__,
            )
            raise
        logger.info("Probe initialized | operation=init_probe, outcome=success")
        return probe
