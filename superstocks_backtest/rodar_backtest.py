"""Roda o backtest completo e gera o relatório.

Exemplos:
    python rodar_backtest.py                                  # S&P 500 + DELL, regras padrão
    python rodar_backtest.py --universo DELL,NVDA,PLTR        # lista própria
    python rodar_backtest.py --universo minha_lista.txt       # um ticker por linha
    python rodar_backtest.py --gatilho fechamento --tipo-media SMA --max-entradas 2
    python rodar_backtest.py --vwap diario                    # inclui a VWAP ancorada no dia do gap
    python rodar_backtest.py --help                           # todos os parâmetros
"""

from __future__ import annotations

import argparse
from dataclasses import fields, replace
from pathlib import Path

import pandas as pd

from superstocks.config import OPCOES, Config
from superstocks.dados import baixar_balancos, baixar_precos, cobertura_sp500, membros_sp500
from superstocks.graficos import grafico_curvas, grafico_reclaim, grafico_sanidade
from superstocks.intradiario import barras_2min, com_reclaims
from superstocks.metricas import metricas_capital, metricas_trades
from superstocks.relatorio import dia, legenda_saidas, num, pct, texto_comparativo, texto_sanidade
from superstocks.simulador import SAIDAS, simular
from superstocks.sinais import RECLAIM, VWAP, preparar_ativo

PASTA = Path(__file__).parent
SANIDADE = "DELL"  # sempre incluída no universo e auditada à parte
SANIDADE_INICIO, SANIDADE_FIM = "2025-01-01", "2026-12-31"
AQUECIMENTO = pd.Timedelta(days=520)  # histórico antes do início, para as médias de 30 semanas


def ler_argumentos() -> tuple[argparse.Namespace, Config]:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--universo", default="sp500", help="sp500, lista separada por vírgulas ou arquivo .txt")
    p.add_argument("--cache", type=Path, default=PASTA / "cache", help="apague a pasta para atualizar os dados")
    p.add_argument("--resultados", type=Path, default=PASTA / "resultados")
    grupo = p.add_argument_group("parâmetros da estratégia (explicados em superstocks/config.py)")
    for c in fields(Config):
        opcao = "--" + c.name.replace("_", "-")
        if isinstance(c.default, bool):
            grupo.add_argument(opcao, action=argparse.BooleanOptionalAction, default=c.default)
        else:
            grupo.add_argument(
                opcao, type=type(c.default), default=c.default, choices=OPCOES.get(c.name),
                help=f"padrão: {c.default}",
            )  # fmt: skip
    args = p.parse_args()
    return args, Config(**{c.name: getattr(args, c.name) for c in fields(Config)})


def montar_universo(opcao: str, cfg: Config, cache: Path) -> dict[str, list[tuple[pd.Timestamp, pd.Timestamp]]]:
    """Ticker -> períodos em que ele pode gerar gatilho. A DELL entra sempre, no período todo."""
    sempre = [(pd.Timestamp.min, pd.Timestamp.max)]
    if opcao == "sp500":
        inicio, fim = pd.Timestamp(cfg.inicio), pd.Timestamp(cfg.fim)
        universo = {
            t: periodos
            for t, periodos in membros_sp500(cache).items()
            if any(entrou <= fim and saiu > inicio for entrou, saiu in periodos)
        }
    else:
        texto = Path(opcao).read_text() if opcao.endswith(".txt") else opcao
        universo = {t.upper(): sempre for t in texto.replace(",", " ").split()}
    return universo | {SANIDADE: sempre}


def main() -> None:
    args, cfg = ler_argumentos()
    args.resultados.mkdir(parents=True, exist_ok=True)

    # 1. Dados
    print("Carregando dados...")
    inicio_dados = str((pd.Timestamp(cfg.inicio) - AQUECIMENTO).date())
    if cfg.vwap == "2min" and pd.Timestamp(cfg.inicio) < pd.Timestamp(cfg.inicio_2min):
        cfg = replace(cfg, inicio=cfg.inicio_2min)
        print(f"  inicio em {dia(pd.Timestamp(cfg.inicio))}, por causa das barras de 2 minutos (--inicio-2min)")
    universo = montar_universo(args.universo, cfg, args.cache)
    precos = baixar_precos(sorted({*universo, "SPY"}), inicio_dados, cfg.fim, args.cache)
    calendario = precos["SPY"].index
    if args.universo == "sp500":
        cobertura, ausentes = cobertura_sp500(universo, precos, calendario[calendario >= cfg.inicio])
        texto_cobertura = f"; cobertura de {pct(cobertura)} dos dias-membro"
    else:
        ausentes, texto_cobertura = sorted(set(universo) - set(precos)), ""
    auditar = SANIDADE in precos and calendario[-1] >= pd.Timestamp(SANIDADE_INICIO)

    # 2. Sinais
    if cfg.modo_ep == "B":
        print("  modo B: na primeira vez, baixar os balancos do S&P 500 leva uns 5 minutos")
    ativos = {
        t: preparar_ativo(
            t, precos[t], calendario, cfg,
            elegivel=lambda data, t=t: any(entrou <= data < saiu for entrou, saiu in universo[t]),
            obter_balancos=lambda t=t: baixar_balancos(t, args.cache),
        )
        for t in universo if t in precos
    }  # fmt: skip
    variantes = {f"{cfg.tipo_media} 9": (9,), f"{cfg.tipo_media} 21": (21,), "Combinada": (9, 21)}
    if cfg.vwap != "nao":
        variantes[VWAP] = (VWAP,)
    if cfg.vwap == "2min":
        variantes[RECLAIM] = (RECLAIM,)
        ativos, sem_barras = com_reclaims(ativos, cfg, args.cache)
        if sem_barras:
            print(f"  {sem_barras} gatilhos sem barras de 2 minutos ficaram fora do teste")

    # 3. Simulação: cada entrada com as 3 saídas, na carteira toda e só na DELL
    linhas, curvas, trades, trades_sanidade = [], {}, [], []
    for variante, medias in variantes.items():
        curvas[variante] = {}
        for regra in SAIDAS:
            r = simular(ativos, medias, regra, cfg)
            curvas[variante][regra] = r.capital
            trades.append(r.trades.assign(variante=variante, regra=regra))
            linhas.append(
                {"entrada": variante, "saida": regra, **metricas_capital(r.capital),
                 **metricas_trades(r.trades), "exposicao": r.exposicao.mean()}
            )  # fmt: skip
            if auditar:
                r = simular({SANIDADE: ativos[SANIDADE]}, medias, regra, cfg)
                trades_sanidade.append(r.trades.assign(variante=variante, regra=regra))

    datas = curvas[variante][regra].index
    spy = precos["SPY"]["Adj Close"].reindex(datas)  # ajustado: inclui os dividendos reinvestidos
    spy = spy / spy.iloc[0] * cfg.capital
    linhas.append({"entrada": "Buy & Hold SPY", "saida": "-", **metricas_capital(spy), "exposicao": 1.0})
    tabela = pd.DataFrame(linhas)
    trades = pd.concat(trades, ignore_index=True)

    texto_dell = "A simulacao nao chega a esse periodo."
    if auditar:
        sanidade = pd.concat(trades_sanidade, ignore_index=True)
        if len(sanidade):
            sanidade = sanidade[sanidade["gatilho"].between(SANIDADE_INICIO, SANIDADE_FIM)]
        inicio_sanidade = max(SANIDADE_INICIO, cfg.inicio)
        texto_dell = texto_sanidade(ativos[SANIDADE], sanidade, cfg, inicio_sanidade, SANIDADE_FIM)
        sanidade.to_csv(args.resultados / "dell_trades.csv", index=False)
        grafico_sanidade(
            ativos[SANIDADE], sanidade, cfg, inicio_sanidade, SANIDADE_FIM, args.resultados / "dell_2025_2026.png"
        )
        reclaims = sanidade[sanidade["media"] == RECLAIM] if len(sanidade) else sanidade
        if len(reclaims):
            gatilho = next(g for g in ativos[SANIDADE].gatilhos if g.data == reclaims["gatilho"].max())
            barras = barras_2min(ativos[SANIDADE], gatilho, args.cache)
            grafico_reclaim(ativos[SANIDADE], gatilho, barras, reclaims, args.resultados / "dell_vwap_2min.png")

    # 4. Relatório
    n_gatilhos = sum(g.data >= datas[0] for a in ativos.values() for g in a.gatilhos)
    dados = f"{len(universo) - len(ausentes)} papeis com dados ({len(ausentes)} sem dados no Yahoo{texto_cobertura})"
    regras = (
        f"EP modo {cfg.modo_ep}, compra por {cfg.gatilho}, medias {cfg.tipo_media}, stop {cfg.stop_tipo}, "
        f"ate {cfg.max_entradas} entrada(s) por gatilho"
    )
    if cfg.vwap != "nao":
        regras += ", VWAP ancorada no dia do gap"
    if cfg.vwap == "2min":
        regras += f" (stop do reclaim: {cfg.stop_reclaim})"
    print(f"""
Universo: {args.universo} + {SANIDADE}, {dados}
Periodo:  {dia(datas[1])} a {dia(datas[-1])} | Capital: US$ {num(cfg.capital, 0)}
Custos:   {pct(cfg.slippage, 2)} de slippage + {pct(cfg.corretagem, 2)} de corretagem, por lado
Regras:   {regras}
Gatilhos semanais: {n_gatilhos}

=== COMPARATIVO ===
{texto_comparativo(tabela)}

{legenda_saidas(cfg)}

=== TESTE DE SANIDADE: {SANIDADE} ({SANIDADE_INICIO[:4]}-{SANIDADE_FIM[:4]}), simulada sozinha ===
{texto_dell}
""")
    if ausentes:
        print(f"Sem dados no Yahoo (fora do teste): {', '.join(ausentes)}\n")

    tabela.to_csv(args.resultados / "comparativo.csv", index=False)
    trades.to_csv(args.resultados / "trades.csv", index=False)
    grafico_curvas(curvas, spy, args.resultados / "curvas_patrimonio.png")
    print(f"Arquivos salvos em {args.resultados}")


if __name__ == "__main__":
    main()
