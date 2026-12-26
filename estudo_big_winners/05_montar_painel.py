"""Passo 5: o painel do estudo. Uma linha = uma empresa em um fim de mês.

De cada lado da linha:
  ANTES  (o que você saberia no dia): crescimento do último balanço já publicado, preço, tamanho.
  DEPOIS (o que se quer prever): retorno total nos 12 meses seguintes.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

from comum import DADOS

# colunas inteiras vazias (ação recém-listada) geram só avisos; o resultado correto é "sem dado"
warnings.filterwarnings("ignore", message="All-NaN|Degrees of freedom|Mean of empty")

INICIO = pd.Timestamp("2019-06-28")   # antes disso a base de preços mistura tickers reciclados
HORIZONTES = {"3m": 3, "6m": 6, "12m": 12}
VALIDADE_BALANCO = 190                # dias entre o fim do período e a data do sinal

# SIC = Standard Industrial Classification, o código de setor usado pela SEC.
# Nestes setores "receita" tem outro significado (juros, prêmios) ou não há operação (SPAC).
FINANCEIROS = [(6020, 6099), (6110, 6199), (6310, 6411), (6726, 6726), (6770, 6770), (6798, 6799)]


def setor(sic: pd.Series) -> pd.Series:
    s = pd.to_numeric(sic, errors="coerce")
    fin = np.zeros(len(s), bool)
    for a, b in FINANCEIROS:
        fin |= s.between(a, b).to_numpy()
    return pd.Series(np.select(
        [fin, s.isin([2833, 2834, 2835, 2836, 8731]), s.between(3840, 3851) | s.between(8000, 8099),
         s.between(7370, 7379) | s.between(3570, 3579) | s.between(3660, 3679) | s.eq(3559),
         s.between(1300, 1399) | s.between(2900, 2999) | s.between(1200, 1299),
         s.between(1000, 1099) | s.between(1400, 1499) | s.between(3300, 3399),
         s.between(5200, 5999), s.between(4900, 4999), s.between(6000, 6999), s.isna()],
        ["banco/seguro/REIT/SPAC", "biotecnologia/farma", "saúde", "tecnologia", "energia", "mineração/metais",
         "varejo/restaurantes", "utilidades", "outros financeiros", "sem setor"], default="indústria/outros"), index=sic.index)


def acoes_confiaveis(media: pd.Series, capa: pd.Series) -> pd.Series:
    """Nº de ações: média diluída da DRE; se divergir mais de 5x do nº da capa do balanço, fica o maior
    (o erro típico é a empresa informar em milhares, o que encolhe o número)."""
    razao = media / capa
    r = media.where(razao.isna() | razao.between(0.2, 5), np.fmax(media, capa))
    return r.fillna(capa)


def corrigir_escala(valor: pd.Series, volume_diario: pd.Series) -> pd.Series:
    """Nenhuma empresa negocia mais que o próprio valor TODO dia (mediana de 3 meses).
    Se parece que sim, o nº de ações estava em milhares; se nem x1000 resolve, fica sem dado."""
    v = valor.where(~(valor < volume_diario), valor * 1000)
    return v.where(~(v < volume_diario) & (v < 2e13))


class Precos:
    """Matriz dia x ação do índice de retorno total, com acesso rápido."""

    def __init__(self, p: pd.DataFrame):
        self.dias = np.sort(p["data"].unique()).astype("datetime64[D]")
        self.n_pid = int(p["pid"].max()) + 1
        i, j = np.searchsorted(self.dias, p["data"].to_numpy().astype("datetime64[D]")), p["pid"].to_numpy()

        def mat(col):
            m = np.full((len(self.dias), self.n_pid), np.nan)
            m[i, j] = p[col].to_numpy()
            return m

        self.idx = mat("idx_total")
        self.bruto = mat("bruto")
        self.split = mat("split_acum")
        self.fin = self.bruto * mat("volume")
        neg = np.isfinite(self.idx)
        self.ultimo = np.where(neg.any(0), len(self.dias) - 1 - np.argmax(neg[::-1], axis=0), -1)
        self.primeiro = np.where(neg.any(0), np.argmax(neg, axis=0), len(self.dias))
        self.idx_cheio = pd.DataFrame(self.idx).ffill().to_numpy()  # parado no último preço após sair da bolsa
        self.bruto_cheio = pd.DataFrame(self.bruto).ffill(limit=5).to_numpy()
        self.split_cheio = pd.DataFrame(self.split).ffill().bfill().to_numpy()

    def pos(self, data) -> int:
        """Último pregão até a data."""
        return int(np.searchsorted(self.dias, np.datetime64(data, "D"), side="right")) - 1


def fim_do_horizonte(t: pd.Timestamp, meses: int) -> pd.Timestamp:
    """Último dia do calendário, `meses` meses depois do mês de t."""
    return (t.to_period("M") + meses).end_time.normalize()


def ultimo_dia_util(fim_mes: pd.Timestamp) -> pd.Timestamp:
    return fim_mes if fim_mes.weekday() < 5 else fim_mes - pd.offsets.BDay(1)


def fins_de_mes(dias: np.ndarray) -> pd.DatetimeIndex:
    s = pd.Series(pd.to_datetime(dias))
    f = s.groupby(s.dt.to_period("M")).max()
    if s.max() < ultimo_dia_util(fim_do_horizonte(s.max(), 0)):  # mês corrente ainda não terminou
        f = f.iloc[:-1]
    return pd.DatetimeIndex(f)


def sinais_no_dia(cr: pd.DataFrame, t: pd.Timestamp) -> pd.DataFrame:
    """Balanço mais recente de cada empresa entregue ANTES de t (estritamente) e ainda 'fresco'."""
    x = cr[(cr["filed"] < t) & (cr["filed"] >= t - pd.Timedelta(days=VALIDADE_BALANCO))
           & (cr["period"] >= t - pd.Timedelta(days=VALIDADE_BALANCO))]
    return x.sort_values(["period", "filed"]).drop_duplicates("cik", keep="last")


def montar(p: pd.DataFrame, cad: pd.DataFrame, cr: pd.DataFrame) -> pd.DataFrame:
    P = Precos(p)
    log_idx = np.log(P.idx_cheio)
    ret_d = np.diff(log_idx, axis=0, prepend=np.nan)
    ret_d[~np.isfinite(P.idx)] = np.nan
    fotos = np.sort(cad["data"].unique())
    cad = cad.sort_values("data")
    cik_principal = cad[cad["cik"].notna()].groupby("pid")["cik"].agg(lambda x: x.mode().iloc[0])
    ciks_com_balanco = set(cr["cik"])
    meses = [t for t in fins_de_mes(P.dias) if t >= INICIO]
    partes = []
    for t in meses:
        i = P.pos(t)
        foto = fotos[np.searchsorted(fotos, np.datetime64(t + pd.Timedelta(days=4)), side="right") - 1]
        x = cad[cad["data"] == foto][["pid", "ticker", "name", "cik"]].drop_duplicates("pid").copy()
        pid = x["pid"].to_numpy()
        # precisa ter negociado no próprio dia do sinal (preço de compra real)
        x["preco"] = P.bruto[i, pid]
        x = x[x["preco"].notna()]
        pid = x["pid"].to_numpy()
        j63, j252, j21 = max(i - 62, 0), max(i - 252, 0), max(i - 21, 0)
        with np.errstate(all="ignore"):
            x["volume_usd"] = np.nanmedian(P.fin[j63:i + 1, pid], axis=0)
            x["mom_12_1"] = np.where(P.primeiro[pid] <= j252 + 5, P.idx_cheio[j21, pid] / P.idx_cheio[j252, pid] - 1, np.nan)
            x["ret_1m"] = P.idx_cheio[i, pid] / P.idx_cheio[j21, pid] - 1
            x["vol_anual"] = np.nanstd(ret_d[max(i - 125, 0):i + 1, pid], axis=0) * np.sqrt(252)
            x["n_pregoes"] = np.isfinite(P.idx[max(i - 125, 0):i + 1, pid]).sum(0)
            x["dist_max_52s"] = P.idx_cheio[i, pid] / np.nanmax(P.idx[j252:i + 1, pid], axis=0) - 1

        # ---- DEPOIS: retornos à frente
        for nome, h in HORIZONTES.items():
            alvo = fim_do_horizonte(t, h)
            f = P.pos(alvo)
            if P.dias[-1] < np.datetime64(ultimo_dia_util(alvo), "D"):  # janela ainda não terminou
                x[f"ret_{nome}"] = np.nan
                continue
            x[f"ret_{nome}"] = P.idx_cheio[f, pid] / P.idx_cheio[i, pid] - 1
            if nome == "12m":
                x["saiu_da_bolsa"] = P.ultimo[pid] < f - 10
                x["preco_saida"] = np.where(x["saiu_da_bolsa"], P.bruto[np.clip(P.ultimo[pid], 0, None), pid], np.nan)
                jan = P.idx[i + 1:f + 1, pid]
                with np.errstate(all="ignore"):
                    x["pico_12m"] = np.nanmax(jan, axis=0) / P.idx_cheio[i, pid] - 1
                    x["fundo_12m"] = np.nanmin(jan, axis=0) / P.idx_cheio[i, pid] - 1

        # ---- ANTES: último balanço publicado. Se o CIK do mês não tem balanços, usa o principal da ação.
        alt = x["pid"].map(cik_principal)
        x["cik"] = np.where(x["cik"].isin(ciks_com_balanco), x["cik"], alt)
        s = sinais_no_dia(cr, t)
        x = x.merge(s.rename(columns={"name": "nome_sec"}), on="cik", how="left")
        # uma ação por empresa: a classe mais negociada (ex.: GOOGL e GOOG contam uma vez)
        x = x.sort_values("volume_usd", ascending=False)
        x = x[x["cik"].isna() | ~x.duplicated("cik")]
        x.insert(0, "data", t)
        # valor de mercado = ações do balanço x preço bruto, corrigido por splits desde a entrega
        ok = x["filed"].notna()
        ie = np.array([P.pos(d) for d in x.loc[ok, "filed"]], dtype=int)
        aj = P.split_cheio[i, x.loc[ok, "pid"]] / P.split_cheio[ie, x.loc[ok, "pid"]]
        x.loc[ok, "valor_mercado"] = acoes_confiaveis(x.loc[ok, "acoes"], x.loc[ok, "acoes_capa"]) * aj * x.loc[ok, "preco"]
        x["valor_mercado"] = corrigir_escala(x["valor_mercado"], x["volume_usd"])
        partes.append(x)
    r = pd.concat(partes, ignore_index=True)
    r["setor"] = setor(r["sic"])
    r["p_receita"] = r["valor_mercado"] / r["receita_12m"].where(r["receita_12m"] > 0)
    return r


if __name__ == "__main__":
    p = pd.read_parquet(DADOS / "diario.parquet", columns=["data", "pid", "bruto", "volume", "idx_total", "split_acum"])
    cad = pd.read_parquet(DADOS / "cadastro_encadeado.parquet")
    cr = pd.read_parquet(DADOS / "crescimento.parquet")
    r = montar(p, cad, cr)
    r.to_parquet(DADOS / "painel.parquet", index=False)
    com = r[r["ret_12m"].notna()]
    print(f"{len(r):,} linhas empresa-mês; {r.data.nunique()} meses ({r.data.min():%Y-%m} a {r.data.max():%Y-%m})")
    print(f"com 12 meses completos à frente: {com.data.nunique()} meses, até {com.data.max():%Y-%m}")
    print(f"com balanço válido: {r.adsh.notna().mean():.0%}; saíram da bolsa em 12 meses: {com.saiu_da_bolsa.mean():.1%}")
