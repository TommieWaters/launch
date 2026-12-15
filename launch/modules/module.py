import copy
import logging
import types


logger = logging.getLogger(__name__)


class Module:
    state = {}
    tool_schema = []
    system_prompt = []

    def __new__(cls, *args, **kwargs):
        instance = super().__new__(cls)
        # Copy subclass defaults on construction so each module owns mutable lists.
        instance.tool_schema = copy.deepcopy(cls.tool_schema)
        instance.system_prompt = copy.deepcopy(cls.system_prompt)
        return instance

    def apply_to(self, agent):
        state_keys = set(self.state)
        duplicate_state = state_keys.intersection(agent.state)

        methods = {
            name: value
            for name, value in type(self).__dict__.items()
            if not name.startswith("__") and callable(value) and name != "apply_to"
        }
        duplicate_methods = set(methods).intersection(vars(agent))
        # Probe methods and inherited attributes are not necessarily in vars(agent).
        duplicate_methods.update(name for name in methods if hasattr(agent, name))

        existing_schema_names = {schema["name"] for schema in agent.tool_schema}
        new_schema_names = [schema["name"] for schema in self.tool_schema]
        duplicate_schemas = existing_schema_names.intersection(new_schema_names)
        if len(new_schema_names) != len(set(new_schema_names)):
            duplicate_schemas.update(
                name for name in new_schema_names if new_schema_names.count(name) > 1
            )

        if duplicate_state or duplicate_methods or duplicate_schemas:
            collisions = []
            if duplicate_state:
                collisions.append(f"state keys={sorted(duplicate_state)}")
            if duplicate_methods:
                collisions.append(f"callable names={sorted(duplicate_methods)}")
            if duplicate_schemas:
                collisions.append(f"tool schema names={sorted(duplicate_schemas)}")
            logger.warning(
                "Module attachment rejected | state_collision_count=%d, method_collision_count=%d, schema_collision_count=%d",
                len(duplicate_state), len(duplicate_methods), len(duplicate_schemas),
            )
            raise ValueError("Module attachment collision: " + "; ".join(collisions))

        # Validation above is deliberately complete before any agent mutation.
        for attribute_name, attribute_value in self.state.items():
            logger.debug(
                "Module state registered | operation=register, value_type=%s",
                type(attribute_value).__name__,
            )
            agent.state[attribute_name] = attribute_value

        for name, value in methods.items():
            setattr(agent, name, types.MethodType(value, agent))

        agent.tool_schema.extend(copy.deepcopy(self.tool_schema))
        agent.system_prompt.extend(copy.deepcopy(self.system_prompt))
        logger.info(
            "Module attached | state_count=%d, method_count=%d, tool_count=%d",
            len(self.state), len(methods), len(self.tool_schema),
        )