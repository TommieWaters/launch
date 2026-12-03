from .probe import Probe
from .mission_control import MissionControl


class Launch:
    def __init__(self, api_key, provider="openai"):
        self.api_key = api_key
        self.provider = provider

    def init_probe(self, protocol: dict) -> Probe:
        return Probe(self.api_key, protocol)

    def init_mission_control(self) -> MissionControl:
        return MissionControl()
