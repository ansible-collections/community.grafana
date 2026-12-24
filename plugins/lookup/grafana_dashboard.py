# (c) 2018 Ansible Project
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = """
name: grafana_dashboard
author: Thierry Salle (@seuf)
short_description: list or search grafana dashboards
description:
  - This lookup returns a list of grafana dashboards with possibility to filter them by query.
deprecated:
  removed_in: 4.0.0
  why: >-
    The M(community.grafana.grafana_dashboard_info) module covers the same use case. It is built on the
    collection's shared API client, gets every page of the search results, can select the organization by name,
    filter by folder and tags, and gather the dashboard JSON.
  alternative: Use M(community.grafana.grafana_dashboard_info) instead.
notes:
  - >-
    To move to M(community.grafana.grafana_dashboard_info), run it as a task, for example with
    C(delegate_to: localhost), and register its result. RV(community.grafana.grafana_dashboard_info#module:dashboards)
    is a dictionary keyed by uid, so use C(result.dashboards.values() | list) to get a list like this lookup returns.
  - >-
    The options map as follows. O(grafana_url), O(grafana_user), O(grafana_password), O(grafana_api_key) and
    O(validate_certs) keep their names. O(grafana_org_id) becomes
    O(community.grafana.grafana_dashboard_info#module:org_id), or
    O(community.grafana.grafana_dashboard_info#module:org_name) to select the organization by name.
  - >-
    O(search) matches part of the title, ignoring case.
    O(community.grafana.grafana_dashboard_info#module:title) only matches the whole title, so to keep the
    behavior of O(search), filter the result instead, for example with
    C(result.dashboards.values() | selectattr('title', 'search', '(?i)foo') | list).
  - >-
    O(ca_path) has no equivalent option. Add the CA certificate to the system trust store, or point the
    E(SSL_CERT_FILE) environment variable of the task at the CA bundle.
  - >-
    This lookup also returns folders that match O(search), and the raw fields of Grafana's search, such as C(type),
    C(isStarred) and C(folderUrl). M(community.grafana.grafana_dashboard_info) only returns dashboards, with the
    fields documented in RV(community.grafana.grafana_dashboard_info#module:dashboards).
  - >-
    The migration guide has more details and examples:
    U(https://github.com/ansible-collections/community.grafana/blob/main/docs/migrating-from-grafana-dashboard-lookup.md).
options:
  grafana_url:
    description: url of grafana.
    env:
      - name: GRAFANA_URL
    default: http://127.0.0.1:3000
  grafana_api_key:
    description:
      - Grafana API key.
      - When C(grafana_api_key) is set, the options C(grafana_user), C(grafana_password) and C(grafana_org_id) are ignored.
    env:
      - name: GRAFANA_API_KEY
  grafana_user:
    description: grafana authentication user.
    env:
      - name: GRAFANA_USER
    default: admin
  grafana_password:
    description:  grafana authentication password.
    env:
      - name: GRAFANA_PASSWORD
    default: admin
  grafana_org_id:
    description: grafana organisation id.
    env:
      - name: GRAFANA_ORG_ID
    default: 1
  search:
    description: optional filter for dashboard search.
    env:
      - name: GRAFANA_DASHBOARD_SEARCH
  validate_certs:
    description: flag to control SSL certificate validation
    type: boolean
    default: true
  ca_path:
    description: string of the file system path to CA cert bundle to use for validation
    type: string
"""

EXAMPLES = """
- name: get project foo grafana dashboards
  set_fact:
    grafana_dashboards: "{{ lookup('grafana_dashboard', 'grafana_url=http://grafana.company.com grafana_user=admin grafana_password=admin search=foo') }}"

- name: get all grafana dashboards
  set_fact:
    grafana_dashboards: "{{ lookup('grafana_dashboard', 'grafana_url=http://grafana.company.com grafana_api_key=' ~ grafana_api_key) }}"

- name: get project foo grafana dashboards (validate SSL certificates of the instance with custom CA Certificate Bundle)
  set_fact:
    grafana_dashboards: |
        {{
            lookup(
              'grafana_dashboard',
              'grafana_url=https://grafana.company.com grafana_user=admin grafana_password=admin search=foo',
              validate_certs=true,
              ca_path='/path/to/chain.crt'
            )
        }}

# This lookup is deprecated. The first example above, with the grafana_dashboard_info module:
- name: get grafana dashboards
  community.grafana.grafana_dashboard_info:
    grafana_url: http://grafana.company.com
    grafana_user: admin
    grafana_password: admin
  delegate_to: localhost
  register: result

- name: keep project foo grafana dashboards
  set_fact:
    grafana_dashboards: "{{ result.dashboards.values() | selectattr('title', 'search', '(?i)foo') | list }}"
"""

import json
import os
from urllib.error import HTTPError
from ansible.errors import AnsibleError
from ansible.plugins.lookup import LookupBase
from ansible.module_utils.urls import basic_auth_header, open_url, SSLValidationError
from ansible.module_utils.common.text.converters import to_native
from ansible.utils.display import Display

display = Display()


ANSIBLE_GRAFANA_URL = "http://127.0.0.1:3000"
ANSIBLE_GRAFANA_API_KEY = None
ANSIBLE_GRAFANA_USER = "admin"
ANSIBLE_GRAFANA_PASSWORD = "admin"
ANSIBLE_GRAFANA_ORG_ID = 1
ANSIBLE_GRAFANA_DASHBOARD_SEARCH = None

if os.getenv("GRAFANA_URL") is not None:
    ANSIBLE_GRAFANA_URL = os.environ["GRAFANA_URL"]

if os.getenv("GRAFANA_API_KEY") is not None:
    ANSIBLE_GRAFANA_API_KEY = os.environ["GRAFANA_API_KEY"]

if os.getenv("GRAFANA_USER") is not None:
    ANSIBLE_GRAFANA_USER = os.environ["GRAFANA_USER"]

if os.getenv("GRAFANA_PASSWORD") is not None:
    ANSIBLE_GRAFANA_PASSWORD = os.environ["GRAFANA_PASSWORD"]

if os.getenv("GRAFANA_ORG_ID") is not None:
    ANSIBLE_GRAFANA_ORG_ID = os.environ["GRAFANA_ORG_ID"]

if os.getenv("GRAFANA_DASHBOARD_SEARCH") is not None:
    ANSIBLE_GRAFANA_DASHBOARD_SEARCH = os.environ["GRAFANA_DASHBOARD_SEARCH"]


class GrafanaAPIException(Exception):
    pass


class GrafanaAPI:
    def __init__(self, validate_certs, ca_path, **kwargs):
        self.grafana_url = kwargs.get("grafana_url", ANSIBLE_GRAFANA_URL)
        self.grafana_api_key = kwargs.get("grafana_api_key", ANSIBLE_GRAFANA_API_KEY)
        self.grafana_user = kwargs.get("grafana_user", ANSIBLE_GRAFANA_USER)
        self.grafana_password = kwargs.get("grafana_password", ANSIBLE_GRAFANA_PASSWORD)
        self.grafana_org_id = kwargs.get("grafana_org_id", ANSIBLE_GRAFANA_ORG_ID)
        self.search = kwargs.get("search", ANSIBLE_GRAFANA_DASHBOARD_SEARCH)
        self.validate_certs = validate_certs
        self.ca_path = ca_path

    def grafana_switch_organisation(self, headers):
        try:
            r = open_url(
                "%s/api/user/using/%s" % (self.grafana_url, self.grafana_org_id),
                headers=headers,
                method="POST",
                validate_certs=self.validate_certs,
                ca_path=self.ca_path,
            )
        except HTTPError as e:
            raise GrafanaAPIException(
                "Unable to switch to organization %s : %s"
                % (self.grafana_org_id, to_native(e))
            )
        except SSLValidationError as e:
            raise GrafanaAPIException(
                "Unable to validate server's certificate with %s: %s"
                % (self.ca_path, to_native(e))
            )
        if r.getcode() != 200:
            raise GrafanaAPIException(
                "Unable to switch to organization %s : %s"
                % (self.grafana_org_id, str(r.getcode()))
            )

    def grafana_headers(self):
        headers = {"content-type": "application/json; charset=utf8"}
        if self.grafana_api_key:
            headers["Authorization"] = "Bearer %s" % self.grafana_api_key
        else:
            headers["Authorization"] = basic_auth_header(
                self.grafana_user, self.grafana_password
            )
            self.grafana_switch_organisation(headers)

        return headers

    def grafana_list_dashboards(self):
        # define http headers
        headers = self.grafana_headers()

        dashboard_list = []
        try:
            if self.search:
                r = open_url(
                    "%s/api/search?query=%s" % (self.grafana_url, self.search),
                    headers=headers,
                    method="GET",
                    validate_certs=self.validate_certs,
                    ca_path=self.ca_path,
                )
            else:
                r = open_url(
                    "%s/api/search/" % self.grafana_url,
                    headers=headers,
                    method="GET",
                    validate_certs=self.validate_certs,
                    ca_path=self.ca_path,
                )
        except HTTPError as e:
            raise GrafanaAPIException("Unable to search dashboards : %s" % to_native(e))
        except SSLValidationError as e:
            raise GrafanaAPIException(
                "Unable to validate server's certificate with %s: %s"
                % (self.ca_path, to_native(e))
            )
        if r.getcode() == 200:
            try:
                dashboard_list = json.loads(r.read())
            except Exception as e:
                raise GrafanaAPIException("Unable to parse json list %s" % to_native(e))
        else:
            raise GrafanaAPIException(
                "Unable to list grafana dashboards : %s" % str(r.getcode())
            )

        return dashboard_list


class LookupModule(LookupBase):
    def run(self, terms, variables=None, **kwargs):
        self.set_options(var_options=variables, direct=kwargs)
        grafana_args = terms[0].split(" ")
        grafana_dict = {}
        ret = []

        for param in grafana_args:
            try:
                key, value = param.split("=", 1)
            except ValueError:
                raise AnsibleError(
                    "grafana_dashboard lookup plugin needs key=value pairs, but received %s"
                    % terms
                )
            grafana_dict[key] = value

        grafana = GrafanaAPI(
            validate_certs=self.get_option("validate_certs"),
            ca_path=self.get_option("ca_path"),
            **grafana_dict,
        )

        ret = grafana.grafana_list_dashboards()

        return ret
