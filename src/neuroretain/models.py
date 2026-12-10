"""Pembangun model: jaringan sekuensial Keras dan pipeline scikit-learn."""

import keras
import numpy as np
from keras import layers, ops
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from neuroretain import config

CATEGORICAL_FEATURES = ("session_gap", "skill_gap")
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


def build_networks(
    n_skills: int,
    level: str = "time",
    cell: str = "gru",
    head: str = "mlp",
    hidden: int = 128,
    embed_dim: int = 64,
    dropout: float = 0.2,
    **_training_options,
) -> tuple[keras.Model, keras.Model]:
    """Build the training network and its inference twin; both share the same layers.

    The training network predicts every position of a padded sequence. The
    inference network takes one student's history and a list of queries and
    returns one probability per query.

    Args:
        n_skills: number of skills.
        level: ``item`` (skills and item difficulty) or ``time`` (plus gaps and help use).
        cell: ``simple_rnn``, ``lstm`` or ``gru``.
        head: ``mlp`` or ``monotone`` (probability can only fall as the skill
            gap grows; needs ``level="time"``).
        hidden: state size.
        embed_dim: embedding size.
        dropout: dropout rate.
    """
    timed = level == "time"
    skills_shape = (None, config.MAX_SKILLS_PER_ITEM)
    history = {
        "h_inter": keras.Input(skills_shape, dtype="int32", name="h_inter"),
        "h_num": keras.Input((None, 4 if timed else 2), name="h_num"),
    }
    query = {
        "q_skills": keras.Input(skills_shape, dtype="int32", name="q_skills"),
        "q_num": keras.Input((None, 2), name="q_num"),
    }
    small = max(embed_dim // 8, 4)
    h_parts = [MeanEmbedding(2 * n_skills + 1, embed_dim)(history["h_inter"]), history["h_num"]]
    q_parts = [MeanEmbedding(n_skills + 1, embed_dim)(query["q_skills"]), query["q_num"]]
    if timed:
        history["h_gap"] = keras.Input((None,), dtype="int32", name="h_gap")
        query["q_cat"] = keras.Input((None, 3), dtype="int32", name="q_cat")
        h_parts.append(layers.Embedding(config.N_SESSION_GAP_BUCKETS, small)(history["h_gap"]))
        q_parts.append(
            layers.Embedding(config.N_SESSION_GAP_BUCKETS, small)(query["q_cat"][..., 0])
        )
        q_parts.append(layers.Embedding(config.MAX_COUNT_BUCKET + 1, small)(query["q_cat"][..., 2]))
    q_base = layers.Concatenate()(q_parts)
    q_full = q_base
    if timed and head == "mlp":
        gap = layers.Embedding(config.N_SKILL_GAP_BUCKETS, small)(query["q_cat"][..., 1])
        q_full = layers.Concatenate()([q_base, gap])
    states = RNN_CELLS[cell](hidden, return_sequences=True)(layers.Concatenate()(h_parts))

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
        logit = out(drop(hidden_layer(layers.Concatenate()([state_seq, full]))))
        if head == "monotone":
            logit = logit - rate(layers.Concatenate()([state_seq, base])) * log_days
        return ops.sigmoid(logit)

    train_net = keras.Model({**history, **query}, predict(states, q_base, q_full))
    # Inferensi: status setelah langkah terakhir riwayat, disiarkan ke semua kueri.
    last = states[:, -1:, :] + ops.zeros_like(q_full[..., :1])
    infer_net = keras.Model({**history, **query}, predict(last, q_base, q_full)[..., 0])
    return train_net, infer_net


def build_tabular(name: str, columns: list[str], seed: int) -> Pipeline:
    """Return a scikit-learn pipeline for ``name`` in {``logreg``, ``hgb``}."""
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
    else:
        prep = ColumnTransformer([("all", "passthrough", numeric + categorical)])
        model = HistGradientBoostingClassifier(
            categorical_features=list(range(len(numeric), len(columns))),
            early_stopping=False,
            random_state=seed,
        )
    return Pipeline([("prep", prep), ("model", model)])
