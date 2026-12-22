# -*- coding: utf-8 -*-
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
#
# Copyright: (c) 2026, Ansible Community
#

from __future__ import absolute_import, division, print_function

__metaclass__ = type


class ModuleDocFragment(object):
    # Options for modules that manage or query a resource that belongs in a
    # Grafana folder. Kept in step with FolderResource.argument_spec() in
    # plugins/module_utils/_arg_spec_fragments.py.
    DOCUMENTATION = r"""
options:
    folder:
        description:
            - The uid or the title of an existing folder.
            - A uid is tried first. A title is looked up among the folders directly
              under O(parent_folder), or among the top level folders.
            - V(General), in any case, means the root folder, unless O(parent_folder)
              is set. Use the uid of a top level folder that has this title.
            - When creating objects, if this is not set, they are created in the
              root folder.
            - This option is primarily used to filter the search scope for one
              or more Grafana resources.
        type: str
    parent_folder:
        description:
            - The uid of the parent of O(folder), when O(folder) is a subfolder
              given by its title.
            - Requires O(folder).
            - Used to help resolve folders with the same name, but in different
              subfolders.
            - Grafana versions before 11 may ignore this option when looking up
              O(folder) by its title, which can have unexpected results, such as
              using a top level folder with the same title.
        type: str
"""
