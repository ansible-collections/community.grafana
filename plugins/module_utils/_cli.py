import re
from typing import List

from ansible.module_utils.basic import AnsibleModule


class GrafanaCliBase:
    def __init__(self, module: AnsibleModule) -> None:
        self.module = module
        self._command_base = tuple(self._build_command_base())

    def _build_command_base(self) -> List[str]:
        """
        Build the command prefix used for every CLI call.

        The legacy ``grafana-cli`` binary is preferred if it is present. Otherwise,
        ``grafana cli`` is used.

        Returns:
            The command prefix, for example ``["/usr/sbin/grafana", "cli"]``.
        """
        cli = self.module.get_bin_path("grafana-cli", required=False)
        if cli is None:
            cli = self.module.get_bin_path("grafana", required=True)
            return [cli, "cli"]

        return [cli]

    def build_command_with_arguments(self, args: List[str] = None) -> List[str]:
        """
        Build a full CLI command by appending arguments to the command prefix.

        Args:
            args: The arguments to append to the command prefix.

        Returns:
            The full command, ready to pass to ``module.run_command``.
        """
        return list(self._command_base + tuple(args or ()))


class GrafanaPluginsCli(GrafanaCliBase):
    _VERSION_LINE = re.compile(r"^v?\d")
    _REMOTE_LINE = re.compile(r"id:\s*(?P<id>\S+)\s+version:\s*(?P<version>\S+)")

    def __init__(self, module: AnsibleModule) -> None:
        super().__init__(module)

    def _build_command_base(self) -> List[str]:
        """
        Build the command prefix for ``plugins`` subcommands.

        Global flags are added for each of the module's CLI-related parameters that is set,
        and ``--insecure`` is added if ``validate_certs`` is false.

        Returns:
            The command prefix, ending with ``plugins``.
        """
        command = super()._build_command_base()
        params = self.module.params
        cli_opts = {
            "--homepath": "grafana_homepath",
            "--pluginUrl": "grafana_plugin_url",
            "--pluginsDir": "grafana_plugins_dir",
            "--repo": "grafana_repo",
        }

        for flag, param in cli_opts.items():
            param_val = params.get(param, None)
            if param_val is not None:
                command.append(flag)
                command.append(param_val)

        if params.get("validate_certs") is False:
            command.append("--insecure")

        command.append("plugins")

        return command

    def list_installed_plugins(self) -> dict:
        """
        List the plugins installed in the plugins directory.

        Returns:
            A mapping of plugin ID to installed version.

        Raises:
            SystemExit: From ``module.fail_json``, if the CLI command returns a non-zero
                exit code.
        """
        command = self.build_command_with_arguments(["ls"])

        _, stdout, _ = self.module.run_command(
            command, check_rc=True
        )  # pylint: disable=disallowed-name
        plugins = {}
        for line in stdout.splitlines():
            name, sep, version = line.partition(" @ ")
            if not sep:
                # headers, "no plugins found", blank lines, etc.
                continue

            plugins[name.strip()] = version.strip()

        return plugins

    def list_plugin_versions(self, plugin_name: str) -> List[str]:
        """
        List the versions of a plugin available in the remote repository.

        Args:
            plugin_name: The ID of the plugin.

        Returns:
            The available versions, newest first, as reported by the CLI.
                The list is empty if the plugin cannot be found in the repository, for
                example if it was installed from a URL.
        """
        command = self.build_command_with_arguments(["list-versions", plugin_name])

        rc, stdout, _ = self.module.run_command(
            command, check_rc=False
        )  # pylint: disable=disallowed-name
        if rc != 0:
            return []

        return [
            line.strip()
            for line in stdout.splitlines()
            if self._VERSION_LINE.match(line.strip())
        ]

    def list_remote_plugins(self) -> dict:
        """
        List every plugin available in the remote repository.

        Returns:
            A mapping of plugin ID to a dict with a ``latest_version`` key.

        Raises:
            SystemExit: From ``module.fail_json``, if the CLI command returns a non-zero
                exit code.
        """
        command = self.build_command_with_arguments(["list-remote"])

        _, stdout, _ = self.module.run_command(
            command, check_rc=True
        )  # pylint: disable=disallowed-name
        plugins = {}
        for line in stdout.splitlines():
            match = self._REMOTE_LINE.search(line)
            if match:
                plugins[match.group("id")] = {"latest_version": match.group("version")}

        return plugins

    def get_installed_plugin_version(self, plugin_name: str) -> str:
        """
        Get the installed version of a plugin.

        Args:
            plugin_name: The ID of the plugin.

        Returns:
            The installed version, or None if the plugin is not installed.
        """
        return self.list_installed_plugins().get(plugin_name)

    def get_latest_plugin_version(self, plugin_name: str) -> str:
        """
        Get the newest version of a plugin available in the remote repository.

        Args:
            plugin_name: The ID of the plugin.

        Returns:
            The newest version, or None if the plugin cannot be found in the
                repository.
        """
        versions = self.list_plugin_versions(plugin_name)
        return versions[0] if versions else None

    def install_plugin(self, plugin_name: str, version: str = "latest") -> None:
        """
        Install a plugin, or change the version of an installed plugin.

        Args:
            plugin_name: The ID of the plugin.
            version: The version to install. If ``"latest"`` or None, no
                version is passed to the CLI, so it installs the newest version (or the
                version at the plugin URL, if one is set). Defaults to ``"latest"``.

        Raises:
            SystemExit: From ``module.fail_json``, if the CLI command returns a non-zero
                exit code.
        """
        args = ["install", plugin_name]
        if version != "latest" and version is not None:
            args.append(version)

        self.module.run_command(self.build_command_with_arguments(args), check_rc=True)

    def uninstall_plugin(self, plugin_name: str) -> None:
        """
        Uninstall a plugin.

        Args:
            plugin_name: The ID of the plugin.

        Raises:
            SystemExit: From ``module.fail_json``, if the CLI command returns a non-zero
                exit code.
        """
        command = self.build_command_with_arguments(["uninstall", plugin_name])
        self.module.run_command(command, check_rc=True)
