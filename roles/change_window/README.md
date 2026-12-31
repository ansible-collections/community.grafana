# Record a change window in Grafana

Use `community.grafana.change_window` to compare service metrics with an operation such as a deployment or a patch.
Call the role before the operation. Call it again after verification with the outcome.
The calling playbook controls the operation and any recovery.

## Quick start

Install a collection version that includes `grafana_annotation` and `grafana_annotation_info`.
Grant the Grafana account read and create access to the target annotations.
Time ranges also require update access.

Supply the Grafana base URL and credentials through the play's module defaults.
Keep the token in a secret store or an environment variable.
Run the role on one host for each window.

```yaml
---
- name: Record a service check
  hosts: localhost
  gather_facts: false
  module_defaults:
    group/community.grafana.grafana:
      url: "{{ lookup('ansible.builtin.env', 'GRAFANA_BASE_URL') or lookup('ansible.builtin.env', 'GRAFANA_URL') }}"
      validate_certs: "{{ lookup('ansible.builtin.env', 'GRAFANA_VALIDATE_CERT') | default('true', true) | bool }}"
      grafana_api_key: "{{ lookup('ansible.builtin.env', 'GRAFANA_API_KEY') }}"
  vars:
    change_window_service: payments
    change_window_environment: staging
    change_window_operation: verification
    change_window_correlation_id: "{{ release_id }}"
  tasks:
    - name: Open the window
      ansible.builtin.include_role:
        name: community.grafana.change_window
      vars:
        change_window_event: start

    - name: Simulate a service check
      ansible.builtin.debug:
        msg: The service passed verification.

    - name: Close the window
      ansible.builtin.include_role:
        name: community.grafana.change_window
      vars:
        change_window_event: completed
```

## Try a deployment and rollback

The [deployment example](examples/deployment.yml) simulates application health checks and writes real Grafana annotations.
Set `GRAFANA_BASE_URL` to the base URL without `/api/annotations`.
If you omit this variable, the example reads the base URL from `GRAFANA_URL` for compatibility.
If you enable the callback, [set both URLs](../../extensions/annotations/README.md).
The example verifies TLS certificates by default.
Set `GRAFANA_API_KEY` to a Grafana service account token.
Run the following commands from the collection root. Use a new release ID for each attempt.

```console
ansible-playbook roles/change_window/examples/deployment.yml -e release_id=release-101
ansible-playbook roles/change_window/examples/deployment.yml -e release_id=release-102 -e scenario=failure
ansible-playbook roles/change_window/examples/deployment.yml -e release_id=release-103 -e scenario=rollback_failed
```

The first run creates one successful deployment range.
The second run records a failed deployment and a successful rollback.
The third run records two failures.
Both failed deployments return a nonzero exit code, even when recovery succeeds.

## Inputs

| Variable | Description | Default |
|---|---|---|
| `change_window_event` | Select `start`, `completed` or `failed`. | Required |
| `change_window_operation` | Name the operation, such as `deployment` or `rollback`. | Required |
| `change_window_correlation_id` | Identify the change attempt across playbooks. | Required |
| `change_window_service` | Identify the affected service. | Required |
| `change_window_environment` | Identify the environment. | Required |
| `change_window_summary` | Supply public text for this event. | The role describes the operation, event, service and environment. |
| `change_window_tags` | Add public tags for this event. | `[]` |
| `change_window_dashboard_uid` | Limit the annotation to one dashboard. | Organization scope |
| `change_window_panel_id` | Select a positive panel ID on the specified dashboard. | No panel |
| `change_window_format` | Select `range` or `markers`. | `range` |
| `change_window_failure_policy` | Select `warn` or `block`. | `warn` |

Keep secrets and raw task results out of all annotation fields.
Use nonempty operation, service and environment values without colons or surrounding spaces.
Additional tags can contain a name or a `name:value` pair.
The role reserves `change_window`, `operation`, `service`, `environment`, `format`, `event`, `outcome` and `ansible_correlation`.

## How the role finds a window

Use the same correlation ID, operation, service, environment, organization, dashboard and panel for both calls.
The role queries Grafana on each call. Separate playbooks can therefore open and close the same window.
Related operations can share the correlation ID. Give each new attempt at the same operation a new ID.
Use one writer per window. Concurrent start requests can create duplicates.

- In `range` mode, the role updates the start annotation with the end time, final text and final tags.
- In `markers` mode, the role creates two point annotations. Select this mode when timestamp updates are unavailable.
- Keep the same format for both calls. The role uses the API that the collection modules support.
- The role records Unix milliseconds from the Ansible controller. Synchronize the clocks if different controllers handle the two calls.

Filter Grafana annotations by `change_window` and a tag such as `service:payments`.
The `outcome` tag contains `in_progress`, `success` or `failure`.
Use the `correlation_key` filter in `community.grafana.grafana_annotation_info` to retrieve related operations.

## Repeated calls and failures

A repeated start or identical outcome preserves the stored annotation and timestamps.
A repeated start cannot reopen a closed window.
The role rejects duplicate windows, conflicting outcomes and format changes.
If a start fails under `warn`, the role remembers that window on the same host for the current playbook run.
If Grafana still has no start, the final call warns and skips the write.
Other missing starts cause an error, including those in separate playbook runs.

With `warn`, the role reports Grafana delivery failures and lets the play continue.
With `block`, a failed start stops subsequent tasks on that host unless the caller handles the failure.
For a shared change, run the start task before any hosts begin work.
Both policies report delivery errors for the final event without changing the operation result.
Keep annotation calls outside the block that triggers application recovery.

If creation times out, check Grafana before you retry. The server can save a request before the client times out.
If execution stops before the last call, the outcome remains unknown.
In check mode, the role validates inputs and skips Grafana requests.
