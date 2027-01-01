#!/usr/bin/python
# -*- coding: utf-8 -*-

# Copyright: (c) 2026, Ansible Community
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = """
module: grafana_plugin_info
author:
  - Mike Morency (@mikemorency)

short_description: Gather information about Grafana plugins via the grafana CLI
description:
  - Gather information about Grafana plugins installed locally, and plugins available in the
    remote plugin repository, using the grafana CLI.
  - Only plugins installed in the plugins directory are reported as local plugins. Core plugins
    that are built into Grafana are not included.

requirements:
  - The grafana CLI (or legacy grafana-cli) must be installed and accessible on the Ansible host's
    path.

options:
  names:
    description:
      - A list of plugin IDs to gather information about.
      - If this list is empty, information about all plugins is gathered.
    type: list
    elements: str
    default: []
  collect_local_plugins:
    description:
      - If true, gather information about plugins installed locally and return it in RV(local_plugins).
    type: bool
    default: true
  collect_available_versions:
    description:
      - If true, gather the versions available in the remote repository for each local plugin.
      - This requires one grafana CLI call per local plugin, and network access to O(grafana_repo).
      - This option has no effect if O(collect_local_plugins=false).
    type: bool
    default: true
  collect_remote_plugins:
    description:
      - If true, gather information about plugins available in the remote repository and return it
        in RV(remote_plugins).
      - This requires network access to O(grafana_repo).
    type: bool
    default: false
  grafana_homepath:
    description:
      - The Grafana home directory, which holds the C(conf/defaults.ini) file. It is passed to the
        CLI as C(--homepath).
      - From Grafana 11.6, the CLI reads its config and may fail if it cannot find this directory.
      - The default is the home directory used by the official deb and rpm packages and the
        official Docker image.
    type: path
    default: /usr/share/grafana
  grafana_plugins_dir:
    description:
      - The directory where plugins are installed.
    type: path
    default: /var/lib/grafana/plugins
  grafana_repo:
    description:
      - The HTTPS URL to the Grafana plugin repository to use.
    type: str
    default: https://grafana.com/api/plugins
  validate_certs:
    description:
      - If false, the C(--insecure) flag will be added to all grafana CLI commands.
      - This option controls if HTTPS certificates are validated when contacting the plugin repository.
    default: false
    type: bool

attributes:
  check_mode:
    support: full
    description: This module does not change anything, so it fully supports check mode.
"""

EXAMPLES = """
---
- name: Gather information about all installed plugins
  community.grafana.grafana_plugin_info:
  register: _plugins

- name: Show plugins that can be updated
  ansible.builtin.debug:
    msg: "{{ _plugins.local_plugins | dict2items | selectattr('value.can_update') | map(attribute='key') }}"

- name: Gather information about specific plugins, without contacting the remote repository
  community.grafana.grafana_plugin_info:
    names:
      - grafana-clock-panel
      - grafana-piechart-panel
    collect_available_versions: false

- name: Gather the latest version of every plugin in the remote repository
  community.grafana.grafana_plugin_info:
    collect_local_plugins: false
    collect_remote_plugins: true
"""

RETURN = """
---
local_plugins:
  description:
    - Information about plugins installed locally, keyed by plugin ID.
    - Empty if O(collect_local_plugins=false).
    - C(installed_version) is the version of the plugin that is installed.
    - C(available_versions) is the list of versions available in the remote repository, newest
      first. It is empty if O(collect_available_versions=false), or if the plugin could not be
      found in the remote repository (for example, if it was installed from a URL).
    - C(can_update) is true if a newer version than C(installed_version) is available. It is null
      if the latest available version could not be determined. If
      O(collect_available_versions=false) but O(collect_remote_plugins=true), the latest version
      from RV(remote_plugins) is used.
  type: dict
  returned: always
  sample:
    grafana-clock-panel:
      installed_version: "2.1.7"
      available_versions:
        - "2.1.8"
        - "2.1.7"
        - "2.1.6"
      can_update: true
remote_plugins:
  description:
    - Information about plugins available in the remote repository, keyed by plugin ID.
    - Empty if O(collect_remote_plugins=false).
    - C(latest_version) is the newest version of the plugin in the remote repository.
  type: dict
  returned: always
  sample:
    grafana-clock-panel:
      latest_version: "2.1.8"
"""

import re
import traceback

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.compat.version import LooseVersion
from ansible_collections.community.grafana.plugins.module_utils.base import (
    GrafanaModuleBase,
)
from ansible_collections.community.grafana.plugins.module_utils._cli import (
    GrafanaPluginsCli,
)

_SEMVER = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)


def _semver_precedence(version):
    """Return the SemVer precedence key, or None for non-SemVer versions."""
    match = _SEMVER.fullmatch(version)
    if match is None:
        return None

    major, minor, patch, prerelease = match.groups()
    identifiers = []
    if prerelease is not None:
        for value in prerelease.split("."):
            if value.isdigit():
                # Leading zeros in numeric pre-release identifiers are invalid SemVer.
                if len(value) > 1 and value.startswith("0"):
                    return None
                # Numeric identifiers sort before non-numeric identifiers.
                identifiers.append((0, int(value)))
            else:
                identifiers.append((1, value))

    # A release sorts after all pre-releases of the same core version.
    # Build metadata is deliberately excluded from the precedence key.
    return (int(major), int(minor), int(patch), prerelease is None, identifiers)


class PluginInfoModule(GrafanaModuleBase):
    def __init__(self, module: AnsibleModule) -> None:
        super().__init__(module)
        self.cli = GrafanaPluginsCli(module=module)
        self.names = set(self.params.get("names", []))

    def _filter_by_names(self, plugins: dict) -> dict:
        """
        Keep only the plugins whose IDs are in ``names``.

        Args:
            plugins: A mapping of plugin ID to plugin information.

        Returns:
            The plugins whose IDs are in ``names``, or all of ``plugins`` if ``names``
                is empty.
        """
        if not self.names:
            return plugins

        out = {}
        for plugin_id, info in plugins.items():
            if plugin_id in self.names:
                out[plugin_id] = info
        return out

    def gather_remote_plugins(self) -> dict:
        """
        Gather the plugins available in the remote repository.

        Returns:
            A mapping of plugin ID to a dict with a ``latest_version`` key,
                filtered by ``names``.

        Raises:
            SystemExit: From ``module.fail_json``, if the CLI command fails.
        """
        return self._filter_by_names(self.cli.list_remote_plugins())

    def gather_local_plugins(self, remote_plugins: dict) -> dict:
        """
        Gather the plugins installed locally, and whether each one can be updated.

        If ``collect_available_versions`` is true, the available versions are looked up for
        each plugin. Otherwise, the latest version is taken from ``remote_plugins``, if the
        plugin is in it.

        Args:
            remote_plugins: The output of ``gather_remote_plugins``, or an
                empty dict if remote plugins were not gathered.

        Returns:
            A mapping of plugin ID to a dict with ``installed_version``,
                ``available_versions`` and ``can_update`` keys, filtered by ``names``.

        Raises:
            SystemExit: From ``module.fail_json``, if listing the installed plugins fails.
        """
        installed = self._filter_by_names(self.cli.list_installed_plugins())

        local_plugins = {}
        for plugin_id, installed_version in installed.items():
            available_versions = []
            latest = None
            if self.module.params["collect_available_versions"]:
                available_versions = self.cli.list_plugin_versions(plugin_id)
                latest = available_versions[0] if available_versions else None
            elif plugin_id in remote_plugins:
                latest = remote_plugins[plugin_id]["latest_version"]

            local_plugins[plugin_id] = {
                "installed_version": installed_version,
                "available_versions": available_versions,
                "can_update": self._is_newer_version(latest, installed_version),
            }

        return local_plugins

    @staticmethod
    def _is_newer_version(latest: str, installed: str) -> bool:
        """
        Check whether the latest available version is newer than the installed version.

        Semantic versions are compared according to SemVer precedence. For versions
        that are not SemVer, LooseVersion comparison is used as before. If those versions
        cannot be compared, any difference between them is treated as newer.

        Args:
            latest: The latest available version.
            installed: The installed version.

        Returns:
            True if ``latest`` is newer than ``installed``, False if it is not,
                or None if either version is None.
        """
        if latest is None or installed is None:
            return None

        latest_semver = _semver_precedence(latest)
        installed_semver = _semver_precedence(installed)
        if latest_semver is not None and installed_semver is not None:
            return latest_semver > installed_semver

        try:
            return LooseVersion(latest) > LooseVersion(installed)
        except TypeError:
            # LooseVersion cannot compare mixed int/str components, e.g. 1.0.0 vs 1.beta
            return latest != installed


def main():
    module = AnsibleModule(
        argument_spec=dict(
            names=dict(type="list", elements="str", default=[]),
            collect_local_plugins=dict(type="bool", default=True),
            collect_available_versions=dict(type="bool", default=True),
            collect_remote_plugins=dict(type="bool", default=False),
            grafana_homepath=dict(type="path", default="/usr/share/grafana"),
            grafana_plugins_dir=dict(type="path", default="/var/lib/grafana/plugins"),
            grafana_repo=dict(type="str", default="https://grafana.com/api/plugins"),
            validate_certs=dict(type="bool", default=False),
        ),
        supports_check_mode=True,
    )

    result = dict(changed=False, local_plugins={}, remote_plugins={})
    pm = PluginInfoModule(module)
    try:
        if module.params["collect_remote_plugins"]:
            result["remote_plugins"] = pm.gather_remote_plugins()

        if module.params["collect_local_plugins"]:
            result["local_plugins"] = pm.gather_local_plugins(result["remote_plugins"])
    except Exception as e:
        module.fail_json(
            msg=f"Unexpected error: {type(e).__name__}: {e}",
            exception=traceback.format_exc(),
        )

    module.exit_json(**result)


if __name__ == "__main__":
    main()
