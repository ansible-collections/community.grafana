# Local development

## Running Grafana locally

The integration tests start their own Grafana (see `make integration`), so you
don't need one to run them. A local Grafana is useful when you want to try a
module or playbook by hand, or look at the Grafana API while writing a test.

You need docker or podman. The commands below use `docker`; for podman, use
`podman` instead with the same arguments.

Start Grafana, using one of the versions the CI tests against (see
`.github/versions/grafana.json`):

```console
docker run -d --name grafana-dev -p 3001:3000 docker.io/grafana/grafana:latest
```

This uses port 3001 on your machine because `make integration` needs port 3000
for its own Grafana. It also uses a different container name from the tests
(`community-grafana-test`), which `make integration` removes and recreates on
every run.

Wait until Grafana answers:

```console
curl http://localhost:3001/api/health
```

Then open http://localhost:3001/ and log in as `admin` with the password
`admin`. Grafana asks you to change the password on the first web login; you
can skip that.

To use it from a playbook, point the modules at it:

```yaml
- name: Create a folder
  community.grafana.grafana_folder:
    grafana_url: http://localhost:3001
    grafana_user: admin
    grafana_password: admin
    title: my_folder
    state: present
```

Grafana keeps its data inside the container. To start over with an empty
Grafana, remove the container and run it again:

```console
docker rm -f grafana-dev
```

## Running molecule

`make molecule` runs the scenario in `extensions/molecule/default`. It converges
against Grafana at http://localhost:3000, so start one on port 3000 first:

```console
docker run -d --name grafana-molecule -p 3000:3000 docker.io/grafana/grafana:latest
```

Stop any Grafana that `make integration` left running first
(`docker rm -f community-grafana-test`), because that one also uses port 3000.
