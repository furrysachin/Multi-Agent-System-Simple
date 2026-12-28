import json
from datetime import date

from train_agent import cli


def test_cli_runs_train_agent_and_prints_json(monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_dotenv", lambda: None)

    class FakeAgent:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def run(self, origin, destination, day, **kwargs):
            assert origin == "Pune"
            assert destination == "Goa"
            assert day == date(2027, 1, 3)
            assert kwargs == {
                "travel_class": "3A",
                "fares": 3,
                "limit": 8,
                "passengers": 1,
            }
            return {
                "status": "success",
                "trains": [{"number": "12345", "fare": 500}],
                "warnings": [],
            }

    monkeypatch.setattr(cli, "TrainAgent", FakeAgent)

    assert cli.main(["Pune", "Goa", "2027-01-03"]) == 0
    assert json.loads(capsys.readouterr().out)["trains"][0]["number"] == "12345"
