"""Local, light FreqAI model.

FreqAI gives the data pipeline: features, train/test split, scaling, label
pipeline, per-pair models, model storage and the ``do_predict`` flag. This file
only replaces the estimator with scikit-learn's histogram gradient boosting,
which trains on one CPU in seconds and needs no API, no key and no download of
a large library.
"""

from __future__ import annotations

from typing import Any

from freqtrade.freqai.base_models.BaseRegressionModel import BaseRegressionModel
from freqtrade.freqai.data_kitchen import FreqaiDataKitchen
from sklearn.ensemble import HistGradientBoostingRegressor


class NottraGradientModel(BaseRegressionModel):
    """Regression model for the return over the label period."""

    def fit(self, data_dictionary: dict[str, Any], dk: FreqaiDataKitchen, **kwargs: Any) -> Any:
        params = dict(self.model_training_parameters or {})
        params.setdefault("random_state", 42)
        model = HistGradientBoostingRegressor(**params)
        labels = data_dictionary["train_labels"]
        model.fit(
            data_dictionary["train_features"],
            labels.ravel() if hasattr(labels, "ravel") else labels,
        )
        return model
