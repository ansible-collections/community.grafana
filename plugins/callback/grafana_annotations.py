# -*- coding: utf-8 -*-
# This file is part of Ansible
#
# Ansible is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# Ansible is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with Ansible.  If not, see <http://www.gnu.org/licenses/>.

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = """
    name: grafana_annotations
    type: notification
    short_description: Send playbook events to Grafana as annotations
    author: "Rémi REY (@rrey)"
    description:
      - The callback sends a start annotation and a final report for each playbook.
      - The final report uses the first applicable status in this order, C(FAILED), C(UNREACHABLE), C(RESCUED), or C(OK).
      - Ignored errors appear in host statistics and do not change the final status.
      - Filter reports with C(ansible_status_failed), C(ansible_status_unreachable), C(ansible_status_rescued), or C(ansible_status_ok).
    requirements:
      - Install the C(community.grafana) collection on the Ansible control node.
      - Add C(community.grafana.grafana_annotations) to C(callbacks_enabled) under C([defaults]) in C(ansible.cfg).
      - Set C(grafana_url) under C([callback_grafana_annotations]) or set the E(GRAFANA_URL) environment variable.
    options:
      task_failure_annotations:
        description:
          - Send a separate annotation for each failed task unless the task ignores errors.
          - A later rescue does not remove the annotation.
          - Task results can contain sensitive data. Use C(no_log) to hide the task name and result.
        type: bool
        default: false
        env:
          - name: GRAFANA_TASK_FAILURE_ANNOTATIONS
        ini:
          - section: callback_grafana_annotations
            key: task_failure_annotations
      annotate_check_mode:
        description:
          - Send annotations with the C(preview) tag when you run a playbook with C(--check).
        type: bool
        default: false
        env:
          - name: GRAFANA_ANNOTATE_CHECK_MODE
        ini:
          - section: callback_grafana_annotations
            key: annotate_check_mode
      grafana_url:
        description: Full Grafana URL including C(/api/annotations)
        required: true
        env:
          - name: GRAFANA_URL
        ini:
          - section: callback_grafana_annotations
            key: grafana_url
        type: string
      validate_certs:
        description: validate the SSL certificate of the Grafana server. (For HTTPS url)
        env:
          - name: GRAFANA_VALIDATE_CERT
        ini:
          - section: callback_grafana_annotations
            key: validate_grafana_certs
          - section: callback_grafana_annotations
            key: validate_certs
        default: true
        type: bool
        aliases: [ validate_grafana_certs ]
      http_agent:
        description: The HTTP 'User-agent' value to set in HTTP requests.
        env:
          - name: HTTP_AGENT
        ini:
          - section: callback_grafana_annotations
            key: http_agent
        default: 'Ansible (grafana_annotations callback)'
        type: string
      grafana_api_key:
        description: Grafana API key, allowing to authenticate when posting on the HTTP API.
                     If not provided, grafana_user and grafana_password will
                     be required.
        env:
          - name: GRAFANA_API_KEY
        ini:
          - section: callback_grafana_annotations
            key: grafana_api_key
        type: string
      grafana_user:
        description: Grafana user used for authentication. Ignored if grafana_api_key is provided.
        env:
          - name: GRAFANA_USER
        ini:
          - section: callback_grafana_annotations
            key: grafana_user
        default: ansible
        type: string
      grafana_password:
        description: Grafana password used for authentication. Ignored if grafana_api_key is provided.
        env:
          - name: GRAFANA_PASSWORD
        ini:
          - section: callback_grafana_annotations
            key: grafana_password
        default: ansible
        type: string
      grafana_dashboard_id:
        description: The grafana dashboard id where the annotation shall be created.
        env:
          - name: GRAFANA_DASHBOARD_ID
        ini:
          - section: callback_grafana_annotations
            key: grafana_dashboard_id
        type: integer
      grafana_panel_ids:
        description: The grafana panel ids where the annotation shall be created.
                     Give a single integer or a comma-separated list of integers.
        env:
          - name: GRAFANA_PANEL_IDS
        ini:
          - section: callback_grafana_annotations
            key: grafana_panel_ids
        default: []
        type: list
        elements: integer
"""

EXAMPLES = r"""
# Add these settings to ansible.cfg. Set GRAFANA_API_KEY in the environment.
# [defaults]
# callbacks_enabled = community.grafana.grafana_annotations

# [callback_grafana_annotations]
# grafana_url = https://grafana.example.com/api/annotations
# task_failure_annotations = false
# annotate_check_mode = false
"""

import json
import socket
import getpass
from datetime import datetime

from ansible import context
from ansible.module_utils.common.text.converters import to_text
from ansible.module_utils.urls import open_url
from ansible.plugins.callback import CallbackBase

PLAYBOOK_START_TXT = """\
Started playbook {playbook}

From '{hostname}'
By user '{username}'
"""

PLAYBOOK_ERROR_TXT = """\
Playbook {playbook} Failure !

From '{hostname}'
By user '{username}'

'{task}' failed on {host}

debug: {result}
"""

PLAYBOOK_STATS_TXT = """\
Playbook {playbook}
Duration: {duration}
Status: {status}

From '{hostname}'
By user '{username}'

Result:
{summary}
"""


def to_millis(dt):
    return int(dt.strftime("%s")) * 1000


class CallbackModule(CallbackBase):
    """Send playbook events to Grafana as dashboard annotations.

    Ansible loads this callback from the installed community.grafana collection.
    See EXAMPLES for the ansible.cfg settings and authentication instructions.
    """

    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "aggregate"
    CALLBACK_NAME = "community.grafana.grafana_annotations"
    CALLBACK_NEEDS_ENABLED = True

    def __init__(self, display=None):
        super(CallbackModule, self).__init__(display=display)

        self.headers = {"Content-Type": "application/json"}
        self.force_basic_auth = False
        self.hostname = socket.gethostname()
        self.username = getpass.getuser()
        self.start_time = datetime.now()

    def set_options(self, task_keys=None, var_options=None, direct=None):
        super(CallbackModule, self).set_options(
            task_keys=task_keys, var_options=var_options, direct=direct
        )

        self.task_failure_annotations = self.get_option("task_failure_annotations")
        self.preview = context.CLIARGS.get("check", False)
        if self.preview and not self.get_option("annotate_check_mode"):
            self.disabled = True

        self.grafana_api_key = self.get_option("grafana_api_key")
        self.grafana_url = self.get_option("grafana_url")
        self.validate_grafana_certs = self.get_option("validate_certs")
        self.http_agent = self.get_option("http_agent")
        self.grafana_user = self.get_option("grafana_user")
        self.grafana_password = self.get_option("grafana_password")
        self.dashboard_id = self.get_option("grafana_dashboard_id")
        self.panel_ids = self.get_option("grafana_panel_ids")

        if self.grafana_api_key:
            self.headers["Authorization"] = "Bearer %s" % self.grafana_api_key
        else:
            self.force_basic_auth = True

        if self.grafana_url is None:
            self.disabled = True
            self._display.warning(
                "Grafana URL was not provided. The "
                "Grafana URL can be provided using "
                "the `GRAFANA_URL` environment variable."
            )
        self._display.debug("Grafana URL: %s" % self.grafana_url)

    def v2_playbook_on_start(self, playbook):
        self.playbook = playbook._file_name
        text = PLAYBOOK_START_TXT.format(
            playbook=self.playbook, hostname=self.hostname, username=self.username
        )
        data = {
            "time": to_millis(self.start_time),
            "text": text,
            "tags": ["ansible", "ansible_event_start", self.playbook, self.hostname],
        }
        self._send_annotations(data)

    def v2_playbook_on_stats(self, stats):
        end_time = datetime.now()
        duration = end_time - self.start_time
        summarize_stat = {host: stats.summarize(host) for host in stats.processed}
        status = "OK"
        for key, label in (
            ("failures", "FAILED"),
            ("unreachable", "UNREACHABLE"),
            ("rescued", "RESCUED"),
        ):
            if any(summary.get(key, 0) for summary in summarize_stat.values()):
                status = label
                break

        text = PLAYBOOK_STATS_TXT.format(
            playbook=self.playbook,
            hostname=self.hostname,
            duration=duration.total_seconds(),
            status=status,
            username=self.username,
            summary=json.dumps(summarize_stat),
        )

        data = {
            "time": to_millis(self.start_time),
            "timeEnd": to_millis(end_time),
            "isRegion": True,
            "text": text,
            "tags": [
                "ansible",
                "ansible_report",
                self.playbook,
                self.hostname,
                "ansible_status_" + status.lower(),
            ],
        }
        self._send_annotations(data)

    def v2_runner_on_failed(self, result, ignore_errors=False, **kwargs):
        if ignore_errors or not self.task_failure_annotations:
            return
        hidden = getattr(result._task, "no_log", False) or result._result.get(
            "_ansible_no_log", False
        )
        text = PLAYBOOK_ERROR_TXT.format(
            playbook=self.playbook,
            hostname=self.hostname,
            username=self.username,
            task="[no_log]" if hidden else result._task,
            host=result._host.name,
            result="[no_log]" if hidden else self._dump_results(result._result),
        )
        data = {
            "time": to_millis(datetime.now()),
            "text": text,
            "tags": ["ansible", "ansible_event_failure", self.playbook, self.hostname],
        }
        self._send_annotations(data)

    def _send_annotations(self, data):
        if self.preview:
            data["tags"].append("preview")
        if self.dashboard_id:
            data["dashboardId"] = int(self.dashboard_id)
        if self.panel_ids:
            for panel_id in self.panel_ids:
                data["panelId"] = int(panel_id)
                self._send_annotation(data)
        else:
            self._send_annotation(data)

    def _send_annotation(self, annotation):
        try:
            open_url(
                self.grafana_url,
                data=json.dumps(annotation),
                headers=self.headers,
                method="POST",
                validate_certs=self.validate_grafana_certs,
                url_username=self.grafana_user,
                url_password=self.grafana_password,
                http_agent=self.http_agent,
                force_basic_auth=self.force_basic_auth,
            )
        except Exception as e:
            self._display.error("Could not submit message to Grafana: %s" % to_text(e))
