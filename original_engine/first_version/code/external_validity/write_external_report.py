"""Generate human-readable interpretation from completed frozen analysis."""
import json
from pathlib import Path
import pandas as pd
from run_external_validity import OUT, sha, now, save

r=json.loads((OUT/'RUN_RECEIPT.json').read_text(encoding='utf-8'))
m=pd.read_csv(OUT/'MODEL_COMPARISONS.csv')
co=pd.read_csv(OUT/'MODEL_COEFFICIENTS.csv')
c=r['counts']
assert len(m)==13 and m.status.eq('CONVERGED').all()
assert m.covariance_type.eq('HC0').all()
assert sha(OUT/'EXTERNAL_PROTOCOL.md')==r['protocol']['sha256']
comparison_rows=[]
for sample in ['P_PQ_common','constraint_common','P_positive_common']:
    for x in m.loc[m['sample'].eq(sample)].to_dict('records'):
        comparison_rows.append(f"| {sample} | {x['model']} | {int(x['n']):,} | {x['aic']:,.3f} | {x['deviance']:,.3f} | {x['delta_aic_vs_same_sample_baseline']:+.3f} | {x['pearson_chi2_per_df']:.3f} |")
restricted=co.loc[co['sample'].eq('P_positive_common') & co.term.isin(['constraint','log1p_P','Q','log1p_PQ'])]
coef_rows='\n'.join(f"| {x['term']} | {x['coefficient']:+.5f} | {x['robust_HC0_se']:.5f} | [{x['ci95_lower']:+.5f}, {x['ci95_upper']:+.5f}] | {x['p_value']:.3f} |" for x in restricted.to_dict('records'))
source_rows='\n'.join(f"| `{Path(p).name}` | `{v['sha256']}` |" for p,v in r['sources'].items())
text=f'''# Exploratory supplementary external-outcome check: 2016 assignees and 2017 patent output

Analysis completed: {r['completed_utc']} UTC. Report assembled: {now()} UTC; local date 2026-12-03 Asia/Taipei.

## Decision for the parent review

**Counts and all 13 planned model fits are complete. This exercise does not presently support the authors' claim.** It supplies a reproducible next-year output proxy and descriptive incremental-association results. It does not establish external validity, original-paper operationalization fidelity, causal effects, or out-of-time predictive performance. Whole-phase K acceptance is **not** asserted.

Poisson models show substantial to severe overdispersion: Pearson chi-square / residual df ranges from **{m.pearson_chi2_per_df.min():.2f} to {m.pearson_chi2_per_df.max():.2f}**, substantially above the Poisson equidispersion reference of approximately 1. All fits converged with HC0 covariance and no captured fitting warnings; these numerical facts do not resolve model misspecification. HC0 changes coefficient uncertainty estimates; it does not repair a wrong conditional-mean model, provide network/cluster-robust inference, or validate predictions across time cohorts.

Lower AIC values below are **in-sample descriptive fit comparisons on identical rows**, using the fitted Poisson likelihood. They are not a held-out test, a forecast score, or evidence that an asserted brokerage mechanism improves future innovation. AIC retains the Poisson likelihood even when robust covariance is requested; robust standard errors do not make AIC robust to overdispersion. No robust alternative count model or repeated time-cohort evaluation was run here. Further robust specification work and genuine time-cohort validation are needed before any claim-support assessment can be upgraded.

## Protocol and construction

`EXTERNAL_PROTOCOL.md` was frozen at {r['protocol']['frozen_utc']} UTC, before this task read 2017 outcome rows or computed counts. Frozen SHA-256: `{r['protocol']['sha256']}`. That hash remains unchanged.

The source population includes ALL utility grants with withdrawn == 0 in each exact grant year. The complete grant index supplies patent_id/year/type/withdrawal filters. The full raw assignee TSV was streamed in {r['chunk_rows']:,}-row pandas chunks, selecting only patent_id and assignee_id. Each patent-assignee pair is deduplicated globally within its year, including duplicates spanning chunks. No AI flag or AI selection was read into the analysis. The upstream complete metric table contains an AI annotation, but this analysis never loaded or used that column.

The cohort consists of every nonblank assignee_id on at least one eligible 2016 grant. Its outcome is the number of distinct eligible 2017 patent IDs linked to that same assignee_id; absent 2017 assignments become zero. A patent shared by several assignees contributes once to each assignee. Therefore summed assignee output is a count of patent-assignee incidences, not a count of distinct patents. No names were matched or entities imputed. Zero means no recorded eligible 2017 assignment under the current ID, not proof of no real-world inventive activity.

## Counts and source quality

| Check | 2016 | 2017 |
|---|---:|---:|
| Eligible non-withdrawn utility grants | {c['eligible_grants_2016']:,} | {c['eligible_grants_2017']:,} |
| Eligible assignee-table rows before pair deduplication | {c['eligible_membership_rows_2016']:,} | {c['eligible_membership_rows_2017']:,} |
| Duplicate patent-assignee rows removed | {c['duplicate_eligible_membership_rows_2016']:,} | {c['duplicate_eligible_membership_rows_2017']:,} |
| Distinct eligible patent-assignee pairs | {c['distinct_patent_assignee_pairs_2016']:,} | {c['distinct_patent_assignee_pairs_2017']:,} |
| Grants with at least one nonblank assignee | {c['eligible_grants_with_nonblank_assignee_2016']:,} | {c['eligible_grants_with_nonblank_assignee_2017']:,} |
| Grants without a nonblank observed assignee | {c['eligible_grants_without_nonblank_assignee_2016']:,} | {c['eligible_grants_without_nonblank_assignee_2017']:,} |
| Distinct observed assignees in that year | {c['distinct_assignees_2016']:,} | {c['distinct_assignees_2017']:,} |

Scanned **{c['raw_rows_scanned']:,}** raw assignee rows, with no blank patent IDs and no blank assignee IDs among selected 2016/2017 rows. Grants without an observed assignee remain documented but cannot define an assignee affiliation. The 2017 source-year filter includes all {c['eligible_grants_2017']:,} eligible grants; outcome counts are subsequently restricted to the fixed 2016 assignee cohort, rather than filtering the source to an AI subset or to positive outcomes.

All **{c['cohort_assignees']:,}** 2016 assignees remain in `OUTCOMES_2017_BY_2016_ASSIGNEE.csv`: **{c['cohort_zero_output_2017']:,}** ({100*c['cohort_zero_output_2017']/c['cohort_assignees']:.2f}%) have zero recorded 2017 output and **{c['cohort_positive_output_2017']:,}** have positive output. Their summed 2017 output is **{c['cohort_output_patent_assignee_sum_2017']:,}** assignments across **{c['eligible_2017_grants_linked_to_2016_cohort']:,}** distinct grants. All-cohort outcome mean is 6.445 and population variance is 6,862.337. This unconditional variance/mean difference describes outcome heterogeneity; model-conditioned overdispersion is separately diagnosed by Pearson chi-square / df.

The metric join is one-to-one, with **0 missing cohort rows**, **0 metric-only assignees**, and **0 mismatches** between independently counted 2016 affiliations and the existing metric table. Thus the earlier file's “pilot” path does not imply sampled assignee membership here: complete 2016 source memberships were independently reconstructed and match all 43,414 metric nodes. This checks membership/count coverage, not independent correctness of every network formula.

## Predictors, samples and fitting

The baseline uses only 2016 affiliation count, degree and strength plus an intercept. Affiliation count is the number of distinct eligible 2016 patents. Degree is the number of distinct co-assignee neighbors in the 2016 binary projection; strength sums co-assigned-patent edge weights. Baseline predictors enter as log1p counts. Each additional model adds exactly one of constraint, log1p(P), Q, or log1p(PQ). All nonconstant regressors are standardized within their comparison sample; `MODEL_TRANSFORMATIONS.csv` records means and population SDs. No offset, interactions, outcome-driven tuning or joint brokerage-metric model was used.

All-cohort baseline/P/PQ comparisons use **43,414** rows. Constraint is undefined for **37,261 isolates**, so the constraint common sample has **6,153** rows. The common **P>0** sample has **1,284** rows and supports all four separate additions. Q stays missing outside P>0; **42,130** cohort rows have undefined Q. Isolates and other excluded modeling rows remain in the outcome table. An additional standalone full-cohort baseline is retained for coverage auditing; it duplicates the full-cohort comparison baseline, bringing the planned fit receipt to 13 successful fits rather than 13 independent experiments.

Statsmodels {r['versions']['statsmodels']} fitted Poisson GLMs with a log link, HC0 covariance, maxiter 200 and tolerance 1e-8. Every design matrix was full rank. Captured model warnings: 0. Python {r['versions']['python']}, pandas {r['versions']['pandas']}, NumPy {r['versions']['numpy']}, pyarrow {r['versions']['pyarrow']}. Run elapsed time: {r['elapsed_seconds']:.2f} seconds. There is no randomized fitting step.

## Descriptive model comparisons

Delta AIC is model minus the same-sample baseline; negative values indicate lower fitted Poisson AIC. Never compare absolute AIC across these different row samples. Full unrounded results, likelihoods, residual df, Pearson statistics and deviance reductions are in `MODEL_COMPARISONS.csv`.

| Same-row sample | Model | n | AIC | Deviance | Delta AIC vs baseline | Pearson chi-square / df |
|---|---|---:|---:|---:|---:|---:|
{chr(10).join(comparison_rows)}

The pattern depends strongly on the comparison population. In the all-cohort sample, P/PQ additions lower AIC by about 524/578 but their coefficients are negative after baseline adjustment. Among nonisolates, constraint lowers AIC by about 161, whereas P slightly increases it and PQ changes it little. On the P>0 sample, constraint barely changes AIC, while P/Q/PQ lower it by about 8/9/14. This does not establish a universally superior brokerage measure. The samples differ materially in network position, outcome distribution and eligible population.

## Restricted P>0 coefficients and uncertainty

Each row below is the added metric in its own baseline-adjusted model on the same 1,284 assignees. Coefficients are per one population SD of the transformed predictor; baseline terms are included but omitted from this display. These are exploratory HC0 intervals, without multiplicity adjustment or network-dependence correction.

| Added term | Coefficient | HC0 SE | 95% interval | p-value |
|---|---:|---:|---|---:|
{coef_rows}

All four restricted-sample intervals include zero. These estimates do not support a positive independent association for any added metric in this specification. Failure to distinguish these coefficients from zero is also not proof of absence of an effect. On the larger samples, some HC0 intervals exclude zero; that does not override severe overdispersion, dependence concerns, proxy uncertainty, exploratory comparisons or temporal leakage.

## Interpretation limits and pending work

This outcome is a supplementary next-year grant-output proxy; exact original-paper operationalization is pending. Grant counts do not directly measure innovative quality, information access, brokerage use, control, economic performance or causal effects. Current-snapshot entity resolution can incorporate information unavailable in 2016, creating temporal leakage even though predictor patent records are limited to 2016. Assignee revisions and reporting omissions may alter apparent continuity and zero counts.

The outcome uses a different year from the predictor network, but comes from the same patent data system. It is not an independently sourced external-provider outcome. No future cohort was held out for evaluating a model trained on earlier predictor/outcome cohorts. Therefore “next-year outcome” must not be relabeled “out-of-time prediction.” Official source provenance and release identity remain **UNVERIFIED** for all inputs, and local hash consistency does not certify a publisher release.

Before assessing support for the authors' claim, first establish the original outcome and comparison specification, address overdispersed count modeling and plausible clustering/dependence, examine influential observations and relevant model diagnostics under a declared analysis plan, and evaluate additional chronological cohorts with time-safe entity linkage and genuinely held-out scoring. These checks are recommendations for later authorized work, not completed results. This report makes no claim of robust-model confirmation, causal validity, or Phase K completion. Parent review is independently in progress; its conclusions are not preempted here.

## Reproducible artifacts and preservation

Rerun command: `python run_external_validity.py` from this directory, or use its absolute path. The script reads the complete grant index, raw assignee archive and complete 2016 metrics; it writes only its own external_validity directory. All inspected source size/mtime values were stable during the run. Frozen protocol SHA remained unchanged. Source files and other agents' outputs were not modified; no packages were installed.

| Read-only source | SHA-256 |
|---|---|
{source_rows}

Primary artifacts: `EXTERNAL_PROTOCOL.md`, `PROTOCOL_FREEZE_RECEIPT.json`, `OUTCOMES_2017_BY_2016_ASSIGNEE.csv`, `QUALITY_COUNTS.csv`, `COUNT_RECEIPT.json`, `MODEL_COMPARISONS.csv`, `MODEL_COEFFICIENTS.csv`, `MODEL_TRANSFORMATIONS.csv`, `SAMPLE_MANIFEST.json`, four `SAMPLE_*.csv` membership files, `MODEL_WARNINGS.json`, `RUN_RECEIPT.json`, this report, and `VALIDATION_RECEIPT.json`. The membership files and hashes permit exact same-row comparisons. Source/output hashes and package versions are recorded in the run receipt.
'''
(OUT/'EXTERNAL_VALIDITY_REPORT.md').write_text(text,encoding='utf-8')
print(json.dumps({'report':str(OUT/'EXTERNAL_VALIDITY_REPORT.md'),'models_converged':13,'dispersion_min':float(m.pearson_chi2_per_df.min()),'dispersion_max':float(m.pearson_chi2_per_df.max())}))
