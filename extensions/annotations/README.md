# Show automation changes in Grafana

Did Prometheus lose contact with a service during a deployment?
You can compare the deployment times with the service graph in Grafana.

An **annotation** marks a point or an interval on a graph.
The [change_window role](../../roles/change_window/README.md) records the start and outcome of an operation in Grafana.
The [Automation Change Timeline dashboard](dashboards/automation_change_timeline.json) shows that interval alongside data from Prometheus.

## Try a deployment

Use self-managed Grafana OSS or Enterprise with a Prometheus data source.
Install a version of `community.grafana` that includes the role and both annotation modules.
The example simulates a deployment of the `payments` service in `staging`.
It writes a real annotation to Grafana. It leaves the service unchanged.

1. [Configure access](#configure-access) for the command line or Ansible Automation Platform (AAP).
2. [Run the deployment example](#run-the-deployment-example).
3. [Import the dashboard](#display-the-change) to see the result.

If you already record change windows, go directly to the [dashboard instructions](#display-the-change).
The example works without Event-Driven Ansible (EDA) or a callback.

## Configure access

Create a [Grafana service account](https://grafana.com/docs/grafana/latest/administration/service-accounts/) in the target organization.
For the deployment example, grant permission to read, create and update annotations.
For other jobs, use the following table to select permissions.

| Operation | Annotation permissions |
| --- | --- |
| Read events | Read |
| Send callback events | Create |
| Create and verify markers | Create and read |
| Close a time range | Read and update |
| Remove an annotation | Read and delete |

Keep the token in a credential store.
Use HTTPS and install the certificate authority certificate where the job runs.
Keep tokens out of URLs, playbooks, job variables, annotation text and tags.

### Command line

For a local run, use Bash to set the connection details.
Replace the sample URL with your Grafana base URL.
Include any installation path, such as `/grafana`. Omit the trailing slash.
The last two commands let you supply the token without displaying it.

```bash
export GRAFANA_BASE_URL=https://monitor.example.com/grafana
export GRAFANA_URL="$GRAFANA_BASE_URL/api/annotations"
read -rs -p 'Grafana service account token: ' GRAFANA_API_KEY
export GRAFANA_API_KEY
```

### Ansible Automation Platform (AAP)

1. Install the collection in the job's [execution environment](execution-environment/README.md).
2. Open **Automation Execution > Infrastructure > Credentials**.
3. In **Credential Types**, create a [custom credential type](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.7/secure-assembly_controller_custom_credentials) named `grafana_annotation_credentials`.
4. Open the [credential template](credentials/grafana_annotation_credentials.yml).
5. Copy the contents under `inputs` into **Input configuration**. Omit the `inputs:` line.
6. Copy the contents under `injectors` into **Injector configuration**. Omit the `injectors:` line.
7. Save the type. Create a credential of this type.
8. Enter the base URL and the service account token. Keep certificate verification enabled.
9. Attach the credential to the job template that writes annotations.

For example, enter `https://monitor.example.com/grafana` for an installation under `/grafana`.
Omit the trailing slash, query string and annotation endpoint.

| Environment variable | Value that the controller supplies |
| --- | --- |
| `GRAFANA_BASE_URL` | The instance URL for module tasks |
| `GRAFANA_URL` | The instance URL followed by `/api/annotations` for the callback |
| `GRAFANA_API_KEY` | The secret service account token |
| `GRAFANA_VALIDATE_CERT` | The certificate verification setting, which defaults to true |

The [EDA examples](../eda/README.md#2-configure-the-two-credentials-in-automation-decisions) use separate credentials to receive alerts and launch jobs.
Only jobs that call Grafana need the Grafana credential.

## Run the deployment example

The [deployment playbook](../../roles/change_window/examples/deployment.yml) reads the environment variables.
It uses `module_defaults` to pass the connection settings to the Grafana modules.

**From the command line**, run these commands from the collection root in the same Bash session.

```bash
ansible-playbook roles/change_window/examples/deployment.yml -e release_id=release-101
unset GRAFANA_API_KEY
```

**In AAP**, select the deployment playbook in the job template.
Set `release_id: release-101` in the extra variables. Launch the job.

After a successful run, Grafana stores one time range for `release-101`.
This release ID connects the start and end of the deployment.
Use a new ID for each new attempt.

## Display the change

The JSON file defines a Grafana dashboard. Import it once.
Each time you refresh the dashboard, Grafana queries the current data.
The file contains no deployment records or metric samples.

1. In the same Grafana organization, open **Dashboards**.
2. Select **New > Import**.
3. Upload [automation_change_timeline.json](dashboards/automation_change_timeline.json).
4. Select **Import**.
5. On the dashboard, select your Prometheus data source under **Metrics**.
6. Select a time range that includes the deployment. The default is the last hour.

### Read the graph

Look for the deployment interval on the **Scrape status** graph.
The simulated deployment can finish in seconds. Zoom in to see a short interval.

Prometheus periodically reads metrics from a target. Each read is a *scrape*.
A value of **1** means Prometheus collected metrics. A value of **0** means the attempt failed.
A successful scrape alone does not confirm that the application works correctly.

The panel runs `up{job="$service", environment="$environment"}`.
The default query expects a target with the labels `job="payments"` and `environment="staging"`.
The playbook does not create this target.
If your labels differ, edit the panel query to match your target.
Grafana can still show the annotation when Prometheus returns no data.

### Find a specific change

**Service** and **Environment** filter both the graph and the change annotations.
**Event** and **Correlation** filter only the annotations.

The **Change windows** query requires all the following tags.

| Control | Default tag |
| --- | --- |
| Fixed role tag | `change_window` |
| Service | `service:payments` |
| Environment | `environment:staging` |
| Event | `event:completed` |
| Correlation | `ansible_correlation:release-101` |

Enter only the value after the colon in each text box.
For example, if release `release-102` failed, enter `failed` under **Event** and `release-102` under **Correlation**.
A closed range replaces the start event with the final event.
Use `start` for an open range or the first of two markers.

If you [enable the callback](#optional-playbook-reports), turn on **Playbook reports** to show all reports with the `ansible_report` tag.
The four change filters do not apply to callback reports.
If the callback emits status tags, edit the [annotation query](https://grafana.com/docs/grafana/latest/visualizations/dashboards/build-dashboards/annotate-visualizations/) to add a status tag such as `ansible_status_failed`.

## Record an approved change

The [incident handoff rulebook](../eda/README.md#request-approval) requests approval for a job.
The [sample job](../eda/playbooks/grafana_incident_handoff.yml) validates and reports the alert identifiers.
It does not write a timeline annotation.
A Grafana alert annotation such as `change_id` supplies context for the alert.

To record an actual change, adapt the job that runs **after approval**.
Keep the identifier checks and the workflow approval step.
Attach the Grafana credential to the job template in Automation Execution.
Use the same module defaults as the [deployment example](../../roles/change_window/examples/deployment.yml).

For the [approval test](../eda/README.md#test-incident-approval), assume one remediation attempt per change ID.
Add these variables to the approved play. The module defaults use `instance_url`.

```yaml
vars:
  instance_url: "{{ lookup('ansible.builtin.env', 'GRAFANA_BASE_URL') }}"
  change_window_service: example-api
  change_window_environment: staging
  change_window_operation: remediation
  change_window_correlation_id: "{{ grafana_change_id }}"
  change_window_tags:
    - "incident:{{ grafana_incident_id }}"
    - "fingerprint:{{ grafana_alert_fingerprint }}"
```

Set the service and environment in trusted job configuration.
Call the role with `start` before the operation and `completed` or `failed` after verification.
For another attempt with the same change ID, use a new correlation ID for both calls.
The alert fingerprint can recur across incidents.

After success, set **Service** to `example-api` and **Correlation** to `CHG0012345` on the [dashboard](#display-the-change).
Keep **Environment** at `staging` and **Event** at `completed`.
The direct job does not receive a change ID. The resolution job can receive an empty change ID.
Use the mapping above only for the approval workflow.

## Optional playbook reports

A callback records the entire playbook run, even if the playbook never calls the role.
If you use both, Grafana stores the playbook report separately from the change window.

Ansible loads callbacks before it runs tasks.
To enable reports, add the callback to the project's `ansible.cfg` before launch.
Keep any other enabled callbacks in the list.

```ini
[defaults]
callbacks_enabled = community.grafana.grafana_annotations
```

Check the installed options with `ansible-doc -t callback community.grafana.grafana_annotations`.
If the callback lists both options below, use these settings to suppress task failure details and check-mode writes.

```ini
[callback_grafana_annotations]
task_failure_annotations = false
annotate_check_mode = false
```

Both options default to true in versions that provide them.
Older versions can send task failure details and check-mode events even with these settings.
If a job handles sensitive results, verify redaction before you enable the callback.
The callback can include host names, playbook names and task results in public text.

## Event fields and delivery

To create a custom annotation, use `community.grafana.grafana_annotation`.
To look up an existing annotation, use `community.grafana.grafana_annotation_info`.

| Producer | Required inputs | Optional inputs and behavior |
| --- | --- | --- |
| Annotation module | Connection settings and `text` for creation | Supply `tags`, `correlation_key`, `time`, `time_end` or dashboard scope. Use `annotation_id` for updates and deletions. |
| Change window | Service, environment, operation, correlation ID and event | Add a summary, tags, dashboard scope or failure policy. Select `range` or `markers`. |
| Callback | Annotation endpoint and authentication | Select a dashboard ID and panel IDs. The callback generates the text, timestamps and tags. |

The modules use organization scope by default.
A `panel_id` requires a `dashboard_uid`.
Use positive Unix timestamps in milliseconds since the UTC epoch.
Creation uses the current time if you omit `time`.
Equal start and end times indicate a point. The end cannot precede the start.

Use plain tags or `name:value` pairs with one colon.
The role adds `operation`, `format` and `outcome` to the tags in the dashboard table.
The events `start`, `completed` and `failed` correspond to `in_progress`, `success` and `failure`.

Use public identifiers for jobs, workflows, alerts and changes.
The role passes `change_window_correlation_id` to the module as `correlation_key`.
The module rejects blank keys and imposes no explicit maximum length.
For compatibility with the alert examples, use 1–64 ASCII characters.
Start with a letter or digit. Use letters, digits, periods, underscores or hyphens for subsequent characters.

The module stores the key in a reserved `ansible_correlation:` tag. It encodes special characters in the tag value.
For example, search for `release/101` with `grafana_annotation_info`. Enter `release%2F101` on the dashboard.
The callback does not add a correlation key.

### Failures and repeated runs

- **Modules.** A failed request fails the task. Reads, updates and deletions can retry after one and two seconds.
  These retries apply to temporary connection errors and HTTP 429, 500, 502, 503 and 504.
  Creation sends one request. After a timeout, search for the key before you retry.
  A repeated key alone does not prevent duplicate creation.
- **Role.** The role looks up the same window before each write.
  Repeating an identical outcome preserves the timestamps. Use one writer per window to avoid concurrent creation.
  Invalid transitions fail under both policies.
- **Warn.** The default `change_window_failure_policy: warn` lets work continue after a delivery failure.
- **Block.** With `block`, a failed start stops subsequent tasks on that host unless the caller handles the failure.
  For a shared change, require a successful start job before any change job runs.
  Both policies report final delivery errors without replacing the operation result.
- **Callback.** Delivery errors do not stop the playbook. The callback sends a start marker and a final report.
  Older versions report `FAILED` for a task failure even after recovery. They can report `OK` for unreachable hosts.
  Versions with recap reporting select the first applicable status from `FAILED`, `UNREACHABLE`, `RESCUED` and `OK`.
  Ignored errors alone leave the status at `OK`. A rescue does not remove an earlier failure marker.
- **Check mode.** Modules can read data but skip writes. The role validates inputs without contacting Grafana.
  Callbacks that support `annotate_check_mode` add the `preview` tag when this option is enabled.

## Find the cause of a missing annotation

| Check | Next step |
| --- | --- |
| The job cannot load the collection or callback. | Check the selected execution environment, project configuration and attached credential. |
| Grafana returns 401 or 403. | Check the token, organization and permissions for the requested operation. |
| Grafana rejects a valid request outside Ansible too. | Check the Grafana server logs, API version and reverse proxy path. |
| Only the collection sends incorrect fields or reports incorrect results. | Report a collection issue with a minimal example, versions and sanitized output. |
| The information module finds the event but the panel does not show it. | Check the dashboard time range, organization, enabled queries and exact tag values. |
| The annotation appears without a metric. | Check the Prometheus data source and label selectors in Explore. |
