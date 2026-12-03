class MissionControl:
    def __init__(self):
        self.deployments = []
        self.fuel = True

    def add_probe(self, probe, objective):
        self.deployments.append(
            {
                "probe": probe,
                "objective": objective,
            }
        )

    def get_user_input(self, prompt):
        print("#############################################")
        print("User: ")
        user_input = input(prompt)
        return user_input

    def launch(self):
        for deployment in self.deployments:
            print("Launching probe...")

            passed_in = deployment["objective"]
            while self.fuel:
                response = deployment["probe"].ignite(passed_in)
                print("response", response)
                if "chat" in response:
                    get_user_input = self.get_user_input(response)
                    passed_in = get_user_input
                elif "is_done" in response:
                    print("Probe has completed its objectives.")
                    self.fuel = False
