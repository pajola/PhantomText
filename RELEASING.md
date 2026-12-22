# Releasing

How a version reaches PyPI ([ADR-018](docs/decisions/ADR-018-release-policy.md)).

## One-time setup (maintainer)

1. **PyPI trusted publisher.** On pypi.org → *phantomtext* → *Publishing* → add a GitHub publisher:
   owner `pajola`, repository `PhantomText`, workflow `ci.yml`, environment `pypi`.
2. **GitHub environment.** Repository *Settings* → *Environments* → new environment `pypi` → *Required
   reviewers*: yourself. Every publish then waits for your click.
3. **Docs site.** *Settings* → *Pages* → *Source*: **GitHub Actions**. The `docs-deploy` job then
   publishes `mkdocs build` to <https://pajola.github.io/PhantomText/> on every push to `main`.

## Each release

1. On a branch: set `version` in `pyproject.toml` (e.g. `1.0.0rc1`), move `CHANGELOG.md`'s *Unreleased*
   section under that version with the current `python -m phantomtext.eval` numbers, merge the PR.
   If the eval baselines changed, regenerate `docs/detection-matrix.md`
   (`python docs/tools/detection_matrix.py`; a test fails until you do).
2. Tag `main` and push the tag:

   ```bash
   git tag v1.0.0rc1 && git push origin v1.0.0rc1
   ```

3. CI runs every check, builds the 7 wheels and the sdist, checks the tag matches the version, then
   waits on the `pypi` environment. Approve it in the run's page; it publishes.
4. Pre-releases (`rcN`) first; the final version when a release candidate has had two weeks without a
   blocking issue.

A tag that doesn't match `pyproject.toml`'s version fails before anything is published.
