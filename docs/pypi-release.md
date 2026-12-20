# Publish the PhysBooth wheel

The manual workflow in `.github/workflows/publish-pypi.yml` builds the SDK and Blender backend together. Only the wheel goes to PyPI. The SDK kit, lifting extension, assets, and scene metadata archives stay separate. Publishing exposes the packaged Python source even if GitHub and the scene dataset stay private.

## One-time setup

1. Put the reviewed workflow on the default branch of `songrise/PhysBooth`. Configure the GitHub environment `pypi` for deployments from `main` only. Enable a reviewer if the repository plan supports one.
2. For the first release, sign in as the intended PyPI owner and [register a pending publisher](https://pypi.org/manage/account/publishing/). Enter these exact values.

| PyPI field | Value |
| --- | --- |
| Project | `physbooth` |
| Owner | `songrise` |
| Repository | `PhysBooth` |
| Workflow filename | `publish-pypi.yml` |
| Environment | `pypi` |

A pending publisher does not reserve the name. If the project already exists under your account, configure the publisher in project settings instead. No PyPI password or token belongs in the repository.

## Release

Run **Prepare or publish the PhysBooth wheel** from `main` in GitHub Actions. Enter the exact version from `pyproject.toml` and leave **Publish this wheel to public PyPI** unchecked for a rehearsal. Check the wheel contents, description, dependencies, licenses and import test. Confirm that the selected release commit has not changed before running again with publication enabled. This second run rebuilds the wheel. Only its publish job can request a short-lived PyPI token.

After publication, compare the SHA-256 in the publishing run with the [PyPI file metadata](https://pypi.org/pypi/physbooth/json). Test installing the exact version from PyPI in a fresh environment before switching the dataset card to the PyPI install command.

See [PyPI's setup guide](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/) and [the PyPA publishing action](https://github.com/pypa/gh-action-pypi-publish).
