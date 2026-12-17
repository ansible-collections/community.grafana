#!/usr/bin/python
# -*- coding: utf-8 -*-

# Copyright: (c) 2026, Ansible Community
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

DOCUMENTATION = """
module: grafana_plugin
author:
  - Thierry Sallé (@seuf)
  - Mike Morency (@mikemorency)

short_description: Manage Grafana plugins via grafana-cli
description:
  - Install and remove Grafana plugins.
  - See U(https://grafana.com/docs/plugins/installation/) for upstream documentation.

requirements:
  - The grafana CLI (or legacy grafana-cli) must be installed and accessible on the Ansible host's
    path.

options:
  name:
    description:
      - The name of the plugin to manage.
    required: true
    type: str
  version:
    description:
      - The desired version of the plugin.
      - If the version is greater than the installed version, the plugin is updated.
        If the version is less than the installed version, the plugin is downgraded.
      - If this value is undefined, it defaults to V(latest). V(latest) is resolved to the newest
        version available in O(grafana_repo).
      - If this value is undefined or V(latest) and O(grafana_plugin_url) is set, no version
        comparison is done. The plugin is only installed if it is missing.
      - If both this value and O(grafana_plugin_url) are set, this value must match the version of
        the plugin at O(grafana_plugin_url), or the module fails after installing it.
    type: str
  grafana_homepath:
    description:
      - The Grafana home directory, which holds the C(conf/defaults.ini) file. It is passed to the
        CLI as C(--homepath).
      - From Grafana 11.6, the CLI reads its config when installing plugins and fails if it cannot
        find this directory.
      - The default is the home directory used by the official deb and rpm packages and the
        official Docker image.
    type: path
    default: /usr/share/grafana
  grafana_plugins_dir:
    description:
      - The directory where the plugin should be installed.
    type: path
    default: /var/lib/grafana/plugins
  grafana_repo:
    description:
      - The HTTPS URL to the Grafana plugin repository to use.
    type: str
    default: https://grafana.com/api/plugins
  grafana_plugin_url:
    description:
      - The full HTTPS URL to the plugin zip file. If set, the plugin is downloaded from this URL
        instead of from O(grafana_repo).
      - Requires Grafana 4.6.x or later.
    type: str
  state:
    description:
      - Whether the plugin should be installed or uninstalled.
      - If V(present), the plugin is installed and its version will match O(version).
      - If V(absent), the plugin is uninstalled. O(version) is ignored.
    choices:
      - present
      - absent
    default: present
    type: str
  validate_certs:
    description:
      - If false, the C(--insecure) flag will be added to all grafana CLI commands.
      - This option controls if HTTPS certificates are validated when downloading plugins.
    default: false
    type: bool

attributes:
  check_mode:
    description: Can run in check_mode and return changed status prediction without modifying target.
    support: full
  diff_mode:
    description: Will return details on what has changed (or possibly needs changing in check_mode), when in diff mode.
    support: full
"""

EXAMPLES = """
---
- name: Install/update Grafana piechart panel plugin
  community.grafana.grafana_plugin:
    name: grafana-piechart-panel
    version: latest
    state: present

- name: Install a specific version of a plugin
  community.grafana.grafana_plugin:
    name: grafana-clock-panel
    version: 2.1.3

- name: Install a plugin into a custom plugins directory
  community.grafana.grafana_plugin:
    name: grafana-worldmap-panel
    version: latest
    grafana_plugins_dir: /opt/grafana/plugins

- name: Install a plugin from a private plugin repository
  community.grafana.grafana_plugin:
    name: my-company-panel
    version: latest
    grafana_repo: https://plugins.example.com/api/plugins
    validate_certs: true

- name: Install a plugin from a zip file URL
  community.grafana.grafana_plugin:
    name: my-company-panel
    grafana_plugin_url: https://example.com/downloads/my-company-panel-1.0.0.zip

- name: Remove a plugin
  community.grafana.grafana_plugin:
    name: grafana-worldmap-panel
    state: absent
"""

RETURN = """
---
version:
  description:
    - The version of the plugin after the module runs.
    - Null if the plugin is not installed, for example when O(state=absent).
    - In check mode, this is the version that would have been installed. This is null in check mode
      if the plugin is installed from O(grafana_plugin_url) without O(version), because the version
      cannot be known until the plugin is installed.
  type: str
  returned: always
  sample: 1.6.4
msg:
  description:
    - A human-readable message explaining why no change was made.
  type: str
  returned: when the plugin is already in the desired state
  sample: Grafana plugin grafana-piechart-panel already installed
"""

import traceback

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.community.grafana.plugins.module_utils.base import (
    GrafanaModuleBase,
)
from ansible_collections.community.grafana.plugins.module_utils._cli import (
    GrafanaPluginsCli,
)

__metaclass__ = type


class PluginModule(GrafanaModuleBase):
    def __init__(self, module: AnsibleModule) -> None:
        super().__init__(module=module)
        self.plugin_name = self.params["name"]
        self._is_url_sourced = bool(self.params.get("grafana_plugin_url"))
        self.cli = GrafanaPluginsCli(module=module)
        self.desired_version = self._resolve_desired_version()
        self.installed_version = self._resolve_installed_version()

    def _resolve_desired_version(self) -> str:
        """
        Work out which version of the plugin should be installed.

        If the ``version`` parameter is unset or ``latest``, the newest version in the remote
        repository is used, unless the plugin is installed from a URL.

        Returns:
            The desired version. None if ``state`` is ``absent``, or if the plugin
                is installed from a URL and no specific version was requested.

        Raises:
            SystemExit: From ``module.fail_json``, if the latest version of the plugin
                cannot be found in the remote repository.
        """
        if self.params["state"] == "absent":
            return None

        _v = self.params.get("version", None)
        if _v == "latest":
            _v = None

        if self._is_url_sourced or _v is not None:
            return _v

        _v = self.cli.get_latest_plugin_version(plugin_name=self.plugin_name)
        if _v is None:
            self.module.fail_json(
                msg=f"Could not determine latest version of {self.plugin_name}"
            )

        return _v

    def _resolve_installed_version(self) -> str:
        """
        Look up the installed version of the plugin.

        Returns:
            The installed version, or None if the plugin is not installed.
        """
        return self.cli.get_installed_plugin_version(plugin_name=self.plugin_name)

    def install_is_needed(self) -> bool:
        """
        Check whether the plugin needs to be installed or have its version changed.

        Returns:
            True if the plugin is missing, or if its installed version differs from the
                desired version. False if the plugin is installed from a URL without a
                specific version and is already installed.
        """
        if self.installed_version is None:
            return True

        if self._is_url_sourced and self.desired_version is None:
            return False

        if self.desired_version == self.installed_version:
            return False

        return True

    def perform_install(self) -> None:
        """
        Install the desired version of the plugin and refresh the installed version.

        Raises:
            SystemExit: From ``module.fail_json``, if the CLI command fails, or if the
                installed version does not match the desired version afterwards.
        """
        self.cli.install_plugin(
            self.plugin_name, self.desired_version
        )  # desired None means omit the version arg
        self.installed_version = self._resolve_installed_version()
        if self.desired_version and self.installed_version != self.desired_version:
            # Note to dev, this may happen when the version in a url sourced plugin does not match the desired version
            msg = (
                f"The grafana plugin {self.plugin_name}'s installed version {self.installed_version} does "
                f"not match the desired version {self.desired_version}."
            )
            if self._is_url_sourced:
                msg += (
                    " This may be because the plugin at the source URL has a different version than "
                    "the module's version parameter."
                )
            self.module.fail_json(msg=msg)

    def perform_uninstall(self) -> None:
        """
        Uninstall the plugin.

        Raises:
            SystemExit: From ``module.fail_json``, if the CLI command fails.
        """
        self.cli.uninstall_plugin(self.plugin_name)
        self.installed_version = None


def do_present_state(module: AnsibleModule, result: dict, pm: PluginModule) -> None:
    """
    Make sure the plugin is installed with the desired version.

    In check mode, the result reports the change that would be made, without installing.

    Args:
        module: The module being run.
        result: The module result. It is updated in place.
        pm: The plugin module logic for the plugin being managed.
    """
    if not pm.install_is_needed():
        result["msg"] = f"Grafana plugin {pm.plugin_name} already installed"
        return

    result["changed"] = True
    result["version"] = pm.desired_version
    result["diff"] = {
        "before": {"version": pm.installed_version},
        "after": {"version": pm.desired_version},
    }
    if module.check_mode:
        return

    pm.perform_install()
    result["diff"]["after"] = {"version": pm.installed_version}
    result["version"] = pm.installed_version


def do_absent_state(module: AnsibleModule, result: dict, pm: PluginModule) -> None:
    """
    Make sure the plugin is not installed.

    In check mode, the result reports the change that would be made, without uninstalling.

    Args:
        module: The module being run.
        result: The module result. It is updated in place.
        pm: The plugin module logic for the plugin being managed.
    """
    if pm.installed_version is None:
        result["msg"] = f"Grafana plugin {pm.plugin_name} is already uninstalled."
        return

    result["changed"] = True
    result["version"] = None
    result["diff"] = {
        "before": {"version": pm.installed_version},
        "after": {"version": None},
    }
    if module.check_mode:
        return

    pm.perform_uninstall()


def main():
    module = AnsibleModule(
        argument_spec=dict(
            name=dict(required=True, type="str"),
            version=dict(type="str"),
            grafana_homepath=dict(type="path", default="/usr/share/grafana"),
            grafana_plugins_dir=dict(type="path", default="/var/lib/grafana/plugins"),
            grafana_repo=dict(type="str", default="https://grafana.com/api/plugins"),
            grafana_plugin_url=dict(type="str"),
            validate_certs=dict(type="bool", default=False),
            state=dict(choices=["present", "absent"], default="present"),
        ),
        supports_check_mode=True,
    )

    # big try/except wrapper since we are using the CLI almost immediately
    try:
        pm = PluginModule(module)
        result = {
            "changed": False,
            "version": pm.installed_version,
        }

        if module.params["state"] == "present":
            do_present_state(module, result, pm)
        elif module.params["state"] == "absent":
            do_absent_state(module, result, pm)

    except Exception as e:
        module.fail_json(
            msg=f"Unexpected error: {type(e).__name__}: {e}",
            exception=traceback.format_exc(),
        )

    module.exit_json(**result)


if __name__ == "__main__":
    main()
