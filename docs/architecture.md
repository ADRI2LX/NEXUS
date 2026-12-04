# Architecture

## Boundaries
- Network: transport-independent exchange of immutable objects.
- Truth: provenance graph and evidence, not automatic truth guarantees.
- Memory: versioned metadata and explicit conflict review.
- Verify: isolated execution with resource limits.
- Intelligence: optional local or remote models with human approval for consequential actions.

## Prototype limitations
Local stores must be trusted directories. Atomic writes, concurrency, symlink hardening, streaming large files, authentication, quotas and hostile-input testing are required before production use.
