"""Condições diárias (só com dados da véspera) e lista de candidatos."""
import pickle,numpy as np,pandas as pd
def carrega(c):
    d=pickle.load(open(f'{c}/diario.pkl','rb'));T=d['T'];o,h,l,cl,dv=[pd.DataFrame(x,columns=T) for x in d['A']]
    return d,o,h,l,cl,dv
def monta(c):
    d,o,h,l,cl,dv=carrega(c);T=d['T'];n=len(d['D'])
    # nova série depois de 10+ pregões sem negócio (ticker reaproveitado)
    val=cl.notna().values;idade=np.zeros(val.shape,int);falta=np.zeros(val.shape[1],int);cont=np.zeros(val.shape[1],int)
    ini=np.zeros(val.shape,bool)
    for i in range(n):
        novo=val[i]&(falta>=10);ini[i]=novo|(val[i]&(cont==0));cont=np.where(novo,1,cont+val[i]);falta=np.where(val[i],0,falta+1);idade[i]=cont
    def ema(s):
        a=2/(s+1);e=np.full(cl.shape,np.nan);v=cl.values;p=np.full(v.shape[1],np.nan)
        for i in range(n):
            p=np.where(ini[i],v[i],np.where(val[i],a*v[i]+(1-a)*p,p));e[i]=p
        return pd.DataFrame(e,columns=T).where(idade>=s)
    E={s:ema(s) for s in(9,21,50,150)}
    pc=cl.ffill(limit=9).shift();tr=np.maximum(h-l,np.maximum((h-pc).abs(),(l-pc).abs()))
    atr=tr.rolling(14,min_periods=10).mean();adr=(h/l-1).rolling(20,min_periods=15).mean();dm=dv.rolling(20,min_periods=15).mean()
    P=lambda x:x.shift()
    uni=(P(dm)>=100e6)&(P(adr)>=.04)&(idade>=151);uni['QQQ']=False
    A=(cl<E[50])&(E[50]<E[150])&(E[9]<E[21])&(E[21]<E[21].shift(5))
    q=(cl['QQQ']<E[21]['QQQ']).shift(fill_value=False).values
    # setor
    s4={t:d['SIC'].get(t) for t in T};liq=(dm>=20e6)&E[50].notna();ab=(cl<E[50]).where(liq);r63=(cl/cl.shift(63)-1).where(liq)
    G4,G2={},{}
    for t,s in s4.items():
        if s:G4.setdefault(s,[]).append(t);G2.setdefault(s[:2],[]).append(t)
    frac=pd.DataFrame(np.nan,index=cl.index,columns=T);med=frac.copy()
    ag=lambda g:(ab[g].astype(float).mean(axis=1),r63[g].median(axis=1),ab[g].notna().sum(axis=1))
    a2={k:ag(g) for k,g in G2.items()};fr,me={},{}
    for s,g in G4.items():
        f,m,k=ag(g);f2,m2,_=a2[s[:2]];f=f.where(k>=5,f2);m=m.where(k>=5,m2)
        for t in g:fr[t]=f;me[t]=m
    frac=pd.DataFrame(fr).reindex(columns=T);med=pd.DataFrame(me).reindex(columns=T)
    Cc=(frac>=.6)&((cl/cl.shift(63)-1)<med)
    f=dict(A=P(A.astype(float))==1,C=P(Cc.astype(float))==1);k=P(atr)
    loc={s:(P(cl)<P(E[s]))&(h>=P(E[s])-.25*k) for s in E if s<150}
    return dict(d=d,o=o,h=h,l=l,c=cl,E=E,atr=atr,uni=uni,q=q,loc=loc,**f)
if __name__=='__main__':
    import sys;m=monta(sys.argv[1]);u=m['uni'].values;A=m['A'].values;C=m['C'].values;q=m['q'][:,None]
    print('universo dia-ação',u.sum(),'média/dia',u.sum(1)[160:].mean(),'dias QQQ fraco',m['q'].mean())
    for s in(9,21,50):
        L=m['loc'][s].values;print(s,'local',(u&L).sum(),'+A',(u&L&A).sum(),'+A+B',(u&L&A&q).sum(),'+A+B+C',(u&L&A&q&C).sum())
    any_=m['loc'][9].values|m['loc'][21].values|m['loc'][50].values
    print('qualquer local',(u&any_).sum(),'ABC sem local',(u&A&C&q).sum(),'uniao',(u&(any_|(A&C&q))).sum())
