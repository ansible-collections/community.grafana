# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
#
# Copyright: (c) 2026, Ansible Community
#

from __future__ import absolute_import, division, print_function

__metaclass__ = type


class ModuleDocFragment(object):
    # Connection options for modules built on the REST API client in
    # plugins/module_utils/api_clients. Kept in step with
    # RestApiClient.argument_spec() in plugins/module_utils/_arg_spec_fragments.py.
    DOCUMENTATION = r"""
options:
    url:
        description:
            - The Grafana URL.
        required: true
        type: str
        aliases: [ grafana_url ]
    url_username:
        description:
            - The Grafana user for API authentication.
            - Mutually exclusive with O(grafana_api_key).
        default: admin
        type: str
        aliases: [ grafana_user ]
    url_password:
        description:
            - The Grafana password for API authentication.
        default: admin
        type: str
        aliases: [ grafana_password ]
    grafana_api_key:
        description:
            - The Grafana API key or service account token.
            - If set, it is used instead of O(url_username) and O(url_password).
            - Mutually exclusive with O(url_username).
        type: str
    use_proxy:
        description:
            - If V(false), it will not use a proxy, even if one is defined in an environment variable on the target hosts.
        type: bool
        default: true
    validate_certs:
        description:
            - If V(false), SSL certificates will not be validated.
            - This should only be set to V(false) on personally controlled sites using self-signed certificates.
        type: bool
        default: true
    client_cert:
        description:
            - PEM formatted certificate chain file to be used for SSL client authentication.
            - This file can also include the key as well, and if the key is included, O(client_key) is not required.
        type: path
    client_key:
        description:
            - PEM formatted file that contains your private key to be used for SSL client authentication.
            - If O(client_cert) contains both the certificate and key, this option is not required.
        type: path
    timeout:
        description:
            - The number of seconds to wait for each request to Grafana.
            - Some requests, such as deleting a large dashboard, can take longer than the default.
            - Must be at least V(1).
        type: int
        default: 10
        version_added: 3.1.0
"""
