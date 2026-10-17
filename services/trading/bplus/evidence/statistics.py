"""Development multiplicity diagnostic, never a strategy approval statistic."""
import math


def holm(pvalues):
    if not pvalues or any(type(p) not in (int,float) or not math.isfinite(p) or not 0<=p<=1 for p in pvalues):raise ValueError('FINITE_PROBABILITY_LIST_REQUIRED')
    order=sorted(range(len(pvalues)),key=lambda i:pvalues[i]);adjusted=[0.]*len(order);running=0.
    for rank,i in enumerate(order):
        running=max(running,min(1.,(len(order)-rank)*pvalues[i]));adjusted[i]=running
    return adjusted


def fold_sign_diagnostic(candidates):
    results=[]
    for key,fold_pnl in candidates:
        if not fold_pnl or any(not math.isfinite(p) for p in fold_pnl):raise ValueError('FINITE_FOLD_PNL_REQUIRED')
        nonzero=[p for p in fold_pnl if p!=0];n=len(nonzero);wins=sum(p>0 for p in nonzero)
        p=sum(math.comb(n,i) for i in range(wins,n+1))/2**n if n else 1.
        results.append({'key':key,'cost2_positive_folds':wins,'nonzero_folds':n,'one_sided_fold_sign_p':p})
    adjusted=holm([x['one_sided_fold_sign_p'] for x in results])
    for r,p in zip(results,adjusted):r.update(holm_adjusted_p=p,reject_at_05=p<.05)
    return {'method':'ONE_SIDED_FOLD_SIGN_PLUS_HOLM','candidates':results,'family_size':len(results),
      'assumptions':'Sign test requires independent symmetric-null fold outcomes; adjacent market folds need not satisfy this.',
      'validated_statistical_significance':False,'selection_rule':'DIAGNOSTIC_ONLY_NO_APPROVAL',
      'execution_permitted':False}
