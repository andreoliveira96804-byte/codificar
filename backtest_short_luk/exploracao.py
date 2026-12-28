"""Ideia surgida DEPOIS de ver o resultado (exploratória): ex-líder que começou a cair."""
import json,sys,motor as M
E=M.E;c=M.Cl
lid=M.np.zeros_like(c,bool);lid[1:]=((E[50]>E[150])&(E[9]<E[21]))[:-1]
hi=M.pd.DataFrame(M.H).rolling(63,min_periods=40).max().values;cai=M.np.zeros_like(lid);cai[1:]=(c/hi-1<=-.15)[:-1]
sv=M.flag['A'];o={}
for n,f in {'Ex-líder':lid,'Ex-líder, caiu 15%+':lid&cai}.items():
    M.flag['A']=f
    for k,a in {'+ mercado fraco':dict(f='AB'),'+ mercado, saída no dia':dict(f='AB',modo='d1'),'sem filtro de mercado':dict(f='A')}.items():
        t=M.roda(**a);o[n+' '+k]=r=M.res(t);print(n,k,{q:(M.np.round(v,3).tolist()) for q,v in r.items() if q in('n','acerto','media_R','ic','FL')})
        if a==dict(f='AB'):
            p=t.data<'2025-11-25';print('   antes/depois das lives',round(t.R[p].mean(),3),round(t.R[~p].mean(),3),t.groupby(t.data.str[:4]).R.agg(['size','mean']).round(2).to_dict('index'))
json.dump(o,open('exploracao.json','w'),ensure_ascii=False,indent=1,default=float)
t=M.pd.read_csv('operacoes.csv');print(t[(t.ticker=='STX')&(t.data=='2026-12-10')].to_string());j=M.T.index('STX');i=list(M.D).index('2026-12-10')
print([(M.D[k],M.O[k,j],M.H[k,j],c[k,j]) for k in range(i,i+4)])
print('R dia1 vs noite: stopadas no dia',(t.stopado&(t.data==t.data_saida)).mean(),'stopadas depois',(t.stopado&(t.data!=t.data_saida)).mean(),'R medio destas',t.R[t.stopado&(t.data!=t.data_saida)].mean())
