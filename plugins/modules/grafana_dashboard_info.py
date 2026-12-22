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
    - O(folder) limits the search to dashboards directly in that folder, not in its
      subfolders. If it is not set, dashboards in every folder are gathered.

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
- community.grafana.folder_resource

notes:
- Ansible scrubs module output, so any text in RV(dashboards) that matches a secret
  option, such as O(url_password), is replaced with a placeholder. To back up
  dashboards, use M(community.grafana.grafana_dashboard) with
  O(community.grafana.grafana_dashboard#module:state=export), which writes them to
  files unmodified.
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

- name: Find the dashboards in a folder to back up
  community.grafana.grafana_dashboard_info:
    grafana_url: https://grafana.company.com
    grafana_user: admin
    grafana_password: "{{ grafana_password }}"
    org_name: Engineering
    folder: Infrastructure
  register: infra

- name: Export one file per dashboard
  community.grafana.grafana_dashboard:
    grafana_url: https://grafana.company.com
    grafana_user: admin
    grafana_password: "{{ grafana_password }}"
    org_name: Engineering
    state: export
    uid: "{{ item }}"
    path: "/backups/{{ item }}.json"
  loop: "{{ infra.dashboards.keys() | list }}"

- name: Get the uids of every dashboard tagged linux and production
  community.grafana.grafana_dashboard_info:
    grafana_url: https://grafana.company.com
    grafana_api_key: "{{ grafana_api_key }}"
    tags: [linux, production]
  register: tagged

- name: Show them
  ansible.builtin.debug:
    msg: "{{ tagged.dashboards.keys() | list }}"
"""

RETURN = """
dashboards:
    description:
        - The gathered dashboards, keyed by the uid of each dashboard.
        - When O(uid) is set, this holds one dashboard, or is empty if it does not
          exist.
    returned: always
    type: dict
    sample:
        node-exporter-full:
            uid: node-exporter-full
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
        be2f1a3c:
            uid: be2f1a3c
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
    DashboardAPI,
    FolderAPI,
)
from ansible_collections.community.grafana.plugins.module_utils.models._dashboard import (
    Dashboard,
)
from ansible_collections.community.grafana.plugins.module_utils._rest_module import (
    GrafanaRestModule,
    handle_api_errors,
)
from ansible_collections.community.grafana.plugins.module_utils._arg_spec_fragments import (
    FolderResource,
    OrgResource,
    RestApiClient,
)


class DashboardInfoModule(GrafanaRestModule):
    def __init__(self, module: AnsibleModule):
        """
        Build the dashboard and folder APIs.

        Args:
            module: The grafana_dashboard_info module.

        Raises:
            GrafanaAPIError: The organization could not be looked up or
                selected.
        """
        super().__init__(module)
        self.api = DashboardAPI(self.client)
        self.folders = FolderAPI(self.client)

    def gather(self):
        """
        Gather the dashboards that match the options.

        A dashboard is looked up by the uid option if it is set, otherwise
        searched for by the folder, title and tags options. With the
        gather_model option, each search result is looked up by uid to add its
        version, provisioned and dashboard JSON.

        Returns:
            The dashboards as Dashboard.to_output formats them, keyed by uid.
            Empty if none match.

        Raises:
            GrafanaAPIError: Grafana answered with an error, or the folder
                option names a folder that does not exist.
        """
        uid = self.params.get("uid")
        dashboards = []

        if uid:
            response = self.api.get_by_uid(uid)
            if response:
                dashboards = [Dashboard(response).to_output()]

        else:
            for dash_data in self._query_dashboards():
                if self.params["gather_model"]:
                    # Attempt to gather detailed data. But fallback if data is None,
                    # for example when the dashboard was deleted in the meantime.
                    dash_data = self.api.get_by_uid(dash_data["uid"]) or dash_data
                dashboards.append(Dashboard(dash_data).to_output())

        return {d["uid"]: d for d in dashboards}

    def _query_dashboards(self):
        """
        Search for the dashboards that match the folder, title and tags options.

        Returns:
            The search results. The title must match exactly, and only
            dashboards directly in the folder are included.

        Raises:
            GrafanaAPIError: Grafana answered with an error, or the folder
                option names a folder that does not exist.
        """
        p = self.params
        folder_uids = None  # search all folders

        if p.get("folder"):
            # determine the folder to search in
            folder_uid = self.folders.get_by_uid_or_name(
                p["folder"], p.get("parent_folder")
            )
            folder_uids = [folder_uid]

        hits = self.api.search_dashboards(
            query=p.get("title"), folder_uids=folder_uids, tags=p.get("tags")
        )

        if p.get("title"):
            # include only matching titles
            hits = [h for h in hits if h.get("title") == p["title"]]
        return hits


def setup_module_object():
    """
    Build the module and check its options.

    Returns:
        The AnsibleModule.
    """
    argument_spec = RestApiClient.argument_spec()
    argument_spec.update(OrgResource.argument_spec())
    argument_spec.update(FolderResource.argument_spec())
    argument_spec.update(
        uid=dict(type="str"),
        title=dict(type="str"),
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
        required_by=FolderResource.required_by(),
    )


def main():
    """
    Run the module.
    """
    module = setup_module_object()
    with handle_api_errors(module):
        dashboards = DashboardInfoModule(module).gather()
    module.exit_json(changed=False, dashboards=dashboards)


if __name__ == "__main__":
    main()
