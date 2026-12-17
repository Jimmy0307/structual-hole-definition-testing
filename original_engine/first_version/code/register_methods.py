"""Explicit requested-method x layer status, including unexecuted methods."""
import csv,json
from pathlib import Path
BASE=Path(__file__).parent
FAMILIES={
'F01':['constraint_binary','constraint_count','constraint_fractional','constraint_directed_symmetrized','effective_size_binary','effective_size_weighted','efficiency','hierarchy','redundancy','local_constraint'],
'F02':['normalized_constraint_binary','constraint_minimum_binary','constraint_maximum_conjecture_binary','three_term_decomposition','JS_seven_binary_O1','JS_seven_count_O1','dyadic_component','triadic_quadratic_components','covariance_variance_attribution','inverse_degree_effect','tie_concentration_effect'],
'F03':['ISH_degree_weighted','RSH_binary_sociocentric','RSH_weighted','second_type_constraint'],
'F04':['P','Q','PQ','exclusive_indicator','alternative_two_step_brokers','shortest_bypass_rho','walk_discounted_quality'],
'F05':['coordinator','gatekeeper','representative','consultant','liaison','raw_directed_brokerage','fractional_brokerage','expected_brokerage','group_permutation_comparison'],
'F06':['global_betweenness_exact','global_betweenness_approximate','ego_betweenness','articulation','bridges','alternative_shortest_paths','node_removal_connectivity'],
'F07':['HIS','MaxD_objective_restricted','MaxD_source_algorithm2','MaxBlock_extension'],
'F08':['HAM_continuous_objective','HAM_kmeans_stage','SHII','community_partition_sensitivity'],
'F09':['SHCE_dmax2_scenarios','SHCE_longer_distance','bonding_utility_scenario','bridging_utility_scenario','cost_gamma_delta_sensitivity'],
'F10':['BC_redundancy_binary','BC_effective_size_binary','BC_efficiency_derived','BC_constraint_dyadic','BC_constraint_sum_derived','BC_redundancy_weighted','BC_constraint_weighted','Opsahl_native_closure'],
'F11':['row_stochastic_membership','alter_composition','alter_heterogeneity','fractional_overlapping_roles','attribute_augmented_ties','category_specific_brokerage'],
'F12':['degree','strength','density','open_triads','clustering_closure','association_strength','O_over_E_independence','cosine','Jaccard','inclusion_index','assortative_mixing','structural_equivalence','knowledge_heterogeneity']}
LAYERS=['assignee_projection','inventor_projection','CPC_group_projection','CPC_subclass_projection','citation_directed','assignee_patent_incidence','inventor_patent_incidence','CPC_patent_incidence']

def route(f,m,l):
    # This function makes nonexecution explicit; it never fills an absent score.
    if l.startswith('inventor'):return 'DATA_BLOCKED','data_recovery/DATA_RECOVERY_REPORT.md','official inventor archive unavailable'
    incidence=l.endswith('incidence')
    if f=='F10':
        if not incidence:return 'NOT_APPLICABLE','','native incidence definition; projected Burt is a different variant'
        if l=='assignee_patent_incidence' and not m.endswith('weighted'):
            p='opsahl/OPSAHL_RECEIPT.json' if m=='Opsahl_native_closure' else 'native_two_mode/NATIVE_TWO_MODE_RECEIPT.json'
            if m=='BC_constraint_dyadic':return 'PASS_PARTIAL',p,'dyadic terms computed internally; only explicit analyst-derived node sum persisted'
            return 'PASS_FULL',p,'binary2016assignee; efficiency/sum explicitly analyst-derived'
        return 'NOT_STARTED','','source verified; this layer/weight variant not executed'
    if incidence and f not in ['F11','F12']:return 'NOT_APPLICABLE','','one-mode method; declare a projection or native alternative'
    if f=='F11':
        if l=='citation_directed' and m=='fractional_overlapping_roles':
            return 'PASS_PARTIAL','brokerage_roles/EXECUTION_RECEIPT.json','row-normalized at-issue section overlap technology sensitivity; missing-category flags explicit'
        if l in ['assignee_projection','assignee_patent_incidence'] and m in ['row_stochastic_membership','alter_composition','alter_heterogeneity']:
            return 'PASS_FULL','overlap/F11_EXECUTION_RECEIPT.json','2016assignee CPCsubclass exposure membership construction; isolate neighbor composition undefined'
        return 'NOT_STARTED','','requires explicit membership matrix/variant; no score imputation'
    if f=='F05':
        if l!='citation_directed':return 'NOT_APPLICABLE','','requires directed relation and declared category/role convention'
        if m=='group_permutation_comparison':return 'NOT_STARTED','','no source variance/z-score/p-value or permutation inference executed'
        return 'PASS_PARTIAL','brokerage_roles/EXECUTION_RECEIPT.json','source-verified technology-category and overlap sensitivities only; sequence-zero labels allNA, sequence-one separate; not observed transaction behavior'
    if f in ['F07','F08']:
        if l!='assignee_projection':return 'NOT_STARTED','','community/objective specification and this-layer run outstanding'
        if m=='HIS':return 'PASS_PARTIAL','diffusion/EXECUTION_RECEIPT.json','LCC3073,9declaredpartition scenarios,forcedTopk'
        if m=='MaxD_objective_restricted':return 'PASS_PARTIAL','diffusion/EXECUTION_RECEIPT.json','restricted exact objective case; not Algorithm2'
        if m in ['HAM_continuous_objective','community_partition_sensitivity']:return 'PASS_PARTIAL','ham/HAM_RUN_RECEIPT.json','LCC3073 m2/4/8; not full disconnected graph'
        return 'NOT_STARTED','','source/algorithm/reproduction gaps recorded; no inherited PASS'
    if f=='F09':
        if l=='assignee_projection' and m!='SHCE_longer_distance':return 'PASS_FULL','shce/SHCE_RECEIPT.json','2016,dmax2,b=1,45uncalibratedeconomic scenarios only'
        return 'NOT_STARTED','','longer paths or this layer not computed'
    if l=='citation_directed':
        if m=='degree':return 'PASS_FULL','citation/DIAGNOSTICS_RECEIPT.json','in/out degrees kept separate'
        if m=='global_betweenness_exact':return 'PASS_PARTIAL','citation_internal_centrality/CENTRALITY_RECEIPT.json','all303049internal-window nodes exact; historical-boundary BC not computed'
        return 'NOT_STARTED','','directed/symmetrized variant must be source-specified and executed separately'
    if incidence:return 'NOT_STARTED','','native incidence control calculation needs explicit denominator'
    if l=='assignee_projection':
        if f=='F01':
            if m=='constraint_directed_symmetrized':return 'NOT_APPLICABLE','','observed relation is undirected coownership'
            if m=='local_constraint':return 'PASS_PARTIAL','weighted_projection.py','computed as internal terms; full dyadic table not persisted'
            return 'PASS_FULL',('projection_bias/PROJECTION_BIAS_RECEIPT.json' if 'weighted' in m or 'count' in m or 'fractional' in m else 'assignee_2016/EXECUTION_RECEIPT.json'),'2016observedassignee nodes; valid denominators apply'
        if f=='F02':
            if m in ['normalized_constraint_binary','constraint_minimum_binary','constraint_maximum_conjecture_binary']:
                return 'PASS_FULL','normalized_constraint/NORMALIZATION_RECEIPT.json','published binary bounds; maximum is conjectured; N0/1 author convention explicit'
            return 'PASS_FULL',('weighted_js/WEIGHTED_JS_RECEIPT.json' if 'count' in m or 'tie_concentration' in m else 'comparison/results/var_C_identity.csv'),'restrictedO1; source variant and valid population retained'
        if f=='F03':
            if m in ['ISH_degree_weighted','RSH_binary_sociocentric']:return 'PASS_FULL','extended/EXTENDED_RECEIPT.json','binary source variants and all2016nodes; no weightedRSH'
            return 'NOT_STARTED','','original variant verification/implementation outstanding'
        if f=='F04':
            if m=='walk_discounted_quality':return 'NOT_STARTED','','source equation verified; resolvent variant not computed'
            if m=='alternative_two_step_brokers':return 'PASS_PARTIAL','assignee_2016/EXECUTION_RECEIPT.json','common-neighbor competition counts computed internally forQ/PQ; no full pair-level table persisted'
            return 'PASS_FULL',('bypass/BYPASS_RECEIPT.json' if m=='shortest_bypass_rho' else 'assignee_2016/EXECUTION_RECEIPT.json'),'binary2016whole-network observed boundary; Qundefined when P0'
        if f=='F06':
            if m=='global_betweenness_approximate':return 'NOT_STARTED','','exact2016BC available; no approximate score silently substituted'
            if m in ['bridges','node_removal_connectivity']:return 'PASS_FULL','removal_impact/REMOVAL_RECEIPT.json','exact edge bridge IDs and surviving-node disconnection impact persisted'
            return 'PASS_FULL',('bypass/BYPASS_RECEIPT.json' if m=='alternative_shortest_paths' else 'assignee_2016/EXECUTION_RECEIPT.json'),'exact2016binary observedgraph; articulation is indicator only'
        if f=='F12':
            if m in ['assortative_mixing','structural_equivalence']:return 'NOT_STARTED','','requires explicit feature/role/neighbor similarity definition'
            if m=='knowledge_heterogeneity':return 'PASS_FULL','overlap/F11_EXECUTION_RECEIPT.json','CPC exposure heterogeneity proxy, not actual information content'
            return 'PASS_FULL',('controls/CONTROL_RECEIPT.json' if m in ['association_strength','O_over_E_independence','cosine','Jaccard','inclusion_index'] else 'assignee_2016/NETWORK_DIAGNOSTICS.json'),'whole2016observedgraph; association zero pairs implicit'
    if l in ['CPC_group_projection','CPC_subclass_projection']:
        if m in ['degree','strength','density','open_triads','clustering_closure','constraint_binary','effective_size_binary','efficiency','P','Q','PQ','exclusive_indicator','alternative_two_step_brokers']:
            if m=='alternative_two_step_brokers':return 'PASS_PARTIAL','cpc_pair_quality/PAIR_QUALITY_RECEIPT.json','computed within quality shares; full common-neighbor pair table not persisted'
            if l=='CPC_group_projection':return 'PASS_FULL',('cpc_pair_quality/PAIR_QUALITY_RECEIPT.json' if m in ['P','Q','PQ','exclusive_indicator'] else 'cpc/group_metrics/EXECUTION_RECEIPT.json'),'all163939group nodes; classification-topology interpretation only'
            return 'PASS_FULL','cpc/EXECUTION_RECEIPT.json','all665subclass nodes; separate hierarchy sensitivity'
        return 'NOT_STARTED','','no complete execution of this specific method/variant in this CPC layer'
    return 'NOT_STARTED','','execution not evidenced'

def main():
    registry=[];rows=[]
    for family,methods in FAMILIES.items():
        for method in methods:
            registry.append(dict(family=family,method=method,formula_source_registry='literature/FORMULA_REGISTRY.json',scope='variant-specific source/status must be consulted'))
            for layer in LAYERS:
                status,evidence,reason=route(family,method,layer)
                rows.append(dict(family=family,method=method,layer=layer,status=status,evidence=evidence,reason=reason,
                                 evidence_exists=bool(evidence and (BASE/evidence).exists()),window='2016 unless explicitly stated'))
    with (BASE/'METHOD_VARIANT_LAYER_STATUS.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    (BASE/'REQUESTED_ALGORITHM_REGISTRY.json').write_text(json.dumps(dict(families=12,variants=len(registry),method_layer_cells=len(rows),methods=registry),indent=2))
    print(json.dumps(dict(variants=len(registry),cells=len(rows),missing_pass_evidence=[r for r in rows if r['status'].startswith('PASS') and not r['evidence_exists']])))
if __name__=='__main__':main()
