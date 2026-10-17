"""Bounded deterministic numeric extraction; NOT trained NLP or a probability.

Consumes permitted text locally, retains spans/hashes rather than redistributing
raw articles. Reaction outcomes are a separate label table, never features.
"""
import re,hashlib,math
from datetime import timedelta
from ..evidence.asof import utc,digest

VERSION='gold.numeric.rules.v1'
NUMBER=r'(?P<value>[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(?P<unit>%|bps|billion|million|thousand|bn|mln|k)?'
CATEGORIES={'INFLATION':r'\b(cpi|pce|inflation)\b','EMPLOYMENT':r'\b(payrolls?|nfp|unemployment|jobs)\b',
 'FOMC':r'\b(fomc|federal reserve|fed rate)\b','EARNINGS':r'\b(eps|earnings|revenue|guidance)\b',
 'ENERGY':r'\b(wti|oil|natural gas|lng|eia|inventory)\b','RATES_DOLLAR':r'\b(yield|treasury|dxy|dollar)\b',
 'METALS':r'\b(gold|silver)\b','AI_CAPEX':r'\b(ai capex|capital expenditure|data cent(?:er|re))\b'}


def extract(headline,body,*,published_at,received_at,corrected_at=None,asof,source_hash,origin='UNKNOWN'):
    if not isinstance(headline,str) or not isinstance(body,str) or max(len(headline),len(body))>16000:raise ValueError('BOUNDED_TEXT_REQUIRED')
    if not re.fullmatch('[a-f0-9]{64}',source_hash) or hashlib.sha256(body.encode()).hexdigest()!=source_hash:raise ValueError('BODY_HASH_REQUIRED')
    now=utc(asof);pub=utc(published_at);received=utc(received_at) if received_at else None;corrected=utc(corrected_at) if corrected_at else pub
    if received and received<pub:raise ValueError('RECEIPT_BEFORE_PUBLICATION')
    if corrected_at and received and corrected<received:raise ValueError('CORRECTION_BEFORE_RECEIPT')
    available=max(pub,received or pub,corrected)
    visible=received is not None and available<=now
    spans=[];by_text={}
    # Explicit "actual" and "expected/consensus" anchors only; dates, article
    # importance and prices in unrelated sentences are not macro surprises.
    for label,text in [('HEADLINE',headline),('TELEGRAM_BODY',body)]:
        facts={}
        for field,anchor in [('actual',r'\bactual\s*[:=]?\s*\$?'),('consensus',r'\b(?:expected|consensus|est\.)\s*[:=]?\s*\$?')]:
            matches=list(re.finditer(anchor+NUMBER,text,re.I))
            if len(matches)==1:
                m=matches[0];value=float(m['value'].replace(',',''));unit=(m['unit'] or 'UNSPECIFIED').lower()
                spans.append({'field':field,'value':value,'unit':unit,'start':m.start('value'),'end':m.end(),'text_source':label})
                facts[field]=(value,unit)
        by_text[label]=facts
    h,b=by_text['HEADLINE'],by_text['TELEGRAM_BODY'];conflict=any(k in b and b[k]!=v for k,v in h.items())
    neg=lambda t:bool(re.search(r'\b(no|not|denies|denied|false|retracted)\b',t,re.I))
    if neg(headline)!=neg(body):conflict=True
    facts=b or h;actual=facts.get('actual');consensus=facts.get('consensus');surprise=None
    if actual and consensus and actual[1]==consensus[1] and actual[1]!='unspecified' and not conflict:
        surprise=actual[0]-consensus[0]
    text=headline+'\n'+body;categories=sorted(k for k,pattern in CATEGORIES.items() if re.search(pattern,text,re.I))
    # Scope is explicit: unobserved or contradictory extraction exposes no value.
    result={'version':VERSION,'source_hash':source_hash,'origin':origin,'available_at':available.isoformat(),
      'categories':categories if visible else [],'evidence':spans if visible else [],'surprise':surprise if visible else None,
      'actual':actual[0] if visible and actual and not conflict else None,
      'consensus':consensus[0] if visible and consensus and not conflict else None,
      'context_conflict':conflict if visible else None,'missing':not visible or not(actual and consensus) or conflict,
      'direction_probability':None,'decision':'NO_TRADE','reason':'CONTEXT_CONFLICT' if visible and conflict else 'UNVALIDATED_RULE_EXTRACTION' if visible else 'NEWS_UNAVAILABLE',
      'execution_permitted':False}
    return {**result,'extraction_hash':digest(result)}


def reaction_labels(prices,events,*,asof):
    """Exact complete MNQ minute paths after availability; no calendar fill.

    Event clock may be publication+buffer for a release study, explicitly not a
    measured news receipt. Reference is last completed bar at availability.
    """
    now=utc(asof);index={};previous=None
    for row in prices:
        t=utc(row['decision_time_utc'])
        if previous is not None and t<=previous:raise ValueError('SORTED_UNIQUE_PRICE_TIME_REQUIRED')
        if not re.fullmatch(r'MNQ[FGHJKMNQUVXZ]\d{2}',row['contract']):raise ValueError('MNQ_TARGET_ONLY')
        if not math.isfinite(float(row['close'])) or float(row['close'])<=0:raise ValueError('POSITIVE_FINITE_PRICE')
        index[t]=row;previous=t
    results=[];seen={}
    for e in events:
        identity=e['event_id'];clock=(e['published_at'],e['available_at'])
        if identity in seen:
            if seen[identity]!=clock:raise ValueError('CONFLICTING_EVENT_CLOCK')
            continue
        seen[identity]=clock;pub=utc(e['published_at']);available=utc(e['available_at'])
        if available<pub:raise ValueError('BACKDATED_EVENT_AVAILABILITY')
        anchor=available.replace(second=0,microsecond=0)
        base=index.get(anchor)
        for horizon in (1,5,15,30,60):
            end=anchor+timedelta(minutes=horizon);path=[index.get(anchor+timedelta(minutes=i)) for i in range(horizon+1)]
            valid=base is not None and end<=now and all(r and r['contract']==base['contract'] and r['segment_id']==base['segment_id'] for r in path)
            results.append({'event_id':identity,'horizon_minutes':horizon,'reference_bar_utc':anchor.isoformat(),
              'label_end_utc':end.isoformat(),'label_available_at':end.isoformat(),'return':float(path[-1]['close'])/float(base['close'])-1 if valid else None,
              'missing':not valid,'event_source_hash':e['source_hash'],'clock_basis':e['clock_basis'],
              'source_class':'OUTCOME_LABEL_NOT_FEATURE','execution_permitted':False})
    return results


def extract_gold_item(item,bridge_row,*,asof):
    """Bind permitted original text to the existing classified Gold bridge.

    Gold classification/store/recovery times remain availability constraints.
    Body is processed locally and never returned in this numeric contract.
    """
    from .gold import normalize,FIELDS
    row=normalize({k:v for k,v in bridge_row.items() if k in FIELDS})
    if (item.get('id')!=row.get('id') or item.get('headline')!=row['headline'] or
            not isinstance(item.get('body'),str) or hashlib.sha256(item['body'].encode()).hexdigest()!=row['bodyHash']):
        raise ValueError('GOLD_ORIGINAL_TEXT_IDENTITY_REQUIRED')
    available=row['available_at'];visible=available is not None and utc(available)<=utc(asof)
    result=extract(row['headline'],item['body'],published_at=row['publishedAt'],
        received_at=row.get('receivedAt') if visible else None,corrected_at=row.get('correctedAt'),
        asof=asof,source_hash=row['bodyHash'],origin=row['originMode'])
    result.pop('extraction_hash');result.update(available_at=available,gold_record_hash=row['record_hash'],
        revision=row['revision'],revision_history=row['revisionHistory'],upstream_commit=row['upstreamCommit'])
    return {**result,'extraction_hash':digest(result)}
