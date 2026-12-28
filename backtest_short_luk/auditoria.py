"""Refaz operações sorteadas do zero, com download novo e código separado, e passa os shorts narrados pelas regras."""
import sys,datetime as dt,zoneinfo,pandas as pd,numpy as np,re
from concurrent.futures import ThreadPoolExecutor
from dados import get,B
t=pd.read_csv('operacoes.csv');NY=zoneinfo.ZoneInfo('America/New_York');am=t.sample(150,random_state=3)
def um(r):
    d0=dt.date.fromisoformat(r.data);dly=get(f'{B}/v2/aggs/ticker/{r.ticker}/range/1/day/2021-12-29/{d0+dt.timedelta(12)}',adjusted='true',limit=50000)['results']
    x=pd.DataFrame(dly);x.index=[dt.datetime.fromtimestamp(a/1000,NY).date().isoformat() for a in x.t];p=x[x.index<r.data];e=p.c.ewm(span=21,adjust=False).mean().iloc[-1]
    pc=p.c.shift();a=pd.concat([p.h-p.l,(p.h-pc).abs(),(p.l-pc).abs()],axis=1).max(axis=1).tail(14).mean()
    m=[b for b in get(f'{B}/v2/aggs/ticker/{r.ticker}/range/5/minute/{r.data}/{r.data}',adjusted='true',limit=50000)['results'] if dt.time(9,30)<=dt.datetime.fromtimestamp(b['t']/1000,NY).time()<dt.time(16)]
    top=0;en=None
    for k in range(1,len(m)-1):
        top=max(x_['h'] for x_ in m[:k+1]);h=dt.datetime.fromtimestamp(m[k]['t']/1000,NY).time()
        if top>e+a:return r.ticker,r.data,'passou'
        if top>=e-.25*a and dt.time(9,45)<=h<=dt.time(15,30) and m[k]['c']<m[k-1]['l'] and .003<=top/m[k+1]['o']-1<=.03:en=k+1;break
    if en is None:return r.ticker,r.data,'sem entrada'
    pe=m[en]['o'];ex=None
    for b in m[en:]:
        if b['h']>=top:ex=max(top,b['o']);break
    fut=x[x.index>=r.data]
    if ex is None:
        ex=fut.c.iloc[0]
        for b in fut.iloc[1:3].itertuples():
            if b.h>=top:ex=max(top,b.o);break
            ex=b.c
    return r.ticker,r.data,abs(pe/r.entrada-1)<1e-3 and abs(ex/r.saida-1)<1e-3,pe,r.entrada,ex,r.saida
with ThreadPoolExecutor(16) as ex:R=list(ex.map(um,am.itertuples()))
print('iguais',sum(r[2] is True or r[2]==True for r in R),'de',len(R));print([r for r in R if not(r[2]==True)][:8])
from sinais import monta
m=monta(sys.argv[1]);D={d:i for i,d in enumerate(m['d']['D'])};T=set(m['d']['T'])
S=sorted({tuple(x.split()[:2]) for x in open(sys.argv[2]).read().split(';')});G={tuple(x.split()[:2]):0 for x in open(sys.argv[2]).read().split(';')}
for x in open(sys.argv[2]).read().split(';'):a,b,c=x.split();G[(a,b)]=max(G[(a,b)],float(c))
L=[]
for k,d in S:
    if k in T:i=D[d];L.append(dict(k=k,d=d,g=G[(k,d)]>1,U=m['uni'][k][i],A=m['A'][k][i],B=m['q'][i],C=m['C'][k][i],Loc=m['loc'][21][k][i]))
L=pd.DataFrame(L);L['tudo']=L[['U','A','B','C','Loc']].all(axis=1);print('ações dele',len(L),L[['U','A','B','C','Loc','tudo']].sum().to_dict());print(L.groupby('g')[['U','A','B','C','Loc','tudo']].mean().round(2),L.g.value_counts().to_dict())
w=t.merge(L[L.tudo],left_on=['ticker','data'],right_on=['k','d']);print(w[['ticker','data','R']])
