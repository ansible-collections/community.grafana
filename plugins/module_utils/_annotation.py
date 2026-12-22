# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import absolute_import, division, print_function

__metaclass__ = type

from .api_clients._annotation import PREFIX


def annotation_argument_spec():
    """Build the argument specification for both annotation modules.

    Returns:
        dict: Shared annotation options for AnsibleModule.
    """
    return dict(
        annotation_id=dict(type="int"),
        dashboard_uid=dict(type="str"),
        panel_id=dict(type="int"),
        tags=dict(type="list", elements="str"),
        correlation_key=dict(type="str", no_log=False),
    )


def validate_annotation_params(module):
    """Validate identifiers and times, then normalize tags in place.

    Args:
        module (AnsibleModule): The module whose parameters need validation.
    """
    p = module.params
    for field in (
        "annotation_id",
        "panel_id",
        "time",
        "time_end",
        "time_from",
        "time_to",
        "limit",
    ):
        if p.get(field) is not None and p[field] <= 0:
            module.fail_json(msg=f"{field} must be positive")
    for field in ("dashboard_uid", "text", "correlation_key"):
        if p.get(field) is not None and not p[field].strip():
            module.fail_json(msg=f"{field} cannot be empty")
    if p["tags"] is not None:
        tags = set()
        for tag in p["tags"]:
            parts = [part.strip() for part in tag.split(":")]
            if len(parts) > 2 or not all(parts) or parts[0] == PREFIX[:-1]:
                module.fail_json(msg=f"Invalid or reserved annotation tag: {tag}")
            tags.add(":".join(parts))
        p["tags"] = sorted(tags)
