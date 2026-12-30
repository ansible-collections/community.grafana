# Migrating from the grafana_dashboard lookup to grafana_dashboard_info

The `community.grafana.grafana_dashboard` lookup plugin is deprecated and will
be removed in community.grafana 4.0.0. Use the
`community.grafana.grafana_dashboard_info` module instead, which is available
from community.grafana 3.1.0.

The module covers what the lookup does, and more: it gets every page of the
search results (the lookup only gets the first), selects the organization by id
or name, filters by folder and tags, and can gather the dashboard JSON. This
guide explains the differences you need to know about when you switch.

## Quick example

Before:

```yaml
- name: Get the dashboards of project foo
  ansible.builtin.set_fact:
    foo_dashboards: >-
      {{ lookup('community.grafana.grafana_dashboard',
                'grafana_url=https://grafana.company.com grafana_user=admin grafana_password=' ~ grafana_password ~ ' search=foo') }}
```

After:

```yaml
- name: Get the dashboards
  community.grafana.grafana_dashboard_info:
    grafana_url: https://grafana.company.com
    grafana_user: admin
    grafana_password: "{{ grafana_password }}"
  delegate_to: localhost
  run_once: true
  register: result

- name: Keep the dashboards of project foo
  ansible.builtin.set_fact:
    foo_dashboards: "{{ result.dashboards.values() | selectattr('title', 'search', '(?i)foo') | list }}"
```

The rest of this guide explains each change.

## Run it as a task

A lookup runs on the controller while a template is rendered, so it can be used
directly in a variable. A module runs as a task, and its result has to be
registered.

The lookup always talked to Grafana from the controller. To keep that, run the
module with `delegate_to: localhost`, or in a play with `hosts: localhost`. Add
`run_once: true` if the play targets several hosts, so Grafana is only queried
once.

To avoid repeating the connection options in every task, set them once for the
`community.grafana.grafana` module group:

```yaml
- hosts: localhost
  module_defaults:
    group/community.grafana.grafana:
      grafana_url: https://grafana.company.com
      grafana_user: admin
      grafana_password: "{{ grafana_password }}"
  tasks:
    - name: Get the dashboards
      community.grafana.grafana_dashboard_info:
      register: result
```

The remaining examples leave out the connection options, as if they were set
this way.

## Options

The lookup takes its options as `key=value` pairs in one string. The module
takes them as regular task options.

| Lookup option | Module option | Notes |
|---|---|---|
| `grafana_url` | `grafana_url` (or `url`) | Required by the module. The lookup defaulted to `http://127.0.0.1:3000`. |
| `grafana_user` | `grafana_user` (or `url_username`) | |
| `grafana_password` | `grafana_password` (or `url_password`) | |
| `grafana_api_key` | `grafana_api_key` | |
| `grafana_org_id` | `org_id` | Or `org_name`, to select the organization by name. |
| `search` | `title`, or filter the result | See [Searching by title](#searching-by-title). |
| `validate_certs` | `validate_certs` | |
| `ca_path` | none | See [Custom CA certificates](#custom-ca-certificates). |

The module also has `folder`, `parent_folder`, `tags`, `uid` and `gather_model`,
which the lookup does not.

### Environment variables

The lookup read its options from the `GRAFANA_URL`, `GRAFANA_API_KEY`,
`GRAFANA_USER`, `GRAFANA_PASSWORD`, `GRAFANA_ORG_ID` and
`GRAFANA_DASHBOARD_SEARCH` environment variables. The module does not. Read
them with the `env` lookup instead:

```yaml
- name: Get the dashboards
  community.grafana.grafana_dashboard_info:
    grafana_url: "{{ lookup('ansible.builtin.env', 'GRAFANA_URL', default='http://127.0.0.1:3000') }}"
    grafana_api_key: "{{ lookup('ansible.builtin.env', 'GRAFANA_API_KEY') }}"
  delegate_to: localhost
  register: result
```

The `env` lookup returns an empty string for a variable that is not set. For
`grafana_api_key` that is harmless: the module falls back to `grafana_user`
and `grafana_password`, like the lookup did. An empty `grafana_url` is not: it
passes the module's validation and only fails when Grafana is contacted, with
a confusing error. The `default` keyword of the `env` lookup keeps the
`http://127.0.0.1:3000` fallback the lookup had.

## The result

The lookup returned a list. The module returns `dashboards`, a dictionary keyed
by the uid of each dashboard. To get a list like the lookup returned:

```yaml
"{{ result.dashboards.values() | list }}"
```

To get just the uids:

```yaml
"{{ result.dashboards.keys() | list }}"
```

### Fields

The lookup returned each result exactly as Grafana's search returns it. The
module returns the same fields for every dashboard, whichever way it was found.

| Lookup field | Module field | Notes |
|---|---|---|
| `uid` | `uid` | |
| `id` | `id` | |
| `title` | `title` | |
| `url` | `url` | |
| `tags` | `tags` | |
| `folderUid` | `folderUid` | `null` for a dashboard in the root folder. The lookup left the field out. |
| `folderTitle` | `folderTitle` | `General` for a dashboard in the root folder. The lookup left the field out. |
| `folderId`, `folderUrl` | none | |
| `type` | none | The module only returns dashboards, see [Folders](#folders). |
| `isStarred`, `sortMeta` | none | |
| `uri`, `slug` | none | Deprecated by Grafana. The slug is the last part of `url`. |
| none | `version`, `provisioned`, `model` | `null` unless `gather_model: true` or `uid` is set. |

### Folders

Grafana's search returns folders as well as dashboards, so the lookup returned
any folder that matched `search`, with `type: dash-folder`. The module only
returns dashboards (`type: dash-db`).

If you filtered the lookup's result with `selectattr('type', 'equalto',
'dash-db')`, drop that filter. If you used the lookup to find folders, use
`community.grafana.grafana_folder` for now; a `grafana_folder_info` module is
planned.

## Searching by title

The lookup's `search` option matched any dashboard whose title contained the
text, ignoring case. The module's `title` option only matches the whole title,
with the same case.

To find one dashboard by its exact title, use `title`:

```yaml
- name: Get the Node Exporter dashboard
  community.grafana.grafana_dashboard_info:
    title: Node Exporter
  register: result
```

To keep the behavior of `search`, gather the dashboards and filter them with
the `search` test. `(?i)` makes the match ignore case:

```yaml
- name: Keep the dashboards with foo in their title
  ansible.builtin.set_fact:
    foo_dashboards: "{{ result.dashboards.values() | selectattr('title', 'search', '(?i)foo') | list }}"
```

The `search` test takes a regular expression. If the text has characters such
as `.`, `(` or `[`, escape it with `regex_escape`:

```yaml
"{{ result.dashboards.values() | selectattr('title', 'search', '(?i)' ~ (text | regex_escape)) | list }}"
```

If you used `search` to find the dashboards of a project or team, consider
filtering on `folder` or `tags` instead. These are applied by Grafana, so the
module does not have to fetch every dashboard first:

```yaml
- name: Get the dashboards in the foo folder that are tagged production
  community.grafana.grafana_dashboard_info:
    folder: foo
    tags: [production]
  register: result
```

## Custom CA certificates

The lookup's `ca_path` option has no equivalent in the module. Either add the
CA certificate to the trust store of the system that runs the task, or point
the `SSL_CERT_FILE` environment variable of the task at the CA bundle:

```yaml
- name: Get the dashboards
  community.grafana.grafana_dashboard_info:
    grafana_url: https://grafana.company.com
    grafana_api_key: "{{ grafana_api_key }}"
  environment:
    SSL_CERT_FILE: /path/to/chain.crt
  delegate_to: localhost
  register: result
```

## Getting the dashboard JSON

The lookup could only return what Grafana's search returns. With
`gather_model: true`, the module also looks up each dashboard and adds its
dashboard JSON as `model`, with its `version` and whether it is `provisioned`.
This makes one extra API call per dashboard.

Ansible hides any text in a module result that matches a secret option, such as
`grafana_password`, so `model` can contain placeholders instead of the real
text. To back up dashboards, use `community.grafana.grafana_dashboard` with
`state: export`, which writes them to files unmodified.
