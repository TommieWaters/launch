import logging
import types


logger = logging.getLogger(__name__)


class Module:
    state = {}
    tool_schema = []
    system_prompt = []

    def apply_to(self, agent):
        for attribute_name, attribute_value in self.state.items():
            if attribute_name not in agent.state:
                logger.info("Adding attribute '%s' to agent with value: %s", attribute_name, attribute_value)
                agent.state[attribute_name] = attribute_value

        for name, value in type(self).__dict__.items():
            if not name.startswith("__") and callable(value) and name != "apply_to":
                logger.info("Registering module method %s", name)
                setattr(agent, name, types.MethodType(value, agent))

        agent.tool_schema.extend(self.tool_schema)
        agent.system_prompt.extend(self.system_prompt)
