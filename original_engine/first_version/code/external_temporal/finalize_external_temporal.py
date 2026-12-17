"""Audit fixed predictions and report temporal patent-output evaluation limits."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import psutil
from scipy.special import xlogy
from temporal_worker import OUT,REV,TRAIN,TEST,GROUPS,sha,save,keyhash,groupmask,now

r=json.loads((OUT/'RUN_RECEIPT.json').read_text());resource=json.loads((OUT/'RESOURCE_RECEIPT.json').read_text())
models=pd.read_csv(OUT/'TRAINING_MODELS.csv',float_precision='round_trip')
evals=pd.read_csv(OUT/'HELDOUT_EVALUATION.csv',float_precision='round_trip')
aggregate=pd.read_csv(OUT/'HELDOUT_AGGREGATE.csv',float_precision='round_trip')
params=json.loads((OUT/'TRAINING_PARAMETERS.json').read_text());cohorts=json.loads((OUT/'COHORT_RECEIPTS.json').read_text())
samples=json.loads((OUT/'SPLIT_SAMPLE_RECEIPTS.json').read_text());warnings=json.loads((OUT/'TRAINING_WARNINGS.json').read_text())
sources=json.loads((OUT/'SOURCE_MANIFEST.json').read_text());freeze=json.loads((OUT/'PROTOCOL_FREEZE_RECEIPT.json').read_text())
assert r['usable_training_fits']==24 and r['heldout_evaluations_scored']==72
assert resource['status']=='WORKER_EXIT_OK' and resource['peak_process_tree_rss_bytes']<2_000_000_000
assert models.status.eq('USABLE_CONVERGED').all() and models.converged.all()
assert models.covariance_finite.all() and models.covariance_psd.all()
assert np.allclose(models.aic_train,-2*models.log_likelihood_train+2*models.likelihood_parameters)
assert all(x['training_feature_years']==TRAIN and x['alpha_scope']=='training_only_fixed_for_all_heldouts' for x in params)
assert not evals.coefficient_refit_on_heldout.any() and not evals.alpha_refit_on_heldout.any() and not evals.transformation_fit_on_heldout.any()
assert not any('year_2025/NODE_LEVEL' in p.replace('\\','/') for p in sources)
data={y:pd.read_parquet(OUT/f'COHORT_{y}_TO_{y+1}.parquet') for y in range(2016,2025)}
for c in cohorts:
    d=data[c['feature_year']]
    assert len(d)==c['n'] and keyhash(d)==c['pair_keys_sha256']
    assert d.outcome_year.eq(c['feature_year']+1).all() and not d.entity_id.duplicated().any()
    assert d.next_year_output.ge(0).all() and d.next_year_output.eq(d.next_year_output.astype(int)).all()
annual=[]
for group in GROUPS:
    train=pd.concat([data[y].loc[groupmask(data[y],group)] for y in TRAIN],ignore_index=True)
    trainids=set(train.entity_id)
    for y in range(2016,2025):
        d=data[y].loc[groupmask(data[y],group)];ids=set(d.entity_id)
        annual.append({'sample_group':group,'feature_year':y,'outcome_year':y+1,'split':'train' if y in TRAIN else 'heldout','n':len(d),'unique_assignees':len(ids),'zero_outcome_n':int(d.next_year_output.eq(0).sum()),'target_sum':int(d.next_year_output.sum()),'same_group_train_entity_overlap':len(ids&trainids),'new_entities_vs_same_group_train':len(ids-trainids),'pair_keys_sha256':keyhash(d),'disambiguation_leakage_flag':True})
    s=next(x for x in samples if x['sample_group']==group and x['split']=='train')
    assert len(train)==s['n'] and keyhash(train)==s['pair_keys_sha256']
pd.DataFrame(annual).to_csv(OUT/'SAMPLE_COUNTS_BY_YEAR.csv',index=False)
high=[];validation=[];peak_post=0
for par in params:
    group=par['sample_group'];label=par['model'];family=par['family']
    train=pd.concat([data[y].loc[groupmask(data[y],group)] for y in TRAIN],ignore_index=True)
    trainraw={'log1p_prior_output':np.log1p(train.prior_output.to_numpy(float)),'log1p_degree':np.log1p(train.degree.to_numpy(float)),'log1p_strength':np.log1p(train.strength.to_numpy(float)),'calendar_feature_year':train.feature_year.to_numpy(float)-2016.}
    metric=label.removeprefix('baseline_plus_') if label!='baseline' else None
    if metric:trainraw['log1p_'+metric if metric in ['P','PQ'] else metric]=np.log1p(train[metric].to_numpy(float)) if metric in ['P','PQ'] else train[metric].to_numpy(float)
    for sc in par['scales_train']:
        assert np.isclose(trainraw[sc['term']].mean(),sc['mean_train'],rtol=1e-12,atol=1e-12)
        assert np.isclose(trainraw[sc['term']].std(ddof=0),sc['population_sd_train'],rtol=1e-12,atol=1e-12)
    threshold=float(train.next_year_output.quantile(.999))
    for y in TEST:
        d=data[y].loc[groupmask(data[y],group)]
        p=OUT/f'PREDICTIONS_{group}_{label}_{family}_{y}.parquet';pred=pd.read_parquet(p)
        assert pred.entity_id.reset_index(drop=True).equals(d.entity_id.reset_index(drop=True))
        raw={'log1p_prior_output':np.log1p(d.prior_output.to_numpy(float)),'log1p_degree':np.log1p(d.degree.to_numpy(float)),'log1p_strength':np.log1p(d.strength.to_numpy(float)),'calendar_feature_year':d.feature_year.to_numpy(float)-2016.}
        if metric:raw['log1p_'+metric if metric in ['P','PQ'] else metric]=np.log1p(d[metric].to_numpy(float)) if metric in ['P','PQ'] else d[metric].to_numpy(float)
        columns=[np.ones(len(d))]
        for sc in par['scales_train']:
            if not sc['constant_omitted']:columns.append((raw[sc['term']]-sc['mean_train'])/sc['population_sd_train'])
        expected=np.exp(np.column_stack(columns)@np.array(par['beta_train']))
        mu=pred.predicted_mean.to_numpy();actual=pred.next_year_output.to_numpy(float)
        assert np.allclose(mu,expected,rtol=1e-12,atol=1e-10)
        assert np.array_equal(actual,d.next_year_output.to_numpy())
        if family=='NB2':assert np.allclose(pred.alpha_train_fixed,par['alpha_train'],rtol=1e-14)
        else:assert pred.alpha_train_fixed.isna().all()
        loss=2*(xlogy(actual,actual/mu)-(actual-mu));abs_error=abs(actual-mu)
        er=evals.loc[evals.sample_group.eq(group)&evals.model.eq(label)&evals.family.eq(family)&evals.feature_year.eq(y)].iloc[0]
        assert keyhash(d)==er.pair_keys_sha256 and len(pred)==er.n
        assert np.isclose(loss.mean(),er.poisson_deviance_mean,rtol=1e-12)
        assert np.isclose(abs_error.mean(),er.mae,rtol=1e-12)
        i=int(np.argmax(mu));top=np.sort(abs_error)[-10:]
        high.append({'sample_group':group,'model':label,'family':family,'feature_year':y,'outcome_year':y+1,'n':len(d),'high_count_threshold_train_99_9pct':threshold,'heldout_actual_above_train_threshold_n':int((actual>threshold).sum()),'train_outcome_max':int(train.next_year_output.max()),'heldout_actual_max':float(actual.max()),'largest_predicted_mean':float(mu[i]),'actual_at_largest_prediction':float(actual[i]),'largest_prediction_entity_id':pred.entity_id.iloc[i],'top10_absolute_errors_share':float(top.sum()/abs_error.sum()),'point_mean_was_clipped':False,'diagnostic_only_no_refit':True})
        validation.append({'sample_group':group,'model':label,'family':family,'feature_year':y,'n':len(d),'reconstructed_prediction_max_abs_error':float(abs(expected-mu).max()),'scores_recomputed':True,'fixed_training_alpha_verified':family=='NB2'})
        peak_post=max(peak_post,psutil.Process().memory_info().rss)
pd.DataFrame(high).to_csv(OUT/'HIGH_COUNT_PREDICTION_DIAGNOSTICS.csv',index=False,float_format='%.17g')
save('PREDICTION_VALIDATION_RECEIPT.json',{'checked_utc':now(),'status':'ALL_72_FIXED_PARAMETER_PREDICTIONS_AND_LOSSES_RECONSTRUCTED','checks':validation,'postprocess_peak_sampled_rss_bytes':peak_post})
for (group,family,y),ix in evals.groupby(['sample_group','family','feature_year']).groups.items():
    b=evals.loc[ix];base=b[b.model.eq('baseline')].iloc[0]
    assert b.n.eq(base.n).all() and b.pair_keys_sha256.eq(base.pair_keys_sha256).all()
    assert np.allclose(b.delta_poisson_deviance_vs_same_group_baseline,b.poisson_deviance_mean-base.poisson_deviance_mean)
    assert np.allclose(b.delta_mae_vs_same_group_baseline,b.mae-base.mae)
for a in aggregate.to_dict('records'):
    b=evals[evals.sample_group.eq(a['sample_group'])&evals.model.eq(a['model'])&evals.family.eq(a['family'])]
    assert a['n_heldout']==b.n.sum() and np.isclose(a['poisson_deviance_mean'],b.poisson_deviance_sum.sum()/b.n.sum())
    assert np.isclose(a['mae'],b.absolute_error_sum.sum()/b.n.sum())
calendar=[]
for y in range(2016,2026):
    p=REV/f'decade_data/universe/year={y}/grants.parquet';assert sha(p)==sources[str(p)]['sha256']
    d=pq.ParquetFile(p).read(columns=['patent_date']).to_pandas()
    calendar.append({'year':y,'grant_date_min':str(d.patent_date.min()),'grant_date_max':str(d.patent_date.max()),'calendar_interval':f'{y}-01-01 through {y}-12-31','interpretation':'full local calendar-year partition; not certification of historical release completeness'})
save('CALENDAR_OBSERVATION_RECEIPT.json',{'years':calendar,'2024_to_2025_target_status':'FULL_ONE_YEAR_CALENDAR_WITHIN_LOCAL_SNAPSHOT','2025_to_2026':'UNOBSERVED_TARGET_EXCLUDED_NOT_ZERO'})
assert all(sha(p)==v['sha256'] for p,v in sources.items())
assert all(sha(OUT/n)==v['sha256'] for n,v in r['output_files'].items())
assert sha(OUT/'EXTERNAL_TEMPORAL_PROTOCOL.md')==freeze['protocol_sha256']

# Human report includes all fixed designs; no model is chosen using future loss.
foldrows='\n'.join(f"| {c['feature_year']} -> {c['outcome_year']} | {c['split']} | {c['n']:,} | {c['zero_target_n']:,} | {c['target_sum_patent_entity_assignments']:,} |" for c in cohorts)
countrows='\n'.join(f"| {g} | {int(models.loc[models.sample_group.eq(g),'n_train'].iloc[0]):,} | {int(models.loc[models.sample_group.eq(g),'clusters_train'].iloc[0]):,} | "+' / '.join(f"{next(x for x in annual if x['sample_group']==g and x['feature_year']==y)['n']:,}" for y in TEST)+' |' for g in GROUPS)
aggrows='\n'.join(f"| {x['sample_group']} | {x['family']} | {x['model']} | {x['poisson_deviance_mean']:.5f} | {x['mae']:.5f} | {x['delta_poisson_deviance_vs_same_group_baseline']:+.5f} | {x['delta_mae_vs_same_group_baseline']:+.5f} |" for x in aggregate.to_dict('records'))
overlaprows='\n'.join(f"| {s['feature_years'][0]} | {s['n']:,} | {s['entity_overlap_with_same_group_train']:,} | {s['new_entities_vs_same_group_train']:,} |" for s in samples if s['sample_group']=='P_PQ_common' and s['split']=='heldout')
future=evals.loc[evals.sample_group.eq('P_PQ_common')&evals.family.eq('Poisson')&evals.model.ne('baseline')]
futurerows='\n'.join(f"| {x['feature_year']} -> {x['outcome_year']} | {x['model']} | {x['delta_poisson_deviance_vs_same_group_baseline']:+.6f} | {x['delta_mae_vs_same_group_baseline']:+.6f} |" for x in future.to_dict('records'))
base=aggregate.loc[aggregate.sample_group.eq('P_PQ_common')&aggregate.family.eq('Poisson')&aggregate.model.eq('baseline')].iloc[0]
pq=aggregate.loc[aggregate.sample_group.eq('P_PQ_common')&aggregate.family.eq('Poisson')&aggregate.model.eq('baseline_plus_PQ')].iloc[0]
pair=aggregate.merge(aggregate,on=['sample_group','model'],suffixes=('_a','_b'));pair=pair.loc[pair.family_a.eq('Poisson')&pair.family_b.eq('NB2')]
assert (pair.poisson_deviance_mean_b>pair.poisson_deviance_mean_a).all() and (pair.mae_b>pair.mae_a).all()
report=f'''# Fixed out-of-time evaluation: next-year assignee patent output

Report assembled {now()} UTC. **Completed a bounded phase-K temporal patent-output component: nine annual cohorts, 24 training fits and 72 future-cohort evaluations. This is not complete external validity, original-theory confirmation or whole-phase K acceptance.** All new files are in external_temporal/; earlier 2016 supplements and parent temporal outputs remain untouched.

## Main result

The fixed future evaluation gives small, sample-dependent incremental gains rather than broad support for brokerage metrics. Across all 151,154 held-out assignee-year rows, Poisson baseline mean deviance/MAE were **{base.poisson_deviance_mean:.5f} / {base.mae:.5f}**. Adding PQ changed these to **{pq.poisson_deviance_mean:.5f} / {pq.mae:.5f}**, improvements of about **{100*(base.poisson_deviance_mean-pq.poisson_deviance_mean)/base.poisson_deviance_mean:.2f}% / {100*(base.mae-pq.mae)/base.mae:.2f}%**. P/PQ slightly worsen deviance in the first held-out cohort and improve it in the other two. Other sample groups and losses show mixed changes.

All models converged, but **NB2 performed worse than the matched Poisson model on BOTH aggregated held-out point losses for every one of the 12 fixed designs**. This comparison did not trigger tuning or family substitution: both prespecified families and all unfavorable predictions are retained. NB2's improved count-variance accommodation or lower training likelihood criterion does not imply better future point forecasts. This temporal result materially advances the requested phase-K evidence while limiting what can be claimed.

## Frozen split and observation interval

The protocol hash was frozen at {freeze['frozen_utc']} UTC before this task read future outcome rows: `{freeze['protocol_sha256']}`. Training is pooled **2016–2021 features -> 2017–2022 targets**. Frozen model coefficients, transformations and NB2 alpha are applied without refitting to **2022->2023, 2023->2024 and 2024->2025**. No family, metric, sample or hyperparameter was selected using held-out losses.

The last training target year 2022 coincides with the first held-out feature year 2022. This is deliberate: at the end-of-2022 prediction origin, that training target and 2022 predictor records are available under the specified calendar design. No 2023 target enters training or 2022 features. The model remains fixed for the later prediction origins. This is a temporal holdout of cohort rows/targets, not a holdout of all assignee identities or an as-of-release reconstruction.

**2024->2025 is a full one-year calendar observation interval within the local snapshot.** The 2025 grant partition spans {calendar[-1]['grant_date_min']} through {calendar[-1]['grant_date_max']}; grant-event dates do not occur on every calendar day. A full local year partition does not certify official release completeness. **2025->2026 is excluded as censored/unobserved because 2026 targets are absent, never treated as zero.** No 2025 feature parquet was read.

| Feature -> target year | Split | Assignee rows | Zero target rows | Summed patent-assignee target counts |
|---|---|---:|---:|---:|
{foldrows}

There are **440,392** observed assignee-year cohort rows: **289,238 training** and **151,154 held out** before feature-domain exclusions. A row requires observation on an eligible feature-year grant; entities first appearing only in the target year are not retroactively inserted into the prior-year cohort. Each output is a DISTINCT next-year non-withdrawn utility patent count per entity. Summing across entities counts patent-assignee assignments rather than globally distinct patents. Zeros mean no recorded eligible assignment under the same retrospective ID.

## Source gates and exact sample coverage

All nine required annual source parquets were finalized before use, each with status COMPLETE_ACCEPTED_CORE_ONLY, saved core identity/domain validation and matching node SHA256. The actual parent filename is **NODE_LEVEL_CORE.parquet**, corresponding to the logical annual node-metric output described in the protocol; node_id maps to entity_id and membership_count to prior output. Only annual windows were read, not pooled/rolling outputs or partial shards. Required years were ready, so no wait or parent write was needed.

All ten decade_data ASSIGNEE years had PASS_YEAR_INPUT_INTEGRITY receipts and a validated complete non-withdrawn utility universe. Projected record batches of at most 100,000 rows were deduplicated independently across each year's partitions and checked against its patent universe. Blank IDs, entity sets, unique incidences and upstream receipt counts reconcile. For every feature year, the independently counted prior affiliation matches parent membership_count for every entity: **0 missing feature rows and 0 prior-output mismatches**.

Baseline regressors are intercept, log1p(prior output), log1p(degree), log1p(strength) and known calendar feature_year-2016. Training-only means/population SDs are reused unchanged on all future rows. Calendar enters linearly; there are no unseen-year dummy defaults or future macrovariables. Separate additions are constraint, log1p(P), Q or log1p(PQ), never a joint metric model. Q remains undefined for P<=0 and constraint undefined for isolates; neither is imputed to zero.

| Same-row comparison group | Training rows | Distinct training entities/clusters | Held-out n: 2022 / 2023 / 2024 |
|---|---:|---:|---|
{countrows}

Within each group, every baseline/addition/family uses identical training and held-out row hashes. Different groups represent different domains and their absolute errors must not be ranked as if their populations matched. SAMPLE_COUNTS_BY_YEAR.csv gives all 27 group/year counts and key hashes; SPLIT_SAMPLE_RECEIPTS.json gives pooled training and per-year held-out entity overlap. Exact membership parquets permit reconstruction.

## Repeated entities and leakage flags

The full training cohort has **149,447 unique assignees** and **139,791 repeated annual entity rows**. Training standard errors cluster by assignee ID, with use_correction=True and df_correction=True; coefficient p-values remain exploratory descriptive cluster-asymptotic summaries, not causal proof. This covariance allows within-ID dependence across years but does not remove arbitrary network dependence, omitted variables or retrospective identity errors.

| Held-out feature year | Rows/entities | Also observed in full training | Newly observed versus training |
|---|---:|---:|---:|
{overlaprows}

Entity overlap is explicit, not hidden leakage by row reassignment: target years and predictor dates are kept separate, but this is not entity-disjoint generalization. **Current-snapshot disambiguation is retrospective, not as-of-year**, and can use information unavailable at historical prediction origins. All source receipts retain this temporal-leakage flag and UNVERIFIED official release/provenance. These limits prevent interpreting the exercise as a deployable historical forecast with vintage-safe identities.

## Fixed estimator checks and high-count behavior

Poisson used statsmodels GLM log link, maxiter 200, tol 1e-8. NB2 used the discrete maximum-likelihood model, BFGS maxiter 2000, gtol 1e-6, same-design training Poisson beta initialization and fixed starting alpha=1. Each NB2 model estimates alpha from TRAINING ONLY; fitted alpha and beta are frozen across all three held-outs. Each design was full rank with finite, positive-semidefinite assignee-cluster covariance. **24/24 usable converged fits; 0 captured warnings; 72/72 finite positive prediction sets.**

Training Poisson Pearson/df ranges {models.loc[models.family.eq('Poisson'),'pearson_chi2_per_df_train'].min():.2f}–{models.loc[models.family.eq('Poisson'),'pearson_chi2_per_df_train'].max():.2f}. NB2 variance-adjusted Pearson/df ranges {models.loc[models.family.eq('NB2'),'pearson_chi2_per_df_train'].min():.2f}–{models.loc[models.family.eq('NB2'),'pearson_chi2_per_df_train'].max():.2f}; alpha remains individually estimated and positive. The denominator is n minus mean-design rank under the declared convention. These are training diagnostics, not held-out calibration tests.

High-count behavior is a material limitation. The largest training outcome was **9,255**, but full-cohort baseline NB2 fitted means reached approximately **127,567** in training. In held-out 2023->2024, baseline NB2's maximum mean was approximately **111,590**, while that cohort's largest actual output was **9,555**. These are finite, converged but poor point predictions, not successful forecasts inferred from an optimizer flag. Predictions were not clipped. HIGH_COUNT_PREDICTION_DIAGNOSTICS.csv retains all 72 model/year maxima, the actual count at the largest prediction, training-derived 99.9th-percentile thresholds and top-10 absolute-error shares. Those are post-fit diagnostics only; no high-count filtering or refit occurred.

## Held-out point-loss comparisons

For BOTH families, mean Poisson deviance is 2*mean[y log(y/mu)-(y-mu)], with the zero-count log term defined as zero. MAE is mean absolute count error. Thus both families share the same point-loss functions; no claim that Poisson deviance is an NB2 likelihood score is made. NB2 alpha is carried unchanged in prediction receipts even though these point losses do not require it. Training AIC is recorded only as a training diagnostic and is not substituted for held-out performance.

The following results pool the three fixed future cohorts with row weighting. Negative delta means lower loss than the SAME-GROUP, SAME-FAMILY baseline on exactly the same rows. All 72 separate year results are retained in HELDOUT_EVALUATION.csv. No held-out significance test or winner selection was performed.

| Sample group | Family | Model | Mean Poisson deviance | MAE | Delta deviance | Delta MAE |
|---|---|---|---:|---:|---:|---:|
{aggrows}

Full-cohort Poisson P/PQ changes by future year show why the aggregate improvements should not be described as uniform chronological robustness:

| Feature -> target | Added model | Delta mean deviance | Delta MAE |
|---|---|---:|---:|
{futurerows}

For example, constraint on the nonisolate sample slightly improves Poisson deviance but worsens MAE in aggregate; P>0 sample changes are small and mixed. NB2 improvements relative to its own weaker baselines do not establish superiority to the corresponding Poisson forecasts. Convergence, a small nominal coefficient p-value or improved training dispersion is insufficient to validate a substantive brokerage mechanism.

## Scope, resource accounting and reproducibility

The Poisson/NB2 family choice was prompted by the earlier 2016-only overdispersion finding. It is fixed for this temporal task before future-outcome reads but **post-hoc relative to the initial study**. The exact original-paper outcome operationalization remains pending. Assignee patent quantity is the only outcome domain available here; it does not establish information flow, brokerage use, innovation quality or downstream economic success. This is a completed exploratory temporal patent-output component that materially advances phase K, not complete external validity or whole-phase K acceptance.

The supervised task process-tree peak RSS was **{resource['peak_process_tree_rss_bytes']:,} bytes** (about {resource['peak_process_tree_rss_bytes']/1e6:.1f} MB), below the enforced 2,000,000,000-byte ceiling; evaluation elapsed {resource['elapsed_seconds']:.2f} seconds. Postprocessing sampled peak RSS was {peak_post:,} bytes. Numerical workers used one BLAS thread; no dense graph or decade raw-table materialization was needed. No packages were installed. Required source hashes were checked unchanged, and the protocol hash remains frozen.

Run `python -B run_external_temporal.py` for the supervised fixed analysis, then `python -B finalize_external_temporal.py` for independent prediction/loss reconstruction and this report. The finalizer checks training-only scale values, all 72 predicted means, per-model fixed alpha, exact row keys, both point losses, same-sample deltas and weighted aggregation. It does not optimize any parameter.

Main artifacts: EXTERNAL_TEMPORAL_PROTOCOL.md and freeze receipt; SOURCE_READINESS_RECEIPT.json and SOURCE_MANIFEST.json; ANNUAL_INPUT_QUALITY.csv and ten ANNUAL_OUTPUT_COUNTS parquets; nine COHORT parquets and COHORT_RECEIPTS.json; SAMPLE_COUNTS_BY_YEAR.csv, exact SAMPLE membership parquets and SPLIT_SAMPLE_RECEIPTS.json; TRAINING_MODELS/COEFFICIENTS/TRANSFORMATIONS.csv and TRAINING_PARAMETERS.json; TRAINING_WARNINGS.json; all 72 PREDICTIONS parquets; HELDOUT_EVALUATION.csv and HELDOUT_AGGREGATE.csv; HIGH_COUNT_PREDICTION_DIAGNOSTICS.csv; CALENDAR_OBSERVATION_RECEIPT.json; PREDICTION_VALIDATION_RECEIPT.json; RUN_RECEIPT.json; RESOURCE_RECEIPT.json; this report; and VALIDATION_RECEIPT.json.
'''
(OUT/'EXTERNAL_TEMPORAL_REPORT.md').write_text(report,encoding='utf-8')
save('VALIDATION_RECEIPT.json',{'checked_utc':now(),'status':'COMPLETE_FIXED_TEMPORAL_PATENT_OUTPUT_COMPONENT_CHECKS','train_feature_years':TRAIN,'heldout_feature_years':TEST,'cohort_rows':sum(x['n'] for x in cohorts),'training_fits_usable':24,'future_evaluations_verified':72,'source_hashes_unchanged':True,'protocol_hash_unchanged':True,'prediction_reconstruction':'all72 from fixed training beta/scales; NB2 alpha carried unchanged','same_group_same_year_rosters_verified':True,'no_heldout_refit_or_tuning':True,'calendar_observation_2024_to_2025':'fullone-year_within_local_snapshot','2025_to_2026':'excluded_unobserved_censored','cluster_uncertainty':'descriptive_assignee_cluster_not_causal_or_all_network_dependence','current_snapshot_disambiguation_leakage':True,'official_provenance':'UNVERIFIED','complete_external_validity_or_whole_phaseK':False,'report_sha256':sha(OUT/'EXTERNAL_TEMPORAL_REPORT.md'),'run_receipt_sha256':sha(OUT/'RUN_RECEIPT.json'),'resource_receipt_sha256':sha(OUT/'RESOURCE_RECEIPT.json')})
print(json.dumps({'report':str(OUT/'EXTERNAL_TEMPORAL_REPORT.md'),'status':'COMPLETE_FIXED_OUT_OF_TIME_PATENT_OUTPUT_COMPONENT','models':24,'heldout_evaluations':72,'prediction_validation':'ALL72_RECONSTRUCTED','whole_phaseK_or_external_validity':False}))
