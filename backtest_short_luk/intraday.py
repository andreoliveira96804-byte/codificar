"""Velas de 5 min do pregão regular nos dias candidatos. python intraday.py CACHE PARTE TOTAL"""
import sys,pickle,datetime as dt,zoneinfo,numpy as np
from concurrent.futures import ThreadPoolExecutor
from sinais import monta
from dados import get,B
NY=zoneinfo.ZoneInfo('America/New_York')
def lista(m):
    u=m['uni'].values;A=m['A'].values;C=m['C'].values;q=m['q'][:,None];L={s:x.values for s,x in m['loc'].items()}
    return np.argwhere(u&(L[21]|(A&C&q)|((L[9]|L[50])&A&q)))
if __name__=='__main__':
    c,p,k=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]);m=monta(c);D,T=m['d']['D'],m['d']['T'];X=lista(m)[p::k]
    def um(ij):
        i,j=ij;d=D[i];r=get(f'{B}/v2/aggs/ticker/{T[j]}/range/5/minute/{d}/{d}',adjusted='true',limit=50000).get('results',[])
        a=int(dt.datetime.fromisoformat(d+'T09:30').replace(tzinfo=NY).timestamp()*1000);out=np.full((78,4),np.nan,np.float32)
        for x in r:
            b=(x['t']-a)//300000
            if 0<=b<78:out[b]=(x['o'],x['h'],x['l'],x['c'])
        return out
    with ThreadPoolExecutor(32) as ex:V=np.stack(list(ex.map(um,X)))
    np.savez_compressed(f'{c}/m5_{p}.npz',X=X,V=V);print(p,len(X),'vazios',int(np.isnan(V[:,:,3]).all(1).sum()))
