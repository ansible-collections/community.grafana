"""Run the Grafana conditions and filters without an AAP controller."""

import subprocess
from pathlib import Path

import yaml
from ansible_rulebook.validators import Validate

RULEBOOK = (
    Path(__file__).parents[2]
    / "extensions/eda/rulebooks/grafana_bounded_remediation.yml"
)


def test_grafana_alerts(tmp_path):
    document = yaml.safe_load(RULEBOOK.read_text())
    Validate.rulebook(document)
    (ruleset,) = document
    (source,) = ruleset["sources"]
    (rule,) = ruleset["rules"]
    job = rule["action"]["run_job_template"]
    assert job["name"] == "grafana_bounded_remediation"
    assert job["organization"] == "Default"
    assert job["include_events"] is False
    assert job["job_args"]["limit"] == "localhost"
    variables = job["job_args"]["extra_vars"]
    assert set(variables) == {"grafana_alert_fingerprint", "grafana_incident_id"}

    labels = {"alertname": "HighMemoryUsage", "service": "example-api"}
    alert = {
        "status": "firing",
        "labels": dict(labels, instance="all", playbook="other.yml"),
        "annotations": {"incident_id": "INC0012345"},
        "fingerprint": "c6eadffa33fcdf37",
    }
    second = dict(alert, fingerprint="1234567890123456")
    del second["annotations"]
    missing = alert.copy()
    del missing["fingerprint"]
    rejected = [
        missing,
        dict(alert, fingerprint="invalid"),
        dict(alert, annotations={"incident_id": "bad,id"}),
        dict(alert, status="resolved"),
        dict(alert, labels=dict(labels, service="other")),
        dict(alert, labels=dict(labels, alertname="Unknown")),
    ]
    for index, item in enumerate(rejected[2:]):
        item["fingerprint"] = f"{index:016x}"
    # Use a local source and print the job arguments instead of launching a job.
    del source["ansible.eda.webhook"]
    source["eda.builtin.generic"] = {
        "payload": [
            {"payload": {"alerts": rejected + [alert, alert, second]}},
            {"payload": {"alerts": [alert]}},
        ],
        "event_delay": 2,
    }
    assert rule["throttle"]["once_within"] == "10 minutes"
    rule["throttle"]["once_within"] = "1 second"
    rule["action"] = {"debug": {"msg": ["JOB", *variables.values()]}}
    path = tmp_path / "test.yml"
    path.write_text(yaml.safe_dump([ruleset], sort_keys=False))
    result = subprocess.run(
        ["ansible-rulebook", "--rulebook", str(path)],
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert output.count("JOB") == 3, output
    assert output.count("c6eadffa33fcdf37") == 2, output
    assert output.count("INC0012345") == 2, output
    assert output.count("1234567890123456") == 1, output


def test_numeric_identifiers():
    from ansible_rulebook.util import substitute_variables

    (ruleset,) = yaml.safe_load(RULEBOOK.read_text())
    job = ruleset["rules"][0]["action"]["run_job_template"]
    event = {"fingerprint": "1234567890123456", "annotations": {"incident_id": "0012"}}
    assert substitute_variables(job["job_args"]["extra_vars"], {"event": event}) == {
        "grafana_alert_fingerprint": "1234567890123456",
        "grafana_incident_id": "0012",
    }


def test_sample_playbook():
    playbook = RULEBOOK.parents[1] / "playbooks" / RULEBOOK.name
    command = ["ansible-playbook", "-i", "localhost,", str(playbook)]
    for incident in ("INC0012345", ""):
        result = subprocess.run(
            command
            + [
                "-e",
                "grafana_alert_fingerprint=c6eadffa33fcdf37",
                "-e",
                f"grafana_incident_id={incident}",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        assert "c6eadffa33fcdf37" in result.stdout
        assert (incident or "unavailable") in result.stdout
        assert "changed=0" in result.stdout

    invalid = subprocess.run(
        command + ["-e", "grafana_alert_fingerprint=invalid"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert invalid.returncode != 0
    assert "Report the Grafana alert identifiers" not in invalid.stdout
