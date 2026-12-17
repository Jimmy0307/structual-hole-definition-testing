# Formula source audit addendum — 2026-12-04

This additive audit records a primary-source page check and source-boundary clarifications. It does not edit the earlier literature registry, replace local PDFs, or change any frozen result.

## Johnson–Sasson (2026): official publisher source

- Article: John Chandler Johnson and Amir Sasson, “Reassessing Constraint’s Meaning: A Framework for Reinterpreting Structural Holes’ Findings,” *Strategy Science*, published online 10 March 2026.
- DOI: [10.1287/stsc.2024.0297](https://doi.org/10.1287/stsc.2024.0297).
- Primary publisher page and open-access PDF: [INFORMS article](https://pubsonline.informs.org/doi/10.1287/stsc.2024.0297), [official PDF](https://pubsonline.informs.org/doi/pdf/10.1287/stsc.2024.0297).
- The official online PDF is 20 pages. The source equation locators are printed article pages: Eq. (1) constraint and Eq. (2) proportional tie share, p. 4; Eq. (4) seven-term decomposition, p. 5; Table 2 term interpretation, p. 6; binary/unweighted simplification Eq. (5), p. 7. The variance/covariance analysis is discussed later in the article, including the printed pp. 8–9 and p. 16 passages recorded in the existing formula registry.
- Primary-source text confirms that `O_j` is a contact organization/concentration factor, not “openness”; it describes organization around alter `j`. The ordinary application sets `O_j=1` where appropriate. Its tie share sums the ego's directed in- and out-activity and uses the source's whole-network denominator.
- The article labels terms 1–3 as the first (size/dyadic) component and terms 4–7 as structural terms in the authors' decomposition. The article does not make the seven-term algebra a causal partition. Its cross-node variance discussion requires evaluating term covariance, not merely observing that the terms add back to constraint.
- A local PDF with SHA256 `79d42a97e7797bd85564aebbae61c2b69777c115bbf5d0b96ea25db68186d0ee` remains in the literature corpus with an xref-coverage preflight warning. A direct local archive attempt against the official publisher was blocked by its delivery layer; no new publisher PDF was saved locally. The official publisher PDF was inspected online for the page/equation anchors above. Thus, online primary-source page verification is available, while a clean local archive hash for that official file is not.

## Burt (1992): source coverage boundary

Burt's book has no verified DOI in the present source record. A Duke-hosted excerpt, [Burt chapter PDF](https://people.duke.edu/~jmoody77/s884/Reading/Burt2.pdf), includes effective-size material at printed pp. 54–55 and the organization/constraint discussion around pp. 62–64. The local 34-page file is a separately identified chapter/scan, not the complete 1992 book. The contract cites the original book's page anchors, but does not claim full-book acquisition or full-text review.

## Other primary sources checked in the current registry

| Method | Source anchor | DOI / source status |
|---|---|---|
| Burchard–Cornwell native two-mode redundancy and effective size | 2018, Eqs. (6)–(7), printed pp. 14–15; weighted Eqs. (9)–(10), pp. 17–18 | DOI `10.1016/j.socnet.2018.04.001`; local original-PDF hash recorded in the formula registry. |
| Yu et al. ISH | 2017, definitions and Eqs. (2)–(3), printed p. 320 | DOI `10.1016/j.physa.2017.05.028`; local source was targeted-formula checked. |
| Burt RSH | 2015, “Reinforcement” definitions, printed pp. 153–154 | DOI `10.1016/j.socnet.2015.04.008`; local source was targeted-formula checked. |
| Borgatti–Everett P/Q/PQ | 2026, section 5, printed pp. 13–14; bypass alternatives are in the separately cited appendix sections | DOI `10.1287/stsc.2026.0799`; official publisher page gives publication date and author order; local source registry contains formula transcription. |
| Opsahl native two-mode closure | Closed 4-paths over eligible 4-paths; an eligible path is closed by membership in at least one six-cycle with five nodes | DOI `10.1016/j.socnet.2011.07.001`; author explanation at [toreopsahl.com](https://toreopsahl.com/tnet/two-mode-networks/clustering/). |

## Formula-source status versus implementation status

Source transcription, implementation parity, real-data coverage, and release provenance are separate gates. The formula registry remains the detailed evidence table; it records targeted reading, formulas still pending, and items not fully reviewed. Existing independent fixtures do not constitute an independent second reviewer. The full Burt book, several non-core methods, weighted Burchard–Cornwell variants, and CPC seven-term implementation remain explicit limitations.
