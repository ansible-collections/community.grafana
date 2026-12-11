from __future__ import absolute_import, division, print_function

__metaclass__ = type

from unittest.mock import MagicMock

import pytest

from ansible.module_utils import basic
from ansible_collections.community.grafana.plugins.modules import grafana_plugin

from ...common.utils import ModuleTestCase, run_module

PLUGIN = "alexanderzobnin-zabbix-app"

LS_OUTPUT = """installed plugins:
alexanderzobnin-zabbix-app @ 3.10.5
grafana-piechart-panel @ 1.6.4

Restart grafana after installing plugins . <service grafana-server restart>
"""

LS_EMPTY_OUTPUT = """installed plugins:

Restart grafana after installing plugins . <service grafana-server restart>
"""

LIST_VERSIONS_OUTPUT = "4.0.0\n3.10.5\n3.10.4\n"

INSTALL_OUTPUT = """installing alexanderzobnin-zabbix-app @ 4.0.0
from: https://grafana.com/api/plugins/alexanderzobnin-zabbix-app/versions/4.0.0/download
into: /var/lib/grafana/plugins

Installed alexanderzobnin-zabbix-app successfully
"""

UNINSTALL_OUTPUT = """Removing plugin: alexanderzobnin-zabbix-app

Restart grafana after installing plugins . <service grafana-server restart>
"""

UNINSTALL_MISSING_OUTPUT = """Removing plugin: alexanderzobnin-zabbix-app
Error: ✗ plugin does not exist
"""


class FakeGrafanaCli:
    """Fake run_command that answers grafana-cli subcommands.

    ``outputs`` maps a subcommand (ls, install, update, uninstall,
    list-versions) to an ``(rc, stdout, stderr)`` tuple. A subcommand without
    an output fails the test. ``commands`` records every command line.
    """

    def __init__(self, **outputs):
        self.outputs = {k.replace("_", "-"): v for k, v in outputs.items()}
        self.commands = []

    def __call__(self, cmd, **kwargs):
        self.commands.append(cmd)
        subcommand = cmd.split(" plugins ", 1)[1].split()[0]
        if subcommand not in self.outputs:
            raise AssertionError("Unexpected grafana-cli call: %s" % cmd)
        return self.outputs[subcommand]


@pytest.fixture
def cli_path(tmp_path, monkeypatch):
    """Put an executable grafana-cli on an otherwise empty PATH."""
    cli = tmp_path / "grafana-cli"
    cli.write_text("#!/bin/sh\n")
    cli.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    return str(cli)


class TestGrafanaCliBin:
    def test_binary_found_on_path(self, cli_path):
        assert grafana_plugin.grafana_cli_bin({}) == cli_path + " plugins"

    def test_binary_not_found(self, tmp_path, monkeypatch):
        monkeypatch.setenv("PATH", str(tmp_path))
        with pytest.raises(grafana_plugin.GrafanaCliException, match="not present"):
            grafana_plugin.grafana_cli_bin({})

    def test_non_executable_is_ignored(self, tmp_path, monkeypatch):
        (tmp_path / "grafana-cli").write_text("#!/bin/sh\n")
        monkeypatch.setenv("PATH", str(tmp_path))
        with pytest.raises(grafana_plugin.GrafanaCliException):
            grafana_plugin.grafana_cli_bin({})

    def test_global_options(self, cli_path):
        params = {
            "grafana_plugin_url": "https://plugins.example.com/zabbix.zip",
            "grafana_plugins_dir": "/opt/grafana/plugins",
            "grafana_repo": "https://repo.example.com",
            "validate_certs": False,
        }
        assert grafana_plugin.grafana_cli_bin(params) == (
            cli_path + " --pluginUrl https://plugins.example.com/zabbix.zip"
            " --pluginsDir /opt/grafana/plugins"
            " --repo https://repo.example.com --insecure plugins"
        )

    def test_unset_options_are_skipped(self, cli_path):
        params = {
            "grafana_plugin_url": None,
            "grafana_plugins_dir": "",
            "grafana_repo": None,
            "validate_certs": True,
        }
        assert grafana_plugin.grafana_cli_bin(params) == cli_path + " plugins"


class TestPluginVersions:
    @pytest.mark.parametrize(
        "name, expected",
        [
            pytest.param(PLUGIN, "3.10.5", id="first"),
            pytest.param("grafana-piechart-panel", "1.6.4", id="second"),
            pytest.param("grafana-clock-panel", None, id="not_installed"),
        ],
    )
    def test_get_grafana_plugin_version(self, cli_path, name, expected):
        cli = FakeGrafanaCli(ls=(0, LS_OUTPUT, ""))
        module = MagicMock(run_command=cli)

        assert (
            grafana_plugin.get_grafana_plugin_version(module, {"name": name})
            == expected
        )
        assert cli.commands == [cli_path + " plugins ls"]

    def test_get_grafana_plugin_version_none_installed(self, cli_path):
        module = MagicMock(run_command=FakeGrafanaCli(ls=(0, LS_EMPTY_OUTPUT, "")))
        assert (
            grafana_plugin.get_grafana_plugin_version(module, {"name": PLUGIN}) is None
        )

    @pytest.mark.parametrize(
        "stdout, expected",
        [
            pytest.param(LIST_VERSIONS_OUTPUT, "4.0.0", id="newest_first"),
            pytest.param("", None, id="no_versions"),
        ],
    )
    def test_get_grafana_plugin_version_latest(self, cli_path, stdout, expected):
        cli = FakeGrafanaCli(list_versions=(0, stdout, ""))
        module = MagicMock(run_command=cli)

        assert (
            grafana_plugin.get_grafana_plugin_version_latest(module, {"name": PLUGIN})
            == expected
        )
        assert cli.commands == [cli_path + " plugins list-versions " + PLUGIN]

    def test_parse_version(self):
        assert grafana_plugin.parse_version("my-plugin @ 1.2.3 ") == (
            "my-plugin",
            "1.2.3",
        )


class TestGrafanaPluginModule(ModuleTestCase):
    """Run grafana_plugin.main() with a fake grafana-cli."""

    @pytest.fixture(autouse=True)
    def setup_cli(self, cli_path):
        # validate_certs defaults to false, so the module always adds --insecure
        self.cli = cli_path + " --insecure plugins"

    def run(self, mocker, cli, expect_success=True, **module_args):
        mocker.patch.object(basic.AnsibleModule, "run_command", side_effect=cli)
        return run_module(
            grafana_plugin.main,
            dict({"name": PLUGIN}, **module_args),
            expect_success=expect_success,
        )

    def test_install_when_missing(self, mocker):
        cli = FakeGrafanaCli(
            ls=(0, LS_EMPTY_OUTPUT, ""), install=(0, INSTALL_OUTPUT, "")
        )

        result = self.run(mocker, cli)

        assert result["changed"] is True
        assert result["version"] == "4.0.0"
        assert cli.commands == [self.cli + " ls", self.cli + " install " + PLUGIN]

    def test_install_specific_version_when_missing(self, mocker):
        cli = FakeGrafanaCli(
            ls=(0, LS_EMPTY_OUTPUT, ""), install=(0, INSTALL_OUTPUT, "")
        )

        result = self.run(mocker, cli, version="4.0.0")

        assert result["changed"] is True
        assert cli.commands[-1] == self.cli + " install " + PLUGIN + " 4.0.0"

    def test_install_latest_when_missing(self, mocker):
        cli = FakeGrafanaCli(
            ls=(0, LS_EMPTY_OUTPUT, ""), install=(0, INSTALL_OUTPUT, "")
        )

        self.run(mocker, cli, version="latest")

        assert cli.commands[-1] == self.cli + " install " + PLUGIN

    @pytest.mark.parametrize(
        "version", [pytest.param(None, id="any"), pytest.param("3.10.5", id="same")]
    )
    def test_already_installed(self, mocker, version):
        cli = FakeGrafanaCli(ls=(0, LS_OUTPUT, ""))

        result = self.run(mocker, cli, version=version)

        assert result["changed"] is False
        assert result["version"] == "3.10.5"
        assert result["msg"] == "Grafana plugin already installed"
        assert cli.commands == [self.cli + " ls"]

    def test_latest_already_installed(self, mocker):
        cli = FakeGrafanaCli(ls=(0, LS_OUTPUT, ""), list_versions=(0, "3.10.5\n", ""))

        result = self.run(mocker, cli, version="latest")

        assert result["changed"] is False
        assert cli.commands == [
            self.cli + " ls",
            self.cli + " list-versions " + PLUGIN,
        ]

    def test_update_to_latest(self, mocker):
        cli = FakeGrafanaCli(
            ls=(0, LS_OUTPUT, ""),
            list_versions=(0, LIST_VERSIONS_OUTPUT, ""),
            update=(0, INSTALL_OUTPUT, ""),
        )

        result = self.run(mocker, cli, version="latest")

        assert result["changed"] is True
        assert result["version"] == "4.0.0"
        assert cli.commands[-1] == self.cli + " update " + PLUGIN

    def test_change_to_specific_version(self, mocker):
        cli = FakeGrafanaCli(ls=(0, LS_OUTPUT, ""), install=(0, INSTALL_OUTPUT, ""))

        result = self.run(mocker, cli, version="4.0.0")

        assert result["changed"] is True
        assert cli.commands[-1] == self.cli + " install " + PLUGIN + " 4.0.0"

    def test_uninstall(self, mocker):
        cli = FakeGrafanaCli(uninstall=(0, UNINSTALL_OUTPUT, ""))

        result = self.run(mocker, cli, state="absent")

        assert result["changed"] is True
        assert "uninstalled" in result["msg"]
        assert cli.commands == [self.cli + " uninstall " + PLUGIN]

    def test_uninstall_when_missing(self, mocker):
        cli = FakeGrafanaCli(uninstall=(1, UNINSTALL_MISSING_OUTPUT, ""))

        result = self.run(mocker, cli, state="absent")

        assert result["changed"] is False
        assert "already uninstalled" in result["msg"]

    def test_install_failure(self, mocker):
        cli = FakeGrafanaCli(
            ls=(0, LS_EMPTY_OUTPUT, ""), install=(1, "", "plugin not found")
        )

        result = self.run(mocker, cli, expect_success=False)

        assert result["msg"] == (
            "'%s install %s' execution returned an error : [1]  plugin not found"
            % (self.cli, PLUGIN)
        )

    def test_unexpected_error(self, mocker):
        mocker.patch.object(
            basic.AnsibleModule, "run_command", side_effect=OSError("boom")
        )

        result = run_module(grafana_plugin.main, {"name": PLUGIN}, expect_success=False)

        assert result["msg"] == "<class 'OSError'> : boom "

    def test_cli_not_installed(self, mocker, tmp_path, monkeypatch):
        empty = tmp_path / "empty"
        empty.mkdir()
        monkeypatch.setenv("PATH", str(empty))

        result = run_module(grafana_plugin.main, {"name": PLUGIN}, expect_success=False)

        assert result["msg"] == "grafana-cli binary is not present or not in PATH"


def test_install_without_version_param(cli_path):
    """Callers may leave out the version key entirely."""
    cli = FakeGrafanaCli(ls=(0, LS_EMPTY_OUTPUT, ""), install=(0, INSTALL_OUTPUT, ""))
    module = MagicMock(run_command=cli)

    result = grafana_plugin.grafana_plugin(module, {"name": PLUGIN, "state": "present"})

    assert result["changed"] is True
    assert cli.commands[-1] == cli_path + " plugins install " + PLUGIN
