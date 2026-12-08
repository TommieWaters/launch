from .probe import Probe


class Launch:
    def __init__(self, api_key):
        self.api_key = api_key

    def init_probe(self, protocol: dict) -> Probe:
        return Probe(self.api_key, protocol)
