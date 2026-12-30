"""Run the Grafana conditions and filters without an AAP controller."""

import json
import subprocess
from pathlib import Path

import pytest
import yaml
from ansible_rulebook.validators import Validate

RULEBOOK = (
    Path(__file__).parents[2]
    / "extensions/eda/rulebooks/grafana_bounded_remediation.yml"
)


HANDOFF = RULEBOOK.with_name("grafana_incident_handoff.yml")


def load_rulebook(path):
    document = yaml.safe_load(path.read_text())
    Validate.rulebook(document)
    (ruleset,) = document
    (source,) = ruleset["sources"]
    (rule,) = ruleset["rules"]
    return ruleset, source, rule


def run_alerts(tmp_path, ruleset, source, rule, variables, alerts, repeat):
    # Use a local source and print the job arguments instead of launching a job.
    del source["ansible.eda.webhook"]
    source["eda.builtin.generic"] = {
        "payload": [
            {"payload": {"alerts": alerts}},
            {"payload": {"alerts": [repeat]}},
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
    return output


def test_grafana_alerts(tmp_path):
    ruleset, source, rule = load_rulebook(RULEBOOK)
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
    output = run_alerts(
        tmp_path,
        ruleset,
        source,
        rule,
        variables,
        rejected + [alert, alert, second],
        alert,
    )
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


def test_incident_handoff(tmp_path):
    ruleset, source, rule = load_rulebook(HANDOFF)
    assert ruleset["execution_strategy"] == "parallel"
    (action,) = rule["action"]
    assert action == "run_workflow_template"
    workflow = rule["action"][action]
    assert workflow["name"] == "grafana_incident_handoff"
    assert workflow["organization"] == "Default"
    assert workflow["include_events"] is False
    assert workflow["job_args"]["limit"] == "localhost"
    variables = workflow["job_args"]["extra_vars"]
    assert set(variables) == {
        "grafana_alert_fingerprint",
        "grafana_incident_id",
        "grafana_change_id",
    }

    labels = {"alertname": "HighDiskUsage", "service": "example-api"}
    ids = {"incident_id": "INC0012345", "change_id": "CHG0012345"}
    alert = {
        "status": "firing",
        "labels": dict(
            labels, approval_required="true", instance="all", workflow="other"
        ),
        "annotations": ids,
        "fingerprint": "c6eadffa33fcdf37",
    }
    rejected = [
        {"status": "resolved"},
        {"labels": labels},
        {"labels": dict(alert["labels"], approval_required="false")},
        {"labels": dict(alert["labels"], alertname="HighMemoryUsage")},
        {"labels": dict(alert["labels"], service="other")},
        {"annotations": {}},
        {"annotations": {"incident_id": "INC1"}},
        {"annotations": {"change_id": "CHG1"}},
        {"annotations": dict(ids, incident_id="bad,id")},
        {"annotations": dict(ids, change_id="x" * 65)},
    ]
    alerts = [
        dict(alert, fingerprint=f"{index:016x}", **fields)
        for index, fields in enumerate(rejected)
    ]
    alerts.extend(
        [
            {k: v for k, v in alert.items() if k != "fingerprint"},
            dict(alert, fingerprint="invalid"),
            alert,
            alert,
            dict(alert, annotations=dict(ids, incident_id="INC2")),
            dict(alert, annotations=dict(ids, change_id="CHG2")),
            dict(alert, fingerprint="1234567890123456"),
        ]
    )
    output = run_alerts(tmp_path, ruleset, source, rule, variables, alerts, alert)
    assert output.count("JOB") == 5, output
    assert output.count(alert["fingerprint"]) == 4, output
    assert output.count("1234567890123456") == 1, output
    assert output.count("INC2") == output.count("CHG2") == 1, output
    assert output.count("INC0012345") == output.count("CHG0012345") == 4, output


def test_handoff_identifiers():
    from ansible_rulebook.util import substitute_variables

    _ruleset, _source, rule = load_rulebook(HANDOFF)
    workflow = rule["action"]["run_workflow_template"]
    event = {
        "fingerprint": "1234567890123456",
        "annotations": {"incident_id": "0012", "change_id": "0034"},
    }
    variables = substitute_variables(
        workflow["job_args"]["extra_vars"], {"event": event}
    )
    assert variables == {
        "grafana_alert_fingerprint": "1234567890123456",
        "grafana_incident_id": "0012",
        "grafana_change_id": "0034",
    }
    result = run_handoff_playbook(variables)
    assert result.returncode == 0, result.stderr
    assert all(value in result.stdout for value in variables.values())
    assert "changed=0" in result.stdout


def run_handoff_playbook(variables):
    playbook = HANDOFF.parents[1] / "playbooks" / HANDOFF.name
    return subprocess.run(
        [
            "ansible-playbook",
            "-i",
            "localhost,",
            str(playbook),
            "-e",
            json.dumps(variables),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("grafana_alert_fingerprint", "invalid"),
        ("grafana_incident_id", 123),
        ("grafana_change_id", ""),
        ("grafana_change_id", None),
    ],
)
def test_invalid_handoff_identifiers(field, value):
    variables = {
        "grafana_alert_fingerprint": "c6eadffa33fcdf37",
        "grafana_incident_id": "INC1",
        "grafana_change_id": "CHG1",
    }
    if value is None:
        del variables[field]
    else:
        variables[field] = value
    result = run_handoff_playbook(variables)
    assert result.returncode != 0
    assert "Validate the alert fingerprint" in result.stdout
    assert "Report the identifiers" not in result.stdout
