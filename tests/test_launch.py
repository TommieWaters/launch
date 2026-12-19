from launch import Launch


def test_init_probe_forwards_api_key_protocol_and_diagnostic_options(monkeypatch):
    captured = {}

    class ProbeStub:
        def __init__(self, api_key, protocol, *, ui=False, logging_file=False):
            captured.update(
                api_key=api_key,
                protocol=protocol,
                ui=ui,
                logging_file=logging_file,
            )

    monkeypatch.setattr("launch.launch.Probe", ProbeStub)
    protocol = {"role": "test"}
    launcher = Launch(api_key="secret", ui=True, logging_file=True)

    probe = launcher.init_probe(protocol)

    assert isinstance(probe, ProbeStub)
    assert captured == {
        "api_key": "secret",
        "protocol": protocol,
        "ui": True,
        "logging_file": True,
    }
