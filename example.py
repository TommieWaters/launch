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
)

# this is an example file of what can be done with this library. this is in early stages and only simple examples exist

role1 = {
    # this would be dictionary of the role of the agent1
}
role2 = {
    # this would be dictionary of the role of the agent2
}

load_dotenv()
launch = Launch(api_key=os.environ["OPENAI_API_KEY"], ui=True, logging_file=True)

agent1 = launch.init_probe(protocol=role1)
agent1.add_modules(
    [
        Documents(),
        ChainOfThought(),
        Goal_complete(),
        FileSystem(),
        Objective(),
    ]
)

agent1.create_objective(
    {
        "name": "name_of_objective",
        "objective": "Create a document called 'test' in working memory.",
    }
)

agent2 = launch.init_probe(protocol=role2)
agent2.add_modules(
    [
        Documents(),
        ChainOfThought(),
        Goal_complete(),
        FileSystem(),
        Objective(),
    ]
)
agent2.create_objective(
    {
        "name": "revise_document",
        "objective": "Review and improve the document created by agent1.",
    }
)

print("launching probe 1")
agent1.launch()
print("probe 1 launched")

print("getting document test")
documentv1 = agent1.get_document("test")
print("document test got")
print("creating document test")
agent2.create_document({"title": "test", "content": documentv1})
print("document test made")


print("launching probe 2")
agent2.launch()

documentv2 = agent2.get_document("test")
print(documentv2)
