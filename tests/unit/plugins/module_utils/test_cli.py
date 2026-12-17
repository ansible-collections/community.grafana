from __future__ import absolute_import, division, print_function

__metaclass__ = type

from unittest.mock import MagicMock

import pytest

from ansible_collections.community.grafana.plugins.module_utils._cli import (
    GrafanaCliBase,
    GrafanaPluginsCli,
)

GRAFANA_CLI = "/usr/bin/grafana-cli"
GRAFANA = "/usr/bin/grafana"

LS_OUTPUT = """installed plugins:
alexanderzobnin-zabbix-app @ 3.10.5
grafana-piechart-panel @ 1.6.4

Restart grafana after installing plugins . <service grafana-server restart>
"""

LS_EMPTY_OUTPUT = """no plugins found

Restart grafana after installing plugins . <service grafana-server restart>
"""

LIST_VERSIONS_OUTPUT = """Fetching versions...
4.0.0
v3.10.5
3.10.4

"""

LIST_REMOTE_OUTPUT = """id: grafana-clock-panel version: 2.1.8
id: grafana-piechart-panel version: 1.6.4
some unrelated line
"""


def make_module(params=None, bins=None, run_command=None):
    """Build a fake AnsibleModule.

    ``bins`` maps binary names to paths. A missing binary returns None, or
    raises when it is required, like AnsibleModule.get_bin_path would fail.
    """
    bins = {"grafana-cli": GRAFANA_CLI} if bins is None else bins

    def get_bin_path(name, required=False):
        path = bins.get(name)
        if path is None and required:
            raise AssertionError("Failed to find required executable %s" % name)
        return path

    module = MagicMock()
    module.params = params if params is not None else {}
    module.get_bin_path.side_effect = get_bin_path
    module.run_command.return_value = run_command or (0, "", "")
    return module


class TestGrafanaCliBase:
    def test_prefers_grafana_cli(self):
        module = make_module(bins={"grafana-cli": GRAFANA_CLI, "grafana": GRAFANA})
        assert GrafanaCliBase(module).build_command_with_arguments() == [GRAFANA_CLI]

    def test_falls_back_to_grafana_cli_subcommand(self):
        module = make_module(bins={"grafana": GRAFANA})
        assert GrafanaCliBase(module).build_command_with_arguments() == [GRAFANA, "cli"]

    def test_no_binary_found(self):
        module = make_module(bins={})
        with pytest.raises(AssertionError, match="grafana"):
            GrafanaCliBase(module)

    def test_build_command_with_arguments(self):
        cli = GrafanaCliBase(make_module())
        assert cli.build_command_with_arguments(["a", "b"]) == [GRAFANA_CLI, "a", "b"]

    def test_build_command_does_not_change_base(self):
        cli = GrafanaCliBase(make_module())
        cli.build_command_with_arguments(["a"]).append("b")
        assert cli.build_command_with_arguments() == [GRAFANA_CLI]


class TestGrafanaPluginsCliCommandBase:
    def test_all_options(self):
        module = make_module(
            params={
                "grafana_homepath": "/opt/grafana",
                "grafana_plugin_url": "https://example.com/plugin.zip",
                "grafana_plugins_dir": "/opt/plugins",
                "grafana_repo": "https://repo.example.com",
                "validate_certs": False,
            }
        )
        assert GrafanaPluginsCli(module).build_command_with_arguments() == [
            GRAFANA_CLI,
            "--homepath",
            "/opt/grafana",
            "--pluginUrl",
            "https://example.com/plugin.zip",
            "--pluginsDir",
            "/opt/plugins",
            "--repo",
            "https://repo.example.com",
            "--insecure",
            "plugins",
        ]

    def test_unset_options_are_skipped(self):
        module = make_module(
            params={
                "grafana_plugin_url": None,
                "grafana_plugins_dir": None,
                "validate_certs": True,
            }
        )
        assert GrafanaPluginsCli(module).build_command_with_arguments() == [
            GRAFANA_CLI,
            "plugins",
        ]

    def test_grafana_binary(self):
        module = make_module(params={"validate_certs": True}, bins={"grafana": GRAFANA})
        assert GrafanaPluginsCli(module).build_command_with_arguments(["ls"]) == [
            GRAFANA,
            "cli",
            "plugins",
            "ls",
        ]


class TestGrafanaPluginsCli:
    def make_cli(self, run_command=None):
        module = make_module(params={"validate_certs": True}, run_command=run_command)
        return GrafanaPluginsCli(module), module

    def test_list_installed_plugins(self):
        cli, module = self.make_cli((0, LS_OUTPUT, ""))
        assert cli.list_installed_plugins() == {
            "alexanderzobnin-zabbix-app": "3.10.5",
            "grafana-piechart-panel": "1.6.4",
        }
        module.run_command.assert_called_once_with(
            [GRAFANA_CLI, "plugins", "ls"], check_rc=True
        )

    def test_list_installed_plugins_none(self):
        cli, _module = self.make_cli((0, LS_EMPTY_OUTPUT, ""))
        assert cli.list_installed_plugins() == {}

    @pytest.mark.parametrize(
        "name, expected",
        [
            pytest.param("grafana-piechart-panel", "1.6.4", id="installed"),
            pytest.param("grafana-clock-panel", None, id="not_installed"),
        ],
    )
    def test_get_installed_plugin_version(self, name, expected):
        cli, _module = self.make_cli((0, LS_OUTPUT, ""))
        assert cli.get_installed_plugin_version(name) == expected

    def test_list_plugin_versions(self):
        cli, module = self.make_cli((0, LIST_VERSIONS_OUTPUT, ""))
        assert cli.list_plugin_versions("my-plugin") == ["4.0.0", "v3.10.5", "3.10.4"]
        module.run_command.assert_called_once_with(
            [GRAFANA_CLI, "plugins", "list-versions", "my-plugin"], check_rc=False
        )

    def test_list_plugin_versions_not_in_repo(self):
        cli, _module = self.make_cli((1, "", "plugin not found"))
        assert cli.list_plugin_versions("my-plugin") == []

    @pytest.mark.parametrize(
        "run_command, expected",
        [
            pytest.param((0, LIST_VERSIONS_OUTPUT, ""), "4.0.0", id="newest_first"),
            pytest.param((0, "", ""), None, id="no_versions"),
            pytest.param((1, "", "error"), None, id="not_in_repo"),
        ],
    )
    def test_get_latest_plugin_version(self, run_command, expected):
        cli, _module = self.make_cli(run_command)
        assert cli.get_latest_plugin_version("my-plugin") == expected

    def test_list_remote_plugins(self):
        cli, module = self.make_cli((0, LIST_REMOTE_OUTPUT, ""))
        assert cli.list_remote_plugins() == {
            "grafana-clock-panel": {"latest_version": "2.1.8"},
            "grafana-piechart-panel": {"latest_version": "1.6.4"},
        }
        module.run_command.assert_called_once_with(
            [GRAFANA_CLI, "plugins", "list-remote"], check_rc=True
        )

    @pytest.mark.parametrize(
        "version, expected_args",
        [
            pytest.param("1.2.3", ["install", "my-plugin", "1.2.3"], id="specific"),
            pytest.param("latest", ["install", "my-plugin"], id="latest"),
            pytest.param(None, ["install", "my-plugin"], id="none"),
        ],
    )
    def test_install_plugin(self, version, expected_args):
        cli, module = self.make_cli()
        cli.install_plugin("my-plugin", version)
        module.run_command.assert_called_once_with(
            [GRAFANA_CLI, "plugins"] + expected_args, check_rc=True
        )

    def test_install_plugin_default_version(self):
        cli, module = self.make_cli()
        cli.install_plugin("my-plugin")
        module.run_command.assert_called_once_with(
            [GRAFANA_CLI, "plugins", "install", "my-plugin"], check_rc=True
        )

    def test_uninstall_plugin(self):
        cli, module = self.make_cli()
        cli.uninstall_plugin("my-plugin")
        module.run_command.assert_called_once_with(
            [GRAFANA_CLI, "plugins", "uninstall", "my-plugin"], check_rc=True
        )
