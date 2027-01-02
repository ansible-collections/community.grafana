from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

from ansible.module_utils import basic
from ansible_collections.community.grafana.plugins.modules import grafana_plugin_info

from ...common.utils import ModuleTestCase, run_module

GRAFANA_CLI = "/usr/bin/grafana-cli"

LS_OUTPUT = """installed plugins:
grafana-clock-panel @ 2.1.7
grafana-piechart-panel @ 1.6.4
"""

LIST_REMOTE_OUTPUT = """id: grafana-clock-panel version: 2.1.8
id: grafana-piechart-panel version: 1.6.4
id: grafana-worldmap-panel version: 1.0.6
"""

LIST_VERSIONS = {
    "grafana-clock-panel": (0, "2.1.8\n2.1.7\n2.1.6\n", ""),
    "grafana-piechart-panel": (1, "", "plugin not found"),
}


class FakeGrafanaCli:
    """Fake run_command for the plugin subcommands the info module uses."""

    def __init__(self):
        self.commands = []

    def __call__(self, cmd, **kwargs):
        args = cmd[cmd.index("plugins") + 1 :]
        self.commands.append(args)
        if args[0] == "ls":
            return (0, LS_OUTPUT, "")
        if args[0] == "list-remote":
            return (0, LIST_REMOTE_OUTPUT, "")
        if args[0] == "list-versions":
            return LIST_VERSIONS[args[1]]
        raise AssertionError("Unexpected grafana CLI call: %s" % cmd)

    def subcommands(self):
        return [c[0] for c in self.commands]


def make_plugin_info_module(mocker, **params):
    mocker.patch.object(grafana_plugin_info, "GrafanaPluginsCli")
    module = mocker.MagicMock()
    module.params = params
    return grafana_plugin_info.PluginInfoModule(module)


class TestFilterByNames:
    PLUGINS = {"a": 1, "b": 2, "c": 3}

    def test_no_names(self, mocker):
        pm = make_plugin_info_module(mocker, names=[])
        assert pm._filter_by_names(self.PLUGINS) == self.PLUGINS

    def test_names(self, mocker):
        pm = make_plugin_info_module(mocker, names=["a", "c", "z"])
        assert pm._filter_by_names(self.PLUGINS) == {"a": 1, "c": 3}


@pytest.mark.parametrize(
    "latest, installed, expected",
    [
        pytest.param("2.0.0", "1.0.0", True, id="differs"),
        pytest.param("1.0.0", "1.0.0", False, id="same"),
        pytest.param("1.0.0", "2.0.0", True, id="differs_treated_as_newer"),
        pytest.param("1.0.0", "1.0.0-beta", True, id="prerelease_installed"),
        pytest.param(None, "1.0.0", None, id="latest_unknown"),
        pytest.param("1.0.0", None, None, id="installed_unknown"),
    ],
)
def test_is_newer_version_without_available_versions(latest, installed, expected):
    assert (
        grafana_plugin_info.PluginInfoModule._is_newer_version(latest, installed)
        is expected
    )


@pytest.mark.parametrize(
    "available_versions, installed, expected",
    [
        pytest.param(["2.1.8", "2.1.7", "2.1.6"], "2.1.7", True, id="older_listed"),
        pytest.param(["2.1.8", "2.1.7", "2.1.6"], "2.1.8", False, id="latest"),
        pytest.param(["1.10.0", "1.9.0"], "1.9.0", True, id="numeric_not_lexical"),
        pytest.param(["1.0.0", "1.0.0-beta"], "1.0.0-beta", True, id="prerelease"),
        pytest.param(["1.0.0-1", "1.0.0-beta"], "1.0.0-beta", True, id="mixed_types"),
        pytest.param(["1.0.0+2", "1.0.0+1"], "1.0.0+1", True, id="build_metadata"),
        pytest.param(["v1.10", "v1.9"], "v1.9", True, id="not_semver"),
        pytest.param(["2.1.8", "2.1.7"], "2.2.0-dev", None, id="not_listed"),
    ],
)
def test_is_newer_version_with_available_versions(
    available_versions, installed, expected
):
    assert (
        grafana_plugin_info.PluginInfoModule._is_newer_version(
            available_versions[0], installed, available_versions
        )
        is expected
    )


class TestGrafanaPluginInfoModule(ModuleTestCase):
    def run(self, mocker, expect_success=True, **module_args):
        cli = FakeGrafanaCli()
        mocker.patch.object(
            basic.AnsibleModule, "get_bin_path", return_value=GRAFANA_CLI
        )
        mocker.patch.object(basic.AnsibleModule, "run_command", side_effect=cli)
        result = run_module(
            grafana_plugin_info.main, module_args, expect_success=expect_success
        )
        return result, cli

    def test_defaults(self, mocker):
        result, cli = self.run(mocker)

        assert result["changed"] is False
        assert result["remote_plugins"] == {}
        assert result["local_plugins"] == {
            "grafana-clock-panel": {
                "installed_version": "2.1.7",
                "available_versions": ["2.1.8", "2.1.7", "2.1.6"],
                "can_update": True,
            },
            "grafana-piechart-panel": {
                "installed_version": "1.6.4",
                "available_versions": [],
                "can_update": None,
            },
        }
        assert "list-remote" not in cli.subcommands()

    def test_names(self, mocker):
        result, cli = self.run(mocker, names=["grafana-clock-panel", "not-installed"])

        assert list(result["local_plugins"]) == ["grafana-clock-panel"]
        assert ["list-versions", "grafana-piechart-panel"] not in cli.commands

    def test_without_available_versions(self, mocker):
        result, cli = self.run(mocker, collect_available_versions=False)

        assert result["local_plugins"]["grafana-clock-panel"] == {
            "installed_version": "2.1.7",
            "available_versions": [],
            "can_update": None,
        }
        assert cli.subcommands() == ["ls"]

    def test_remote_versions_used_for_can_update(self, mocker):
        result, cli = self.run(
            mocker, collect_available_versions=False, collect_remote_plugins=True
        )

        local = result["local_plugins"]
        assert local["grafana-clock-panel"]["can_update"] is True
        assert local["grafana-piechart-panel"]["can_update"] is False
        assert local["grafana-clock-panel"]["available_versions"] == []
        assert "list-versions" not in cli.subcommands()

    def test_remote_plugins_only(self, mocker):
        result, cli = self.run(
            mocker, collect_local_plugins=False, collect_remote_plugins=True
        )

        assert result["local_plugins"] == {}
        assert result["remote_plugins"] == {
            "grafana-clock-panel": {"latest_version": "2.1.8"},
            "grafana-piechart-panel": {"latest_version": "1.6.4"},
            "grafana-worldmap-panel": {"latest_version": "1.0.6"},
        }
        assert cli.subcommands() == ["list-remote"]

    def test_remote_plugins_filtered_by_names(self, mocker):
        result, _cli = self.run(
            mocker,
            names=["grafana-worldmap-panel"],
            collect_local_plugins=False,
            collect_remote_plugins=True,
        )

        assert list(result["remote_plugins"]) == ["grafana-worldmap-panel"]

    def test_check_mode(self, mocker):
        result, _cli = self.run(mocker, _ansible_check_mode=True)

        assert result["changed"] is False
        assert "grafana-clock-panel" in result["local_plugins"]

    def test_unexpected_error(self, mocker):
        mocker.patch.object(
            basic.AnsibleModule, "get_bin_path", return_value=GRAFANA_CLI
        )
        mocker.patch.object(
            basic.AnsibleModule, "run_command", side_effect=OSError("boom")
        )

        result = run_module(grafana_plugin_info.main, {}, expect_success=False)

        assert result["msg"] == "Unexpected error: OSError: boom"
        assert "OSError: boom" in result["exception"]
