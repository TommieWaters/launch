import types


class Module:
    state = {}
    tool_schema = []
    system_prompt = []

    def apply_to(self, agent):
        for attribute_name, attribute_value in self.state.items():
            if not agent.state.get(attribute_name):
                print(
                    f"Adding attribute '{attribute_name}' to agent with value: {attribute_value}"
                )
                agent.state[attribute_name] = attribute_value

        for name, value in type(self).__dict__.items():
            if not name.startswith("__") and callable(value) and name != "apply_to":
                print(name)
                setattr(agent, name, types.MethodType(value, agent))

        agent.tool_schema.extend(self.tool_schema)
        agent.system_prompt.extend(self.system_prompt)
