# Feature/ci-pipeline

## Scope and features
- GitHub Actions on pushes, pull requests and manual dispatch.
- Python 3.11, 3.12 and 3.13 matrix; fail-fast disabled to observe all supported versions.
- 13 unit/HTTP regression cases cover persistence, explicit completion, aliases, identity changes, input checks, content escaping, resource cleanup and rollback.
- Podman image build and test execution inside the image.
- Read-only workflow token permissions; no deployment or uploading user task data.
- Stage/master and PR-to-stage/master policy check prohibits .feature-docs in the resulting tracked tree.
- Documented Feature/<feature-name> branch naming, stage integration and release PRs to master.
- Bug issues created before fix commits, issue-linked regression tests and validation before closure.

## Files
.github/workflows/ci.yml; docs/CONTRIBUTING.md; README.md. Depends on tracker PR #1. PR #2 retargets stage after tracker integration.

## Review changes
Includes reviewed fixes for issues #3–#6 via ancestry from Feature/commitment-tracker. No CI deployment target configured. Branch protections are not configured by this workflow.

## Validation and limitations
Python tests and Podman checks are required before merge. Hosted checks validate Linux containers; Windows/macOS launchers and PC audio are not validated. Action versions and base image may change and should be pinned for release hardening.

## Branch-only record
Retain this document only on the feature branch. Remove before later integration merges and restore after merging. It must never be present in final stage/master trees.

Subsequent Feature branches must start from master after stage release promotion.
