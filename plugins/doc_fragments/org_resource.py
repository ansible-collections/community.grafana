# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
#
# Copyright: (c) 2026, Ansible Community
#

from __future__ import absolute_import, division, print_function

__metaclass__ = type


class ModuleDocFragment(object):
    # Options for modules that manage or query a resource belonging to a
    # Grafana organization. Kept in step with OrgResource.argument_spec() in
    # plugins/module_utils/_arg_spec_fragments.py.
    DOCUMENTATION = r"""
options:
    org_id:
        description:
            - Grafana organization ID in which the resource should be managed or queried.
            - The authenticated user must be a member of this organization.
            - Not used when O(grafana_api_key) is set, because an API key only
              belongs to one organization.
            - Mutually exclusive with O(org_name).
        default: 1
        type: int
    org_name:
        description:
            - Grafana organization name in which the resource should be managed or queried.
            - The authenticated user must be a member of this organization.
            - Not used when O(grafana_api_key) is set, because an API key only
              belongs to one organization.
            - Mutually exclusive with O(org_id).
        type: str
"""
