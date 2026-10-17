# Pilot gates

The local implementations and guided setup are described in [IMPLEMENTATION_QUEUE.md](IMPLEMENTATION_QUEUE.md). The remaining release gates require a real configured machine:

1. Review/merge the feature stack in order and rerun combined CI; no automatic stage merge or release promotion.
2. Extract the source ZIP on Windows, run Setup.cmd, sign in locally, verify persistent data and stop/start/upgrade recovery.
3. Authenticate Claude Code with Vertex ADC, verify project/model/IAM and test one explicit interpretation call.
4. Authorize one real read-only MCP tool, map its schema, verify two successive batches and source provenance in the inbox. Add remaining services individually.
5. Test foreground audio, consent expiration, Ctrl+C stream release, local spoken output and optional wake filtering. Test the existing alert companion separately.
6. Run a workweek pilot. Automatic reply/progress interpretation and unattended recording are not available.
