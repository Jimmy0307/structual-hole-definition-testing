# V4.1 Remaining Limitations

- P4 remains BENCHMARK_PARTIAL_WITH_BLOCKERS: 7,781 effective Blocked; READY 0. No P4 cells were run.
- The R1 BrokenPipe receipts omitted child exit codes and worker tracebacks, so their historical root cause cannot be uniquely reconstructed. R2 recovered each once with exit code 0.
- The R1 checkpoint PermissionError's historical lock owner is unknown. R2 reproduced the Windows file-handle lock failure mode and validated bounded recovery.
- Pipeline audit retains PARTIAL method-direction coverage for unresolved or non-node source cells; these are excluded from the 108 defined analysis units.
- Clustering, community, and local-density statistics remain NEEDS_RESEARCH_REVIEW without a validated frozen definition.
- Blocked cells have no node scores; outcome-level selection bias and missing-at-random cannot be identified.
- Rolling and pooled windows overlap. Their summaries are sensitivity descriptions, not independent observations.
- Agreement and reversal findings are exploratory; correlation does not imply causation or mathematical equivalence.
- Raw RSH and normalized RSH are distinct result variants and remain separate.
