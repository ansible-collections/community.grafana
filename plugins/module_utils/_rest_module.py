# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
#
# Copyright: (c) 2026, Ansible Community
#


from __future__ import absolute_import, division, print_function

__metaclass__ = type

from contextlib import contextmanager

from ansible.module_utils.basic import AnsibleModule

from .base import GrafanaModuleBase
from .api_clients._client import GrafanaAPIError, GrafanaClient


@contextmanager
def handle_api_errors(module):
    """
    Fail the module on any GrafanaAPIError raised in the block.

    API classes raise instead of failing so that they work outside of modules
    and so that callers can handle errors they expect. Wrap the module's main
    work in this to report everything else.
    """
    try:
        yield
    except GrafanaAPIError as e:
        module.fail_json(**e.to_dict())


class GrafanaRestModule(GrafanaModuleBase):
    """
    Base class for modules that talk to the Grafana HTTP API.

    Builds a GrafanaClient from the module parameters and selects the
    organization for basic auth. API keys and service account tokens are
    already scoped to a single organization, so no switch is done for them.

    The constructor calls the API, so create the object inside
    handle_api_errors.
    """

    def __init__(self, module: AnsibleModule):
        """
        Build the client and switch to the organization to work in.

        Fails the module if the timeout option is less than 1, or if no
        organization has the name in the org_name option.

        Args:
            module: The module, with the RestApiClient options and, for basic
                auth, the OrgResource options.

        Raises:
            GrafanaAPIError: The organization could not be looked up or
                selected.
        """
        super().__init__(module)
        # Modules that do not use the RestApiClient options have no timeout
        # option, and keep the client default.
        extra = {}
        timeout = self.params.get("timeout")
        if timeout is not None:
            # urllib treats 0 as a non-blocking socket, so every request would
            # fail with an unclear error.
            if timeout < 1:
                self.module.fail_json(
                    msg=f"timeout must be at least 1 second, not {timeout}"
                )
            extra["timeout"] = timeout
        self.client = GrafanaClient(
            url=self.params["url"],
            api_key=self.params.get("grafana_api_key"),
            username=self.params.get("url_username"),
            password=self.params.get("url_password"),
            validate_certs=self.params.get("validate_certs", True),
            use_proxy=self.params.get("use_proxy", True),
            client_cert=self.params.get("client_cert"),
            client_key=self.params.get("client_key"),
            **extra,
        )

        self.org_id = None
        if not self.params.get("grafana_api_key"):
            self.org_id = self._resolve_org_id()
            if self.org_id is not None:
                self.client.switch_active_organization(self.org_id)

    def _resolve_org_id(self):
        org_name = self.params.get("org_name")
        if not org_name:
            return self.params.get("org_id")

        org_id = self.client.get_organization_id_by_name(org_name)
        if org_id is None:
            self.module.fail_json(
                msg=f"Unable to find an organization with the name {org_name}"
            )
        return org_id
