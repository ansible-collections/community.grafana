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
      the dashboard JSON. If there is no uid, it is found by its title in O(folder).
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
              found by its title in O(folder), and Grafana generates a uid for a new
              dashboard.
            - When O(state=absent) or O(state=export), the dashboard is found by this
              uid. If it is not set, the dashboard is found by O(title) in O(folder).
        type: str
    title:
        description:
            - The title of the dashboard.
            - When O(state=present), this replaces the C(title) of the dashboard JSON,
              which renames the dashboard.
            - Used to find the dashboard when no uid is known. The title must match
              exactly, and only dashboards directly in O(folder) are searched.
            - To rename a dashboard, it must be found by its uid, from O(uid) or from
              the C(uid) field of the dashboard JSON. Without a uid, the dashboard
              is looked up by its new title, which does not match, so a second
              dashboard is created and the old one is left as it is.
            - Grafana allows several dashboards with the same title in one folder.
              If more than one matches, the module fails; set O(uid) instead.
        aliases: [ name ]
        type: str
        version_added: 3.1.0
    folder:
        description:
            - The uid or the title of the folder the dashboard belongs in.
            - A uid is tried first. A title is looked up among the folders directly
              under O(parent_folder), or among the top level folders.
            - V(General) is the root folder.
            - When O(state=present), a dashboard in another folder is moved here.
            - The folder must exist, whatever the O(state). This module manages
              dashboards, not folders, so a folder that is not found is treated as
              a mistake and the module fails, even when O(state=absent).
        default: General
        type: str
    parent_folder:
        description:
            - The uid of the parent of O(folder), when O(folder) is a subfolder
              given by its title.
        version_added: "2.2.0"
        type: str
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

notes:
- Supports check mode and diff mode. The diff shows the dashboard JSON and the folder
  uid, without the C(id) and C(version) fields that Grafana manages.
- Only classic dashboard JSON is supported. A Grafana resource with an C(apiVersion)
  of C(dashboard.grafana.app/v0alpha1) or C(dashboard.grafana.app/v1beta1) is
  accepted, and its C(spec) is used as the dashboard JSON. The v2 dashboard schema
  is not supported.
- When authenticating with a user and password, the module selects O(org_id) or
  O(org_name) for its own requests.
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
import tempfile

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.common.text.converters import to_native, to_text
from ansible.module_utils.urls import open_url
from ansible_collections.community.grafana.plugins.module_utils.api_clients._dashboard import (
    DashboardAPI,
    FolderAPI,
    dashboard_result,
)
from ansible_collections.community.grafana.plugins.module_utils._rest_module import (
    GrafanaRestModule,
    handle_api_errors,
)
from ansible_collections.community.grafana.plugins.module_utils._arg_spec_fragments import (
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

# Fields of the dashboard JSON that Grafana manages.
MANAGED_FIELDS = ("id", "version")


def _json_string_body(value):
    """value as text, encoded as it appears between the quotes of a JSON string."""
    return json.dumps(to_text(value))[1:-1]


def _folder_uid(folder):
    """The uid of a folder, or "" for the root folder, as Grafana reports it."""
    return folder["uid"] if folder else ""


class DashboardModule(GrafanaRestModule):
    def __init__(self, module):
        super().__init__(module)
        self.api = DashboardAPI(self.client)
        self.folders = FolderAPI(self.client)

    # Finding things

    def resolve_folder(self):
        """The folder from the folder option, or None for the root folder."""
        return self.folders.resolve(
            self.params["folder"], self.params.get("parent_folder")
        )

    def find_dashboard(self, uid, title, folder):
        """
        Return the existing dashboard as {"dashboard": ..., "meta": ...}, or None.

        Found by uid if there is one, otherwise by title in folder.
        """
        if uid:
            return self.api.get_by_uid(uid)
        if not title:
            return None

        folder_uid = folder["uid"] if folder else None
        hits = self.api.find_by_title(title, folder_uid)
        if len(hits) > 1:
            uids = ", ".join(sorted(h["uid"] for h in hits))
            self.module.fail_json(
                msg=(
                    f"Several dashboards are titled '{title}' in folder "
                    f"'{self.params['folder']}' (uids: {uids}). Set the uid option "
                    "to choose one."
                )
            )
        return self.api.get_by_uid(hits[0]["uid"]) if hits else None

    # The desired dashboard

    def load_source(self):
        """Return the dashboard JSON from path, content or dashboard_id, decoded."""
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

        path = p["path"]
        if path.startswith(("http://", "https://")):
            return self._download(path)
        try:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
        except (IOError, OSError) as e:
            self.module.fail_json(
                msg=f"Unable to read the dashboard file {path}: {to_native(e)}"
            )
        return self._parse_json(text, path)

    def _download(self, url):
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
            text = to_text(response.read())
        except Exception as e:
            self.module.fail_json(
                msg=f"Unable to download the dashboard from {url}: {to_native(e)}"
            )
        return self._parse_json(text, url)

    def _parse_json(self, text, source):
        try:
            return json.loads(text)
        except ValueError as e:
            self.module.fail_json(
                msg=f"The dashboard from {source} is not valid JSON: {to_native(e)}"
            )

    def get_desired_model(self):
        """
        The dashboard JSON to save: the source with the module options applied,
        and without the fields that Grafana manages.
        """
        model = self.unwrap(self.load_source())

        if self.params.get("uid"):
            model["uid"] = self.params["uid"]
        if self.params.get("title"):
            model["title"] = self.params["title"]
        if self.params.get("inputs") is not None:
            model = self.apply_inputs(model, self.params["inputs"])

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

    def unwrap(self, data):
        """
        Return the classic dashboard JSON held in data.

        Accepts a dashboard as exported by Grafana's API ({"dashboard": ...,
        "meta": ...}), and a Grafana resource whose spec is a classic dashboard.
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

    def apply_inputs(self, model, inputs):
        """
        Replace each ${NAME} in the dashboard JSON with the value of input NAME,
        and remove __inputs. A declared input without a value in inputs uses
        the value from __inputs.
        """
        # The declared inputs, with their default value or None.
        values = {}
        for declared in model.pop("__inputs", None) or []:
            if declared.get("name"):
                values[declared["name"]] = declared.get("value")

        undeclared = sorted(set(inputs) - set(values))
        for name, value in inputs.items():
            values[name] = value

        missing = sorted(name for name, value in values.items() if value is None)
        if missing:
            self.module.fail_json(
                msg=(
                    "The dashboard declares inputs that have no value: "
                    f"{', '.join(missing)}. Set them in the inputs option."
                )
            )
        if undeclared:
            self.module.warn(
                "The dashboard does not declare these inputs, but they are still "
                f"replaced where they appear: {', '.join(undeclared)}"
            )

        # Replace in the JSON text, which reaches every string in the dashboard
        # without walking it. The placeholder and the value are both encoded as
        # they appear inside a JSON string, so a value with quotes or
        # backslashes cannot break the JSON.
        text = json.dumps(model)
        for name, value in values.items():
            text = text.replace(
                _json_string_body("${" + name + "}"), _json_string_body(value)
            )
        return json.loads(text)

    # Comparison and diffs

    @staticmethod
    def compare_view(model, folder):
        """
        What is compared and shown in a diff: the dashboard JSON without the
        fields Grafana manages, and the uid of the folder ("" for the root).
        """
        view = {k: v for k, v in model.items() if k not in MANAGED_FIELDS}
        return {"folderUid": _folder_uid(folder), "dashboard": view}

    @classmethod
    def existing_view(cls, existing):
        folder_uid = existing["meta"].get("folderUid")
        return cls.compare_view(
            existing["dashboard"], {"uid": folder_uid} if folder_uid else None
        )

    # Changes

    def save(self, model, folder, existing=None):
        """Create or update the dashboard and return it as Grafana now reports it."""
        payload = {
            "dashboard": dict(model),
            "folderUid": _folder_uid(folder),
            "overwrite": False,
        }
        if existing:
            # Grafana refuses the save if the dashboard changed since it was read.
            payload["dashboard"]["uid"] = existing["dashboard"]["uid"]
            payload["dashboard"]["version"] = existing["dashboard"].get("version")
        if self.params.get("commit_message"):
            payload["message"] = self.params["commit_message"]

        response = self.api.save(payload)
        return self.api.get_by_uid(response["uid"])

    @staticmethod
    def predict(model, folder, existing=None):
        """The dashboard as it would be after a save, for check mode."""
        model = dict(model)
        meta = dict(existing["meta"]) if existing else {}
        if existing:
            model.setdefault("uid", existing["dashboard"].get("uid"))
            model["id"] = existing["dashboard"].get("id")
            model["version"] = (existing["dashboard"].get("version") or 0) + 1
        meta["folderUid"] = _folder_uid(folder)
        meta["folderTitle"] = folder["title"] if folder else "General"
        return {"dashboard": model, "meta": meta}


def setup_module_object():
    argument_spec = RestApiClient.argument_spec()
    argument_spec.update(OrgResource.argument_spec())
    argument_spec.update(
        state=dict(choices=["present", "absent", "export"], default="present"),
        uid=dict(type="str"),
        title=dict(type="str", aliases=["name"]),
        folder=dict(type="str", default="General"),
        parent_folder=dict(type="str"),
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
        required_if=[
            ["state", "present", ["path", "content", "dashboard_id"], True],
            ["state", "absent", ["uid", "title"], True],
            ["state", "export", ["path"]],
            ["state", "export", ["uid", "title"], True],
        ],
    )


def do_present_state(dm, result, module):
    model = dm.get_desired_model()
    folder = dm.resolve_folder()
    existing = dm.find_dashboard(model.get("uid"), model["title"], folder)
    title = model["title"]

    if existing is None:
        result["changed"] = True
        result["msg"] = f"Dashboard {title} created"
        result["diff"] = {"before": None, "after": dm.compare_view(model, folder)}
        if module.check_mode:
            dashboard = dm.predict(model, folder)
        else:
            dashboard = dm.save(model, folder)
    else:
        desired = dict(model)
        desired.setdefault("uid", existing["dashboard"].get("uid"))
        before = dm.existing_view(existing)
        after = dm.compare_view(desired, folder)
        dashboard = existing
        if before == after:
            result["msg"] = f"Dashboard {title} unchanged"
        else:
            result["changed"] = True
            result["msg"] = f"Dashboard {title} updated"
            result["diff"] = {"before": before, "after": after}
            if module.check_mode:
                dashboard = dm.predict(desired, folder, existing)
            else:
                dashboard = dm.save(desired, folder, existing)

    result["dashboard"] = dashboard_result(dashboard)
    result["uid"] = result["dashboard"]["uid"]


def find_for_absent_or_export(dm, module):
    """The dashboard named by uid, or by title in folder, and how to name it."""
    uid = module.params.get("uid")
    title = module.params.get("title")
    folder = None if uid else dm.resolve_folder()
    existing = dm.find_dashboard(uid, title, folder)
    if existing:
        label = existing["dashboard"].get("title")
    else:
        label = title or f"with uid {uid}"
    return existing, label


def do_absent_state(dm, result, module):
    existing, label = find_for_absent_or_export(dm, module)
    result["dashboard"] = None
    if existing is None:
        result["msg"] = f"Dashboard {label} does not exist."
        result["uid"] = module.params.get("uid")
        return

    result["changed"] = True
    result["msg"] = f"Dashboard {label} deleted"
    result["uid"] = existing["dashboard"]["uid"]
    result["diff"] = {"before": dm.existing_view(existing), "after": None}
    if not module.check_mode:
        dm.api.delete(existing["dashboard"]["uid"])


def do_export_state(dm, result, module):
    module.deprecate(
        "state=export is deprecated. Use community.grafana.grafana_dashboard_info "
        "and ansible.builtin.copy instead.",
        version="4.0.0",
        collection_name="community.grafana",
    )
    existing, label = find_for_absent_or_export(dm, module)
    if existing is None:
        result["msg"] = f"Dashboard {label} does not exist."
        result["uid"] = module.params.get("uid")
        result["dashboard"] = None
        return

    path = module.params["path"]
    result["uid"] = existing["dashboard"]["uid"]
    result["dashboard"] = dashboard_result(existing)
    new_text = json.dumps(existing, indent=2)

    old_text = None
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                old_text = f.read()
        except (IOError, OSError) as e:
            module.fail_json(msg=f"Unable to read {path}: {to_native(e)}")
        try:
            if json.loads(old_text) == existing:
                result["msg"] = f"Dashboard {label} already exported to {path}"
                return
        except ValueError:
            pass

    result["changed"] = True
    result["msg"] = f"Dashboard {label} exported to {path}"
    result["diff"] = {
        "before": old_text or "",
        "after": new_text,
        "before_header": path,
        "after_header": path,
    }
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
    except (IOError, OSError) as e:
        module.fail_json(msg=f"Unable to write {path}: {to_native(e)}")
    module.atomic_move(tmp_path, os.path.abspath(path))


def main():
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
