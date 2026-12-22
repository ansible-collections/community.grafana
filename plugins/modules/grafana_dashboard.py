#!/usr/bin/python
# -*- coding: utf-8 -*-

# Copyright: (c) 2017, Thierry Sallé (@seuf)
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = """
module: grafana_dashboard
author:
    - Thierry Sallé (@seuf)
    - Mike Morency (@mikemorency)
version_added: "1.0.0"
short_description: Manage Grafana dashboards
description:
    - Create, update, or delete Grafana dashboards through the Grafana HTTP API.
    - The dashboard is found by its uid, from O(uid) or from the C(uid) field of
      the dashboard JSON. If there is no uid, it is found by its title in O(folder),
      or in every folder if O(folder) is not set.
    - The dashboard JSON is compared with the existing dashboard, and the dashboard
      is only saved when they differ, or when it should move to another folder.
    - Only classic dashboard JSON is supported. See the notes.

options:
    state:
        description:
            - Whether the dashboard should exist or not.
            - V(export) writes an existing dashboard to O(path). It is deprecated and
              will be removed in community.grafana 4.0.0. Use
              M(community.grafana.grafana_dashboard_info) and M(ansible.builtin.copy)
              instead.
        choices: [ absent, export, present ]
        default: present
        type: str
    uid:
        description:
            - The uid of the dashboard.
            - When O(state=present), this replaces the C(uid) of the dashboard JSON.
              A new dashboard is created with this uid.
            - If neither this nor the dashboard JSON sets a uid, the dashboard is
              found by its title, and Grafana generates a uid for a new
              dashboard.
            - When O(state=absent) or O(state=export), the dashboard is found by this
              uid. If it is not set, the dashboard is found by O(title).
        type: str
    title:
        description:
            - The title of the dashboard.
            - When O(state=present), this replaces the C(title) of the dashboard JSON,
              which renames the dashboard.
            - Used to find the dashboard when no uid is known. The title must match
              exactly. Only dashboards directly in O(folder) are searched, or
              dashboards in every folder if O(folder) is not set.
            - To rename a dashboard, it must be found by its uid, from O(uid) or from
              the C(uid) field of the dashboard JSON. Without a uid, the dashboard
              is looked up by its new title, which does not match, so a second
              dashboard is created and the old one is left as it is.
            - Grafana allows several dashboards with the same title, even in one
              folder. If more than one matches, the module fails; set O(uid), or
              O(folder) when they are in different folders.
        aliases: [ name ]
        type: str
        version_added: 3.1.0

    inputs:
        description:
            - Values for the inputs the dashboard declares in C(__inputs), keyed by
              input name, for example C(DS_PROMETHEUS).
            - Each C(${NAME}) in the dashboard JSON is replaced by the value of input
              C(NAME), the way Grafana's import does. An input that is not set here
              uses the C(value) given in C(__inputs), if any.
            - For a datasource input, give the uid of the datasource.
            - The module fails if a declared input has no value. C(__inputs) is
              removed from the saved dashboard.
            - If not set, the dashboard JSON is saved as is, with any C(${NAME}) left
              in it.
        type: dict
        version_added: 3.1.0
    commit_message:
        description:
            - The message saved in the version history of the dashboard.
            - Only used when the dashboard is created or updated.
        type: str

    # Replaces the folder description of the folder_resource doc fragment. Ansible
    # does not append descriptions, so the shared lines are repeated here. The type
    # still comes from the fragment.
    folder:
        description:
            - The uid or the title of an existing folder.
            - A uid is tried first. A title is looked up among the folders directly
              under O(parent_folder), or among the top level folders.
            - V(General), in any case, means the root folder, unless O(parent_folder)
              is set. Use the uid of a top level folder that has this title.
            - When O(state=present), the dashboard is created in this folder, or moved
              to it if it is in another folder.
            - If not set, a new dashboard is created in the root folder, and an existing
              dashboard stays where it is. Set O(folder=General) to keep it in the
              root folder.
            - If neither this nor a uid is set, the dashboard is looked up by its title
              in every folder.
            - The folder must exist, even when O(state=absent), or the module fails.

    # Start content source options

    path:
        description:
            - When O(state=present), a path to a file with the dashboard JSON, or an
              http or https URL to download it from.
            - When O(state=export), the file the dashboard is written to.
            - The URL is downloaded without the Grafana credentials.
            - Mutually exclusive with O(content) and O(dashboard_id).
        aliases: [ dashboard_url ]
        type: str
    content:
        description:
            - The dashboard JSON, as a dictionary or as a JSON string.
            - Mutually exclusive with O(path) and O(dashboard_id).
        type: raw
        version_added: 3.1.0
    dashboard_id:
        description:
            - The id of a public dashboard on grafana.com to import.
            - The dashboard is downloaded from grafana.com without the Grafana
              credentials.
            - Mutually exclusive with O(path) and O(content).
        version_added: "1.0.0"
        type: str
    dashboard_revision:
        description:
            - The revision of the O(dashboard_id) dashboard to import.
        default: '1'
        version_added: "1.0.0"
        type: str

    # Start deprecated options

    overwrite:
        description:
            - This option has no effect. The module is idempotent. It updates the
              dashboard when it differs from the dashboard JSON and leaves it as it
              is otherwise, so there is no need to ask for an overwrite.
            - Grafana still refuses an update if the dashboard changed since the
              module read it.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
        type: bool
    slug:
        description:
            - This option has no effect. It was only used by Grafana versions before 5.
            - This option is deprecated and will be removed in community.grafana 4.0.0.
        type: str

extends_documentation_fragment:
- community.grafana.rest_api_client
- community.grafana.org_resource
- community.grafana.folder_resource

notes:
- Only classic dashboard JSON is supported. A Grafana resource with an C(apiVersion)
  of C(dashboard.grafana.app/v0alpha1), C(dashboard.grafana.app/v1alpha1),
  C(dashboard.grafana.app/v1beta1) or C(dashboard.grafana.app/v1) is accepted, and
  its C(spec) is used as the dashboard JSON. The v2 dashboard schema is not
  supported.
- O(timeout) also applies to the download of the dashboard JSON from a URL or
  grafana.com.
"""

EXAMPLES = """
- name: Import a dashboard from a file
  community.grafana.grafana_dashboard:
    grafana_url: https://grafana.company.com
    grafana_api_key: "{{ grafana_api_key }}"
    path: /path/to/dashboards/foo.json
    commit_message: Updated by Ansible

- name: Import a dashboard from a variable
  community.grafana.grafana_dashboard:
    grafana_url: https://grafana.company.com
    grafana_api_key: "{{ grafana_api_key }}"
    content: "{{ lookup('ansible.builtin.template', 'foo.json.j2') }}"

- name: Create a small dashboard inline
  community.grafana.grafana_dashboard:
    grafana_url: https://grafana.company.com
    grafana_api_key: "{{ grafana_api_key }}"
    folder: team-a
    content:
      uid: team-a-overview
      title: Team A overview
      tags: [team-a]
      panels: []

- name: Import Node Exporter Full from grafana.com, with its datasource input set
  community.grafana.grafana_dashboard:
    grafana_url: https://grafana.company.com
    grafana_api_key: "{{ grafana_api_key }}"
    dashboard_id: "1860"
    dashboard_revision: "37"
    uid: node-exporter-full
    title: Node Exporter
    folder: Infrastructure
    inputs:
      DS_PROMETHEUS: P1809F7CD0C75ACF3

- name: Import a dashboard from a URL into a subfolder
  community.grafana.grafana_dashboard:
    grafana_url: https://grafana.company.com
    grafana_api_key: "{{ grafana_api_key }}"
    parent_folder: public
    folder: myteam
    path: https://grafana.com/api/dashboards/6098/revisions/1/download

- name: Delete a dashboard by uid
  community.grafana.grafana_dashboard:
    grafana_url: https://grafana.company.com
    grafana_user: admin
    grafana_password: "{{ grafana_password }}"
    org_name: Engineering
    state: absent
    uid: "000000653"

- name: Delete a large dashboard, which can take longer than the default timeout
  community.grafana.grafana_dashboard:
    grafana_url: https://grafana.company.com
    grafana_api_key: "{{ grafana_api_key }}"
    state: absent
    title: Everything
    folder: Archive
    timeout: 60
"""

RETURN = """
uid:
    description:
        - The uid of the dashboard.
        - Can be empty in check mode when a dashboard without a uid would be created.
    returned: success
    type: str
    sample: node-exporter-full
dashboard:
    description:
        - The dashboard as Grafana reports it after the task.
        - In check mode, the dashboard as it would be.
        - V(null) after the dashboard was deleted or if it does not exist.
    returned: success
    type: dict
    sample:
        uid: node-exporter-full
        id: 12
        title: Node Exporter
        url: /d/node-exporter-full/node-exporter
        version: 3
        tags: [linux]
        folderUid: infrastructure
        folderTitle: Infrastructure
        provisioned: false
        model:
            uid: node-exporter-full
            id: 12
            title: Node Exporter
            version: 3
            tags: [linux]
            panels: []
            schemaVersion: 39
    contains:
        uid:
            description: The uid of the dashboard.
            type: str
            sample: node-exporter-full
        id:
            description:
                - The numeric id of the dashboard.
                - Some Grafana APIs, such as dashboard permissions in older Grafana
                  versions, need this instead of the uid.
            type: int
            sample: 12
        title:
            description: The title of the dashboard.
            type: str
            sample: Node Exporter
        url:
            description: The path of the dashboard, relative to the Grafana URL.
            type: str
            sample: /d/node-exporter-full/node-exporter
        version:
            description: Incremented by Grafana each time the dashboard is saved.
            type: int
            sample: 3
        tags:
            description: The tags of the dashboard.
            type: list
            elements: str
            sample: [linux]
        folderUid:
            description: The uid of the folder the dashboard is in, or V(null) for the root folder.
            type: str
            sample: infrastructure
        folderTitle:
            description: The title of the folder the dashboard is in.
            type: str
            sample: Infrastructure
        provisioned:
            description: Whether the dashboard is provisioned from a file and cannot be changed through the API.
            type: bool
            sample: false
        model:
            description: The dashboard JSON.
            type: dict
            sample:
                uid: node-exporter-full
                title: Node Exporter
                panels: []
msg:
    description: What the module did.
    returned: always
    type: str
    sample: Dashboard Node Exporter updated
"""

import json
import os
import re
import tempfile
from typing import Any, Optional

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.common.text.converters import to_native, to_text
from ansible.module_utils.urls import open_url
from ansible_collections.community.grafana.plugins.module_utils.api_clients._dashboard import (
    DashboardAPI,
    FolderAPI,
)
from ansible_collections.community.grafana.plugins.module_utils.models._dashboard import (
    MANAGED_FIELDS,
    Dashboard,
    DesiredDashboard,
)
from ansible_collections.community.grafana.plugins.module_utils._rest_module import (
    GrafanaRestModule,
    handle_api_errors,
)
from ansible_collections.community.grafana.plugins.module_utils._arg_spec_fragments import (
    FolderResource,
    OrgResource,
    RestApiClient,
)

GRAFANA_COM_DOWNLOAD_URL = (
    "https://grafana.com/api/dashboards/{id}/revisions/{revision}/download"
)

# Resource apiVersions whose spec is classic dashboard JSON.
CLASSIC_RESOURCE_VERSIONS = (
    "dashboard.grafana.app/v0alpha1",
    "dashboard.grafana.app/v1alpha1",
    "dashboard.grafana.app/v1beta1",
    "dashboard.grafana.app/v1",
)


def _json_string_body(value: Any):
    """
    Encode a value as it appears between the quotes of a JSON string.

    Args:
        value: The value. It is converted to text first.

    Returns:
        The JSON string for the value, without its quotes.
    """
    return json.dumps(to_text(value))[1:-1]


def _replace_placeholders(model: dict, values: dict):
    """
    Replace each ${NAME} in the dashboard JSON with the value of NAME.

    All of them are replaced in one pass, so a value that looks like a
    placeholder is not replaced again.

    Args:
        model: The dashboard JSON. It is not changed.
        values: The value of each placeholder, keyed by name.

    Returns:
        The dashboard JSON with the placeholders replaced.
    """
    if not values:
        # An empty pattern would match everywhere.
        return model

    # Replace in the JSON text, which reaches every string in the dashboard
    # without walking it. The placeholder and the value are both encoded as they
    # appear inside a JSON string, so a value with quotes or backslashes cannot
    # break the JSON.
    replacements = {
        _json_string_body("${" + name + "}"): _json_string_body(value)
        for name, value in values.items()
    }
    pattern = "|".join(re.escape(placeholder) for placeholder in replacements)
    text = re.sub(pattern, lambda m: replacements[m.group()], json.dumps(model))
    return json.loads(text)


class DashboardModule(GrafanaRestModule):
    def __init__(self, module: AnsibleModule):
        """
        Work out the desired dashboard, and find the existing one.

        Fails the module if the dashboard JSON cannot be loaded or is not
        valid, or if several dashboards match the title.

        Args:
            module: The grafana_dashboard module.

        Raises:
            GrafanaAPIError: Grafana answered with an error, or the folder
                option names a folder that does not exist.
        """
        super().__init__(module)
        self.api = DashboardAPI(self.client)

        # A folder that is set but not found is an error, whatever the state.
        # Without the folder option, folder is None: a search by title looks in
        # every folder, and the folder of an existing dashboard is left as it is.
        folder = None
        if module.params.get("folder") is not None:
            folder = FolderAPI(self.client).find(
                module.params["folder"], module.params.get("parent_folder")
            )
        # The uid to search in, ROOT_FOLDER_UID for the root folder, or None to
        # search every folder.
        self.folder_uid = folder["uid"] if folder else None

        # The dashboard the user means. For O(state=present) it is the dashboard
        # to save; otherwise it only holds the uid and title used to find it.
        self.desired = self._resolve_desired(folder)

        # Whether the dashboard already exists, and what it is like now.
        self.existing_dash = self._find_existing_dashboard()

    def _download(self, url: str):
        """
        Download and decode dashboard JSON, without the Grafana credentials.

        Fails the module if the download fails or the response is not JSON.

        Args:
            url: The http or https URL to download.

        Returns:
            The decoded JSON.
        """
        # open_url instead of the Grafana client or fetch_url, so that the
        # Grafana credentials are never sent to another host.
        try:
            response = open_url(
                url,
                method="GET",
                validate_certs=self.params["validate_certs"],
                use_proxy=self.params["use_proxy"],
                timeout=self.params["timeout"],
            )
            # strict, because the default keeps bytes that are not UTF-8 as
            # surrogates, which would be saved as garbled text.
            text = to_text(response.read(), errors="strict")
        except Exception as e:
            self.module.fail_json(
                msg=f"Unable to download the dashboard from {url}: {to_native(e)}"
            )
        return self._parse_json(text, url)

    def _parse_json(self, text: str, source: str):
        """
        Decode dashboard JSON.

        Fails the module if text is not valid JSON.

        Args:
            text: The JSON text.
            source: Where the text came from, for the failure message.

        Returns:
            The decoded JSON.
        """
        try:
            return json.loads(text)
        except ValueError as e:
            self.module.fail_json(
                msg=f"The dashboard from {source} is not valid JSON: {to_native(e)}"
            )

    def _load_dashboard_source(self):
        """
        Load the dashboard JSON from the path, content or dashboard_id option.

        Fails the module if the file cannot be read, the download fails, or the
        JSON is not valid.

        Returns:
            The decoded JSON, which has not been checked to be a dashboard yet.
        """
        p = self.params
        if p.get("content") is not None:
            content = p["content"]
            if isinstance(content, str):
                return self._parse_json(content, "the content option")
            return content

        if p.get("dashboard_id"):
            return self._download(
                GRAFANA_COM_DOWNLOAD_URL.format(
                    id=p["dashboard_id"], revision=p["dashboard_revision"]
                )
            )

        path = p.get("path")
        if not path:
            self.module.fail_json(
                "One of the options content, dashboard_id, or path must be provided "
                "and cannot be an empty string."
            )

        if path.startswith(("http://", "https://")):
            return self._download(path)
        try:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError) as e:
            self.module.fail_json(
                msg=f"Unable to read the dashboard file {path}: {to_native(e)}"
            )
        return self._parse_json(text, path)

    def _resolve_desired(self, folder: Optional[dict] = None):
        """
        Work out which dashboard the user means, whatever the state.

        Fails the module if state=present and the dashboard JSON is not valid.

        Args:
            folder: The folder as FolderAPI.find returns it, or None if the
                folder option is not set.

        Returns:
            The DesiredDashboard. For state=present, it is the dashboard to
            save. Otherwise there is no dashboard JSON, and it only has the uid
            and title options that are set, which are enough to find the
            dashboard.
        """
        p = self.params
        if p["state"] == "present":
            model = self._resolve_source_model()
        else:
            model = {k: p[k] for k in ("uid", "title") if p.get(k)}
        return DesiredDashboard(model, folder)

    def _resolve_source_model(self):
        """
        Get the dashboard JSON to save from the source the user gave.

        Fails the module if the dashboard JSON is not valid, has a uid that is
        not a string, or has no title.

        Returns:
            The dashboard JSON with the uid, title and inputs options applied,
            and without the fields Grafana manages.
        """
        p = self.params
        model = self._extract_dashboard_model(self._load_dashboard_source())

        if p.get("uid"):
            model["uid"] = p["uid"]
        if p.get("title"):
            model["title"] = p["title"]
        if p.get("inputs") is not None:
            model = self.apply_inputs(model, p["inputs"])

        for field in MANAGED_FIELDS:
            model.pop(field, None)

        # Not converted to text: Grafana ignores a uid that is not a string and
        # gives the dashboard a new one, and YAML reads an unquoted 000123 as an
        # octal number, so the converted uid would not be the one meant.
        uid = model.get("uid")
        if uid is not None and not isinstance(uid, str):
            self.module.fail_json(
                msg=(
                    f"The dashboard JSON has a uid that is not a string: {uid!r}. "
                    "Quote the uid in the dashboard JSON, or set the uid option."
                )
            )

        title = model.get("title")
        if not isinstance(title, str) or not title.strip():
            self.module.fail_json(
                msg=(
                    "The dashboard JSON has no title. Set a 'title' field in the "
                    "dashboard JSON, or set the title option."
                )
            )
        return model

    def _extract_dashboard_model(self, data: Any):
        """
        Get the classic dashboard JSON out of whatever holds it.

        Fails the module if data is not an object, or is a Grafana resource
        with an apiVersion that this module does not support.

        Args:
            data: The decoded dashboard JSON. Either classic dashboard JSON, a
                dashboard as exported by Grafana's API ({"dashboard": ...,
                "meta": ...}), or a Grafana resource whose spec is a classic
                dashboard.

        Returns:
            A copy of the classic dashboard JSON. For a resource, its
            metadata.name is the uid if the spec has none.
        """
        if not isinstance(data, dict):
            self.module.fail_json(
                msg="The dashboard JSON must be an object, not a "
                f"{type(data).__name__}."
            )
        if isinstance(data.get("dashboard"), dict):
            data = data["dashboard"]

        api_version = data.get("apiVersion")
        if api_version and ("spec" in data or "kind" in data):
            if api_version not in CLASSIC_RESOURCE_VERSIONS or not isinstance(
                data.get("spec"), dict
            ):
                self.module.fail_json(
                    msg=(
                        f"The dashboard JSON is a Grafana resource with apiVersion "
                        f"{api_version}, which this module does not support. Export "
                        "the dashboard from Grafana as classic JSON instead."
                    )
                )
            model = dict(data["spec"])
            name = (data.get("metadata") or {}).get("name")
            if name and not model.get("uid"):
                model["uid"] = name
            return model

        return dict(data)

    def _find_existing_dashboard(self):
        """
        Find the dashboard as it is now in Grafana.

        It is found by the uid of the desired dashboard if there is one,
        otherwise by its title in the folder option, or in every folder if the
        folder option is not set. Fails the module if several dashboards match
        the title.

        Returns:
            The existing Dashboard, or None if it does not exist.

        Raises:
            GrafanaAPIError: Grafana answered with an error.
        """
        uid = self.desired.uid
        if not uid:
            uid = self._find_uid_by_title()

        response = self.api.get_by_uid(uid) if uid else None
        return Dashboard(response) if response else None

    def _find_uid_by_title(self):
        """
        Find the uid of the dashboard with the title of the desired one.

        It is looked up in the folder option, or in every folder if the folder
        option is not set. Fails the module, with the uids of the matches, if
        several dashboards have the title.

        Returns:
            The uid, or None if no dashboard has the title.

        Raises:
            GrafanaAPIError: Grafana answered with an error.
        """
        title = self.desired.title
        hits = self.api.find_by_title(title, self.folder_uid)
        if len(hits) > 1:
            if self.folder_uid:
                where = f" in folder '{self.params['folder']}'"
                fix = "Set the uid option to choose one."
            else:
                where = ""
                fix = "Set the uid option, or the folder option, to choose one."
            self.module.fail_json(
                msg=f"Several dashboards are titled '{title}'{where}. {fix}",
                uids=[h["uid"] for h in hits],
            )
        return hits[0]["uid"] if hits else None

    def apply_inputs(self, model: dict, inputs: dict):
        """
        Fill in the inputs of a dashboard the way Grafana's import does.

        Each ${NAME} in the dashboard JSON is replaced with the value of input
        NAME. A declared input that is not in inputs uses the value from
        __inputs. Fails the module if a declared input has no value, and warns
        about inputs that are not declared, which are still replaced.

        Args:
            model: The dashboard JSON. Its __inputs is removed.
            inputs: The value of each input, keyed by input name.

        Returns:
            The dashboard JSON with the inputs filled in, without __inputs.
        """
        declared = {
            i["name"]: i.get("value")
            for i in model.pop("__inputs", None) or []
            if i.get("name")
        }
        values = dict(declared, **inputs)
        self._check_inputs(declared, values)
        return _replace_placeholders(model, values)

    def _check_inputs(self, declared: dict, values: dict):
        """
        Check the inputs before they are filled in.

        Fails the module if an input has no value, and warns about inputs that
        the dashboard does not declare.

        Args:
            declared: The inputs the dashboard declares, with their default
                value or None.
            values: The value to use for each input, or None if it has none.
        """
        missing = sorted(name for name, value in values.items() if value is None)
        if missing:
            self.module.fail_json(
                msg=(
                    "The dashboard declares inputs that have no value: "
                    f"{', '.join(missing)}. Set them in the inputs option."
                )
            )

        undeclared = sorted(set(values) - set(declared))
        if undeclared:
            self.module.warn(
                "The dashboard does not declare these inputs, but they are still "
                f"replaced where they appear: {', '.join(undeclared)}"
            )

    # Changes

    def save(self, dashboard: Dashboard, existing: Optional[Dashboard] = None):
        """
        Create or update the dashboard in Grafana.

        Fails the module if the dashboard is gone when it is read back.

        Args:
            dashboard: The dashboard to save, as DesiredDashboard.update makes
                it. Its dashboard JSON and folder are saved.
            existing: The dashboard as it is now, to update it, or None to
                create it.

        Returns:
            The saved Dashboard, as Grafana now reports it.

        Raises:
            GrafanaAPIError: Grafana refused the save, for example because the
                dashboard changed since it was read, or the saved dashboard
                could not be read back.
        """
        response = self.api.save(
            dashboard.model,
            dashboard.folder_uid,
            existing,
            self.params.get("commit_message"),
        )
        uid = response["uid"]
        # None means HTTP 404. Any other error is raised as a GrafanaAPIError.
        saved = self.api.get_by_uid(uid)
        if saved is None:
            self.module.fail_json(
                msg=(
                    f"Dashboard {dashboard.label} was saved, but it was removed "
                    "before it could be read back."
                ),
                uid=uid,
                dashboard=dashboard.to_output(),
            )
        return Dashboard(saved)


def setup_module_object():
    """
    Build the module and check its options.

    Returns:
        The AnsibleModule.
    """
    argument_spec = RestApiClient.argument_spec()
    argument_spec.update(OrgResource.argument_spec())
    argument_spec.update(FolderResource.argument_spec())
    argument_spec.update(
        state=dict(choices=["present", "absent", "export"], default="present"),
        uid=dict(type="str"),
        title=dict(type="str", aliases=["name"]),
        path=dict(type="str", aliases=["dashboard_url"]),
        content=dict(type="raw"),
        dashboard_id=dict(type="str"),
        dashboard_revision=dict(type="str", default="1"),
        inputs=dict(type="dict"),
        commit_message=dict(type="str"),
        overwrite=dict(
            type="bool",
            removed_in_version="4.0.0",
            removed_from_collection="community.grafana",
        ),
        slug=dict(
            type="str",
            removed_in_version="4.0.0",
            removed_from_collection="community.grafana",
        ),
    )

    return AnsibleModule(
        argument_spec=argument_spec,
        supports_check_mode=True,
        required_together=RestApiClient.required_together(),
        mutually_exclusive=RestApiClient.mutually_exclusive()
        + OrgResource.mutually_exclusive()
        + [["path", "content", "dashboard_id"]],
        required_by=FolderResource.required_by(),
        required_if=[
            ["state", "present", ["path", "content", "dashboard_id"], True],
            ["state", "absent", ["uid", "title"], True],
            ["state", "export", ["path"]],
            ["state", "export", ["uid", "title"], True],
        ],
    )


def do_present_state(dm: DashboardModule, result: dict, module: AnsibleModule):
    """
    Create the dashboard, or update it if it differs from the desired one.

    In check mode, the dashboard is not saved, and the result holds the
    dashboard as it would be.

    Args:
        dm: The module, with the desired and existing dashboards.
        result: The module result, updated with changed, msg, diff, dashboard
            and uid.
        module: The AnsibleModule.

    Raises:
        GrafanaAPIError: Grafana refused the save.
    """
    existing = dm.existing_dash
    updated = dm.desired.update(existing)

    if existing is not None and updated.matches(existing):
        result["msg"] = f"Dashboard {existing.title} unchanged"
        dashboard = existing
    else:
        result["changed"] = True
        action = "updated" if existing else "created"
        result["msg"] = f"Dashboard {updated.title} {action}"
        result["diff"] = {
            "before": existing.to_output() if existing else None,
            "after": updated.to_output(),
        }
        if module.check_mode:
            dashboard = updated
        else:
            dashboard = dm.save(updated, existing)

    result["dashboard"] = dashboard.to_output()
    result["uid"] = dashboard.uid


def do_absent_state(dm: DashboardModule, result: dict, module: AnsibleModule):
    """
    Delete the dashboard if it exists.

    In check mode, the dashboard is not deleted.

    Args:
        dm: The module, with the existing dashboard.
        result: The module result, updated with changed, msg, diff, dashboard
            and uid.
        module: The AnsibleModule.

    Raises:
        GrafanaAPIError: Grafana refused the delete.
    """
    existing = dm.existing_dash
    result["dashboard"] = None
    if existing is None:
        result["msg"] = f"Dashboard {dm.desired.label} does not exist."
        result["uid"] = dm.desired.uid
        return

    result["changed"] = True
    result["msg"] = f"Dashboard {existing.label} deleted"
    result["uid"] = existing.uid
    result["diff"] = {"before": existing.to_output(), "after": None}
    if not module.check_mode:
        dm.api.delete(existing.uid)


def do_export_state(dm: DashboardModule, result: dict, module: AnsibleModule):
    """
    Write the existing dashboard to the path option, if the file differs.

    Deprecated: warns that state=export will be removed. The file holds the
    dashboard as Grafana returns it from a lookup by uid. In check mode, the
    file is not written. Fails the module if the file cannot be read or
    written.

    Args:
        dm: The module, with the existing dashboard.
        result: The module result, updated with changed, msg, dashboard and
            uid.
        module: The AnsibleModule.
    """
    module.deprecate(
        "state=export is deprecated. Use community.grafana.grafana_dashboard_info "
        "and ansible.builtin.copy instead.",
        version="4.0.0",
        collection_name="community.grafana",
    )
    existing = dm.existing_dash
    if existing is None:
        result["msg"] = f"Dashboard {dm.desired.label} does not exist."
        result["uid"] = dm.desired.uid
        result["dashboard"] = None
        return

    label = existing.label
    path = module.params["path"]
    result["uid"] = existing.uid
    result["dashboard"] = existing.to_output()
    new_text = json.dumps(existing.to_dict(), indent=2)

    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                if json.load(f) == existing.to_dict():
                    result["msg"] = f"Dashboard {label} already exported to {path}"
                    return
        except OSError as e:
            module.fail_json(msg=f"Unable to read {path}: {to_native(e)}")
        except ValueError:
            # Not valid JSON, so it differs and is overwritten.
            pass

    result["changed"] = True
    result["msg"] = f"Dashboard {label} exported to {path}"
    if module.check_mode:
        return

    directory = os.path.dirname(os.path.abspath(path))
    try:
        fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".grafana_dashboard")
        # Removed by fail_json if the write or the move fails. After a
        # successful move the file is gone and there is nothing to remove.
        module.add_cleanup_file(tmp_path)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(new_text)
    except OSError as e:
        module.fail_json(msg=f"Unable to write {path}: {to_native(e)}")
    module.atomic_move(tmp_path, os.path.abspath(path))


def main():
    """
    Run the module.
    """
    module = setup_module_object()
    result = {"changed": False}

    state = module.params["state"]
    with handle_api_errors(module):
        dm = DashboardModule(module)
        if state == "present":
            do_present_state(dm, result, module)
        elif state == "absent":
            do_absent_state(dm, result, module)
        else:
            do_export_state(dm, result, module)

    module.exit_json(**result)


if __name__ == "__main__":
    main()
