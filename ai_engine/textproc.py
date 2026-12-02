"""
Text preprocessing and hand-crafted severity features for the complaint models.

These classes are referenced by the saved (joblib) model pipelines, so this module
path must stay stable: ai_engine.textproc
"""
import re

import numpy as np
from scipy import sparse
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

# Negations and quantity words carry meaning for complaints, so they are kept.
KEEP = {"no", "not", "nor", "never", "cannot", "all", "none", "only", "very", "too", "few", "many"}
STOP_WORDS = frozenset(w for w in ENGLISH_STOP_WORDS if w not in KEEP) | {
    "sir", "madam", "dear", "respected", "hello", "kindly", "please", "thank", "thanks", "request", "needful"
}
TOKEN_RE = re.compile(r"[a-z]+")


def light_stem(token):
    """Very small suffix stripper so 'leaking', 'leaks', 'leaked' share a stem."""
    for suf in ("ing", "edly", "ed", "es", "s"):
        if token.endswith(suf) and len(token) - len(suf) >= 3 and not token.endswith("ss"):
            return token[: -len(suf)]
    return token


def normalize(text):
    text = (text or "").lower()
    text = re.sub(r"https?://\S+", " url ", text)
    text = re.sub(r"\d+", " num ", text)
    return text


def tokenize(text):
    """lower-case -> tokenize -> stop-word removal -> light stemming"""
    return [light_stem(t) for t in TOKEN_RE.findall(normalize(text)) if t not in STOP_WORDS and len(t) > 1]


def preprocess(text):
    return " ".join(tokenize(text))


# Cue lexicons used as *additional* numeric features for the priority model. The model
# learns how much weight each cue deserves; they do not decide the label on their own.
CUES = {
    "safety": ["spark", "shock", "fire", "smoke", "burn", "gas", "leak gas", "collapse", "fall", "injur", "danger",
               "hazard", "unsafe", "live wire", "harass", "threat", "ragg", "brake", "rash", "poison", "accident"],
    "scale": ["all student", "entire", "whole", "hundreds", "everyone", "campus", "department", "hostel block",
              "every day", "many"],
    "academic": ["exam", "practical", "lecture", "class", "test", "semester", "assignment", "project", "result"],
    "urgency": ["urgent", "immediate", "immediately", "asap", "emergency", "today", "tomorrow", "right now"],
    "duration": ["week", "month", "again", "still", "nothing happened", "since", "repeated", "continuous"],
    "minor": ["minor", "small", "slight", "only me", "only my", "can wait", "not urgent", "few days", "inconvenience"],
}


class SeverityCues(BaseEstimator, TransformerMixin):
    """Counts cue phrases per group and returns a small dense->sparse feature block."""

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        rows = []
        for text in X:
            t = (text or "").lower()
            feats = [min(sum(t.count(c) for c in cues), 3) / 3.0 for cues in CUES.values()]
            feats.append(min(len(t.split()), 120) / 120.0)  # description length
            rows.append(feats)
        return sparse.csr_matrix(np.asarray(rows, dtype=float))

    def get_feature_names_out(self, input_features=None):
        return np.array([f"cue_{k}" for k in CUES] + ["cue_length"], dtype=object)
