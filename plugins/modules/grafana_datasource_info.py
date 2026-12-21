#!/usr/bin/python
# -*- coding: utf-8 -*-

# Copyright: (c) 2026, Mike Morency (@mikemorency)
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = """
module: grafana_datasource_info
author:
    - Mike Morency (@mikemorency)

short_description: Gather information about Grafana datasources
version_added: 3.1.0
description:
    - Gather information about the datasources of one Grafana organization.
    - Look up a single datasource by O(uid) or O(name), or list every datasource
      when neither is set.
    - Secret values are never returned. See RV(datasources) for how they are
      reported.

options:
    org_id:
        description:
            - Grafana organization ID whose datasources are gathered.
            - Not used when O(grafana_api_key) is set, because an API key only
              belongs to one organization.
            - Mutually exclusive with O(org_name).
        default: 1
        type: int
    org_name:
        description:
            - Grafana organization name whose datasources are gathered.
            - The authenticated user must be a member of this organization.
            - Not used when O(grafana_api_key) is set, because an API key only
              belongs to one organization.
            - Mutually exclusive with O(org_id).
        type: str
    name:
        description:
            - The exact name of the datasource to gather. The match is case
              sensitive.
            - Mutually exclusive with O(uid).
            - If neither O(name) nor O(uid) is set, every datasource is gathered.
        type: str
    uid:
        description:
            - The uid of the datasource to gather.
            - Mutually exclusive with O(name).
            - If neither O(name) nor O(uid) is set, every datasource is gathered.
        type: str
    gather_all_details:
        description:
            - When listing every datasource, Grafana's list leaves out some fields,
              such as RV(datasources[].version), RV(datasources[].secureJsonFields),
              RV(datasources[].basicAuthUser) and RV(datasources[].withCredentials).
              It also has RV(datasources[].typeName), which a single lookup does not.
            - If V(true), each datasource is looked up again to gather every field.
              This makes one extra API call per datasource.
            - If V(false), each datasource has the fields of Grafana's list instead.
            - Has no effect when O(name) or O(uid) is set, since a single lookup
              already returns every field.
        default: true
        type: bool
    gather_health:
        description:
            - If V(true), run the health check of each gathered datasource and add
              the result as RV(datasources[].health).
            - This makes one extra API call per datasource. Health checks query the
              datasource's backend, so they can be slow and add load to it.
            - A failed health check does not make the module fail.
        default: false
        type: bool

notes:
    - Only datasources the authenticated user is allowed to read are returned.
    - When authenticating with a user and password, the module switches the user's
      active organization in Grafana to O(org_id) or O(org_name). This change stays
      after the task ends and also affects the user's browser sessions.

extends_documentation_fragment:
- community.grafana.basic_auth
- community.grafana.api_key
"""

EXAMPLES = """
- name: Gather every datasource
  community.grafana.grafana_datasource_info:
    grafana_url: "https://grafana.company.com"
    grafana_user: "admin"
    grafana_password: "xxxxxx"
  register: all_datasources

- name: Gather datasource names and uids quickly, without the extra lookups
  community.grafana.grafana_datasource_info:
    grafana_url: "https://grafana.company.com"
    grafana_api_key: "{{ grafana_api_key }}"
    gather_all_details: false
  register: all_datasources

- name: Gather one datasource by name in another organization
  community.grafana.grafana_datasource_info:
    grafana_url: "https://grafana.company.com"
    grafana_user: "admin"
    grafana_password: "xxxxxx"
    org_name: "Engineering"
    name: "prometheus"
  register: prometheus

- name: Check the health of one datasource
  community.grafana.grafana_datasource_info:
    grafana_url: "https://grafana.company.com"
    grafana_api_key: "{{ grafana_api_key }}"
    uid: "P1809F7CD0C75ACF3"
    gather_health: true
  register: ds

- name: Fail if the datasource is missing or unhealthy
  ansible.builtin.assert:
    that:
      - ds.datasources | length == 1
      - ds.datasources[0].health.status == "OK"
    fail_msg: "{{ ds.datasources[0].health.message | default('Datasource not found') }}"

- name: Gather the health of every datasource
  community.grafana.grafana_datasource_info:
    grafana_url: "https://grafana.company.com"
    grafana_api_key: "{{ grafana_api_key }}"
    gather_all_details: false
    gather_health: true
  register: all_datasources

- name: List the datasources whose health check failed
  ansible.builtin.debug:
    msg: "{{ item.name }} ({{ item.uid }}): {{ item.health.message }}"
  loop: "{{ all_datasources.datasources | selectattr('health.status', 'equalto', 'ERROR') }}"
  loop_control:
    label: "{{ item.name }}"

- name: Get the uids of every prometheus datasource
  ansible.builtin.set_fact:
    prometheus_uids: >-
      {{ all_datasources.datasources
         | selectattr('type', 'equalto', 'prometheus')
         | map(attribute='uid') }}
"""

RETURN = """
datasources:
  description:
    - The gathered datasources, as Grafana returns them, ordered by name. Grafana
      sorts names without regard to case.
    - When O(name) or O(uid) is set, this holds one datasource, or is empty if it
      does not exist.
    - The fields depend on the Grafana version, the datasource type, and
      O(gather_all_details).
    - Secret values are replaced by V(SENSITIVE). This covers any
      C(secureJsonData) values, the old C(password) and C(basicAuthPassword)
      fields, and C(jsonData) keys whose names suggest a secret, such as
      C(password), C(secret), C(token) or C(apiKey).
    - A username and password in C(url) are each replaced by C(****), for
      example C(http://****:****@prometheus:9090). A C(url) that holds an C(@)
      but cannot be parsed is replaced whole by V(SENSITIVE).
    - C(secureJsonFields) only lists which secrets are set, never their values,
      so it is returned as is.
  returned: always
  type: list
  elements: dict
  sample:
    - access: proxy
      apiVersion: ""
      basicAuth: true
      basicAuthUser: grafana
      database: ""
      id: 3
      isDefault: true
      jsonData:
        httpMethod: POST
        timeInterval: 30s
        tlsSkipVerify: false
      name: prometheus
      orgId: 1
      readOnly: false
      secureJsonFields:
        basicAuthPassword: true
      type: prometheus
      typeLogoUrl: public/app/plugins/datasource/prometheus/img/prometheus_logo.svg
      uid: P1809F7CD0C75ACF3
      url: http://****:****@prometheus:9090
      user: ""
      version: 2
      withCredentials: false
      health:
        status: OK
        message: Successfully queried the Prometheus API.
    - access: proxy
      apiVersion: ""
      basicAuth: false
      basicAuthUser: ""
      database: ""
      id: 7
      isDefault: false
      jsonData:
        password: SENSITIVE
        trends: true
        username: zabbix
      name: zabbix
      orgId: 1
      readOnly: false
      secureJsonFields: {}
      type: alexanderzobnin-zabbix-datasource
      typeLogoUrl: public/plugins/alexanderzobnin-zabbix-datasource/img/icn-zabbix-datasource.svg
      uid: be2f1a3c-7d4e-4f5a-9b6c-1d2e3f4a5b6c
      url: https://zabbix.company.com/api_jsonrpc.php
      user: ""
      version: 1
      withCredentials: false
      health:
        status: ERROR
        message: "Post \\"https://zabbix.company.com/api_jsonrpc.php\\": dial tcp: lookup zabbix.company.com: no such host"
  contains:
    id:
      description: The numeric ID of the datasource.
      returned: always
      type: int
      sample: 3
    uid:
      description: The unique identifier of the datasource.
      returned: always
      type: str
      sample: P1809F7CD0C75ACF3
    orgId:
      description: The ID of the organization the datasource belongs to.
      returned: always
      type: int
      sample: 1
    name:
      description: The name of the datasource.
      returned: always
      type: str
      sample: prometheus
    type:
      description: The plugin ID of the datasource type.
      returned: always
      type: str
      sample: prometheus
    typeName:
      description: The display name of the datasource type.
      returned: when O(gather_all_details=false) and neither O(name) nor O(uid) is set
      type: str
      sample: Prometheus
    typeLogoUrl:
      description: The path of the datasource type's logo, relative to the Grafana URL.
      returned: always
      type: str
      sample: public/app/plugins/datasource/prometheus/img/prometheus_logo.svg
    access:
      description: The access mode, V(proxy) or V(direct).
      returned: always
      type: str
      sample: proxy
    url:
      description:
        - The URL of the datasource.
        - A username and password in the URL are each replaced by C(****).
      returned: always
      type: str
      sample: http://prometheus:9090
    user:
      description: The user the datasource logs in with.
      returned: always
      type: str
      sample: ""
    database:
      description: The database of the datasource.
      returned: always
      type: str
      sample: ""
    basicAuth:
      description: Whether basic auth is used to connect to the datasource.
      returned: always
      type: bool
      sample: true
    basicAuthUser:
      description: The basic auth user.
      returned: when O(name) or O(uid) is set, or when O(gather_all_details=true)
      type: str
      sample: grafana
    withCredentials:
      description: Whether credentials are sent with cross-site requests.
      returned: when O(name) or O(uid) is set, or when O(gather_all_details=true)
      type: bool
      sample: false
    isDefault:
      description: Whether this is the default datasource of the organization.
      returned: always
      type: bool
      sample: true
    jsonData:
      description:
        - The settings of the datasource. The keys depend on its type.
        - Values of keys whose names suggest a secret are replaced by V(SENSITIVE).
      returned: always
      type: dict
      sample:
        httpMethod: POST
        timeInterval: 30s
    secureJsonFields:
      description:
        - The names of the secrets that are set, each with the value V(true).
        - Secret values are never returned.
      returned: when O(name) or O(uid) is set, or when O(gather_all_details=true)
      type: dict
      sample:
        basicAuthPassword: true
    version:
      description: Incremented by Grafana each time the datasource is updated.
      returned: when O(name) or O(uid) is set, or when O(gather_all_details=true)
      type: int
      sample: 2
    readOnly:
      description: Whether the datasource is provisioned from a file and cannot be changed through the API.
      returned: always
      type: bool
      sample: false
    health:
      description:
        - The result of the datasource's health check.
      returned: when O(gather_health=true)
      type: dict
      sample:
        status: OK
        message: Successfully queried the Prometheus API.
      contains:
        status:
          description:
            - V(OK) if the check passed, V(ERROR) if it failed.
            - V(UNKNOWN) means no result could be read, for example because the
              plugin has no health check or the user may not query the datasource.
          type: str
          sample: OK
        message:
          description:
            - The message of the health check, set by the datasource plugin.
            - For V(UNKNOWN), why no result could be read.
          type: str
          sample: Successfully queried the Prometheus API.
"""

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.community.grafana.plugins.module_utils.api_clients._datasource import (
    DatasourceAPI,
)
from ansible_collections.community.grafana.plugins.module_utils._rest_module import (
    GrafanaRestModule,
    handle_api_errors,
)
from ansible_collections.community.grafana.plugins.module_utils._sanitize import (
    sanitize_datasource,
)
from ansible_collections.community.grafana.plugins.module_utils import base


class DatasourceInfoModule(GrafanaRestModule):
    def __init__(self, module):
        super().__init__(module)
        self.api = DatasourceAPI(self.client)

    def gather(self):
        datasources = self._find_datasources()
        if self.params["gather_health"]:
            for ds in datasources:
                ds["health"] = self.api.get_health(ds["uid"])
        return [sanitize_datasource(ds) for ds in datasources]

    def _find_datasources(self):
        if self.params.get("uid"):
            ds = self.api.get_by_uid(self.params["uid"])
            return [ds] if ds else []
        if self.params.get("name"):
            ds = self.api.get_by_name(self.params["name"])
            return [ds] if ds else []

        datasources = self.api.list()
        if not self.params["gather_all_details"]:
            return datasources

        detailed = []
        for ds in datasources:
            # Keep the list entry if the datasource was deleted in the meantime.
            detailed.append(self.api.get_by_uid(ds["uid"]) or ds)
        return detailed


def setup_module_object():
    argument_spec = base.grafana_argument_spec()
    # The info module has no state, but the shared spec defines one.
    argument_spec.pop("state", None)
    argument_spec.update(
        org_id=dict(default=1, type="int"),
        org_name=dict(type="str"),
        name=dict(type="str"),
        uid=dict(type="str"),
        gather_all_details=dict(type="bool", default=True),
        gather_health=dict(type="bool", default=False),
    )

    return AnsibleModule(
        argument_spec=argument_spec,
        supports_check_mode=True,
        required_together=[["url_username", "url_password", "org_id"]],
        mutually_exclusive=[
            ["url_username", "grafana_api_key"],
            ["org_id", "org_name"],
            ["name", "uid"],
        ],
    )


def main():
    module = setup_module_object()
    with handle_api_errors(module):
        datasources = DatasourceInfoModule(module).gather()
    module.exit_json(changed=False, datasources=datasources)


if __name__ == "__main__":
    main()
