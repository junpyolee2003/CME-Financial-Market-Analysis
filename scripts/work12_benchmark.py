"""Actual bounded multi-model WFO training/backtest; research outputs only."""
import argparse,hashlib,inspect,json,shutil
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from services.trading.bplus.work12.pipeline import *
from services.trading.bplus.work12.reference import baselines

ROOT=Path(__file__).resolve().parents[1]

def extract_safe(source,dest):
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=False)
    with ZipFile(source)as z:
        if sum(x.file_size for x in z.infolist())>1024**3:raise ValueError('INPUT_ARCHIVE_TOO_LARGE')
        for info in z.infolist():
            path=(dest/info.filename).resolve()
            if dest.resolve()not in path.parents or info.file_size>256*1024**2 or (info.external_attr>>16)&0o170000==0o120000:raise ValueError('UNSAFE_ARCHIVE_PATH')
            z.extract(info,dest)

def resolve_data(source,out):
    source=Path(source)
    if source.is_file():
        dest=Path(out)/'sources'
        if not dest.exists():extract_safe(source,dest)
    elif (source/'news/history').is_dir():return source
    else:
        dest=Path(out)/'sources'
        if not dest.exists():shutil.copytree(source,dest)
    history=dest/'news/history'
    if not history.exists():extract_safe(dest/'news/telegram_2023_2025_two_channels.zip',history)
    return dest

def guard(out,data,limit):
    manifest_path=Path(out)/'data_manifest.json'
    value={'dataset_manifest_sha256':sha(manifest_path),'model_code_sha256':sha(ROOT/'services/trading/bplus/work12/models.py'),
      'fit_code_sha256':hashlib.sha256((inspect.getsource(fit_price)+inspect.getsource(train_fold)).encode()).hexdigest(),
      'limit':limit,'folds':FOLDS,'families':FAMILIES,'seed':SEED}
    path=Path(out)/'RUN_GUARD.json'
    if path.exists()and json.loads(path.read_text())!=json.loads(json.dumps(value)):
        raise ValueError('DATA_OR_TRAINING_CODE_CHANGED_USE_NEW_OUTPUT_DIRECTORY')
    dump(path,value)

def protocol():
    return {'version':VERSION,'seed':SEED,'families':FAMILIES,'folds':FOLDS,'A_minutes':AH,'B_days':BH,'C':'OOF A30 vs B5/B20 risk-normalized selector; cross-meta OOF for D',
      'news':['P','F validation-only 0/.25/.5/.75/1','D OOF learned gate'],'entry_minutes':[5,15],'risk_stop_atr':[1.5,2.],'target_stop_ratio':2,
      'contracts':1,'initial_equity_usd':100000,'max_trade_risk_usd':1000,'session_loss_usd':1000,'hard_loss_usd':10000,
      'risk_policy':'NEW_RESEARCH_POLICY_NOT_ORIGINAL_WORK10','cost_points_base':2,'cost_multipliers':[1,2,4],'default_news_delay_minutes':5,
      'delay_stress':[0,5,15,30],'minimum_price_probability_margin':.005,'zero_news_weight':'P_PROBABILITY_AND_P_THRESHOLD',
      'selection':'canonical validation sequential mean R then net; min trades, otherwise fixed .53','threshold_grid':THRESHOLDS,
      'configurations':756,'comparison':'retrospective WFO,2025 exposed, no independent approval','execution_permitted':False}

def package(out,include_all_signals=False):
    out=Path(out);release=out/'release';release.mkdir(exist_ok=True);dest=release/'Work12_MNQ_Research'
    dest.mkdir(exist_ok=False)
    for name in ('models','predictions','selection','trades','equity','figures'):
        if (out/name).exists():shutil.copytree(out/name,dest/name,ignore=shutil.ignore_patterns('__pycache__'))
    if (out/'signals').exists():
        (dest/'signals').mkdir();ids=set()
        for name in ('top_candidates.csv','top_by_cost4_sharpe.csv','conditional_cohort_candidates.csv'):
            if (out/name).exists():ids.update(pd.read_csv(out/name).candidate_id)
        available=list((out/'signals').glob('*.pkl.gz'))
        chosen=available if include_all_signals else[p for p in available if p.name.removesuffix('.pkl.gz')in ids]
        for p in chosen:shutil.copyfile(p,dest/'signals'/p.name)
        dump(dest/'SIGNAL_EXPORT.json',{'all_trade_logs_and_experiments_included':True,'available_signal_caches':len(available),'exported_signal_caches':len(chosen),
           'scope':'All models/predictions/trades/equity; redundant per-config signal caches exported for top/conditional/stress references by default',
           'rebuild_all':'run evaluate from the original input with the supplied predictions/selection; or --include-all-signals when packaging'})
    for p in out.iterdir():
        if p.is_file()and p.suffix in ('.csv','.json','.md','.html','.xml','.log')and p.name!='data_manifest_private.json':shutil.copyfile(p,dest/p.name)
    shutil.copytree(ROOT/'services/trading',dest/'services/trading',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    if (ROOT/'data/raw').exists():shutil.copytree(ROOT/'data/raw',dest/'data/raw')
    (dest/'scripts').mkdir();shutil.copyfile(__file__,dest/'scripts/work12_benchmark.py')
    for name in ('requirements-work12.txt',):shutil.copyfile(ROOT/name,dest/name)
    readme=ROOT/'docs/competition2026/work12/README.md'
    if readme.exists():shutil.copyfile(readme,dest/'README.md')
    files={str(p.relative_to(dest)):sha(p)for p in sorted(dest.rglob('*'))if p.is_file()}
    dump(dest/'MANIFEST.json',{'version':VERSION,'files':files,'execution_permitted':False})
    archive=release/'Work12_MNQ_Trained_Models_Backtests_2026-10-18.zip'
    with ZipFile(archive,'x',ZIP_DEFLATED,compresslevel=3)as z:
        for p in sorted(dest.rglob('*')):
            if p.is_file():z.write(p,str(p.relative_to(dest)))
    receipt={'path':str(archive.resolve()),'sha256':sha(archive),'bytes':archive.stat().st_size,'content_files':len(files)}
    dump(out/'package_receipt.json',receipt);return receipt

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--data-root',required=True);p.add_argument('--out',required=True)
    p.add_argument('--stage',choices=['all','prepare','train','evaluate','extras','report','package'],default='all');p.add_argument('--resume',action='store_true')
    p.add_argument('--workers',type=int,default=2);p.add_argument('--max-fit-rows',type=int,default=20000);p.add_argument('--final-refit',action='store_true')
    p.add_argument('--include-all-signals',action='store_true')
    a=p.parse_args();out=Path(a.out)
    if out.exists()and not a.resume:raise FileExistsError('USE_NEW_OUTPUT_DIRECTORY_OR_EXPLICIT_RESUME')
    out.mkdir(parents=True,exist_ok=True);data=resolve_data(a.data_root,out)
    m,d,x,n,nf,axis=prepare(data,ROOT,out);guard(out,data,a.max_fit_rows)
    if not(out/'protocol.json').exists():dump(out/'protocol.json',protocol())
    if a.stage in ('all','train'):train_all(FOLDS,FAMILIES,out,a.max_fit_rows,a.workers)
    if a.stage in ('all','evaluate'):evaluate(FOLDS,FAMILIES,m,x,nf,out);baselines(m,x,out,FOLDS)
    if a.stage in ('all','extras'):
        from services.trading.bplus.work12.extras import corrected_risk_heads,data_quality,reproduce,axis_ablation,daily_only_ablation,final_refit,price_context_control
        from services.trading.bplus.work12.analysis import tables,latency,inference_examples,news_training_usage,standalone_years,gap_decomposition,conditional_costs
        corrected_risk_heads(d,out);data_quality(data,m,d,out);reproduce(out,x,d);axis_ablation(m,x,axis,out,'core11');axis_ablation(m,x,axis,out);daily_only_ablation(data,d,out)
        _,top=tables(out);price_context_control(m,x,nf,out);news_training_usage(out,x,nf,n);standalone_years(out,m,top);gap_decomposition(out);conditional_costs(out,m,nf)
        coverage=json.loads((out/'data_manifest.json').read_text())['news'];latency(out,m,x,n,coverage,top);inference_examples(out,x,d,nf)
        if a.final_refit:final_refit(d,x,nf,out)
    if a.stage in ('all','report'):
        from services.trading.bplus.work12.analysis import report
        from services.trading.bplus.work12.visuals import build_dashboard
        report(out);build_dashboard(out)
    if a.stage in ('all','package'):print(json.dumps(package(out,a.include_all_signals),indent=2))

if __name__=='__main__':main()
