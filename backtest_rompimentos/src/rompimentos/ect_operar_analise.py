"""Resultados do backtest com filtros de volume e tendência, na ordem do plano ``config/estudo_ect_operar.yaml``."""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from . import avaliacao as av
from . import ect_barras, ect_operar, eventos
from .ect_analise import Sorteios, aparar, csv
from .ect_entradas import NB, PRAZOS_MIN
from .ect_operar import ANTES, LOGO, MESMO_DIA, OPERACOES, PEDIDA, PRINCIPAL, RECENTE, SAIDAS, TODO, VARIANTES, VERSOES, liquido

IC = ("ic_inf", "ic_sup", "erro_padrao", "p")
FILTROS = ("rompimento", "rompimento + volume", "rompimento + tendência", PEDIDA)
LONGAS = ("linha do meio", "trilha de 3 ATR")


def sem_sobrepor(o: pd.DataFrame) -> pd.DataFrame:
    """Uma posição por vez em cada evento: o sinal seguinte só vale se a compra for depois da venda anterior."""
    o, fica = o.sort_values(["i", "e", "ke"], kind="stable"), []
    ult, livre = -1, (-1, -1)
    for i, e, ke, x, kx in zip(o.i, o.e, o.ke, o.x, o.kx):
        if i != ult:
            ult, livre = i, (-1, -1)
        fica.append((e, ke) >= livre)
        if fica[-1]:
            livre = (x, kx)
    return o[fica]


class Resultados:
    def __init__(self, mesa: ect_operar.Mesa, d: pd.DataFrame, ent: dict[str, pd.DataFrame], o: pd.DataFrame):
        self.mesa, self.es, self.pl, self.d, self.ent, self.o = mesa, mesa.es, mesa.pl, d, ent, o
        i = self.es.pl["inferencia"]
        novo = lambda b: Sorteios(self.es.bl, b, i["reamostragens"], i["semente"], i["ic"])
        self.s, self.s_longo = novo(i["bloco"]), novo(i["bloco_horizontes_longos"])
        self.min, nota = self.pl["testes"]["minimo"], self.pl["eventos"]["nota_minima"]
        self.a, self.nota = o[o.nota >= nota], nota
        self.tri = pd.Categorical(pd.PeriodIndex(self.es.p.datas, freq="Q").astype(str)).codes.astype(int)
        self.g = {k: z for k, z in self.a.groupby(["entrada", "saida"], observed=True)}

    # -------------------------------------------------------------- ajudas
    def _s(self, saida: str) -> Sorteios:
        return self.s_longo if saida in LONGAS else self.s

    @staticmethod
    def sorteio(S: Sorteios, t: np.ndarray, y: np.ndarray) -> np.ndarray:
        """Média de y em cada reamostragem de datas."""
        d = t.astype(int) - S.ini
        with np.errstate(invalid="ignore", divide="ignore"):
            return (S.W @ np.bincount(d, weights=y, minlength=S.n)) / (S.W @ np.bincount(d, minlength=S.n).astype(float))

    @staticmethod
    def periodos(o: pd.DataFrame) -> list[tuple[str, np.ndarray]]:
        a = o.data.to_numpy(str) < "2025"
        return [(TODO, np.ones(len(a), bool)), (ANTES, a), (RECENTE, ~a)]

    def resumo(self, o: pd.DataFrame, venda: str = PRINCIPAL, **rot) -> dict:
        y, r, n = o.exc.to_numpy(), o.ret.to_numpy(), len(o)
        if n == 0:
            return dict(**rot, operacoes=0)
        out = dict(**rot, operacoes=n, retorno=r.mean(), retorno_mediano=np.median(r), acima_spy=y.mean(), **{k: np.nan for k in IC}, acima_spy_mediano=np.median(y), ganhou=(r > 0).mean(),
                   bateu_spy=(y > 0).mean(), ganho_medio=r[r > 0].mean() if (r > 0).any() else np.nan, perda_media=r[r <= 0].mean() if (r <= 0).any() else np.nan, pregoes=o.pregoes.mean(),
                   sem_custo=(liquido(o, 0) - o.spy).mean(), com_25pb=(liquido(o, .0025) - o.spy).mean(), p5=np.quantile(r, .05), p95=np.quantile(r, .95))
        if n >= self.min:
            m = self._s(venda).media(o.t.to_numpy().astype(int), y)
            out.update({k: m[k] for k in IC}, menor_efeito_visivel=2.8 * m["erro_padrao"])
        return out

    def por_periodo(self, o: pd.DataFrame, venda: str = PRINCIPAL, **rot) -> list[dict]:
        return [self.resumo(o[k], venda, periodo=per, **rot) for per, k in self.periodos(o)]

    def contra_spy(self, o: pd.DataFrame, saida: str, **rot) -> dict:
        r = self.resumo(o, saida)
        cedo = o.data.to_numpy(str) < "2025"
        return dict(**rot, n=r["operacoes"], valor=r["acima_spy"], **{k: r[k] for k in IC}, cedo=o.exc[cedo].mean(), recente=o.exc[~cedo].mean(), com_25pb=r["com_25pb"], menor_efeito_visivel=r.get("menor_efeito_visivel", np.nan))

    def menos(self, a: pd.DataFrame, b: pd.DataFrame, venda: str, **rot) -> dict:
        """Média das operações de a menos a das operações de b, com as mesmas datas sorteadas para as duas."""
        S, y25 = self._s(venda), lambda o: (liquido(o, .0025) - o.spy).mean()
        rot = dict(**rot, n=len(a), n_base=len(b))
        if min(len(a), len(b)) < self.min:
            return rot
        v = S._resumo(a.exc.mean() - b.exc.mean(), self.sorteio(S, a.t.to_numpy(), a.exc.to_numpy()) - self.sorteio(S, b.t.to_numpy(), b.exc.to_numpy()))
        p = [a.exc[ka].mean() - b.exc[kb].mean() for (_, ka), (_, kb) in zip(self.periodos(a)[1:], self.periodos(b)[1:])]
        return dict(**rot, valor=v["valor"], **{k: v[k] for k in IC}, cedo=p[0], recente=p[1], com_25pb=y25(a) - y25(b), menor_efeito_visivel=2.8 * v["erro_padrao"])

    @staticmethod
    def julgar(linhas: list[dict]) -> pd.DataFrame:
        """Holm na família e o critério de leitura do plano."""
        d = pd.DataFrame(linhas)
        ok = d.p.notna()
        d.loc[ok, "p_holm"] = av.holm(d.p[ok].to_numpy())
        s = np.sign(d.valor)
        periodos = (np.sign(d.cedo) == s) & (np.sign(d.recente) == s)
        d["leitura"] = np.select([~ok, (d.p_holm < .05) & periodos & (np.sign(d.com_25pb) == s), (d.p < .05) & periodos], ["amostra insuficiente", "evidência robusta", "indício"], "inconclusivo")
        return d

    # -------------------------------------------------------------- 1. a regra pedida
    def regra(self) -> None:
        g, x = self.g, PRINCIPAL
        csv(pd.DataFrame([l for r in (*FILTROS, LOGO) for l in self.por_periodo(g[(r, x)], entrada=r)]), "operar_regra")
        todos = self.mesa.operar(ect_operar.diaria(self.es, self.d[self.d.rompimento & (self.d.nota >= self.nota)]), x)
        todos["data"] = self.es.p.datas[todos.t]
        k = self.d.set_index(["i", "t"])[PEDIDA]
        ok = k.reindex(pd.MultiIndex.from_frame(todos[["i", "t"]])).to_numpy(bool)
        q, t = self.tri[todos.t], todos.t.to_numpy()
        v, cedo = self.s.diferenca(t, todos.exc.to_numpy(), ok, q), todos.data.to_numpy(str) < "2025"
        pt = lambda c, y: self.s.ponto(np.asarray(y)[c], ok[c], q[c])
        filtros = dict(teste="R2", pergunta="rompimentos aprovados pelos dois filtros − reprovados, no mesmo trimestre", n=int(ok.sum()), n_base=int((~ok).sum()), valor=v["valor"], **{c: v[c] for c in IC},
                       cedo=pt(cedo, todos.exc), recente=pt(~cedo, todos.exc), com_25pb=pt(slice(None), liquido(todos, .0025) - todos.spy), menor_efeito_visivel=2.8 * v["erro_padrao"])
        print(csv(self.julgar([self.contra_spy(g[(PEDIDA, x)], x, teste="R1", pergunta="a regra pedida contra o SPY"), filtros,
                               self.menos(g[(PEDIDA, x)], g[(LOGO, x)], x, teste="R3", pergunta="a regra pedida − comprar todos os gaps na primeira abertura")]), "operar_regra_testes").T.to_string())
        b, lin = g[(PEDIDA, x)], []
        csv(pd.DataFrame([self.resumo(z, ano=a, entrada=r) for r in (PEDIDA, LOGO) for a, z in g[(r, x)].groupby(g[(r, x)].data.str[:4])]), "operar_regra_anos")
        add = lambda nome, o: lin.append(self.resumo(o, checagem=nome))
        add("a regra pedida", b)
        add("nota acima de 0,50", b[b.nota > self.nota])
        add("nota exatamente 0,50", b[b.nota == self.nota])
        add("só ações com preço e liquidez do protocolo", b[self.es.ind.elegivel[b.t, b.j]])
        s = self.ent[PEDIDA]
        w = sem_sobrepor(self.mesa.operar(s[self.es.ev.nota.to_numpy()[s.i] >= self.nota], x))
        add("todos os sinais, uma posição por vez", w.assign(data=self.es.p.datas[w.t]))
        prox = self.es.ev.sort_values("g").groupby("j").g.shift(-1).reindex(self.es.ev.index).fillna(self.es.p.T).to_numpy()
        add("sem outro gap da planilha até a venda", b[b.x <= prox[b.i]])
        add("sem os 1% maiores e menores", b.assign(exc=aparar(b.exc.to_numpy()), ret=aparar(b.ret.to_numpy())))
        for c in (0, 5, 25, 50):
            r = liquido(b, c / 1e4)
            add(f"custo de {c / 100:.2f}% por lado".replace(".", ","), b.assign(ret=r, exc=r - b.spy))
        csv(pd.DataFrame(lin), "operar_regra_checagens")

    # -------------------------------------------------------------- 2. o indicador
    def indicador(self) -> None:
        lin, testes = [], []
        for graf in ("diário", *PRAZOS_MIN):
            nome = f"keltner {graf}" + ("" if graf == "diário" else " min")
            for v, rot in VERSOES.items():
                for x in (PRINCIPAL, MESMO_DIA):
                    if (nome + v, x) in self.g:
                        o = self.g[(nome + v, x)]
                        lin += self.por_periodo(o, x, grafico=str(graf), versao=rot, uso=x)
                        if v == " + filtros":
                            testes.append(self.contra_spy(o, x, teste=f"{graf} {'min ' if graf != 'diário' else ''}· {x}", grafico=str(graf), uso=x))
        csv(pd.DataFrame(lin), "operar_indicador")
        print(csv(self.julgar(testes), "operar_indicador_testes").drop(columns=["grafico", "uso"]).round(4).to_string())

    # -------------------------------------------------------------- 3. variantes e saídas
    def variantes(self) -> None:
        b, x = self.g[(PEDIDA, PRINCIPAL)], PRINCIPAL
        csv(pd.DataFrame([l for v in (PEDIDA, *VARIANTES) for l in self.por_periodo(self.g[(v, x)], entrada=v)]), "operar_variantes")
        print(csv(self.julgar([self.menos(self.g[(v, x)], b, x, teste=v) for v in VARIANTES]), "operar_variantes_testes").round(4).to_string())

    def saidas(self) -> None:
        """Mesmas operações em todas as saídas: só compras com 60 pregões de dados pela frente."""
        lin, testes, T = [], [], self.es.p.T
        nomes = (PEDIDA, "keltner diário + filtros", *(f"keltner {m} min + filtros" for m in PRAZOS_MIN))
        for r in nomes:
            comum = {x: self.g[(r, x)].query("e + 60 <= @T - 1").set_index("i") for x in SAIDAS}
            ix = comum[SAIDAS[-1]].index
            for x in SAIDAS:
                ix = ix.intersection(comum[x].index)
            for x in SAIDAS:
                o = comum[x].loc[ix].reset_index()
                lin.append(dict(**self.resumo(o, x, entrada=r, saida=x), por_pregao=o.exc.sum() / o.pregoes.sum(), **{f"motivo_{n}": (o.motivo == k).mean() for k, n in enumerate(ect_operar.MOTIVOS)}))
                if r == PEDIDA and x != PRINCIPAL:
                    b = comum[PRINCIPAL].loc[ix].reset_index()
                    v = b.assign(exc=o.exc.to_numpy() - b.exc.to_numpy())
                    m, cedo = self._s(x).media(v.t.to_numpy().astype(int), v.exc.to_numpy()), v.data.to_numpy(str) < "2025"
                    y25 = lambda z: (liquido(z, .0025) - z.spy).mean()
                    testes.append(dict(teste=x, n=len(v), valor=m["valor"], **{k: m[k] for k in IC}, cedo=v.exc[cedo].mean(), recente=v.exc[~cedo].mean(), com_25pb=y25(o) - y25(b), menor_efeito_visivel=2.8 * m["erro_padrao"]))
        csv(pd.DataFrame(lin), "operar_saidas")
        print(csv(self.julgar(testes), "operar_saidas_testes").round(4).to_string())

    # -------------------------------------------------------------- 4. a melhor de todas é sorte?
    def _t(self, sel: dict) -> pd.DataFrame:
        """Média, erro-padrão e estatística t de cada combinação, com os mesmos sorteios de datas para todas."""
        S, chaves = self.s, [k for k, o in sel.items() if len(o) >= self.min]
        soma, n = np.zeros((S.n, len(chaves))), np.zeros((S.n, len(chaves)))
        for c, k in enumerate(chaves):
            d = sel[k].t.to_numpy().astype(int) - S.ini
            soma[:, c], n[:, c] = np.bincount(d, weights=sel[k].exc, minlength=S.n), np.bincount(d, minlength=S.n)
        with np.errstate(invalid="ignore", divide="ignore"):
            B = (S.W @ soma) / (S.W @ n)
        hat, ep = soma.sum(0) / n.sum(0), np.nanstd(B, axis=0, ddof=1)
        z = (B - hat) / ep
        self._z = z
        return pd.DataFrame(dict(entrada=[k[0] for k in chaves], saida=[k[1] for k in chaves], operacoes=n.sum(0).astype(int), acima_spy=hat, erro_padrao=ep, t_est=hat / ep,
                                 p_sozinha=(1 + (z >= hat / ep).sum(0)) / (len(z) + 1)))

    def grade(self) -> None:
        sel = {k: o for k, o in self.g.items() if k[0] != LOGO}
        d = self._t(sel)
        mx = np.nanmax(self._z, axis=1)
        d["p_entre_todas"] = [(1 + (mx >= t).sum()) / (len(mx) + 1) for t in d.t_est]
        for per, i in ((ANTES, 1), (RECENTE, 2)):
            m = {k: (self.periodos(o)[i][1].sum(), o.exc[self.periodos(o)[i][1]].mean()) for k, o in sel.items()}
            d[f"operacoes_{'cedo' if i == 1 else 'recente'}"], d["cedo" if i == 1 else "recente"] = zip(*(m[(a, b)] for a, b in zip(d.entrada, d.saida)))
        d["com_25pb"] = [(liquido(sel[k], .0025) - sel[k].spy).mean() for k in zip(d.entrada, d.saida)]
        d["pregoes"] = [sel[k].pregoes.mean() for k in zip(d.entrada, d.saida)]
        d = d.sort_values("t_est", ascending=False, ignore_index=True)
        csv(d, "operar_grade")
        csv(pd.DataFrame([dict(combinacoes=len(sel), com_amostra=len(d), t_95_da_sorte=np.quantile(mx, .95), t_mediano_da_sorte=np.median(mx), melhor_t=d.t_est[0], p_da_melhor=d.p_entre_todas[0], significativas_sozinhas=int((d.p_sozinha < .025).sum()),
                               passam_entre_todas=int((d.p_entre_todas < .05).sum()))]), "operar_grade_resumo")
        print(d.head(12).round(4).to_string())

    def escolha(self) -> None:
        """Escolhe a melhor só com o que já tinha terminado em 2024 e olha o que ela fez depois."""
        fim = int(np.searchsorted(self.es.p.datas, "2025-01-01"))
        sel = {k: o for k, o in self.g.items() if k[0] != LOGO}
        a = self._t({k: o[o.x < fim] for k, o in sel.items()}).sort_values("t_est", ascending=False, ignore_index=True)
        dep = {k: o[o.t >= fim] for k, o in sel.items()}
        b = pd.DataFrame([dict(entrada=k[0], saida=k[1], **{n: v for n, v in self.resumo(o, k[1]).items() if n in ("operacoes", "retorno", "acima_spy", "ic_inf", "ic_sup", "p")}) for k, o in dep.items()])
        d = a.merge(b, on=["entrada", "saida"], how="left", suffixes=("_antes", "_depois"))
        d["posicao_antes"], d["posicao_depois"] = np.arange(1, len(d) + 1), d.acima_spy_depois.rank(ascending=False)
        d["t_depois"] = d.merge(self._t(dep)[["entrada", "saida", "t_est"]], on=["entrada", "saida"], how="left", suffixes=("", "_d")).t_est_d
        csv(d, "operar_escolha")
        c = d[["t_est", "t_depois"]].corr(method="spearman").iloc[0, 1]
        csv(pd.DataFrame([dict(combinacoes=len(d), correlacao_de_postos=c, melhor=f"{d.entrada[0]} · {d.saida[0]}", antes=d.acima_spy_antes[0], depois=d.acima_spy_depois[0], dez_melhores_antes=d.acima_spy_antes[:10].mean(),
                               dez_melhores_depois=d.acima_spy_depois[:10].mean(), todas_depois=d.acima_spy_depois.mean())]), "operar_escolha_resumo")
        print(d.head(10)[["entrada", "saida", "operacoes_antes", "acima_spy_antes", "t_est", "operacoes_depois", "acima_spy_depois", "t_depois", "posicao_depois"]].round(4).to_string(), "\ncorrelação de postos", round(c, 3))

    # -------------------------------------------------------------- 5. checagens
    def notas(self) -> None:
        """As mesmas regras nas notas abaixo do corte, comparadas no mesmo trimestre."""
        lin = []
        combos = [(r, PRINCIPAL) for r in (PEDIDA, "keltner diário + filtros", *(f"keltner {m} min + filtros" for m in PRAZOS_MIN), LOGO)] + [(f"keltner {m} min + filtros", MESMO_DIA) for m in PRAZOS_MIN]
        for r, x in combos:
            o = self.o[(self.o.entrada == r) & (self.o.saida == x)]
            alta, t = (o.nota >= self.nota).to_numpy(), o.t.to_numpy().astype(int)
            v, cedo = self.s.diferenca(t, o.exc.to_numpy(), alta, self.tri[t]), o.data.to_numpy(str) < "2025"
            pt = lambda k: self.s.ponto(o.exc.to_numpy()[k], alta[k], self.tri[t][k])
            lin.append(dict(entrada=r, saida=x, operacoes_alta=int(alta.sum()), operacoes_resto=int((~alta).sum()), alta=o.exc[alta].mean(), resto=o.exc[~alta].mean(), diferenca=v["valor"], **{k: v[k] for k in IC}, cedo=pt(cedo), recente=pt(~cedo)))
        print(csv(pd.DataFrame(lin), "operar_notas").round(4).to_string())

    def mesma_hora(self) -> None:
        """Venda no mesmo dia: a operação contra a mesma ação comprada na mesma hora em dias da janela sem sinal até ali."""
        p, spy, partes = self.es.p, self.mesa.spy, []
        jan = self.d.groupby("i").t.agg(["min", "max"])
        ini = np.maximum(jan["min"], self.es.ev.e1.reindex(jan.index))
        ops = {m: self.g[(f"keltner {m} min + filtros", MESMO_DIA)] for m in PRAZOS_MIN}
        por = {m: dict(tuple(o.groupby("i"))) for m, o in ops.items()}
        tk = self.es.ev.tk.to_numpy()
        eventos = pd.Series(sorted(set().union(*por.values())))
        for nome, ev in eventos.groupby(tk[eventos]):
            b = pd.read_parquet(ect_barras.PASTA / f"{nome}.parquet", columns=["d", "k", "o"])
            o5 = np.full((p.T, NB), np.nan)
            o5[b.d, b.k] = b.o
            for i in ev:
                dias = np.arange(ini[i], jan["max"][i] + 1)
                j = int(self.es.ev.j[i])
                r = p.C[dias, j][:, None] / o5[dias] - p.spy.C.to_numpy()[dias][:, None] / spy[dias, :NB]
                for m in PRAZOS_MIN:
                    z = por[m].get(i)
                    if z is None:
                        continue
                    hora = np.full(len(dias), NB)
                    hora[z.t.to_numpy() - ini[i]] = z.ke
                    for t, ke, y in zip(z.t, z.ke, z.cresc - 1 - z.spy):
                        c = r[hora > ke, ke]
                        c = c[~np.isnan(c)]
                        partes.append((m, t, y, c.mean() if len(c) else np.nan, len(c)))
        d = pd.DataFrame(partes, columns=["grafico", "t", "sinal", "controle", "dias"]).dropna()
        lin = []
        for m, z in d.groupby("grafico"):
            v = self.s.media(z.t.to_numpy().astype(int), (z.sinal - z.controle).to_numpy())
            lin.append(dict(grafico=m, operacoes=len(z), sinal=z.sinal.mean(), mesma_hora_sem_sinal=z.controle.mean(), diferenca=v["valor"], **{k: v[k] for k in IC}, dias_de_controle=z.dias.median()))
        print(csv(pd.DataFrame(lin), "operar_mesma_hora").round(5).to_string())

    # -------------------------------------------------------------- 6. perguntas que só surgiram depois de ver os resultados
    def posteriores(self) -> None:
        g, d = self.g, self.d[self.d.nota >= self.nota]
        cedo, vinte = "até 20 pregões", "20 pregões"
        lin = [self.menos(g[(cedo, x)], g[(LOGO, x)], x, comparacao=f"{cedo} − comprar logo", saida=x) for x in (PRINCIPAL, vinte)]
        lin += [self.menos(g[(cedo, x)], g[(PEDIDA, x)], x, comparacao=f"{cedo} − regra pedida", saida=x) for x in (PRINCIPAL, vinte)]
        print(csv(pd.DataFrame(lin), "operar_posterior_cedo").round(4).to_string())
        print(csv(pd.DataFrame([self.resumo(g[(r, vinte)], vinte, entrada=r) for r in (*FILTROS, LOGO)]), "operar_posterior_filtros")[["entrada", "operacoes", "acima_spy", *IC]].round(4).to_string())
        idade = self.d.set_index(["i", "t"]).idade
        lin = []
        for x in (PRINCIPAL, vinte):
            o = g[(PEDIDA, x)]
            v = idade.reindex(pd.MultiIndex.from_frame(o[["i", "t"]])).to_numpy()
            lin += [self.resumo(o[(v >= a) & (v <= b)], x, saida=x, de=a, ate=b) for a, b in ((1, 1), (2, 5), (6, 20), (21, 60))]
        print(csv(pd.DataFrame(lin), "operar_posterior_idade")[["saida", "de", "ate", "operacoes", "retorno", "acima_spy", "ic_inf", "ic_sup", "p"]].round(4).to_string())
        r, nota = d[d.rompimento], self.es.ev.nota.to_numpy()
        passa = [dict(medida="rompimentos que passam", item=n, parcela=k.mean(), base=len(r)) for n, k in (("volume", r["rompimento + volume"]), ("tendência", r["rompimento + tendência"]), ("os dois", r[PEDIDA]))]
        for m in ("diário", *PRAZOS_MIN):
            s = self.ent[f"keltner {m}" + ("" if m == "diário" else " min")]
            passa.append(dict(medida="dias da janela com sinal do Keltner", item=str(m), parcela=len(s[nota[s.i] >= self.nota].drop_duplicates(["i", "t"])) / len(d), base=len(d)))
        print(csv(pd.DataFrame(passa), "operar_posterior_parcelas").round(4).to_string())
        lin, hs = [], list(range(1, 21))
        for n in (PEDIDA, "rompimento", LOGO):
            o = g[(n, vinte)]
            y = eventos.avaliar(self.es.m, pd.DataFrame(dict(j=o.j.astype(int), t=o.t.astype(int))), self.es.bl, hs, self.mesa.c)[[f"exc_{h}" for h in hs]].dropna()
            lin += [dict(entrada=n, pregao=h, operacoes=len(y), acima_spy=y[f"exc_{h}"].mean()) for h in hs]
        csv(pd.DataFrame(lin), "operar_trajetoria")


def rodar(etapas: list[str]) -> None:
    mesa, d, ent, s = ect_operar.preparar()
    o = ect_operar.grade(mesa, ent)
    d.to_parquet(ect_operar.DIAS)
    s.to_parquet(ect_operar.SINAIS_HORA)
    o.to_parquet(OPERACOES)
    r = Resultados(mesa, d, ent, o)
    for e in etapas or ("regra", "indicador", "variantes", "saidas", "grade", "escolha", "notas", "mesma_hora", "posteriores"):
        print(f"\n===== {e}", flush=True)
        getattr(r, e)()


if __name__ == "__main__":
    rodar(sys.argv[1:])
