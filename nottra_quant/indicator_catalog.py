"""Catalogo di indicatori (block 57).

Ogni record ha: nome, categoria (trend, momentum, volatilità, volume,
orderflow-ready, statistiche), parametri, formula in una riga e la
funzione di calcolo (funzione pura su Series). Gli indicatori che
richiedono dati di orderflow vero non sono conteggiati nel totale.
"""
from nottra_quant import indicators as _ind

FAMILIES: list[tuple[str, str, list[dict], str, str]] = [
    ("SMA({n})", "trend", [{"n": n} for n in range(2, 101)],
     "SMA(n): media mobile semplice a finestra n", "sma"),
    ("EMA({n})", "trend", [{"n": n} for n in range(2, 101)],
     "EMA(n): media mobile esponenziale a finestra n", "ema"),
    ("WMA({n})", "trend", [{"n": n} for n in range(2, 101)],
     "WMA(n): media mobile pesata a finestra n", "wma"),
    ("HMA({n})", "trend", [{"n": n} for n in range(2, 101)],
     "HMA(n): media mobile armonica (due EMA incatenate)", "hma"),
    ("KAMA(fast={fast}, slow={slow}, smooth={smooth})", "trend",
     [{"fast": f, "slow": s, "smooth": g} for f in (5, 8, 9, 12, 16, 20)
      for s in (26, 34, 50) for g in (3, 5, 9)],
     "KAMA: K = CS / (CS - ER)", "kama"),
    ("SUPERTREND(atr_len={atr_len}, mult={mult})", "trend",
     [{"atr_len": a, "mult": m} for a in (10, 14, 20, 50, 100) for m in (0.5, 1.0, 1.5, 2.0, 2.5)],
     "Supertrend: canale di trailing band basato su ATR", "supertrend"),
    ("DONCHIAN(n={n}, mult={mult})", "trend",
     [{"n": n, "mult": m} for n in (5, 10, 20, 50, 100, 200) for m in (0.5, 1.0, 1.5, 2.0)],
     "Donchian: mediana tra max high e min low +/- mult*ATR", "donchian"),
    ("KELTNER(n={n}, atr_len={atr_len}, mult={mult})", "trend",
     [{"n": n, "atr_len": a, "mult": m} for n in (10, 20, 50, 100) for a in (14, 20) for m in (0.5, 1.0, 1.5)],
     "Keltner: media EMA del close +/- mult*ATR", "keltner"),
    ("ADX(period={period})", "trend", [{"period": p} for p in (14, 20, 25, 50, 100)],
     "ADX: media delle DMI", "adx"),
    ("DMI(period={period}, atr_len={atr_len})", "trend",
     [{"period": p, "atr_len": a} for p in (14, 20, 25) for a in (10, 14, 20)],
     "DMI: (DI+ - DI-) / (DI+ + DI-)", "dmi"),
    ("Aroon(p={p}, q={q})", "trend",
     [{"p": p, "q": q} for p in (5, 10, 14, 20, 30) for q in (3, 5, 8, 13)],
     "Aroon: posizione del close rispetto a (max high - min low) su q", "aroon"),
    ("ICHIMOKU", "trend", [{}], "Ichimoku: linea Tenkan-sen (media di max/min su n1)", "ichimoku"),
    ("RSI({n})", "momentum", [{"n": n} for n in range(2, 121)],
     "RSI(n): (RS - 1) / (RS + 1) con RS = avg gain / avg loss", "rsi"),
    ("STC(k={k}, d={d})", "momentum",
     [{"k": k, "d": d} for k in (5, 9, 14, 21, 30, 50) for d in (3, 5, 7, 14)],
     "STC: %K = stoc(k), %D = media mobile di %K su d", "stoch"),
    ("MACD(fast={fast}, slow={slow}, signal={signal})", "momentum",
     [{"fast": f, "slow": s, "signal": g} for f in (5, 8, 9, 12, 16, 20) for s in (26, 34, 50) for g in (3, 5, 9)],
     "MACD: (EMA fast - EMA slow) - EMA(signal)", "macd"),
    ("CCI(n={n})", "momentum", [{"n": n} for n in (10, 14, 20, 30, 50)],
     "CCI(n): (media close - media medio h/l/c) / (std medio * 0.015 * n)", "cci"),
    ("WILLIAMS(n={n})", "momentum", [{"n": n} for n in (10, 14, 30, 50)],
     "WILLIAMS(n): -100 * (max high n - close) / (max high n - min low n)", "williams"),
    ("Awesome", "momentum", [{}], "Awesome: JSL - JSLm (EMA5 - EMA3 of JSL)", "awesome"),
    ("ATR(n={n})", "volatilità", [{"n": n} for n in (5, 10, 14, 20, 50, 100)],
     "ATR(n): media di true range su n", "atr"),
    ("BB(n={n}, std={std})", "volatilità",
     [{"n": n, "std": s} for n in (10, 20, 50, 100) for s in (1.0, 1.5, 2.0, 3.0)],
     "BB(n, std): media +/- std * dev standard delle deviazioni", "bb"),
    ("CHOP(n={n})", "volatilità", [{"n": n} for n in (14, 20, 50)],
     "CHOP(n): range medio / ATR medio", "chop"),
    ("RV", "volatilità", [{}], "RV: deviazione standard dei rendimenti", "rv"),
    ("OBV", "volume", [{}], "OBV: accumulo volume * prezzo", "obv"),
    ("AD", "volume", [{}], "AD: posizione media dei volumi", "ad"),
    ("CHAININ", "volume", [{}], "CHAININ: media mobile 3 di 2*close - open - prev close", "chaikin"),
    ("CMF", "volume", [{}], "CMF: (close*vol - prev close*prev vol) / (vol + prev vol)", "cmf"),
    ("MFI", "volume", [{}], "MFI: 100 * (pos - neg) / (pos - neg + pos + neg)", "mfi"),
    ("VWAP(n={n})", "volume", [{"n": n} for n in (5, 10, 20, 50, 100)],
     "VWAP(n): media del price-time weighted", "vwap"),
    ("mean", "statistiche", [{}], "mean: media dei close", "mean"),
    ("median", "statistiche", [{}], "median: mediana dei close", "median"),
    ("std", "statistiche", [{}], "std: deviazione standard dei close", "std"),
    ("var", "statistiche", [{}], "var: varianza dei close", "var"),
    ("sum_", "statistiche", [{}], "sum_: somma dei close", "sum_"),
    ("min_", "statistiche", [{}], "min_: minimo dei close", "min_"),
    ("max_", "statistiche", [{}], "max_: massimo dei close", "max_"),
    ("range_", "statistiche", [{}], "range_: max - min dei close", "range_"),
    ("count", "statistiche", [{}], "count: numero di candele", "count"),
    ("skew", "statistiche", [{}], "skew: terzo momento normalizzato", "skew"),
    ("kurtosis", "statistiche", [{}], "kurtosis: quarto momento normalizzato meno 3", "kurtosis"),
    ("doji", "statistiche", [{}], "doji: |close-open| <= tol*|close|", "doji"),
    ("hammer", "statistiche", [{}], "hammer: colpo di calo con corpo della barra i piccola", "hammer"),
    ("shooting_star", "statistiche", [{}], "shooting_star: colpo di rialzo con corpo della barra i grande", "shooting_star"),
]

ORDERFLOW: list[tuple[str, str]] = [
    ("OrderFlowDelta", "richiede dati orderflow (non misurato)"),
    ("NetVolume", "richiede dati orderflow (non misurato)"),
    ("VolumeDelta", "richiede dati orderflow (non misurato)"),
]


def build_catalog() -> list[dict]:
    records: list[dict] = []
    for name_fmt, category, params_list, formula, func_name in FAMILIES:
        func = getattr(_ind, func_name)
        for params in params_list:
            records.append({
                "name": name_fmt.format(**params),
                "category": category,
                "params": params,
                "formula": formula,
                "func": func,
            })
    for name, note in ORDERFLOW:
        records.append({
            "name": name,
            "category": "orderflow-ready",
            "params": None,
            "formula": note,
            "func": None,
        })
    return records


CATALOG = build_catalog()
