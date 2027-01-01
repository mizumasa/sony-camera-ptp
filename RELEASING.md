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

```powershell
git add .
git commit -m "Release 0.1.0"
git tag v0.1.0
git push origin main
git push origin v0.1.0
```

Normal pushes to `main` build and test wheels. Only a `v*` tag starts the PyPI
publish workflow. PyPI releases are immutable, so a new version is required
for every publication.
