"""
Training and evaluation for the two complaint models.

    Category model : TF-IDF (word 1-2 grams + character 3-5 grams) -> classifier
    Priority model : the same TF-IDF features + SeverityCues numeric features -> classifier

Evaluation protocol (honest by design)
--------------------------------------
* The bundled dataset is SYNTHETIC (see dataset/DATASET.md). Metrics describe how well
  the models learned that sample data, not performance on real institutional complaints.
* Train/test split is GROUPED by issue: roughly 20% of the distinct issues in every
  category are held out completely, so test sentences describe problems the model never
  saw during training. This avoids the inflated scores that template leakage causes.
* Algorithm selection uses 5-fold GroupKFold cross-validation on the training part only.
* The selected algorithm is then evaluated once on the held-out test issues.
* The deployed model is finally refit on all synthetic rows plus any complaints whose
  labels an admin reviewed in the application (feedback rows). Feedback rows are never
  used in the test set.
"""
import csv
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, classification_report, confusion_matrix,
                             precision_recall_fscore_support)
from sklearn.model_selection import GroupKFold, cross_val_score
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

from .textproc import SeverityCues, normalize, tokenize

BASE = Path(__file__).resolve().parent
DATASET = BASE / "dataset" / "complaints_dataset.csv"
ARTIFACTS = BASE / "artifacts"
CATEGORY_MODEL = ARTIFACTS / "category_model.joblib"
PRIORITY_MODEL = ARTIFACTS / "priority_model.joblib"
METRICS = ARTIFACTS / "metrics.json"

CATEGORIES = ["Infrastructure", "Electrical", "Water Supply", "Computer Laboratory", "Classroom", "Canteen",
              "Sanitation", "Library", "Internet / Network", "Transportation", "Other"]
PRIORITIES = ["HIGH", "MEDIUM", "LOW"]
SEED = 42


def load_dataset(path=DATASET):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def grouped_split(rows, test_share=0.2, seed=SEED):
    """Hold out ~test_share of the issues of every category (at least 2)."""
    rnd = random.Random(seed)
    test_issues = set()
    by_cat = {}
    for r in rows:
        by_cat.setdefault(r["category"], set()).add(r["issue_id"])
    for cat, issues in sorted(by_cat.items()):
        issues = sorted(issues)
        k = max(2, round(len(issues) * test_share))
        test_issues.update(rnd.sample(issues, k))
    train = [r for r in rows if r["issue_id"] not in test_issues]
    test = [r for r in rows if r["issue_id"] in test_issues]
    return train, test, sorted(test_issues)


def _text_features():
    return [
        ("word", TfidfVectorizer(tokenizer=tokenize, lowercase=False, token_pattern=None,
                                 ngram_range=(1, 2), sublinear_tf=True, min_df=1)),
        ("char", TfidfVectorizer(analyzer="char_wb", preprocessor=normalize, ngram_range=(3, 5),
                                 sublinear_tf=True, min_df=2)),
    ]


def candidate_classifiers():
    return {
        "Logistic Regression": lambda: LogisticRegression(C=5.0, max_iter=4000, class_weight="balanced"),
        "Linear SVM (calibrated)": lambda: CalibratedClassifierCV(
            LinearSVC(C=0.5, class_weight="balanced"), cv=3),
        "Complement Naive Bayes": lambda: ComplementNB(alpha=0.3),
    }


def build_pipeline(task, algorithm):
    feats = _text_features()
    weights = None
    if task == "priority":
        feats.append(("cues", SeverityCues()))
        weights = {"word": 1.0, "char": 1.0, "cues": 3.0}
    clf = candidate_classifiers()[algorithm]()
    return Pipeline([("features", FeatureUnion(feats, transformer_weights=weights)), ("clf", clf)])


def _evaluate(pipe, X_test, y_test, labels):
    pred = pipe.predict(X_test)
    p_m, r_m, f_m, _ = precision_recall_fscore_support(y_test, pred, labels=labels, average="macro", zero_division=0)
    p_w, r_w, f_w, _ = precision_recall_fscore_support(y_test, pred, labels=labels, average="weighted", zero_division=0)
    report = classification_report(y_test, pred, labels=labels, output_dict=True, zero_division=0)
    per_class = {lbl: {k: round(float(report[lbl][k]), 4) for k in ("precision", "recall", "f1-score", "support")}
                 for lbl in labels}
    return {
        "accuracy": round(float(accuracy_score(y_test, pred)), 4),
        "precision_macro": round(float(p_m), 4), "recall_macro": round(float(r_m), 4), "f1_macro": round(float(f_m), 4),
        "precision_weighted": round(float(p_w), 4), "recall_weighted": round(float(r_w), 4),
        "f1_weighted": round(float(f_w), 4),
        "per_class": per_class,
        "labels": labels,
        "confusion_matrix": confusion_matrix(y_test, pred, labels=labels).tolist(),
    }


def _train_task(task, label_key, labels, train, test, all_rows, feedback, algorithm=None, log=print):
    X_tr = [r["text"] for r in train]
    y_tr = [r[label_key] for r in train]
    groups = [r["issue_id"] for r in train]
    cv_scores = {}
    if algorithm is None:
        cv = GroupKFold(n_splits=5)
        for name in candidate_classifiers():
            t0 = time.time()
            scores = cross_val_score(build_pipeline(task, name), X_tr, y_tr, groups=groups, cv=cv,
                                     scoring="f1_macro", n_jobs=1)
            cv_scores[name] = {"f1_macro_mean": round(float(scores.mean()), 4),
                               "f1_macro_std": round(float(scores.std()), 4)}
            log(f"  [{task}] CV {name}: macro-F1 {scores.mean():.3f} ± {scores.std():.3f} ({time.time() - t0:.1f}s)")
        algorithm = max(cv_scores, key=lambda k: cv_scores[k]["f1_macro_mean"])
    log(f"  [{task}] selected: {algorithm}")

    pipe = build_pipeline(task, algorithm)
    pipe.fit(X_tr, y_tr)
    test_metrics = _evaluate(pipe, [r["text"] for r in test], [r[label_key] for r in test], labels)
    log(f"  [{task}] held-out test accuracy {test_metrics['accuracy']:.3f}, macro-F1 {test_metrics['f1_macro']:.3f}")

    # final model: all synthetic rows + admin-reviewed feedback rows
    fb = [f for f in feedback if f.get(label_key) in labels]
    X_all = [r["text"] for r in all_rows] + [f["text"] for f in fb]
    y_all = [r[label_key] for r in all_rows] + [f[label_key] for f in fb]
    final = build_pipeline(task, algorithm)
    final.fit(X_all, y_all)
    return final, {"algorithm": algorithm, "cv_selection": cv_scores, "test": test_metrics,
                   "train_rows": len(X_tr), "test_rows": len(test), "final_rows": len(X_all),
                   "feedback_rows": len(fb)}


def previous_algorithms():
    try:
        m = json.loads(METRICS.read_text())
        return m["category"]["algorithm"], m["priority"]["algorithm"]
    except Exception:
        return None, None


def train_models(feedback=None, quick=False, log=print):
    """Train, evaluate and save both models. Returns the metrics dict.

    feedback: list of {"text", "category", "priority"} from admin-reviewed complaints.
    quick:    skip cross-validated algorithm selection and reuse the previously chosen
              algorithms (used by the in-app "Retrain" button to keep it fast).
    """
    feedback = feedback or []
    t0 = time.time()
    rows = load_dataset()
    train, test, test_issues = grouped_split(rows)
    cat_alg, pri_alg = previous_algorithms() if quick else (None, None)
    log(f"Dataset: {len(rows)} synthetic rows, {len(train)} train / {len(test)} test, "
        f"{len(test_issues)} held-out issues, {len(feedback)} feedback rows")

    cat_model, cat_info = _train_task("category", "category", CATEGORIES, train, test, rows, feedback, cat_alg, log)
    pri_model, pri_info = _train_task("priority", "priority", PRIORITIES, train, test, rows, feedback, pri_alg, log)

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    joblib.dump(cat_model, CATEGORY_MODEL, compress=3)
    joblib.dump(pri_model, PRIORITY_MODEL, compress=3)
    now = datetime.now(timezone.utc)
    metrics = {
        "trained_at": now.isoformat(timespec="seconds"),
        "version": now.strftime("v%Y.%m.%d-%H%M"),
        "sklearn_version": sklearn.__version__,
        "numpy_version": np.__version__,
        "training_seconds": round(time.time() - t0, 1),
        "dataset": {
            "file": "ai_engine/dataset/complaints_dataset.csv",
            "type": "SYNTHETIC sample dataset (not real institutional data)",
            "rows": len(rows),
            "distinct_issues": len({r["issue_id"] for r in rows}),
            "held_out_issues": test_issues,
        },
        "protocol": "Grouped hold-out: ~20% of issues per category unseen in training; "
                    "algorithm chosen by 5-fold GroupKFold CV (macro-F1) on the training part"
                    + (" (quick retrain: previous algorithm reused, no CV)" if quick else "") + ".",
        "category": cat_info,
        "priority": pri_info,
    }
    METRICS.write_text(json.dumps(metrics, indent=2))
    log(f"Saved models to {ARTIFACTS} in {metrics['training_seconds']}s")
    return metrics
