# Start an approved job from a Grafana alert

This example connects self-managed Grafana OSS or Enterprise to Red Hat Ansible Automation Platform (AAP).
The [Event-Driven Ansible (EDA) rulebook](rulebooks/grafana_bounded_remediation.yml) checks each alert in a notification.
For each match, it requests a job from a fixed template.
The [sample playbook](playbooks/grafana_bounded_remediation.yml) checks and reports the alert identifiers on `localhost`.
It makes no changes to managed hosts.

```text
Grafana alert rule → Webhook contact point → AAP event stream
                                                    ↓
                                          Rulebook activation
                                                    ↓
                                    Job template → Playbook
```

## Which alerts start a job?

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

## Set up AAP

These steps use AAP 2.7. Use the same Git repository and revision for both projects.
The revision must contain the `extensions/eda` directory.

### 1. Configure the job in Automation Execution

1. In **Projects**, create a Git project in the `Default` organization.
2. Wait for the project sync to succeed.
3. In **Infrastructure → Inventories**, create an inventory with only the host `localhost`.
4. In **Templates**, create a job template with the following settings.

| Setting | Value |
| --- | --- |
| Name | `grafana_bounded_remediation` |
| Project and inventory | Select the project and inventory from steps 1 and 3. |
| Playbook | `extensions/eda/playbooks/grafana_bounded_remediation.yml` |
| Limit | `localhost` |
| Extra variables | Enable **Prompt on launch** so EDA can pass the identifiers. |
| Concurrent jobs | Disabled |

### 2. Configure the two credentials in Automation Decisions

In **Infrastructure → Credentials**, create a separate credential for each connection.
Keep passwords and tokens out of Git and alert data.

| Connection | Credential type | Configuration |
| --- | --- | --- |
| Grafana sends alerts to AAP | Basic Event Stream | Set a dedicated username and password for the Grafana webhook. |
| EDA launches the job | Red Hat Ansible Automation Platform | Set the controller URL to `https://<gateway>/api/controller/`. Enter an OAuth token. Leave the username and password empty. |

AAP 2.7 [requires token authentication for the controller API](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.7/secure-con_api_basic_auth_removal_27).
Use an account with permission to launch only the approved template.
[Create a token](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.7/secure-proc_controller_create_application) with **Write** scope for that account.

### 3. Connect the rulebook to the event stream

1. In **Event Streams**, create a Basic Event Stream with the webhook credential.
2. Copy the HTTPS URL for Grafana.
3. In **Projects**, create an Automation Decisions project from the same Git revision.
4. After the sync, select **Rulebook Activations → Create rulebook activation**.
5. Select the Automation Decisions project and `grafana_bounded_remediation.yml`.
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
5. Create a test alert rule named `HighMemoryUsage` with the label `service=example-api`.
6. Route the alert to the contact point through a notification policy.
7. Trigger the alert in a test environment.

## Verify the result

| In AAP | What to check |
| --- | --- |
| **Automation Decisions → Event Streams** | **Events received** increases when AAP accepts the request. |
| **Automation Decisions → Rule Audit** | The rule matches the approved firing alert. A contact point test can reach AAP without matching the rule. |
| **Automation Execution → Jobs** | The job reports the fingerprint and incident ID with `changed=0`. |

If the activation fails, open **History** and select the failed instance.
For a controller `401 Unauthorized` error, check the platform token.
For a rejected webhook, check the event stream credentials.

### Test the event stream without Grafana

Save this notification as `alerts.json`.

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

## Adapt the example

Keep the job template, playbook, inventory and host limit in trusted configuration.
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
They run the sample playbook locally without Grafana or AAP.
