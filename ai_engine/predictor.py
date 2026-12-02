"""
Real-time prediction service. Loads the saved models once per process and analyses
complaint text. If the model files are missing or were built with a different
scikit-learn version, they are retrained automatically from the bundled dataset.
"""
import json
import logging
import re
import threading

import joblib
import sklearn

from . import training

log = logging.getLogger(__name__)
_lock = threading.Lock()
_state = {"cat": None, "pri": None, "metrics": None}

WORD_RE = re.compile(r"[A-Za-z]{3,}")


def _load():
    m = training
    need_train = not (m.CATEGORY_MODEL.exists() and m.PRIORITY_MODEL.exists() and m.METRICS.exists())
    if not need_train:
        try:
            metrics = json.loads(m.METRICS.read_text())
            if metrics.get("sklearn_version") != sklearn.__version__:
                log.warning("Model built with scikit-learn %s, running %s: retraining",
                            metrics.get("sklearn_version"), sklearn.__version__)
                need_train = True
        except Exception:
            need_train = True
    if need_train:
        training.train_models(log=log.info)
    _state["cat"] = joblib.load(m.CATEGORY_MODEL)
    _state["pri"] = joblib.load(m.PRIORITY_MODEL)
    _state["metrics"] = json.loads(m.METRICS.read_text())


def ensure_loaded():
    if _state["cat"] is None:
        with _lock:
            if _state["cat"] is None:
                _load()


def reload_models():
    with _lock:
        _state["cat"] = None
        _load()


def get_metrics():
    ensure_loaded()
    return _state["metrics"]


def _proba(model, text):
    probs = model.predict_proba([text])[0]
    return {str(c): float(p) for c, p in zip(model.classes_, probs)}


def _key_terms(model, text, label, limit=5):
    """Leave-one-word-out explanation: how much does removing each word lower the
    probability of the predicted label? Works for any of the candidate algorithms."""
    base = _proba(model, text).get(label, 0.0)
    words = []
    for w in WORD_RE.findall(text):
        if w.lower() not in (x.lower() for x in words):
            words.append(w)
    words = words[:40]
    if not words:
        return []
    variants = [re.sub(r"\b%s\b" % re.escape(w), " ", text, flags=re.IGNORECASE) for w in words]
    idx = list(model.classes_).index(label)
    probs = model.predict_proba(variants)[:, idx]
    scored = sorted(((base - p, w) for p, w in zip(probs, words)), reverse=True)
    return [{"term": w.lower(), "impact": round(float(d), 4)} for d, w in scored[:limit] if d > 0.005]


def analyze(title, description):
    """Returns predicted category/priority with confidences, full probability
    distributions, key terms and the model version."""
    ensure_loaded()
    text = f"{title or ''}. {description or ''}".strip()
    cat_p = _proba(_state["cat"], text)
    pri_p = _proba(_state["pri"], text)
    cat = max(cat_p, key=cat_p.get)
    pri = max(pri_p, key=pri_p.get)
    metrics = _state["metrics"]
    return {
        "category": cat,
        "category_confidence": round(cat_p[cat], 4),
        "category_probabilities": {k: round(v, 4) for k, v in sorted(cat_p.items(), key=lambda kv: -kv[1])},
        "priority": pri,
        "priority_confidence": round(pri_p[pri], 4),
        "priority_probabilities": {k: round(v, 4) for k, v in sorted(pri_p.items(), key=lambda kv: -kv[1])},
        "category_terms": _key_terms(_state["cat"], text, cat),
        "priority_terms": _key_terms(_state["pri"], text, pri),
        "model_version": f"{metrics['version']} · {metrics['category']['algorithm']} / {metrics['priority']['algorithm']}",
    }
