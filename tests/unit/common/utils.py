# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see LICENSE or https://www.gnu.org/licenses/gpl-3.0.txt)
"""Generic helpers for unit testing Ansible modules.

Adapted from vmware.vmware (tests/unit/common/utils.py).
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import contextlib
from unittest import mock

import pytest

from ansible.module_utils import basic
from ansible.module_utils.testing import patch_module_args  # ansible-core >= 2.19


class AnsibleExitJson(BaseException):
    """Raised in place of AnsibleModule.exit_json; args[0] is the result dict.

    Like the SystemExit the real exit_json raises, this is not an Exception, so
    a module's ``except Exception`` cannot catch it.
    """


class AnsibleFailJson(BaseException):
    """Raised in place of AnsibleModule.fail_json; args[0] is the result dict.

    Like the SystemExit the real fail_json raises, this is not an Exception, so
    a module's ``except Exception`` cannot catch it.
    """


def exit_json(*args, **kwargs):
    if "changed" not in kwargs:
        kwargs["changed"] = False
    raise AnsibleExitJson(kwargs)


def fail_json(*args, **kwargs):
    # The real fail_json also takes msg as a positional argument. When this
    # replaces the method, args[0] is the AnsibleModule.
    if args and isinstance(args[-1], str):
        kwargs["msg"] = args[-1]
    kwargs["failed"] = True
    raise AnsibleFailJson(kwargs)


@contextlib.contextmanager
def set_module_args(args=None):
    """Make AnsibleModule read ``args`` as its module arguments.

    The caller's dict is copied, never modified.
    """
    args = dict(args or {})
    args.setdefault("_ansible_remote_tmp", "/tmp")
    args.setdefault("_ansible_keep_remote_files", False)
    with patch_module_args(args):
        yield


def run_module(module_entry, module_args=None, expect_success=True):
    """Run a module entry point (usually ``main``) and return its result dict.

    Expects exit_json when ``expect_success`` is true, otherwise fail_json.
    The test fails if the module ends the other way.
    """
    raises = AnsibleExitJson if expect_success else AnsibleFailJson
    with pytest.raises(raises) as exc, set_module_args(module_args):
        module_entry()
    return exc.value.args[0]


class ModuleTestCase:
    """Base class for module tests.

    Replaces AnsibleModule.exit_json/fail_json with functions that raise
    AnsibleExitJson/AnsibleFailJson, so tests can catch the module's result.
    """

    def setup_method(self):
        self.mock_module = mock.patch.multiple(
            basic.AnsibleModule, exit_json=exit_json, fail_json=fail_json
        )
        self.mock_module.start()

    def teardown_method(self):
        self.mock_module.stop()
