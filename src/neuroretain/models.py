"""Pembangun model: jaringan sekuensial Keras dan pipeline scikit-learn."""

import keras
import numpy as np
from keras import layers, ops
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from neuroretain import config

CATEGORICAL_FEATURES = ("session_gap", "skill_gap", "lag_gap", "skill_gap_strict")
RNN_CELLS = {"simple_rnn": layers.SimpleRNN, "lstm": layers.LSTM, "gru": layers.GRU}


class MeanEmbedding(layers.Layer):
    """Embed integer ids and average over the last axis, ignoring id 0.

    Lets one sequence step carry several skills (a multi-skill item) without
    expanding the sequence, which would leak the label between sibling skills.
    """

    def __init__(self, input_dim: int, output_dim: int, **kwargs) -> None:
        """Create a table of ``input_dim`` embeddings of size ``output_dim``."""
        super().__init__(**kwargs)
        self.table = self.add_weight(shape=(input_dim, output_dim), initializer="uniform")

    def call(self, ids):
        """Return the mean embedding of the non-zero ids."""
        ids = ops.cast(ids, "int32")
        mask = ops.cast(ids > 0, "float32")[..., None]
        total = ops.sum(ops.take(self.table, ids, axis=0) * mask, axis=-2)
        return total / ops.maximum(ops.sum(mask, axis=-2), 1.0)


class AddPosition(layers.Layer):
    """Add a learned position embedding (attention has no notion of order)."""

    def __init__(self, seq_len: int, dim: int, **kwargs) -> None:
        """Create one embedding of size ``dim`` per position."""
        super().__init__(**kwargs)
        self.table = self.add_weight(shape=(seq_len, dim), initializer="uniform")

    def call(self, x):
        """Return ``x`` plus the position embeddings."""
        return x + self.table[: ops.shape(x)[1]]


def _history_inputs(level: str, item_id: bool) -> dict:
    n_numeric = {"skill": 0, "item": 2, "time": 4}[level]
    inputs = {
        "h_inter": keras.Input((None, config.MAX_SKILLS_PER_ITEM), dtype="int32", name="h_inter")
    }
    if n_numeric:
        inputs["h_num"] = keras.Input((None, n_numeric), name="h_num")
    if level == "time":
        inputs["h_gap"] = keras.Input((None,), dtype="int32", name="h_gap")
    if item_id:
        inputs["h_item"] = keras.Input((None,), dtype="int32", name="h_item")
    return inputs


def _query_inputs(level: str, item_id: bool) -> dict:
    inputs = {
        "q_skills": keras.Input((None, config.MAX_SKILLS_PER_ITEM), dtype="int32", name="q_skills")
    }
    if level != "skill":
        inputs["q_num"] = keras.Input((None, 2), name="q_num")
    if level == "time":
        inputs["q_cat"] = keras.Input((None, 3), dtype="int32", name="q_cat")
    if item_id:
        inputs["q_item"] = keras.Input((None,), dtype="int32", name="q_item")
    return inputs


def build_networks(
    n_skills: int,
    n_items: int,
    level: str = "time",
    cell: str = "gru",
    head: str = "mlp",
    item_id: bool = False,
    hidden: int = 128,
    embed_dim: int = 64,
    dropout: float = 0.2,
    seq_len: int | None = None,
    **_unused,
) -> tuple[keras.Model, keras.Model | None]:
    """Build the training network and, for recurrent cells, its inference twin.

    Both share the same layers. The training network predicts every position of
    a padded sequence. The inference network takes one student's history and a
    list of queries and returns one probability per query.

    Args:
        n_skills: number of skills.
        n_items: number of items.
        level: information level, one of ``config.FEATURE_LEVELS``.
        cell: ``simple_rnn``, ``lstm``, ``gru`` or ``attention``.
        head: ``mlp`` or ``monotone`` (probability can only fall as the skill
            gap grows; needs ``level="time"``).
        item_id: also embed the item id (ablation; not portable to new items).
        hidden: state size.
        embed_dim: embedding size.
        dropout: dropout rate.
        seq_len: padded length, needed only for ``cell="attention"``.
    """
    history, query = _history_inputs(level, item_id), _query_inputs(level, item_id)
    small = max(embed_dim // 8, 4)

    h_parts = [MeanEmbedding(2 * n_skills + 1, embed_dim)(history["h_inter"])]
    q_parts = [MeanEmbedding(n_skills + 1, embed_dim)(query["q_skills"])]
    if "h_num" in history:
        h_parts.append(history["h_num"])
        q_parts.append(query["q_num"])
    if "h_gap" in history:
        h_parts.append(layers.Embedding(config.N_SESSION_GAP_BUCKETS, small)(history["h_gap"]))
        q_parts.append(
            layers.Embedding(config.N_SESSION_GAP_BUCKETS, small)(query["q_cat"][..., 0])
        )
        q_parts.append(layers.Embedding(config.MAX_COUNT_BUCKET + 1, small)(query["q_cat"][..., 2]))
    if item_id:
        h_parts.append(layers.Embedding(2 * (n_items + 1), embed_dim)(history["h_item"]))
        q_parts.append(layers.Embedding(n_items + 1, embed_dim)(query["q_item"]))
    q_base = layers.Concatenate()(q_parts) if len(q_parts) > 1 else q_parts[0]
    q_full = q_base
    if level == "time" and head == "mlp":
        gap = layers.Embedding(config.N_SKILL_GAP_BUCKETS, small)(query["q_cat"][..., 1])
        q_full = layers.Concatenate()([q_base, gap])
    h_vec = layers.Concatenate()(h_parts) if len(h_parts) > 1 else h_parts[0]

    if cell == "attention":
        x = AddPosition(seq_len, hidden)(layers.Dense(hidden)(h_vec))
        attended = layers.MultiHeadAttention(4, hidden // 4, dropout=dropout)(
            x, x, use_causal_mask=True
        )
        x = layers.LayerNormalization()(x + attended)
        feed = layers.Dense(hidden)(layers.Dense(hidden, activation="relu")(x))
        states = layers.LayerNormalization()(x + feed)
    else:
        states = RNN_CELLS[cell](hidden, return_sequences=True)(h_vec)

    hidden_layer = layers.Dense(hidden, activation="relu")
    drop = layers.Dropout(dropout)
    out = layers.Dense(1)
    if head == "monotone":
        # logit = dasar - laju * log(1 + hari sejak skill terakhir dilatih), laju >= 0
        days = [0.0, 0.0, *(h / 24 for h in config.SKILL_GAP_EDGES_HOURS)]
        log_days = layers.Embedding(
            len(days),
            1,
            trainable=False,
            embeddings_initializer=keras.initializers.Constant(np.log1p(days)[:, None]),
        )(query["q_cat"][..., 1])
        rate = layers.Dense(1, activation="softplus")

    def predict(state_seq, base, full):
        z = drop(hidden_layer(layers.Concatenate()([state_seq, full])))
        logit = out(z)
        if head == "monotone":
            logit = logit - rate(layers.Concatenate()([state_seq, base])) * log_days
        return ops.sigmoid(logit)

    train_net = keras.Model({**history, **query}, predict(states, q_base, q_full))
    if cell == "attention":
        return train_net, None
    # Inferensi: status setelah langkah terakhir riwayat, disiarkan ke semua kueri.
    last = states[:, -1:, :] + ops.zeros_like(q_full[..., :1])
    infer_net = keras.Model({**history, **query}, predict(last, q_base, q_full)[..., 0])
    return train_net, infer_net


def build_tabular(name: str, columns: list[str], seed: int) -> Pipeline:
    """Return a scikit-learn pipeline for ``name`` in {``logreg``, ``hgb``, ``forest``}."""
    categorical = [c for c in columns if c in CATEGORICAL_FEATURES]
    numeric = [c for c in columns if c not in CATEGORICAL_FEATURES]
    if name == "logreg":
        prep = ColumnTransformer(
            [
                ("num", StandardScaler(), numeric),
                ("cat", OneHotEncoder(handle_unknown="ignore"), categorical),
            ]
        )
        model = LogisticRegression(max_iter=1000)
    elif name == "hgb":
        prep = ColumnTransformer([("all", "passthrough", numeric + categorical)])
        model = HistGradientBoostingClassifier(
            categorical_features=list(range(len(numeric), len(columns))),
            early_stopping=False,
            random_state=seed,
        )
    else:
        prep = ColumnTransformer([("all", "passthrough", numeric + categorical)])
        model = RandomForestClassifier(
            n_estimators=200, min_samples_leaf=50, max_samples=0.2, n_jobs=-1, random_state=seed
        )
    return Pipeline([("prep", prep), ("model", model)])
