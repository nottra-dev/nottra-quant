# Credits

## Engine

- **Freqtrade 2026.11**, crypto trading bot. License: **GPL-3.0**.
  Source: https://github.com/freqtrade/freqtrade
  License text: https://github.com/freqtrade/freqtrade/blob/develop/LICENSE
  Freqtrade is used unmodified as a dependency. The strategies, data checks,
  walk-forward runner, metrics, report and paper harness in this repository are
  our own work and are licensed MIT. The combined work that includes Freqtrade
  is distributed under GPL-3.0. See the README section "Licenses".

## Libraries

- **TA-Lib** (`ta-lib` Python package), BSD license: https://github.com/TA-Lib/ta-lib-python
- **pandas**, BSD-3-Clause: https://github.com/pandas-dev/pandas
- **NumPy**, BSD-3-Clause: https://github.com/numpy/numpy
- **Matplotlib**, PSF-based license: https://github.com/matplotlib/matplotlib
- **ccxt**, MIT: https://github.com/ccxt/ccxt
- **PyArrow**, Apache-2.0: https://github.com/apache/arrow
- **scikit-learn**, BSD-3-Clause: https://github.com/scikit-learn/scikit-learn
  Used for the FreqAI model (`HistGradientBoostingRegressor`) and for the
  calibrator check.
- **DataSieve**, MIT: https://github.com/rt-sl/datasieve
  FreqAI data cleaning. Imported by Freqtrade's FreqAI module.
- **XGBoost**, Apache-2.0: https://github.com/dmlc/xgboost
  Freqtrade's FreqAI module imports it. This project does not use its model.
- **pytest**, MIT: https://github.com/pytest-dev/pytest
- **Ruff**, MIT: https://github.com/astral-sh/ruff

## Data

- **Coinbase Exchange public candles API**,
  `https://api.exchange.coinbase.com/products/{product}/candles`.
  The endpoint is public and read-only. No key is used and no order endpoint is
  called. Candles are stored in `user_data/data/coinbase/` and are **not** MIT:
  they belong to Coinbase and are used under the Coinbase API terms.
  https://www.coinbase.com/legal/user_agreement
- The cached candles are not committed to the repository. `nottra-quant data`
  downloads them again from the public endpoint.

## License of this repository

MIT, copyright 2026 Nottra. Full text in `LICENSE`.
