from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible.module_utils import basic
from ansible_collections.community.grafana.plugins.modules import grafana_plugin

from ...common.utils import ModuleTestCase, run_module

PLUGIN = "alexanderzobnin-zabbix-app"
GRAFANA_CLI = "/usr/bin/grafana-cli"
CLI_BASE = [
    GRAFANA_CLI,
    "--homepath",
    "/usr/share/grafana",
    "--pluginsDir",
    "/var/lib/grafana/plugins",
    "--repo",
    "https://grafana.com/api/plugins",
    "--insecure",
    "plugins",
]


def ls_output(version=None):
    lines = ["installed plugins:", "grafana-piechart-panel @ 1.6.4"]
    if version:
        lines.append("%s @ %s" % (PLUGIN, version))
    return "\n".join(lines) + "\n"


LIST_VERSIONS_OUTPUT = "4.0.0\n3.10.5\n3.10.4\n"


class FakeGrafanaCli:
    """Fake run_command that answers grafana CLI plugin subcommands.

    ``outputs`` maps a subcommand (ls, install, uninstall, list-versions) to an
    ``(rc, stdout, stderr)`` tuple, or to a list of them that is answered in
    order. A subcommand without an output fails the test. ``commands`` records
    every command after the ``plugins`` argument.
    """

    def __init__(self, **outputs):
        self.outputs = {k.replace("_", "-"): v for k, v in outputs.items()}
        self.commands = []

    def __call__(self, cmd, **kwargs):
        assert cmd[: len(CLI_BASE)] == CLI_BASE
        args = cmd[len(CLI_BASE) :]
        self.commands.append(args)
        if args[0] not in self.outputs:
            raise AssertionError("Unexpected grafana CLI call: %s" % cmd)

        output = self.outputs[args[0]]
        if isinstance(output, list):
            return output.pop(0)
        return output

    def changing_commands(self):
        return [c for c in self.commands if c[0] in ("install", "uninstall")]


class TestGrafanaPluginModule(ModuleTestCase):
    """Run grafana_plugin.main() with a fake grafana CLI."""

    def run(self, mocker, cli, expect_success=True, **module_args):
        mocker.patch.object(
            basic.AnsibleModule, "get_bin_path", return_value=GRAFANA_CLI
        )
        mocker.patch.object(basic.AnsibleModule, "run_command", side_effect=cli)
        return run_module(
            grafana_plugin.main,
            dict({"name": PLUGIN}, **module_args),
            expect_success=expect_success,
        )

    def test_install_latest_when_missing(self, mocker):
        cli = FakeGrafanaCli(
            ls=[(0, ls_output(), ""), (0, ls_output("4.0.0"), "")],
            list_versions=(0, LIST_VERSIONS_OUTPUT, ""),
            install=(0, "", ""),
        )

        result = self.run(mocker, cli)

        assert result["changed"] is True
        assert result["version"] == "4.0.0"
        assert result["diff"] == {
            "before": {"version": None},
            "after": {"version": "4.0.0"},
        }
        assert cli.changing_commands() == [["install", PLUGIN, "4.0.0"]]

    def test_install_specific_version_when_missing(self, mocker):
        cli = FakeGrafanaCli(
            ls=[(0, ls_output(), ""), (0, ls_output("3.10.4"), "")],
            install=(0, "", ""),
        )

        result = self.run(mocker, cli, version="3.10.4")

        assert result["changed"] is True
        assert result["version"] == "3.10.4"
        assert cli.changing_commands() == [["install", PLUGIN, "3.10.4"]]
        assert ["list-versions", PLUGIN] not in cli.commands

    @pytest.mark.parametrize(
        "installed, desired",
        [
            pytest.param("3.10.5", "4.0.0", id="upgrade"),
            pytest.param("4.0.0", "3.10.5", id="downgrade"),
        ],
    )
    def test_change_version(self, mocker, installed, desired):
        cli = FakeGrafanaCli(
            ls=[(0, ls_output(installed), ""), (0, ls_output(desired), "")],
            install=(0, "", ""),
        )

        result = self.run(mocker, cli, version=desired)

        assert result["changed"] is True
        assert result["version"] == desired
        assert result["diff"] == {
            "before": {"version": installed},
            "after": {"version": desired},
        }
        assert cli.changing_commands() == [["install", PLUGIN, desired]]

    def test_upgrade_to_latest(self, mocker):
        cli = FakeGrafanaCli(
            ls=[(0, ls_output("3.10.5"), ""), (0, ls_output("4.0.0"), "")],
            list_versions=(0, LIST_VERSIONS_OUTPUT, ""),
            install=(0, "", ""),
        )

        result = self.run(mocker, cli, version="latest")

        assert result["changed"] is True
        assert result["version"] == "4.0.0"
        assert cli.changing_commands() == [["install", PLUGIN, "4.0.0"]]

    @pytest.mark.parametrize(
        "version",
        [
            pytest.param("4.0.0", id="specific"),
            pytest.param("latest", id="latest"),
        ],
    )
    def test_already_installed(self, mocker, version):
        cli = FakeGrafanaCli(
            ls=(0, ls_output("4.0.0"), ""),
            list_versions=(0, LIST_VERSIONS_OUTPUT, ""),
        )

        result = self.run(mocker, cli, version=version)

        assert result["changed"] is False
        assert result["version"] == "4.0.0"
        assert result["msg"] == "Grafana plugin %s already installed" % PLUGIN
        assert cli.changing_commands() == []

    def test_latest_version_unknown(self, mocker):
        cli = FakeGrafanaCli(
            ls=(0, ls_output(), ""),
            list_versions=(1, "", "plugin not found"),
        )

        result = self.run(mocker, cli, expect_success=False)

        assert result["msg"] == "Could not determine latest version of %s" % PLUGIN
        assert cli.changing_commands() == []

    def test_install_check_mode(self, mocker):
        cli = FakeGrafanaCli(
            ls=(0, ls_output("3.10.5"), ""),
            list_versions=(0, LIST_VERSIONS_OUTPUT, ""),
        )

        result = self.run(mocker, cli, _ansible_check_mode=True)

        assert result["changed"] is True
        assert result["version"] == "4.0.0"
        assert result["diff"] == {
            "before": {"version": "3.10.5"},
            "after": {"version": "4.0.0"},
        }
        assert cli.changing_commands() == []

    def test_uninstall(self, mocker):
        cli = FakeGrafanaCli(ls=(0, ls_output("4.0.0"), ""), uninstall=(0, "", ""))

        result = self.run(mocker, cli, state="absent")

        assert result["changed"] is True
        assert result["diff"] == {
            "before": {"version": "4.0.0"},
            "after": {"version": None},
        }
        assert cli.changing_commands() == [["uninstall", PLUGIN]]

    def test_uninstall_check_mode(self, mocker):
        cli = FakeGrafanaCli(ls=(0, ls_output("4.0.0"), ""))

        result = self.run(mocker, cli, state="absent", _ansible_check_mode=True)

        assert result["changed"] is True
        assert cli.changing_commands() == []

    def test_uninstall_when_missing(self, mocker):
        cli = FakeGrafanaCli(ls=(0, ls_output(), ""))

        result = self.run(mocker, cli, state="absent")

        assert result["changed"] is False
        assert result["msg"] == "Grafana plugin %s is already uninstalled." % PLUGIN
        assert cli.changing_commands() == []

    def test_custom_cli_options(self, mocker):
        commands = []

        def run_command(cmd, **kwargs):
            commands.append(cmd)
            return (0, ls_output("1.0.0"), "")

        mocker.patch.object(
            basic.AnsibleModule, "get_bin_path", return_value=GRAFANA_CLI
        )
        mocker.patch.object(basic.AnsibleModule, "run_command", side_effect=run_command)

        run_module(
            grafana_plugin.main,
            {
                "name": PLUGIN,
                "version": "1.0.0",
                "grafana_homepath": "/opt/grafana",
                "grafana_plugins_dir": "/opt/plugins",
                "grafana_repo": "https://repo.example.com",
                "grafana_plugin_url": "https://example.com/plugin.zip",
                "validate_certs": True,
            },
        )

        assert commands == [
            [
                GRAFANA_CLI,
                "--homepath",
                "/opt/grafana",
                "--pluginUrl",
                "https://example.com/plugin.zip",
                "--pluginsDir",
                "/opt/plugins",
                "--repo",
                "https://repo.example.com",
                "plugins",
                "ls",
            ]
        ]

    def test_unexpected_error(self, mocker):
        mocker.patch.object(
            basic.AnsibleModule, "get_bin_path", return_value=GRAFANA_CLI
        )
        mocker.patch.object(
            basic.AnsibleModule, "run_command", side_effect=OSError("boom")
        )

        result = run_module(grafana_plugin.main, {"name": PLUGIN}, expect_success=False)

        assert result["msg"] == "Unexpected error: OSError: boom"
        assert "OSError: boom" in result["exception"]
