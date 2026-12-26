"""Todos os parâmetros da estratégia em um só lugar.

Cada campo vira automaticamente uma opção de linha de comando em rodar_backtest.py.
Exemplo: `margem_toque` pode ser alterado com `--margem-toque 0.01`.
"""

from __future__ import annotations

from dataclasses import dataclass

OPCOES = {
    "tipo_media": ("EMA", "SMA"),
    "gatilho": ("rompimento", "fechamento"),
    "stop_tipo": ("percentual", "atr"),
    "modo_ep": ("A", "B"),
    "minima_ep": ("semanal", "diaria"),
    "vwap": ("nao", "diario", "2min"),
    "stop_reclaim": ("dia", "pullback"),
}


@dataclass(frozen=True)
class Config:
    # ---------------- Período e capital ----------------
    inicio: str = "2020-01-01"
    fim: str = "2026-12-31"
    capital: float = 100_000.0

    # ---------------- Setup semanal --------------------
    # 1. Base prévia
    sma_tendencia: int = 30  # semanas; a "MM30 semanal" de Weinstein
    base_semanas_min: int = 8
    base_semanas_max: int = 20
    base_fracao_min: float = 0.50  # "majoritariamente" = mais que esta fração das semanas
    base_margem: float = 0.05  # até 5% acima da SMA 30 ainda conta como "próximo a ela"
    # 2. Rompimento da SMA 30
    inclinacao_semanas: int = 4
    inclinacao_min: float = -0.01  # queda de até 1% em 4 semanas ainda conta como "achatada"
    # 3. Expansão de volume (basta uma das duas)
    volume_janela: int = 20  # 20 semanas para a barra semanal, 20 dias para a diária
    volume_semanal_mult: float = 1.5
    volume_diario_mult: float = 2.5
    # 4. Episodic Pivot (EP)
    modo_ep: str = "A"  # A = preço/volume | B = balanço, na data real de divulgação
    ep_alta_semanal: float = 0.12
    ep_salto_diario: float = 0.10
    ep_fechamento_min: float = 0.50  # 0,5 = fechou na metade superior da barra semanal
    ep_gap_min: float = 0.0  # ex.: 0.10 exige um gap de abertura de 10% em algum dia da semana; 0 = não exige
    eps_crescimento_min: float = 0.40  # só no modo B: lucro por ação contra um ano antes
    surpresa_min: float = 0.10  # só no modo B: quanto o resultado superou a estimativa

    # ---------------- Entrada no pullback --------------
    janela_pregoes: int = 30
    tipo_media: str = "EMA"  # EMA | SMA (vale para as médias diárias de entrada e da Saída A)
    margem_toque: float = 0.015
    gatilho: str = "rompimento"  # rompimento = compra ao superar a máxima do candle de toque
    #                              fechamento = 1º fechamento em alta acima da média; compra na abertura
    minima_ep: str = "semanal"  # mínima que o pullback não pode perder: barra semanal ou dia do salto
    max_entradas: int = 1  # entradas por gatilho semanal; 2 permite uma reentrada após ser estopado

    # ---------------- VWAP ancorada no dia do gap ------
    # VWAP é o preço médio ponderado pelo volume; aqui, somado desde a abertura do dia do gap.
    vwap: str = "nao"  # diario = testa também a compra no pullback até a VWAP, com barras diárias
    #                    2min = inclui ainda a compra no reclaim (o preço perde a VWAP e volta a fechar
    #                    acima dela) em barras de 2 minutos; precisa de uma chave da Massive
    inicio_2min: str = "2022-01-03"  # com `vwap = 2min`, a simulação começa aqui: o plano da Massive usado
    #                                  nos resultados publicados guarda 5 anos de barras de 2 minutos
    stop_reclaim: str = "dia"  # dia = 1 centavo abaixo da mínima do dia até a compra
    #                            pullback = mesmo stop das outras entradas (ver stop_tipo)

    # ---------------- Stop e tamanho da posição --------
    stop_tipo: str = "percentual"  # percentual = 0,5% abaixo da mínima do pullback | atr = 0,5 x ATR
    stop_margem: float = 0.005
    stop_atr_mult: float = 0.5
    atr_periodo: int = 14
    risco_por_trade: float = 0.015
    alocacao_max: float = 0.20
    caixa_minimo: float = 0.50  # ignora o sinal se o caixa cobre menos que isto do tamanho calculado

    # ---------------- Saídas ---------------------------
    saida_a_media: int = 21
    saida_a_fechamentos: int = 2
    parcial: bool = False  # Saída A: realiza 1/3 da posição em +3R
    parcial_r: float = 3.0
    parcial_fracao: float = 1 / 3
    sma_magic_line: int = 10  # semanas; "Magic Line" de Jesse Stine (Saída B)

    # ---------------- Custos, por lado -----------------
    slippage: float = 0.0010
    corretagem: float = 0.0005

    def __post_init__(self) -> None:
        for campo, validos in OPCOES.items():
            if getattr(self, campo) not in validos:
                raise ValueError(f"{campo} deve ser um destes: {', '.join(validos)}")
