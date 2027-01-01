# Release sony-camera-ptp

## Initial PyPI setup

1. Create the `pypi` Environment in the GitHub repository settings.
2. Configure a PyPI Trusted Publisher with:
   - Owner: `mizumasa`
   - Repository: `sony-camera-ptp`
   - Workflow: `publish.yml`
   - Environment: `pypi`
3. Change the version in `pyproject.toml` to a version that does not already
   exist on PyPI.

## Release

Before a release, run the isolated install and camera connection smoke test:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File .\scripts\pre_release_smoke_test.ps1
```

The script uses only this repository folder as the install source. It builds a
temporary wheel environment, enumerates the first connected camera, opens a PTP
session, and closes it. It does not capture an image or change camera settings.

```powershell
git add .
git commit -m "Release 0.1.0"
git tag v0.1.0
git push origin main
git push origin v0.1.0
```

When publishing from the parent `CP_07_PyCrSDK` repository, the manual export
script can push the package root and the release tag in one command:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\publish-sony-camera-ptp.ps1 -Push -Tag v0.1.0
```

Normal pushes to `main` build and test wheels. Only a `v*` tag starts the PyPI
publish workflow. PyPI releases are immutable, so a new version is required
for every publication.
