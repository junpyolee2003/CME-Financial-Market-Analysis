"""Futures-only admission and Black-76 analytics for an entitled adapter.
No quotes, chains, observed Greeks or dealer positions are synthesized.
"""
from math import exp, log, sqrt, erf, pi, isfinite
import re
ROOTS={'NQ':('NQ','MNQ'),'GC':('GC','MGC'),'SI':('SI','SIL'),'CL':('CL','MCL'),'NG':('NG','MNG')}


def validate_identity(asset, underlying):
    roots=ROOTS.get(asset.upper(),())
    if not any(re.fullmatch(re.escape(root)+r'(?:[FGHJKMNQUVXZ]\d{1,4})?',underlying.upper()) for root in roots):
        raise ValueError('Verified matching CME futures root/contract required; ETF/index substitutes prohibited')


def black76(future,strike,years,rate,volatility,option_type):
    """European futures-option value; delta/gamma per futures unit; vega per 1.0 vol."""
    if not all(isfinite(v) for v in (future,strike,years,rate,volatility)) or min(future,strike,years,volatility)<=0 or option_type not in ('C','P'): raise ValueError('Invalid Black-76 input')
    sign=1 if option_type=='C' else -1
    n=lambda x:(1+erf(x/sqrt(2)))/2
    d1=(log(future/strike)+volatility**2*years/2)/(volatility*sqrt(years));d2=d1-volatility*sqrt(years)
    discount=exp(-rate*years);density=exp(-d1*d1/2)/sqrt(2*pi)
    price=discount*sign*(future*n(sign*d1)-strike*n(sign*d2))
    return {'price':price,'delta':discount*sign*n(sign*d1),'gamma':discount*density/(future*volatility*sqrt(years)),
            'vega':discount*future*density*sqrt(years),'theta_per_year':rate*price-discount*future*density*volatility/(2*sqrt(years)),
            'rho':-years*price,'classification':'DERIVED','model':'BLACK_76_EUROPEAN_ASSUMPTION',
            'dealer_gamma_sign':None}


def implied_volatility(price,future,strike,years,rate,option_type):
    low,high=1e-8,5.0
    floor=exp(-rate*years)*max((future-strike)*(1 if option_type=='C' else -1),0)
    if not isfinite(price) or price<=floor or price>=black76(future,strike,years,rate,high,option_type)['price']: return None
    for _ in range(100):
        mid=(low+high)/2
        if black76(future,strike,years,rate,mid,option_type)['price']>price: high=mid
        else: low=mid
    return (low+high)/2
