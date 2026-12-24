# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import absolute_import, division, print_function

__metaclass__ = type


class ModuleDocFragment(object):
    """Shared options for annotation tasks."""

    DOCUMENTATION = r"""
options:
  annotation_id:
    type: int
    description: The numeric ID that Grafana assigns to an annotation.
  dashboard_uid:
    type: str
    description: The unique identifier of the dashboard.
  panel_id:
    type: int
    description: The panel ID. This option requires O(dashboard_uid).
  tags:
    type: list
    elements: str
    description: Use plain tags or C(key:value) pairs with one colon.
  correlation_key:
    type: str
    description:
      - The external event identifier. The module uses a reserved C(ansible_correlation:) tag with a URL-encoded value.
      - The key helps you find annotations. Reusing the key does not prevent duplicate creation.
      - The identifier is public. Do not include secrets.
"""
