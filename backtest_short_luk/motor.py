"""Simula o short na resistência e gera as comparações. python motor.py CACHE"""
import sys,json,numpy as np,pandas as pd
from pathlib import Path
from sinais import monta
c=sys.argv[1];m=monta(c);D=np.array(m['d']['D']);T=m['d']['T'];N=len(D)
z=[np.load(f) for f in sorted(Path(c).glob('m5_*.npz'))];X=np.concatenate([a['X'] for a in z]);V=np.concatenate([a['V'] for a in z]).astype(float)
O,H,L,Cl=[m[k].values for k in 'ohlc'];ATR=m['atr'].values;E={s:e.values for s,e in m['E'].items()}
flag=dict(A=m['A'].values,C=m['C'].values,U=m['uni'].values);Q=m['q'];LOC={s:x.values for s,x in m['loc'].items()}
def entra(i,j,v,s,smax):
    """s = média-alvo; None = sem exigir resistência. Devolve preço, stop e barra de entrada."""
    k=ATR[i-1,j];nv=E[s][i-1,j] if s else None;hi=-np.inf;toque=s is None;ant=None
    for b in range(78):
        o,h,l,x=v[b]
        if x!=x:continue
        hi=max(hi,h)
        if s:
            if hi>nv+k:return None
            toque=toque or hi>=nv-.25*k
        if toque and 3<=b<=72 and ant is not None and x<ant:
            n=b+1
            while n<78 and v[n,3]!=v[n,3]:n+=1
            if n>=78:return None
            p=v[n,0];d=hi/p-1
            if .003<=d<=smax:return p,hi,n
        ant=l
    return None
def sai(i,j,v,p,st,n,modo):
    """Devolve (preço de saída, bateu stop, índice do dia)."""
    a=v[n:];hit=a[:,1]>=st
    if modo=='alvo3R':
        al=p-3*(st-p);g=a[:,2]<=al
        if g.any() and (not hit.any() or g.argmax()<hit.argmax()):return al,False,i
    if hit.any():return max(st,a[hit.argmax(),0]),True,i
    lim={'d1':1,'d3':3,'d5':5,'ema9':40,'alvo3R':3}[modo];ult=Cl[i,j] if Cl[i,j]==Cl[i,j] else a[~np.isnan(a[:,3])][-1,3];f=i
    if lim==1:return ult,False,i
    for q in range(1,lim):
        t=i+q
        if t>=N or Cl[t,j]!=Cl[t,j]:break
        if H[t,j]>=st:return max(st,O[t,j]),True,t
        if modo=='alvo3R' and L[t,j]<=al:return min(al,O[t,j]),False,t
        ult=Cl[t,j];f=t
        if modo=='ema9' and ult>E[9][t,j]:break
    return ult,False,f
def roda(f='ABC',s=21,modo='d3',smax=.03,custo=1):
    i,j=X[:,0],X[:,1];k=flag['U'][i,j].copy()
    if s:k&=LOC[s][i,j]
    if 'A' in f:k&=flag['A'][i,j]
    if 'B' in f:k&=Q[i]
    if 'C' in f:k&=flag['C'][i,j]
    R=[]
    for w in np.flatnonzero(k):
        a,b=X[w];e=entra(a,b,V[w],s,smax)
        if not e:continue
        p,st,n=e;x,hit,t=sai(a,b,V[w],p,st,n,modo);d=st/p-1
        cu=custo*(.0005+(.001 if hit else .0005)*x/p);r=(1-x/p)-cu
        R.append((D[a],T[b],p,st,x,hit,D[t],d*100,r*100,r/d,n))
    return pd.DataFrame(R,columns='data ticker entrada stop saida stopado data_saida dist_pct ret_pct R barra'.split())
rg=np.random.default_rng(7)
def res(t):
    if len(t)<5:return dict(n=len(t))
    w=pd.to_datetime(t.data).dt.to_period('W').astype(str);g=t.groupby(w).R.agg(['sum','count']).values;ix=rg.integers(0,len(g),(4000,len(g)))
    b=g[ix,0].sum(1)/g[ix,1].sum(1);r=t.R
    return dict(n=len(t),acerto=100*(r>0).mean(),media_R=r.mean(),ic=[float(x) for x in np.percentile(b,[2.5,97.5])],ganho_R=r[r>0].mean(),perda_R=r[r<=0].mean(),FL=r[r>0].sum()/-r[r<=0].sum(),stop=t.dist_pct.median(),semanas=len(g),top10=np.sort(r)[-10:].sum(),soma=r.sum())
def conta(t,risco=.003,cap=.35,tot=1.5):
    """Conta composta; resultados lançados na saída."""
    eq=1.;ab=[];pk=1.;dd=0.;anos={};pul=0;t=t.sort_values(['data','barra','ticker'])
    por={d:g for d,g in t.groupby('data')}
    for d in D[160:]:
        ini=eq
        for x in por.get(d,t.iloc[:0]).itertuples():
            w=min(risco/(x.dist_pct/100),cap)
            if sum(a[0] for a in ab)+w>tot:pul+=1;continue
            ab.append((w,x.ret_pct/100,x.data_saida))
        eq*=1+sum(a[0]*a[1] for a in ab if a[2]<=d);ab=[a for a in ab if a[2]>d];pk=max(pk,eq);dd=min(dd,eq/pk-1);anos[d[:4]]=anos.get(d[:4],1)*eq/ini
    return dict(total=eq-1,maxdd=dd,anos={k:v-1 for k,v in anos.items()},puladas=pul)
if __name__=='__main__':
    base=roda();base.to_csv('operacoes.csv',index=False,float_format='%.4f')
    casos={'Método completo':base}
    for n,k in {'Sem tendência (BC)':dict(f='BC'),'Sem mercado (AC)':dict(f='AC'),'Sem setor (AB)':dict(f='AB'),'Só tendência':dict(f='A'),'Só resistência EMA21':dict(f=''),'EMA9':dict(s=9),'EMA50':dict(s=50),'Sem exigir resistência':dict(s=None),
      'Saída no dia':dict(modo='d1'),'Saída em 5 dias':dict(modo='d5'),'Saída EMA9':dict(modo='ema9'),'Alvo 3R':dict(modo='alvo3R'),'Stop até 2%':dict(smax=.02),'Stop até 1%':dict(smax=.01),'Custo em dobro':dict(custo=2),'Sem custo':dict(custo=0)}.items():casos[n]=roda(**k)
    casos['Antes das lives']=base[base.data<'2025-11-25'];casos['Período das lives']=base[base.data>='2025-11-25']
    out={n:res(t) for n,t in casos.items()}
    for n,r in out.items():print(f"{n:24}",{k:([round(x,3) for x in v] if isinstance(v,list) else round(float(v),3)) for k,v in r.items()})
    out['por_ano']={a:res(g) for a,g in base.groupby(base.data.str[:4])};print({a:(r['n'],round(r['media_R'],3)) for a,r in out['por_ano'].items()})
    out['conta']=conta(base);print(out['conta']);q=m['c']['QQQ'].values;print('QQQ',q[-1]/q[160]-1,D[160],D[-1])
    json.dump(out,open('resultados.json','w'),ensure_ascii=False,indent=1,default=float)
