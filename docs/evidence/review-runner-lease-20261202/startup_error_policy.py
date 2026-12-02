"""Bounded known pre-existing market data warning; every other startup ERROR rejects admission."""
def classify(lines):
    import re
    errors=[s for s in lines if ' ERROR ' in s]
    allowed={'KRW-BLAST','KRW-BONK','KRW-STORJ'}
    markets=[]
    for line in errors:
        logger=line.split(' ERROR ',1)[1].split(' - ',1)[0].strip()
        found=set(re.findall(r'KRW-[A-Z0-9]+',line))
        if (logger!='c.c.exchange.upbit.UpbitRestClient' or len(found)!=1 or not found<=allowed
                or '404' not in line or 'Code not found' not in line):
            raise RuntimeError('STARTUP_ERROR_REQUIRES_REVIEW')
        markets.extend(found)
    if errors and (len(errors)!=3 or set(markets)!=allowed):
        raise RuntimeError('STARTUP_ERROR_REQUIRES_REVIEW')
    return {'startup_error_count':len(errors),'accepted_market404_count':len(errors),'other_startup_error_count':0,
            'warning_markets':sorted(markets),'warning_note':'Pre-existing public market Code not found pattern; root cause remains unconfirmed'}
