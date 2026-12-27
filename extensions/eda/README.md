# Start an approved job from a Grafana alert

This example connects self-managed Grafana OSS or Enterprise to Red Hat Ansible Automation Platform (AAP).
The [Event-Driven Ansible (EDA) rulebook](rulebooks/grafana_bounded_remediation.yml) checks each alert in a webhook notification.
The [sample playbook](playbooks/grafana_bounded_remediation.yml) checks and reports the identifiers on `localhost`.
It makes no changes to managed hosts. The example works without a Grafana callback plugin.

## Alert requirements

The rulebook accepts only alerts that meet all these conditions.

| Field in each alert | Accepted value |
| --- | --- |
| `status` | `firing` |
| `labels.alertname` | `HighMemoryUsage` |
| `labels.service` | `example-api` |
| `fingerprint` | 16 lowercase hexadecimal characters |
| `annotations.incident_id` | Optional. Use 1 to 64 letters or digits in ASCII. After the first character, you can also use dots, underscores and hyphens. |

Grafana calculates the fingerprint from the alert labels.
If your incident system supplies an incident ID, add it as an alert annotation.
The job receives only `grafana_alert_fingerprint` and `grafana_incident_id` as extra variables.
The rulebook sends an empty string for a missing incident ID.

The first match starts a job. For 10 minutes, the rulebook ignores other matches with the same fingerprint.
A different fingerprint can start another job immediately. A resolved alert does not reset the timer.
Each activation maintains its own timer. A restart can clear the timer.
The timer limits matches even if the job fails.

## Configure AAP

Use a Git revision that contains this example for both projects.
Use a decision environment with the `ansible.eda.webhook` source and the `eda.builtin.event_splitter` filter.
The local tests use `ansible-rulebook` 1.3.2.

1. In **Automation Execution**, create a project from the collection repository in the `Default` organization.
2. Create the `grafana_bounded_remediation` job template for that project.
3. Select `extensions/eda/playbooks/grafana_bounded_remediation.yml` and an inventory with only `localhost`.
4. Set the limit to `localhost`. Enable **Prompt on launch** for extra variables. Disable concurrent jobs.
5. In **Automation Decisions**, create a project from the same repository.
6. Create a dedicated Basic Authentication credential for an [AAP event stream](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.6/administer-assembly_simplified_event_routing).
7. Create the event stream with that credential. Copy its HTTPS URL.
8. Create a rulebook activation for `grafana_bounded_remediation.yml`. Map the `Grafana` source to the event stream.
9. Select a platform credential with permission to launch only the approved job template.
10. Start the activation. Check that its status is **Running**.

AAP replaces the local webhook source with the event stream for this activation.
Always send notifications to the authenticated event stream. Keep credentials out of Git and alert data.

## Configure Grafana

1. Verify that Grafana trusts the certificate of the AAP gateway.
2. Create a [webhook contact point](https://grafana.com/docs/grafana/latest/alerting/configure-notifications/manage-contact-points/integrations/webhook-notifier/).
3. Set the URL to the event stream URL. Select `POST` and keep the default JSON payload.
4. Enter the event stream credentials in the Basic Authentication fields. Keep TLS certificate verification enabled.
5. Create a test alert rule named `HighMemoryUsage` with the label `service=example-api`.
6. Route its notifications to the contact point. Make the alert fire in the test environment.

## Verify the connection

Check the event stream history, the rule audit and the job output.
Grafana can group multiple alerts in one request. The rulebook checks the status of each alert separately.
A contact point test can reach AAP without matching the rule.

For a repeatable test, save this example as `alerts.json`.

```json
{
  "alerts": [
    {
      "status": "firing",
      "labels": {"alertname": "HighMemoryUsage", "service": "example-api"},
      "fingerprint": "c6eadffa33fcdf37",
      "annotations": {"incident_id": "INC0012345"}
    }
  ]
}
```

Set `STREAM_URL` to the HTTPS URL and `STREAM_USER` to the credential username.
Run the command below. Enter the password when curl requests it.

```sh
curl --fail-with-body --user "$STREAM_USER" --json @alerts.json "$STREAM_URL"
```

- Check that one job reports `c6eadffa33fcdf37` and `INC0012345` with zero changes.
- Repeat the request within 10 minutes. Check that the job count stays at one.
- After 10 minutes, repeat the request. Check that a second job starts.
- Omit `--user "$STREAM_USER"` and repeat the request. Check that AAP rejects the request before it reaches the rulebook.
- Repeat with an incorrect password. Check for the same rejection.

## Adapt the example

Review the approved labels, identifier formats and cooldown before you change the job.
Select the template, playbook, inventory and host limit in trusted configuration.
Never use alert data to select these values. Keep `include_events: false` to exclude the full event from job variables.
If a job changes hosts, make sure that a repeated run is safe.

## Run the local tests

Use a Python 3.12 virtual environment with Java available. Run these commands from the repository root.

```sh
python -m pip install ansible-rulebook==1.3.2 ansible-core pytest
python -m pytest -q tests/eda
```

The tests substitute a local source and a debug action. They use a one-second cooldown and run the sample playbook locally.
They do not require Grafana or AAP.
