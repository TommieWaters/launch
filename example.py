import os
from dotenv import load_dotenv

from launch import Launch
from launch.modules import Documents, ChainOfThought, FileSystem, Chat, Goal_complete

# this is an example file of what can be done with this library. this is in early stages and only simple examples exist

role1 = {
    # this would be dictionary of the role of the agent1
}
role2 = {
    # this would be dictionary of the role of the agent2
}

load_dotenv()
launch = Launch(api_key=os.environ["OPENAI_API_KEY"])

agent1 = launch.init_probe(protocol=role1)
agent1.add_modules([Documents(), ChainOfThought(), Goal_complete()])

agent1.create_objective(
    {
        "name": "name_of_objective",
        "objective": "Create a particular document in working memory.",
    }
)

agent2 = launch.init_probe(protocol=role2)
agent2.add_modules([Documents(), ChainOfThought(), Goal_complete()])
agent2.create_objective(
    {"name": "revise_document", "objective": "Review and improve the document created by agent1."}
)

agent1.launch()

documentv1 = agent1.get_document("name of document")
agent2.create_document({"title": "name of document", "content": documentv1})
agent2.launch()

documentv2 = agent2.get_document("name of document")
print(documentv2)
