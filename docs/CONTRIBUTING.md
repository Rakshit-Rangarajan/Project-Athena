# Branch workflow

Repository name: Project-Athena.

- `master`: completed releases. The initial tracker foundation is its first commit.
- `stage`: integration and validation branch, initially matching master.
- `Feature/<feature-name>`: every subsequent change starts on a feature branch; no direct development commits to master or stage.
- Open a feature pull request against stage for integration checks.
- Once the feature is complete and stage passes validation, open a release pull request from stage to master. Merge only completed work with passing checks.
- CI pipeline work currently lives on `Feature/ci-pipeline`. It has passed local Python checks; GitHub and Podman checks still need execution.

Once repository access is available, configure master and stage protections to require pull requests and passing checks. Do not claim protection is active before the GitHub settings have been applied. No automatic merge or local deployment is enabled by this starter.
