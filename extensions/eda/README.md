# Process Grafana alerts with Event-Driven Ansible

These examples connect self-managed Grafana OSS or Enterprise to Red Hat Ansible Automation Platform (AAP).
Each Event-Driven Ansible (EDA) rulebook checks each alert in a notification.
The sample playbooks report identifiers on `localhost`. They make no changes to managed hosts.

| Example | Rulebook | Sample playbook |
| --- | --- | --- |
| [Start a job directly](#start-a-job-directly) | [Bounded remediation](rulebooks/grafana_bounded_remediation.yml) | [Report the alert identifiers](playbooks/grafana_bounded_remediation.yml) |
| [Request approval](#request-approval) | [Incident handoff](rulebooks/grafana_incident_handoff.yml) | [Report the identifiers after approval](playbooks/grafana_incident_handoff.yml) |
| [Record a resolution](#record-a-resolution) | [Resolved correlation](rulebooks/grafana_resolved_correlation.yml) | [Report the resolution](playbooks/grafana_resolved_correlation.yml) |

## Start a job directly

The `grafana_bounded_remediation` rulebook starts a job for each matching alert outside the cooldown period.

| Field in each alert | Required value |
| --- | --- |
| `status` | `firing` |
| `labels.alertname` | `HighMemoryUsage` |
| `labels.service` | `example-api` |
| `fingerprint` | 16 lowercase hexadecimal characters |
| `annotations.incident_id` | Optional. Use 1–64 ASCII letters or digits. After the first character, dots, underscores and hyphens are also valid. |

Grafana calculates the fingerprint from the alert labels.
If your incident system supplies an ID, add it to the alert as the `incident_id` annotation.
The rulebook passes only `grafana_alert_fingerprint` and `grafana_incident_id` as extra variables.
If the ID is absent, the playbook receives an empty string and reports `unavailable`.

**Cooldown.** The first match starts a 10-minute timer for that fingerprint.
During this time, the activation ignores duplicates, even if the job fails or the alert resolves.
A different fingerprint can trigger a job immediately.
Each activation has its own timers. A restart can clear them.

## Request approval

The `grafana_incident_handoff` rulebook starts a workflow for each matching alert outside the cooldown period.
An approver checks the identifiers in the workflow before the sample job can start.

| Field in each alert | Required value |
| --- | --- |
| `status` | `firing` |
| `labels.alertname` | `HighDiskUsage` |
| `labels.service` | `example-api` |
| `labels.approval_required` | The string `"true"` |
| `fingerprint` | 16 lowercase hexadecimal characters |
| `annotations.incident_id` and `annotations.change_id` | Both IDs must use the incident ID format above. |

Add the incident and change IDs as annotations on the Grafana alert rule.
The rulebook passes only `grafana_alert_fingerprint`, `grafana_incident_id`, and `grafana_change_id` as workflow variables.
The activation ignores duplicate combinations of these three values for 10 minutes.
The rulebook can request approval for another incident while the first request waits for approval.
A different value for any identifier permits a new request. A restart can clear the timers.

Keep the alert names distinct. The direct rule checks for `HighMemoryUsage` and ignores the approval label.

## Record a resolution

The `grafana_resolved_correlation` rulebook matches a `firing` alert with a `resolved` alert in the same activation.
The reporting job records the transition in AAP job output. It never starts remediation or requests approval.

Send both notifications to the same event stream. Keep resolved notifications enabled in the Grafana webhook contact point.
Use the [default Grafana webhook fields](https://grafana.com/docs/grafana/latest/alerting/configure-notifications/manage-contact-points/integrations/webhook-notifier/).

| Field in both alerts | Required value |
| --- | --- |
| `labels.service` | `example-api` |
| `labels.alertname` | The same name in both alerts, either `HighMemoryUsage` or `HighDiskUsage`. |
| `fingerprint` and `annotations.incident_id` | Both identifiers must match. Use the formats from the direct job example. |
| `startsAt` | The same start time string in both alerts. This distinguishes separate occurrences with the same fingerprint. |
| For `HighDiskUsage` only | Both alerts must have `labels.approval_required` set to `"true"` and the same valid `annotations.change_id`. |

The resolved alert must include the resolution time in `endsAt`.
Both timestamps must contain valid dates and times.
The rulebook accounts for UTC offsets and fractional seconds when it compares the timestamps.
If the resolution precedes the start, the rulebook keeps the firing alert for a corrected notification.
An invalid resolution does not start the cooldown.
The rulebook passes `grafana_alert_fingerprint`, `grafana_incident_id`, `grafana_change_id`, `grafana_alert_starts_at`, and `grafana_alert_ends_at` to the job.
For `HighMemoryUsage`, the change ID is an empty string.

The activation keeps unmatched events for up to 24 hours. Either alert can arrive first.
The final rule suppresses duplicate reports for 10 minutes per fingerprint, incident ID, change ID, and start time.
A restart can clear pending events and timers.
Use the identifiers to find the related job or workflow. The rulebook does not query AAP for a run ID.

## Set up AAP

These steps use AAP 2.7. Use the same Git repository and revision for both projects.
The revision must contain the `extensions/eda` directory.

### 1. Configure the job in Automation Execution

1. In **Projects**, create a Git project in the `Default` organization.
2. Wait for the project sync to succeed.
3. In **Infrastructure → Inventories**, create an inventory with only the host `localhost`.
4. In **Templates**, create the job template for your example.

For **bounded remediation**, use these settings.

| Setting | Value |
| --- | --- |
| Name | `grafana_bounded_remediation` |
| Project and inventory | Select the project and inventory from steps 1 and 3. |
| Playbook | `extensions/eda/playbooks/grafana_bounded_remediation.yml` |
| Limit | `localhost` |
| Extra variables | Enable **Prompt on launch** so EDA can pass the identifiers. |
| Concurrent jobs | Disabled |

For **resolved correlation**, use the bounded remediation settings with these changes.

| Setting | Value |
| --- | --- |
| Name | `grafana_resolved_correlation` |
| Playbook | `extensions/eda/playbooks/grafana_resolved_correlation.yml` |

For **incident handoff**, use the same project and inventory.
Create a job template named `grafana_report_incident` with the playbook `extensions/eda/playbooks/grafana_incident_handoff.yml`.
Set the limit to `localhost`.

1. In **Templates**, [create a workflow job template](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.7/develop-proc_controller_create_workflow_template) named `grafana_incident_handoff` in `Default`.
2. Enable **Prompt on launch** for extra variables on the workflow.
3. Set the workflow limit to `localhost`.
4. In the workflow visualizer, add an [Approval node](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.7/develop-ref_controller_approval_nodes) as the first step.
5. Set the approval timeout to five minutes.
6. Connect `grafana_report_incident` only to the **Run on success** path from the Approval node.
7. Leave the failure and always paths empty.
8. Give the reviewers permission to read the workflow and approve requests.

Users who can execute the workflow can also approve requests in AAP 2.7.
Protect the launch credential. The rulebook never approves a request.

### 2. Configure the two credentials in Automation Decisions

In **Infrastructure → Credentials**, create a separate credential for each connection.
Keep passwords and tokens out of Git and alert data.

| Connection | Credential type | Configuration |
| --- | --- | --- |
| Grafana sends alerts to AAP | Basic Event Stream | Set a dedicated username and password for the Grafana webhook. |
| EDA launches the job or workflow | Red Hat Ansible Automation Platform | Set the controller URL to `https://<gateway>/api/controller/`. Enter an OAuth token. Leave the username and password empty. |

AAP 2.7 [requires token authentication for the controller API](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.7/secure-con_api_basic_auth_removal_27).
Use an account with permission to launch only the selected job or workflow template.
[Create a token](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.7/secure-proc_controller_create_application) with **Write** scope for that account.

### 3. Connect the rulebook to the event stream

1. In **Event Streams**, create a Basic Event Stream with the webhook credential.
2. Copy the HTTPS URL for Grafana.
3. In **Projects**, create an Automation Decisions project from the same Git revision.
4. After the sync, select **Rulebook Activations → Create rulebook activation**.
5. Select the Automation Decisions project and the rulebook for your example.
6. Use the gear icon beside **Event streams** to [map the `Grafana` source to your event stream](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.7/administer-assembly_simplified_event_routing).
7. Select the platform credential and the default decision environment.
8. Create the activation and check that its status is **Running**.

The mapping replaces the local webhook listener for this activation.
Send alerts to the authenticated event stream URL. You do not need to expose port 5000.

## Send an alert from Grafana

1. Verify that Grafana can resolve the gateway hostname and trusts its TLS certificate.
2. Create a [webhook contact point](https://grafana.com/docs/grafana/latest/alerting/configure-notifications/manage-contact-points/integrations/webhook-notifier/) with the event stream URL.
3. Select `POST` and keep the default JSON payload.
4. Enter the event stream username and password under **Basic Authentication**.
5. Create a test alert rule with the name, labels, and annotations for your example.
6. Route the alert to the contact point through a notification policy.
7. Trigger the alert in a test environment.

## Verify the result

| In AAP | What to check |
| --- | --- |
| **Automation Decisions → Event Streams** | **Events received** increases when AAP accepts the request. |
| **Automation Decisions → Rule Audit** | The selected rule matches the alert or alert pair. A contact point test can reach AAP without matching the rule. |
| **Automation Execution → Jobs** | The direct job reports the fingerprint and incident ID with `changed=0`. The incident workflow waits for approval. The resolution job reports the transition with `changed=0`. |

If the activation fails, open **History** and select the failed instance.
For a controller `401 Unauthorized` error, check the platform token.
For a rejected webhook, check the event stream credentials.

### Test the event stream without Grafana

For bounded remediation, save this notification as `alerts.json`.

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

Set `STREAM_URL` to the event stream HTTPS URL and `STREAM_USER` to the webhook username.
Enter the password when curl prompts you.

```sh
curl --fail-with-body --user "$STREAM_USER" --json @alerts.json "$STREAM_URL"
```

| Test | Expected result |
| --- | --- |
| Send the example once. | One job reports `c6eadffa33fcdf37` and `INC0012345`. |
| Change `status` to `resolved`. | No job starts. |
| Omit `--user "$STREAM_USER"` or supply an incorrect password. | AAP rejects the request before it reaches the rulebook. |

### Test incident approval

For incident handoff, save this notification as `alerts.json` and run the same curl command.

```json
{
  "alerts": [
    {
      "status": "firing",
      "labels": {"alertname": "HighDiskUsage", "service": "example-api", "approval_required": "true"},
      "fingerprint": "b16e2fa54c972801",
      "annotations": {"incident_id": "INC0012345", "change_id": "CHG0012345"}
    }
  ]
}
```

In **Automation Execution → Jobs**, open the workflow job.
Compare its extra variables with the three identifiers in the notification before approval.
Use a different change ID for each new approval test.

| Test | Expected result |
| --- | --- |
| Send the same notification twice within 10 minutes. | One workflow waits for approval. No sample job starts. |
| Approve the request. | The sample job reports all three identifiers with `changed=0`. |
| Deny the request or let five minutes pass without approval. | The workflow stops without starting the sample job. |
| Remove the change ID or the approval label. | No workflow starts. |

### Test resolution correlation

Use the resolution activation for this test.
Save this notification as `alerts.json`. Send it with the curl command above.

```json
{
  "alerts": [
    {
      "status": "firing",
      "labels": {"alertname": "HighMemoryUsage", "service": "example-api"},
      "fingerprint": "c6eadffa33fcdf37",
      "annotations": {"incident_id": "INC0012345"},
      "startsAt": "2026-01-01T01:00:00Z"
    }
  ]
}
```

Verify that no job starts. Replace the contents of `alerts.json` with the resolution below.
Send the file again.

```json
{
  "alerts": [
    {
      "status": "resolved",
      "labels": {"alertname": "HighMemoryUsage", "service": "example-api"},
      "fingerprint": "c6eadffa33fcdf37",
      "annotations": {"incident_id": "INC0012345"},
      "startsAt": "2026-01-01T01:00:00Z",
      "endsAt": "2026-01-01T02:00:00Z"
    }
  ]
}
```

In **Automation Execution → Jobs**, verify that one reporting job shows `firing to resolved` for `INC0012345`.
Verify that the output includes both timestamps. Check that no remediation job or approval workflow starts.
Repeat both requests within 10 minutes. Verify that the job count stays the same.

## Adapt the example

Keep the workflow, job template, playbook, inventory and host limit in trusted configuration.
Never use alert labels to select them.
Keep `include_events: false` to exclude the full event from job variables.

## Run the local tests

Use a Python 3.12 virtual environment with Java available.
Run these commands from the collection root.

```sh
python -m pip install ansible-rulebook==1.3.2 ansible-core pytest
python -m pytest -q tests/eda
```

The tests use a local event source and a debug action.
They run all three sample playbooks locally without Grafana or AAP. Use AAP to test the approval decision.
