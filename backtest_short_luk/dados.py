"""Baixa barras diárias de todo o mercado e a classificação setorial. Uso: python dados.py PASTA_CACHE"""
import sys,json,time,pickle
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import requests,pandas as pd,numpy as np
C=Path(sys.argv[1]);C.mkdir(parents=True,exist_ok=True);B='https://api.massive.com';S=requests.Session()
S.mount('https://',requests.adapters.HTTPAdapter(pool_maxsize=40))
def get(u,**p):
    for k in range(6):
        try:
            r=S.get(u,params=p,timeout=60)
            if r.status_code==200:return r.json()
            if r.status_code==404:return {}
        except requests.RequestException:pass
        time.sleep(1.5**k)
    raise RuntimeError(u)
def tickers():
    o={}
    for ty in('CS','ADRC'):
        for a in('true','false'):
            u,p=B+'/v3/reference/tickers',dict(type=ty,active=a,market='stocks',limit=1000)
            while u:
                j=get(u,**p);[o.__setitem__(x['ticker'],ty) for x in j.get('results',[])];u,p=j.get('next_url'),{}
    return o
def dia(d):return d,[(x['T'],x['o'],x['h'],x['l'],x['c'],x['v']*x.get('vw',x['c'])) for x in get(f'{B}/v2/aggs/grouped/locale/us/market/stocks/{d}',adjusted='true').get('results',[])]
if __name__=='__main__':
    tk=tickers();print('tickers',len(tk))
    ds=[x.strftime('%Y-%m-%d') for x in pd.bdate_range('2021-12-29','2026-12-24')]
    with ThreadPoolExecutor(24) as ex:R=[r for r in ex.map(dia,ds) if r[1]]
    D=[r[0] for r in R];ok=sorted({x[0] for r in R for x in r[1] if x[0] in tk}|{'QQQ'});J={t:i for i,t in enumerate(ok)}
    A=np.full((5,len(D),len(ok)),np.nan)
    for i,(d,l) in enumerate(R):
        for x in l:
            j=J.get(x[0])
            if j is not None:A[:,i,j]=x[1:]
    dv=pd.DataFrame(A[4]).rolling(20,min_periods=15).mean().max().values
    liq=[t for t in ok if dv[J[t]]>=20e6]
    def sic(t):return t,(get(f'{B}/v3/reference/tickers/{t}').get('results') or {}).get('sic_code')
    def sic2(t):
        r=sic(t)
        if r[1]:return r
        for d in ('2025-06-02','2024-01-02','2022-06-01'):
            s=(get(f'{B}/v3/reference/tickers/{t}',date=d).get('results') or {}).get('sic_code')
            if s:return t,s
        return t,None
    with ThreadPoolExecutor(24) as ex:SIC=dict(ex.map(sic2,liq))
    ix=[J[t] for t in liq]+([J['QQQ']] if 'QQQ' not in liq else [])
    pickle.dump(dict(D=D,T=[ok[i] for i in ix],A=A[:,:,ix],SIC=SIC),open(C/'diario.pkl','wb'))
    print('dias',len(D),D[0],D[-1],'liquidas',len(ix),'sem setor',sum(v is None for v in SIC.values()))
