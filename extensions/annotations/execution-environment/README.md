# Build an execution environment for Grafana annotations

An execution environment is the container image that Ansible Automation Platform uses to run a job.
If your image already includes the annotation modules, callback and role, [configure access](../README.md#configure-access).

To build a new image, use Ansible Builder 3.1 and Podman.
The minimal Red Hat image supplies Ansible Core and Ansible Runner.
The build installs the local collection archive without additional collections or a Grafana SDK.
Use a separate decision environment for Event-Driven Ansible rulebooks.

## Prepare the build

Use a clean checkout that contains the annotation modules, callback and role.
Run these commands from the collection root in one Bash session.
Keep the build directory outside the collection.

```bash
build_dir=$(mktemp -d)
ansible-galaxy collection build --output-path "$build_dir"
cp extensions/annotations/execution-environment/execution-environment.yml "$build_dir/"
cd "$build_dir"
ansible-builder create
```

Check that `context/_build/collection/` contains one archive.
The [build definition](execution-environment.yml) selects Core 2.20 by default.
A digest identifies an exact version of a base image.
The following commands select a base image by digest for each Core version.
Core 2.18 uses the repository without a platform version.

```bash
base_216=registry.redhat.io/ansible-automation-platform-27/ee-minimal-rhel9@sha256:5812a9ac3e065909a72d93ea525f7438bd86bad8f87e7d4c647dd2f99b87e330
base_218=registry.redhat.io/ansible-automation-platform/ee-minimal-rhel9@sha256:1fe4b1d8b8f3d18a1c0068b4b7822c57df1cf0c3315bdcd9246c410cddf85e34
base_220=registry.redhat.io/ansible-automation-platform-27/ee-minimal-rhel9@sha256:c4b5af7c389935c2c311bc5232f85d59386b1e922baca51ba17210a8b23c5762

podman login registry.redhat.io
podman build --build-arg EE_BASE_IMAGE="$base_216" -t localhost/grafana-annotations:2.16 context
podman build --build-arg EE_BASE_IMAGE="$base_218" -t localhost/grafana-annotations:2.18 context
podman build --build-arg EE_BASE_IMAGE="$base_220" -t localhost/grafana-annotations:2.20 context
```

## Verify each image

```bash
for core in 2.16 2.18 2.20; do
  image="localhost/grafana-annotations:$core"
  podman run --rm "$image" ansible --version
  podman run --rm "$image" ansible-galaxy collection list community.grafana
  podman run --rm "$image" ansible-doc -t callback community.grafana.grafana_annotations
  podman run --rm "$image" ansible-doc community.grafana.grafana_annotation
  podman run --rm "$image" ansible-doc community.grafana.grafana_annotation_info
done
```

Compare the reported Core version with the image tag.
Compare the collection version with the local archive.
Check [platform compatibility](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.7/administer-define__create__and_build_execution_environments) before deployment.
A catalog digest identifies an image. It does not verify compatibility with your controller.

Publish the selected image to a registry that your controller can access.
Register the image under **Automation Execution > Infrastructure > Execution Environments**.
Select it in the job template.
Run the [deployment example](../README.md#run-the-deployment-example) with a test credential before production use.
