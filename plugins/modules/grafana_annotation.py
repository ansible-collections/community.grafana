#!/usr/bin/python
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = """
module: grafana_annotation
author: Ron Gershburg (@ronger4)
version_added: 3.1.0
short_description: Manage Grafana annotations
description:
  - Manage Grafana annotations in one organization.
  - The module protects alert history by rejecting changes to alert events.
extends_documentation_fragment:
  - community.grafana.rest_api_client
  - community.grafana.org_resource
  - community.grafana.annotation_resource
options:
  annotation_id:
    description:
      - With O(state=present), creation without this ID is not idempotent. Each execution creates a new annotation.
      - Save RV(annotation.id) for idempotent updates and deletions.
      - If the ID does not exist, an update fails and a deletion reports no change.
  dashboard_uid:
    description: The dashboard UID. You cannot move an existing annotation to another dashboard.
  panel_id:
    description: The panel ID requires O(dashboard_uid). You cannot change the panel of an existing annotation.
  tags:
    description:
      - Use plain tags or C(key:value) pairs with one colon. The module ignores tag order.
      - Supply an empty list to remove ordinary tags.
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
  - The module retries temporary read, update and delete failures after one and two seconds.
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

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.community.grafana.plugins.module_utils.models._annotation import (
    Annotation,
    DesiredAnnotation,
)
from ansible_collections.community.grafana.plugins.module_utils._arg_spec_fragments import (
    AnnotationResource,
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

    def __init__(self, module: AnsibleModule):
        """Connect to the annotation API for the selected organization.

        Args:
            module (AnsibleModule): The module with validated parameters.
        """
        super().__init__(module)
        self.api = AnnotationAPI(self.client)

        annotation_id = self.params["annotation_id"]
        row = self.api.get_by_id(annotation_id) if annotation_id else None
        if row and Annotation.is_alert(row):
            module.fail_json(
                msg=f"Annotation {annotation_id} belongs to an alert. Only user-created annotations can be modified."
            )
        self.existing = Annotation.from_response(row) if row else None
        self.desired = DesiredAnnotation.from_params(self.params)

    def save(self, annotation: Annotation):
        """Save an annotation and read the values that Grafana assigned.

        Args:
            annotation: The predicted annotation.

        Returns:
            The saved Annotation.
        """
        annotation_id = annotation.id
        if annotation_id is None:
            # A timeout can occur after Grafana saves the event. A retry could duplicate it.
            response = self.api.create(annotation.to_payload())
            annotation_id = response["id"]
        else:
            self.api.update(annotation_id, annotation.to_payload(self.existing))
        saved = self.api.get_by_id(annotation_id)
        if saved is None:
            self.module.fail_json(
                msg=f"Cannot read annotation {annotation_id} after saving it."
            )
        return Annotation.from_response(saved)


def do_present_state(am: AnnotationModule, result: dict, module: AnsibleModule):
    """Create or update an annotation, or predict the change in check mode.

    Args:
        am: The annotation module with the existing and desired states.
        result: The module result to update.
        module: The Ansible module.
    """
    existing = am.existing
    annotation_id = am.params["annotation_id"]
    if annotation_id and existing is None:
        module.fail_json(msg=f"Annotation {annotation_id} does not exist.")
    try:
        updated = am.desired.update(existing)
    except ValueError as error:
        module.fail_json(msg=str(error))

    if existing and updated.matches(existing):
        result["msg"] = f"Annotation {existing.id} unchanged"
        result["annotation"] = existing.to_output()
        return

    saved = updated if module.check_mode else am.save(updated)
    result["changed"] = True
    label = f"Annotation {saved.id}" if saved.id is not None else "Annotation"
    action = "updated" if existing else "created"
    result["msg"] = f"{label} {action}"
    result["annotation"] = saved.to_output()
    result["diff"] = {
        "before": existing.to_diff() if existing else None,
        "after": saved.to_diff(),
    }


def do_absent_state(am: AnnotationModule, result: dict, module: AnsibleModule):
    """Delete an existing annotation unless the task uses check mode.

    Args:
        am: The annotation module with the existing state.
        result: The module result to update.
        module: The Ansible module.
    """
    result["annotation"] = None
    if am.existing is None:
        result["msg"] = f"Annotation {am.params['annotation_id']} does not exist"
        return
    result["msg"] = f"Annotation {am.existing.id} deleted"
    result["changed"] = True
    result["diff"] = {"before": am.existing.to_diff(), "after": None}
    if not module.check_mode:
        am.api.delete(am.existing.id)


def setup_module_object():
    """Configure the module and validate its arguments.

    Returns:
        AnsibleModule: The module with normalized annotation parameters.
    """
    argument_spec = RestApiClient.argument_spec()
    argument_spec.update(OrgResource.argument_spec())
    argument_spec.update(AnnotationResource.argument_spec())
    argument_spec.update(
        state=dict(type="str", choices=["present", "absent"], default="present"),
        text=dict(type="str"),
        time=dict(type="int"),
        time_end=dict(type="int"),
    )
    module = AnsibleModule(
        argument_spec=argument_spec,
        supports_check_mode=True,
        required_by=AnnotationResource.required_by(),
        required_together=RestApiClient.required_together(),
        mutually_exclusive=RestApiClient.mutually_exclusive()
        + OrgResource.mutually_exclusive(),
        required_if=[
            ["state", "present", ["annotation_id", "text"], True],
            ["state", "absent", ["annotation_id"]],
        ],
    )
    AnnotationResource.validate(module)
    params = module.params
    if params["state"] is None:
        module.fail_json(msg="state cannot be null.")
    if params["annotation_id"] is None:
        if params["state"] == "absent":
            module.fail_json(msg="state=absent requires annotation_id.")
        if params["text"] is None:
            module.fail_json(msg="Creation requires text.")
    return module


def main():
    """Run the annotation task and report its result to Ansible."""
    module = setup_module_object()
    with handle_api_errors(module):
        result = {"changed": False}
        am = AnnotationModule(module)
        if module.params["state"] == "present":
            do_present_state(am, result, module)
        else:
            do_absent_state(am, result, module)
    module.exit_json(**result)


if __name__ == "__main__":
    main()
