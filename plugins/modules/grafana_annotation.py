#!/usr/bin/python
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = """
module: grafana_annotation
author: Ansible Community (@ansible-community)
version_added: 3.1.0
short_description: Manage Grafana annotations
description:
  - Manage Grafana annotations in one organization with the legacy HTTP API.
  - This module excludes alert annotations.
extends_documentation_fragment:
  - community.grafana.rest_api_client
  - community.grafana.org_resource
options:
  annotation_id:
    type: int
    description:
      - The numeric ID that Grafana assigns to an annotation.
      - With O(state=present), creation without this ID is not idempotent. Each execution creates a new annotation.
      - Save RV(annotation.id) for idempotent updates and deletions.
      - If the ID does not exist, an update fails and a deletion reports no change.
  dashboard_uid:
    type: str
    description:
      - The unique identifier of the dashboard.
      - You cannot move an existing annotation to another dashboard.
  panel_id:
    type: int
    description:
      - The panel ID. This option requires O(dashboard_uid).
      - You cannot change the panel of an existing annotation.
  tags:
    type: list
    elements: str
    description:
      - Use plain tags or C(key:value) pairs with one colon.
      - Supply an empty list to remove ordinary tags. The module ignores tag order.
  correlation_key:
    type: str
    description:
      - The external event identifier. The module uses a reserved C(ansible_correlation:) tag with a URL-encoded value.
      - The key helps you find annotations. Reusing the key does not prevent duplicate creation.
      - The identifier is public. Do not include secrets.
  state:
    type: str
    default: present
    choices: [present, absent]
    description:
      - Use V(present) to create or update an annotation. Updates preserve unspecified fields.
      - Use V(absent) with O(annotation_id) to delete an annotation.
      - The module sends a create request only once. After a timeout, use M(community.grafana.grafana_annotation_info) to check delivery.
  text:
    type: str
    description: The annotation text. Creation requires this option.
  time:
    type: int
    description: Start time in Unix milliseconds. Creation uses the current time by default.
  time_end:
    type: int
    description: End time in Unix milliseconds. Set this value equal to O(time) for a point event.
notes:
  - Grant read access and the create, write or delete permission for the requested operation.
  - The module uses a 10-second request timeout. It retries temporary read, update and delete failures after one and two seconds.
"""

EXAMPLES = """
- name: Create a deployment marker
  community.grafana.grafana_annotation:
    url: https://grafana.example.com
    grafana_api_key: "{{ grafana_token }}"
    text: Deployment started
    tags: [deployment]
    correlation_key: release-123
  register: marker

- name: Update the same marker
  community.grafana.grafana_annotation:
    url: https://grafana.example.com
    grafana_api_key: "{{ grafana_token }}"
    annotation_id: "{{ marker.annotation.id }}"
    text: Deployment completed

- name: Delete the marker
  community.grafana.grafana_annotation:
    url: https://grafana.example.com
    grafana_api_key: "{{ grafana_token }}"
    annotation_id: "{{ marker.annotation.id }}"
    state: absent
"""

RETURN = """
annotation:
  description: The saved or predicted annotation. This value is null for an absent annotation.
  type: dict
  returned: always
  contains:
    id:
      description: Grafana annotation ID.
      type: int
      returned: except during a check mode creation
    text:
      description: Annotation text.
      type: str
      returned: always
    time:
      description: Start time in Unix milliseconds.
      type: int
      returned: always
    time_end:
      description: End time in Unix milliseconds.
      type: int
      returned: always
    tags:
      description: Sorted tags without the correlation tag.
      type: list
      elements: str
      returned: always
    dashboard_uid:
      description: Dashboard UID or null.
      type: str
      returned: always
    panel_id:
      description: Panel ID or null.
      type: int
      returned: always
    correlation_key:
      description: External event identifier or null.
      type: str
      returned: always
"""

from time import time

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.community.grafana.plugins.module_utils._annotation import (
    annotation_argument_spec,
    validate_annotation_params,
)
from ansible_collections.community.grafana.plugins.module_utils._arg_spec_fragments import (
    RestApiClient,
    OrgResource,
)
from ansible_collections.community.grafana.plugins.module_utils._rest_module import (
    GrafanaRestModule,
    handle_api_errors,
)
from ansible_collections.community.grafana.plugins.module_utils.api_clients._annotation import (
    AnnotationAPI,
)


class AnnotationModule(GrafanaRestModule):
    """Manage one Grafana annotation by ID."""

    def __init__(self, module):
        """Connect to the annotation API for the selected organization.

        Args:
            module (AnsibleModule): The module with validated parameters.
        """
        super().__init__(module)
        self.api = AnnotationAPI(self.client)

    def _new_annotation(self):
        """Build a new annotation with a default start time and no ID.

        Returns:
            dict: A point annotation unless the caller supplies a later end time.
        """
        params = self.params
        if not params["text"]:
            self.module.fail_json(msg="Creation requires text.")

        start = params["time"] or int(time() * 1000)
        return {
            "dashboard_uid": params["dashboard_uid"],
            "panel_id": params["panel_id"],
            "text": params["text"],
            "tags": params["tags"] or [],
            "correlation_key": params["correlation_key"],
            "time": start,
            "time_end": params["time_end"] or start,
        }

    def _updated_annotation(self, current):
        """Apply only the supplied changes to a copy of the annotation.

        When the start time changes, a point stays a point. A region keeps
        its end time unless the caller supplies a new one.

        Args:
            current (dict): The normalized annotation from Grafana.

        Returns:
            dict: The updated annotation with its original ID and location.
        """
        for field in ("dashboard_uid", "panel_id"):
            value = self.params[field]
            if value is not None and value != current[field]:
                self.module.fail_json(
                    msg=f"Cannot change {field} on an existing annotation."
                )

        updated = current.copy()
        for field in ("text", "tags", "correlation_key", "time", "time_end"):
            if self.params[field] is not None:
                updated[field] = self.params[field]

        if current["time"] == current["time_end"] and self.params["time_end"] is None:
            updated["time_end"] = updated["time"]
        return updated

    def desired(self, current):
        """Build the requested annotation and validate its time range.

        Args:
            current (dict or None): The existing annotation or None for creation.

        Returns:
            dict: The annotation to compare with the current state.
        """
        if current is None:
            result = self._new_annotation()
        else:
            result = self._updated_annotation(current)

        if result["time_end"] < result["time"]:
            self.module.fail_json(msg="time_end cannot precede time.")
        return result

    def run(self):
        """Apply the requested state or predict the result in check mode.

        Returns:
            dict: The change status, resulting annotation and any differences.
        """
        annotation_id = self.params["annotation_id"]
        before = self.api.get(annotation_id) if annotation_id else None
        present = self.params["state"] == "present"
        if present and annotation_id and before is None:
            self.module.fail_json(msg=f"Annotation {annotation_id} does not exist.")

        after = self.desired(before) if present else None
        changed, diff = self.compare_states(before, after)
        if changed and not self.module.check_mode:
            if present:
                after = self.api.save(after)
                # Include the ID and any other values that Grafana assigned.
                changed, diff = self.compare_states(before, after)
            else:
                self.api.delete(annotation_id)

        result = dict(changed=changed, annotation=after)
        if changed:
            result["diff"] = diff
        return result


def setup_module_object():
    """Configure the module and validate its arguments.

    Returns:
        AnsibleModule: The module with normalized annotation parameters.
    """
    argument_spec = RestApiClient.argument_spec()
    argument_spec.update(OrgResource.argument_spec())
    argument_spec.update(annotation_argument_spec())
    argument_spec.update(
        state=dict(type="str", choices=["present", "absent"], default="present"),
        text=dict(type="str"),
        time=dict(type="int"),
        time_end=dict(type="int"),
    )
    module = AnsibleModule(
        argument_spec=argument_spec,
        supports_check_mode=True,
        required_by={"panel_id": ["dashboard_uid"]},
        required_together=RestApiClient.required_together(),
        mutually_exclusive=RestApiClient.mutually_exclusive()
        + OrgResource.mutually_exclusive(),
        required_if=[["state", "absent", ["annotation_id"]]],
    )
    validate_annotation_params(module)
    return module


def main():
    """Run the annotation task and report its result to Ansible."""
    module = setup_module_object()
    with handle_api_errors(module):
        result = AnnotationModule(module).run()
    module.exit_json(**result)


if __name__ == "__main__":
    main()
