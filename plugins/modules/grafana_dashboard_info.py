#!/usr/bin/python
# -*- coding: utf-8 -*-

# Copyright: (c) 2026, Mike Morency (@mikemorency)
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = """
module: grafana_dashboard_info
author:
    - Mike Morency (@mikemorency)

short_description: Gather information about Grafana dashboards
version_added: 3.1.0
description:
    - Gather information about the dashboards of one Grafana organization.
    - Look up a single dashboard by O(uid), or search for dashboards by O(title),
      O(folder) and O(tags). With none of these, every dashboard is gathered.

options:
    uid:
        description:
            - The uid of the dashboard to gather.
            - Mutually exclusive with O(title), O(folder) and O(tags).
        type: str
    title:
        description:
            - Only gather dashboards with exactly this title. The match is case
              sensitive.
        type: str
    folder:
        description:
            - Only gather dashboards directly in this folder, given by its uid or
              its title. Dashboards in its subfolders are not gathered.
            - A uid is tried first. A title is looked up among the folders directly
              under O(parent_folder), or among the top level folders.
            - V(General) is the root folder.
            - If not set, dashboards in every folder are gathered.
        type: str
    parent_folder:
        description:
            - The uid of the parent of O(folder), when O(folder) is a subfolder given
              by its title.
        type: str
    tags:
        description:
            - Only gather dashboards that have every one of these tags.
        type: list
        elements: str
    gather_model:
        description:
            - If V(true), look up each dashboard to add its dashboard JSON as
              RV(dashboards[].model), with RV(dashboards[].version) and
              RV(dashboards[].provisioned). This makes one extra API call per
              dashboard.
            - If V(false), each dashboard has the fields of Grafana's search, and
              those three are V(null).
            - Has no effect when O(uid) is set, since the lookup returns every field.
        default: false
        type: bool

extends_documentation_fragment:
- community.grafana.rest_api_client
- community.grafana.org_resource

notes:
- Only dashboards the authenticated user is allowed to read are returned.
"""

EXAMPLES = """
- name: Gather every dashboard
  community.grafana.grafana_dashboard_info:
    grafana_url: https://grafana.company.com
    grafana_api_key: "{{ grafana_api_key }}"
  register: all_dashboards

- name: Gather one dashboard with its JSON
  community.grafana.grafana_dashboard_info:
    grafana_url: https://grafana.company.com
    grafana_api_key: "{{ grafana_api_key }}"
    uid: node-exporter-full
  register: node_exporter

- name: Save the dashboard JSON to a file
  ansible.builtin.copy:
    content: "{{ node_exporter.dashboards[0].model | to_nice_json }}"
    dest: /path/to/dashboards/node-exporter-full.json
  when: node_exporter.dashboards | length == 1

- name: Back up every dashboard in a folder
  community.grafana.grafana_dashboard_info:
    grafana_url: https://grafana.company.com
    grafana_user: admin
    grafana_password: "{{ grafana_password }}"
    org_name: Engineering
    folder: Infrastructure
    gather_model: true
  register: infra

- name: Write one file per dashboard
  ansible.builtin.copy:
    content: "{{ item.model | to_nice_json }}"
    dest: "/backups/{{ item.uid }}.json"
  loop: "{{ infra.dashboards }}"
  loop_control:
    label: "{{ item.title }}"

- name: Get the uids of every dashboard tagged linux and production
  community.grafana.grafana_dashboard_info:
    grafana_url: https://grafana.company.com
    grafana_api_key: "{{ grafana_api_key }}"
    tags: [linux, production]
  register: tagged

- name: Show them
  ansible.builtin.debug:
    msg: "{{ tagged.dashboards | map(attribute='uid') }}"
"""

RETURN = """
dashboards:
    description:
        - The gathered dashboards, ordered by title.
        - When O(uid) is set, this holds one dashboard, or is empty if it does not
          exist.
    returned: always
    type: list
    elements: dict
    sample:
        - uid: node-exporter-full
          id: 12
          title: Node Exporter
          url: /d/node-exporter-full/node-exporter
          version: 3
          tags: [linux]
          folderUid: infrastructure
          folderTitle: Infrastructure
          provisioned: false
          model:
              uid: node-exporter-full
              id: 12
              title: Node Exporter
              version: 3
              tags: [linux]
              panels: []
              schemaVersion: 39
        - uid: be2f1a3c
          id: 14
          title: Overview
          url: /d/be2f1a3c/overview
          version: null
          tags: []
          folderUid: null
          folderTitle: General
          provisioned: null
          model: null
    contains:
        uid:
            description: The uid of the dashboard.
            returned: always
            type: str
            sample: node-exporter-full
        id:
            description: The numeric id of the dashboard.
            returned: always
            type: int
            sample: 12
        title:
            description: The title of the dashboard.
            returned: always
            type: str
            sample: Node Exporter
        url:
            description: The path of the dashboard, relative to the Grafana URL.
            returned: always
            type: str
            sample: /d/node-exporter-full/node-exporter
        tags:
            description: The tags of the dashboard.
            returned: always
            type: list
            elements: str
            sample: [linux]
        folderUid:
            description: The uid of the folder the dashboard is in, or V(null) for the root folder.
            returned: always
            type: str
            sample: infrastructure
        folderTitle:
            description: The title of the folder the dashboard is in.
            returned: always
            type: str
            sample: Infrastructure
        version:
            description:
                - Incremented by Grafana each time the dashboard is saved.
                - V(null) unless O(uid) is set or O(gather_model=true).
            returned: always
            type: int
            sample: 3
        provisioned:
            description:
                - Whether the dashboard is provisioned from a file and cannot be
                  changed through the API.
                - V(null) unless O(uid) is set or O(gather_model=true).
            returned: always
            type: bool
            sample: false
        model:
            description:
                - The dashboard JSON.
                - V(null) unless O(uid) is set or O(gather_model=true).
            returned: always
            type: dict
            sample:
                uid: node-exporter-full
                title: Node Exporter
                panels: []
"""

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.community.grafana.plugins.module_utils.api_clients._dashboard import (
    GENERAL_FOLDER_UID,
    DashboardAPI,
    FolderAPI,
    dashboard_result,
)
from ansible_collections.community.grafana.plugins.module_utils._rest_module import (
    GrafanaRestModule,
    handle_api_errors,
)
from ansible_collections.community.grafana.plugins.module_utils._arg_spec_fragments import (
    OrgResource,
    RestApiClient,
)


class DashboardInfoModule(GrafanaRestModule):
    def __init__(self, module):
        super().__init__(module)
        self.api = DashboardAPI(self.client)
        self.folders = FolderAPI(self.client)

    def gather(self):
        p = self.params
        if p.get("uid"):
            response = self.api.get_by_uid(p["uid"])
            return [dashboard_result(response)] if response else []

        folder_uids = None
        if p.get("folder"):
            folder = self.folders.resolve(p["folder"], p.get("parent_folder"))
            folder_uids = [folder["uid"] if folder else GENERAL_FOLDER_UID]

        hits = self.api.search(
            query=p.get("title"), folder_uids=folder_uids, tags=p.get("tags")
        )
        if p.get("title"):
            hits = [h for h in hits if h.get("title") == p["title"]]

        dashboards = []
        for hit in hits:
            response = self.api.get_by_uid(hit["uid"]) if p["gather_model"] else None
            # Keep the search result if the dashboard was deleted in the meantime.
            if response:
                dashboards.append(dashboard_result(response))
            else:
                dashboards.append(dashboard_result(search_hit=hit))

        return sorted(dashboards, key=lambda d: ((d["title"] or "").lower(), d["uid"]))


def setup_module_object():
    argument_spec = RestApiClient.argument_spec()
    argument_spec.update(OrgResource.argument_spec())
    argument_spec.update(
        uid=dict(type="str"),
        title=dict(type="str"),
        folder=dict(type="str"),
        parent_folder=dict(type="str"),
        tags=dict(type="list", elements="str"),
        gather_model=dict(type="bool", default=False),
    )

    return AnsibleModule(
        argument_spec=argument_spec,
        supports_check_mode=True,
        required_together=RestApiClient.required_together(),
        mutually_exclusive=RestApiClient.mutually_exclusive()
        + OrgResource.mutually_exclusive()
        + [
            ["uid", "title"],
            ["uid", "folder"],
            ["uid", "tags"],
        ],
        required_by={"parent_folder": "folder"},
    )


def main():
    module = setup_module_object()
    with handle_api_errors(module):
        dashboards = DashboardInfoModule(module).gather()
    module.exit_json(changed=False, dashboards=dashboards)


if __name__ == "__main__":
    main()
