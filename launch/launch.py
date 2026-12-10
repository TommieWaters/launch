from .probe import Probe


class Launch:
    def __init__(self, api_key, ui: bool = False, logging_file: bool = False):
        self.api_key = api_key
        self.ui = ui
        self.logging_file = logging_file

    def init_probe(self, protocol: dict) -> Probe:
        return Probe(
            self.api_key,
            protocol,
            ui=self.ui,
            logging_file=self.logging_file,
        )
