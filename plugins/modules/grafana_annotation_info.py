#!/usr/bin/python
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = """
module: grafana_annotation_info
author: Ron Gershburg (@ronger4)
version_added: 3.1.0
short_description: Find Grafana annotations
description:
  - Find Grafana annotations in one organization.
  - Results can include alert state changes and user-created annotations.
  - The account needs read access to the requested annotations.
  - The module retries temporary annotation request failures after one and two seconds.
extends_documentation_fragment:
  - community.grafana.rest_api_client
  - community.grafana.org_resource
  - community.grafana.annotation_resource
options:
  type:
    type: str
    choices: [all, annotation, alert]
    default: all
    description:
      - Use V(all) for both types, V(annotation) for user-created annotations or V(alert) for alert events.
      - With O(annotation_id), a type mismatch returns an empty list.
  annotation_id:
    description: The numeric annotation ID. Only O(type) can accompany this lookup as a filter.
  tags:
    description: All specified tags must match. Use plain tags or C(key:value) pairs with one colon.
  time_from:
    type: int
    description: Start of the search interval in Unix milliseconds. Requires O(time_to).
  time_to:
    type: int
    description: End of the search interval in Unix milliseconds. Requires O(time_from).
  limit:
    type: int
    description:
      - Return at most this many annotations. The maximum is 10000.
      - Without a limit, the module increases the request size until Grafana returns all matches.
      - If more than 10000 records match, narrow the search or set a limit.
"""

EXAMPLES = """
- name: Find recent alert events
  community.grafana.grafana_annotation_info:
    url: https://grafana.example.com
    grafana_api_key: "{{ grafana_token }}"
    type: alert
    limit: 10

- name: Find deployment markers
  community.grafana.grafana_annotation_info:
    url: https://grafana.example.com
    grafana_api_key: "{{ grafana_token }}"
    type: annotation
    correlation_key: release-123
    tags: [deployment]
  register: markers
"""

RETURN = """
annotations:
  description: Matching annotations. An empty list indicates no matches.
  type: list
  elements: dict
  returned: always
  contains:
    type:
      description: Event type, either C(annotation) or C(alert).
      type: str
      returned: always
    alert_id:
      description: Numeric alert rule ID or null.
      type: int
      returned: always
    alert_uid:
      description: Alert rule UID or null.
      type: str
      returned: always
    alert_name:
      description: Alert rule name or null.
      type: str
      returned: always
    previous_state:
      description: Previous alert state or null.
      type: str
      returned: always
    new_state:
      description: New alert state or null.
      type: str
      returned: always
    id:
      description: Grafana annotation ID.
      type: int
      returned: always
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
    MAX_RESULTS,
)


class AnnotationInfoModule(GrafanaRestModule):
    """Read annotations from one Grafana organization."""

    def __init__(self, module: AnsibleModule):
        """Connect to the annotation API for the selected organization.

        Args:
            module (AnsibleModule): The module with validated parameters.
        """
        super().__init__(module)
        self.api = AnnotationAPI(self.client)

    def gather(self):
        """Look up one ID or search with the supplied filters.

        Returns:
            list: Normalized annotations, or an empty list if none match.
        """
        p = self.params
        if p["annotation_id"]:
            row = self.api.get_by_id(p["annotation_id"])
            if not row:
                return []
            event = Annotation.to_info(row)
            return [event] if p["type"] in ("all", event["type"]) else []
        rows = self.api.search(
            annotation_type=p["type"],
            dashboard_uid=p["dashboard_uid"],
            panel_id=p["panel_id"],
            tags=p["tags"],
            correlation_key=p["correlation_key"],
            time_from=p["time_from"],
            time_to=p["time_to"],
            limit=p["limit"],
        )
        return [Annotation.to_info(row) for row in rows]


def setup_module_object():
    """Configure the module and validate its arguments.

    Returns:
        AnsibleModule: The module with normalized annotation parameters.
    """
    filters = (
        "dashboard_uid",
        "panel_id",
        "tags",
        "correlation_key",
        "time_from",
        "time_to",
        "limit",
    )
    argument_spec = RestApiClient.argument_spec()
    argument_spec.update(OrgResource.argument_spec())
    argument_spec.update(AnnotationResource.argument_spec())
    argument_spec.update(
        type=dict(type="str", choices=["all", "annotation", "alert"], default="all"),
        time_from=dict(type="int"),
        time_to=dict(type="int"),
        limit=dict(type="int"),
    )
    module = AnsibleModule(
        argument_spec=argument_spec,
        supports_check_mode=True,
        required_by=AnnotationResource.required_by(),
        required_together=RestApiClient.required_together()
        + [["time_from", "time_to"]],
        mutually_exclusive=RestApiClient.mutually_exclusive()
        + OrgResource.mutually_exclusive()
        + [["annotation_id", key] for key in filters],
    )
    AnnotationResource.validate(module)
    if module.params["type"] is None:
        module.fail_json(msg="type cannot be null.")
    start, end = module.params["time_from"], module.params["time_to"]
    if (start is None) != (end is None):
        module.fail_json(msg="time_from and time_to must both have values.")
    if start is not None and start > end:
        module.fail_json(msg="time_from cannot follow time_to.")
    if (module.params["limit"] or 0) > MAX_RESULTS:
        module.fail_json(msg=f"limit cannot exceed {MAX_RESULTS}.")
    return module


def main():
    """Return matching annotations without changing Grafana."""
    module = setup_module_object()
    with handle_api_errors(module):
        annotations = AnnotationInfoModule(module).gather()
    module.exit_json(changed=False, annotations=annotations)


if __name__ == "__main__":
    main()
