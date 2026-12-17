# Method construct and score-direction review

The latest Accepted Production Queue contains 54 distinct method IDs. The 2016-12-13 method ledger has 56 IDs including six SHCE parameter variants; the V4 accepted set and the ledger are reconciled by ID in `V4_METHOD_BINDING_AUDIT.csv`.

V4 uses the frozen R12 output-column/direction map, plus one explicit `constraint_directed_symmetrized` contract binding to raw Burt constraint. A method is not direction-aligned from its name alone. Empirical rank association is never treated as mathematical equivalence. Definitional equivalence is marked only when it is explicitly documented in the prior comparison source.

27 method IDs are excluded from directional node ranking because their native output is dyadic/edge-level or the frozen direction/column mapping is unresolved. These are listed individually in the binding audit and remain `NEEDS_RESEARCH_REVIEW`; V4 does not infer a preferred direction.

Methods with unresolved construct interpretation are not declared invalid. They remain outside the directional agreement estimand until their output and ranking direction are supported by a source-level method decision.

Source records: `METHOD_AUDIT_LEDGER_20261213.csv`, the 88-method registry, and `METHOD_OUTPUT_COLUMN_MAPPING_V2.csv`; V4 carries their exact hashes in the contract and source manifest.
