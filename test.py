import logging
import os
from dotenv import load_dotenv

from launch import Launch
from launch.modules import (
    Documents,
    ChainOfThought,
    FileSystem,
    Chat,
    Goal_complete,
    Objective,
    CommandLineModule,
)

# this is an example file of what can be done with this library. this is in early stages and only simple examples exist

role = {
    "role": "you are in an environment where you can call functions to interact with the system. you will be provided with documentation on what modules are loaded and ready to be used. you are in a testing faze. you are to execute the steps on the task in order"
}

load_dotenv()
# This is a host-side diagnostic setting for this interactive reproduction script.
# The library intentionally doesn't install a console handler itself.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
launch = Launch(api_key=os.environ["OPENAI_API_KEY"], ui=True, logging_file=True)

agent = launch.init_probe(protocol=role)
agent.add_modules(
    [
        Documents(),
        CommandLineModule(),
        ChainOfThought(),
        Goal_complete(),
        FileSystem(),
        Chat(),
        Objective(),
    ]
)

agent.create_objective(
    {
        "name": "test",
        "objective": {
            "step1": "create a document in working memory",
            "step2": "edit the document in working memory",
            "step3": "think in chain of thought",
            "step4": "read files in workspace directory",
            "step5": "edit files in workspace directory",
            "step6": "write files to workspace directory (including the one you created first)",
            "step7": "chat with the user",
            "step8": "create an objective for yourself",
            "step9": "complete the objective",
            "step10": "use the command line tool",
            "step11": "run Goal_complete",
        },
    }
)

summary = agent.launch()
print(summary)
