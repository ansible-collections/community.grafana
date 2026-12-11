from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest
import yaml

from ansible_collections.community.grafana.plugins.doc_fragments import (
    api_key,
    basic_auth,
)


@pytest.mark.parametrize(
    "fragment, options",
    [
        pytest.param(api_key, ["grafana_api_key"], id="api_key"),
        pytest.param(basic_auth, ["url_username", "url_password"], id="basic_auth"),
    ],
)
def test_doc_fragment(fragment, options):
    doc = yaml.safe_load(fragment.ModuleDocFragment.DOCUMENTATION)

    for option in options:
        assert option in doc["options"]
        assert doc["options"][option]["description"]
