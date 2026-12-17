import json
import numpy as np
import pandas as pd
from run_nb2_robustness import OUT,sha,now,save

r=json.loads((OUT/'NB2_RUN_RECEIPT.json').read_text())
m=pd.read_csv(OUT/'NB2_MODEL_COMPARISONS.csv')
s=pd.read_csv(OUT/'NB2_FAMILY_SENSITIVITY.csv')
usable=m.status.eq('USABLE_CONVERGED')
rows='\n'.join(f"| {x['sample']} | {x['model']} | {x['n']:,} | {x['alpha']:.5f} | {x['aic']:,.3f} | {x['delta_aic_vs_same_sample_NB2_baseline']:+.3f} | {x['nb2_pearson_chi2_per_df']:.3f} |" for x in m.to_dict('records') if x['status']=='USABLE_CONVERGED')
sens='\n'.join(f"| {x['sample']} | {x['term']} | {x['poisson_coefficient']:+.5f} | {x['nb2_coefficient']:+.5f} | [{x['nb2_ci95_lower']:+.5f}, {x['nb2_ci95_upper']:+.5f}] | {x['nb2_p_value']:.4g} |" for x in s.to_dict('records') if x['nb2_fit_status']=='USABLE_CONVERGED')
report=f'''# Post-hoc NB2 model-family robustness supplement

Completed {r['completed_utc']} UTC; report assembled {now()} UTC. This is a follow-up to the preserved Poisson EXTERNAL_VALIDITY_REPORT.md; that historical report and all Poisson results remain byte-for-byte unchanged.

## Outcome of the bounded task

**{int(usable.sum())}/13 corrected NB2 fits are usable and converged. This is numerical completion, not a PASS for the authors' theoretical claim or external validity.** All use HC0 covariance, full-rank frozen designs, positive independently estimated alpha, finite coefficient uncertainty and covariance that is positive semidefinite within the recorded numerical tolerance. No warnings were captured in the corrected attempt. Condition numbers, objective gradient diagnostics, optimizer return flags and calls are retained in NB2_MODEL_COMPARISONS.csv.

The first attempted implementation failed on all 13 designs: four singular-matrix errors and nine KeyError -1 errors. Those receipts remain under NB2_INITIAL_ATTEMPT_*. The default initialization and pandas positional-index path were suspected from the installed package source; no original stack was retained, so the exact internal causes are not proven. A separately frozen implementation erratum replaced the internal initializer uniformly with preserved same-design Poisson GLM coefficients and fixed starting alpha=1, and supplied the identical designs as NumPy arrays. Each NB2 model then independently estimated all beta coefficients and alpha; alpha was not fixed or shared. No optimizer, sample, control or metric substitution occurred. The first failed attempt is not reclassified as successful.

## Model-family sensitivity and limits

Poisson Pearson chi-square/df was 3.81–6.33. NB2 variance-adjusted Pearson chi-square/df is **{m.loc[usable,'nb2_pearson_chi2_per_df'].min():.2f}–{m.loc[usable,'nb2_pearson_chi2_per_df'].max():.2f}**. The NB2 variance mu + alpha*mu^2 absorbs much of the excess variation, but these ratios remain above 1. This descriptive improvement does not establish correct mean specification, calibration, network/cluster-independent errors, or absence of influential observations. HC0 is not a network/cluster covariance correction.

The full-cohort P/PQ incremental AIC improvements shrink from approximately -524/-578 under Poisson to **-2.03/-5.28** under NB2. In the P>0 sample, incremental AIC changes become +0.15 for constraint, +2.00 for P, -4.18 for Q and -0.14 for PQ. Thus apparent incremental fit depends on the model family and sample; the large Poisson improvements are not stable magnitudes of evidence.

On the nonisolate constraint-complete sample, the negative constraint association remains and becomes larger under NB2 (standardized coefficient -0.19543, HC0 interval [-0.23471,-0.15614]). This is a conditional descriptive association in that population, not validation of a brokerage mechanism. In the P>0 sample, Q has a negative exploratory NB2 coefficient with nominal HC0 p about .0405; its Poisson interval included zero. Several coefficient directions also change across families while their intervals include zero. These sensitivities and multiple exploratory comparisons preclude treating this as a general positive brokerage-output finding.

No held-out scoring, genuine out-of-time model evaluation, time-safe entity resolution, robust influence analysis or additional temporal cohorts were added. Original-paper outcome fidelity remains pending. Source provenance/release remain UNVERIFIED. This supplement does not certify the original theoretical claim, causality, external-provider validation or whole-phase K acceptance.

## Predeclared amendment and controls

NB2 is explicitly POST-HOC: it was prompted by observed Poisson dispersion. NB2_PROTOCOL_AMENDMENT.md was frozen at {r['amendment']['frozen_utc']} UTC before initial NB2 outcome refitting; hash `{r['amendment']['amendment_sha256']}`. NB2_IMPLEMENTATION_ERRATUM.md was separately frozen at {r['implementation_erratum']['frozen_utc']} UTC before corrected refitting; hash `{r['implementation_erratum']['erratum_sha256']}`.

The original theory's nested baseline controls have no predictor-date chronology violation: 2016 affiliation count, degree and strength remain the only baseline predictors; the outcome remains 2017 distinct non-withdrawn utility patents. Constraint/P/Q/PQ are separate additions, never jointly added. All four fixed sample rosters, zero outcomes, Q undefinedness and sample-specific transformations are unchanged. Current-snapshot entity resolution still creates a separate temporal-leakage caveat. Preserving the original nested controls does not remove that caveat or justify causal identification.

The same 43,414 entities remain in the outcome CSV. Samples are full-cohort 43,414, constraint-complete 6,153, and P>0 common 1,284. A standalone baseline duplicates the full-cohort comparison baseline, so 13 fits are not 13 independent experiments.

## NB2 fits, dispersion and identical-row comparisons

Statsmodels {r['versions']['statsmodels']} discrete NegativeBinomial with nb2 likelihood, BFGS maxiter 2000 and gtol 1e-6, HC0 covariance; one corrected attempt per model. Estimated alpha adds one likelihood parameter to the mean-design columns. Pearson denominator is n minus mean-design rank; alpha is not additionally subtracted under this explicitly stated convention. Each alpha is estimated independently.

| Fixed sample | Model | n | Estimated alpha | NB2 AIC | Delta AIC vs same-sample NB2 baseline | NB2 Pearson/df |
|---|---|---:|---:|---:|---:|---:|
{rows}

Compare AIC only on identical rows. Same-design NB2 AIC is lower than Poisson AIC for all corrected fits, but this is an in-sample likelihood comparison, not out-of-time prediction or an external-validity test. HC0 does not make AIC robust. No formal likelihood-ratio test is made at the Poisson alpha=0 boundary. Recorded NB2 deviance uses each fitted alpha; because alpha changes across models, those deviances are not used as nested improvement tests or compared as if they were Poisson deviances.

## Added-metric coefficient sensitivity

One standardized metric per baseline-adjusted fit. Baseline controls and scales are identical to the Poisson versions. Alpha estimates and all coefficient uncertainties are available in NB2_MODEL_COEFFICIENTS.csv. P-values below are nominal, exploratory, without multiplicity adjustment or network/cluster correction.

| Sample | Added term | Poisson coefficient | NB2 coefficient | NB2 HC0 95% interval | NB2 p-value |
|---|---|---:|---:|---|---:|
{sens}

## Reproducibility and preservation

The original Poisson protocol, outcome/quality tables, samples, coefficients, transformations, receipts, report and validation files were hash-checked unchanged. Initial failed NB2 attempt artifacts were copied before correction. The corrected fit receipt records all preservation hashes. Original sources and frozen baseline were not written. No package was installed. Corrected model-run elapsed time: {r['elapsed_seconds']:.2f} seconds.

New files: NB2_PROTOCOL_AMENDMENT.md and freeze receipt; NB2_IMPLEMENTATION_ERRATUM.md and freeze receipt; run_nb2_robustness.py; NB2_MODEL_COMPARISONS.csv; NB2_MODEL_COEFFICIENTS.csv; NB2_FAMILY_SENSITIVITY.csv; NB2_MODEL_WARNINGS.json; NB2_RUN_RECEIPT.json; this report; and NB2_VALIDATION_RECEIPT.json. Rerun the script to reproduce the fixed corrected configuration. Initial-attempt files remain separately labeled and are not overwritten by that script.
'''
(OUT/'NB2_ROBUSTNESS_REPORT.md').write_text(report,encoding='utf-8')
assert len(m)==13 and usable.all()
assert m.converged.all() and m.covariance_finite.all() and m.covariance_psd.all()
assert m.alpha.gt(0).all() and (m.mean_design_rank==m.mean_design_columns).all()
assert np.allclose(m.aic,-2*m.log_likelihood+2*m.likelihood_parameter_count)
assert np.allclose(m.nb2_pearson_chi2_per_df,m.nb2_pearson_chi2/m.pearson_df_n_minus_mean_rank)
for group in m['sample'].unique():
    v=m[m['sample'].eq(group)];base=v[v.model.eq('baseline')].iloc[0]
    assert np.allclose(v.delta_aic_vs_same_sample_NB2_baseline,v.aic-base.aic)
for n,h in r['preserved_poisson_artifact_hashes_before'].items():assert sha(OUT/n)==h
for n,h in r['output_hashes'].items():assert sha(OUT/n)==h
assert sha(OUT/'NB2_PROTOCOL_AMENDMENT.md')==r['amendment']['amendment_sha256']
assert sha(OUT/'NB2_IMPLEMENTATION_ERRATUM.md')==r['implementation_erratum']['erratum_sha256']
save('NB2_VALIDATION_RECEIPT.json',{'checked_utc':now(),'status':'NUMERICAL_AND_ARTIFACT_CHECKS_COMPLETE_NOT_THEORY_PASS','usable_fits':13,'checks':['all 13 converge; full-rank mean designs; positive alpha; finite/PSD HC0 covariance','AIC includes estimated alpha; same-sample deltas match','variance-adjusted Pearson/df identities verified','all original Poisson artifact hashes unchanged','amendment/erratum freeze hashes unchanged; initial failures retained'],'report_sha256':sha(OUT/'NB2_ROBUSTNESS_REPORT.md'),'run_receipt_sha256':sha(OUT/'NB2_RUN_RECEIPT.json')})
print(json.dumps({'status':'COMPLETE_13_USABLE_NB2_FITS','report':str(OUT/'NB2_ROBUSTNESS_REPORT.md'),'Poisson_preserved':True,'NB2_pearson_df_range':[m.nb2_pearson_chi2_per_df.min(),m.nb2_pearson_chi2_per_df.max()]}))
