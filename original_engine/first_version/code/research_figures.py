"""Exportable figures from actual 2016 outputs; no inferential claims."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
BASE=Path(__file__).parent;OUT=BASE/'figures'

def main():
    OUT.mkdir(exist_ok=True)
    d=pd.read_parquet(BASE/'assignee_2016'/'NODE_LEVEL_METRIC_COMPARISON.parquet')
    p=d[d.P>0]
    cov=pd.read_csv(BASE/'assignee_2016'/'CONSTRAINT_VARIANCE_DECOMPOSITION.csv')
    fig,ax=plt.subplots(1,3,figsize=(14,5.4),constrained_layout=True)
    a=d[d.degree>0]
    sc=ax[0].scatter(a.P,a.effective_size,c=a.degree,s=9,alpha=.6,cmap='viridis',rasterized=True)
    ax[0].set(xscale='symlog',yscale='log',xlabel='Open alter pairs P (symlog)',ylabel='Effective size (log)',title='A. Related through degree\n6,153 nonisolates')
    fig.colorbar(sc,ax=ax[0],label='Degree',shrink=.7)
    ax[1].scatter(p.P,p.Q,s=10,alpha=.6,color='#315b9c',rasterized=True)
    ax[1].set(xscale='log',xlabel='Opportunity volume P (log)',ylabel='Mean exclusivity Q',title='B. Opportunity and exclusivity\n1,284 P-positive nodes',ylim=(0,1.03))
    pops=['nonisolates','degree_ge2','P_positive'];labels=['Nonisolates\nn=6,153','Degree >=2\nn=2,333','P>0\nn=1,284']
    terms=[f'js{i}' for i in range(1,8)];names=['Inverse degree','Tie concentration','Covariance','Balanced triadic','Indirect triadic','Shadow ego','Quadriad']
    bottompos=np.zeros(3);bottomneg=np.zeros(3)
    colors=plt.get_cmap('tab10').colors
    for j,(term,name) in enumerate(zip(terms,names)):
        vals=np.array([cov[(cov.population==pop)&(cov.term==term)].share.iloc[0] for pop in pops])*100
        bottom=np.where(vals>=0,bottompos,bottomneg)
        ax[2].bar(range(3),vals,bottom=bottom,color=colors[j],label=name)
        bottompos+=np.maximum(vals,0);bottomneg+=np.minimum(vals,0)
    ax[2].axhline(0,color='black',linewidth=.6)
    ax[2].set(xticks=range(3),xticklabels=labels,ylabel='Cov(term, C) / Var(C), percent',title='C. Population changes attribution')
    ax[2].legend(fontsize=7,loc='upper center',bbox_to_anchor=(.5,-.17),ncol=2)
    for suffix in ['png','svg','pdf']:fig.savefig(OUT/f'2016_assignee_construct_diagnostics.{suffix}',dpi=220)
    plt.close(fig)
    (OUT/'FIGURE_RECEIPT.json').write_text(json.dumps(dict(status='GENERATED_FROM_ACTUAL_OUTPUTS',source_node_rows=len(d),panel_A=6153,panel_B=1284,
        covariance_source='assignee_2016/CONSTRAINT_VARIANCE_DECOMPOSITION.csv',
        note='Binary 2016 assignee only. Scatter panels are descriptive; covariance shares may be negative. ES and P are algebraically linked conditional on degree. No significance/causal claim.'),indent=2))
    print(OUT)
if __name__=='__main__':main()
