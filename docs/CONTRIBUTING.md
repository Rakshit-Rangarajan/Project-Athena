# Branch workflow

Repository name: Project-Athena.

- `master`: completed releases. The first commit bootstraps the README; features enter through reviewed PRs.
- `stage`: integration and validation branch, initially matching master.
- `Feature/<feature-name>`: every subsequent feature branches from the latest master after stage has been promoted; no branching new features from stage; no direct development commits to master or stage.
- Open a feature pull request against stage for integration checks.
- Once the feature is complete and stage passes validation, open a release pull request from stage to master. Merge only completed work with passing checks.
- CI pipeline work currently lives on `Feature/ci-pipeline`. Its 13 regression tests, Python 3.11–3.13 checks and Podman checks passed before integration.

Once repository access is available, configure master and stage protections to require pull requests and passing checks. Do not claim protection is active before the GitHub settings have been applied. No automatic merge or local deployment is enabled by this starter.


## Bug traceability

Create a GitHub bug issue with reproduction, expected/actual behavior and validation before committing a fix. Reference each issue in the fix commit and PR. Include regression tests. Close issues only after the fix is validated and merged to stage; stage merges do not auto-close issues when master remains the default branch.

## Feature-only documentation

Each Feature branch owns `.feature-docs/FEATURE.md`: scope, every feature, behavior, files, configuration, tests, limitations, linked issues and PRs. This document must never be present in the final stage/master trees.

Before merging, save the document's exact content, remove it in a feature-branch commit, verify the PR file list and passing checks, then merge. Restore the document on the retained feature branch immediately after merge. Do not delete the feature branch. This preserves the document there without placing it in the final integration/release tree. Git history may still contain earlier documentation commits; this is a branch-content requirement, not a confidentiality boundary. Never rely on .gitignore or export-ignore to exclude tracked files from merges.

## Required feature tests

Every new feature implementation must include relevant unit tests in the same pull request. Keep isolated unit tests distinguishable from database, HTTP and other integration tests. Assert expected behavior, edge cases and failure paths; do not add tests solely to inflate coverage. Add regression tests for bug fixes. Required CI and the current 100% source-line coverage gate for app/main.py and companion/windows_alerts.py must pass before merging. Extend the coverage gate to newly introduced application modules as part of the feature. Line coverage is not branch coverage or a substitute for behavior assertions.


## Current naming and incremental development

New branches use `feature/<name>` per the user’s updated naming preference. Legacy `Feature/` branches are retained. The requested release-branch name is `main`; the repository still reports `master` until the GitHub rename is performed. Do not silently promote or rename it. While release promotion is pending, update a feature branch with the validated stage prerequisite so its PR compares against the actual integration baseline and does not replace already integrated code. Keep the change in a reviewable draft; ask before merging a previously conflicting draft.
