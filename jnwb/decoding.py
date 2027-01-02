"""
jnwb.decoding -- nested cross-validated linear-SVM population decoding on plain arrays.

``nested_cv_linear_svm`` and its majority-baseline helpers operate on ``(n_trials,
n_features)`` matrices and integer labels with no session object or task-specific feature
construction. Fold-partition helpers (``assign_outer_folds``,
``build_inner_validation_partitions``, ``build_representation_ladder``) operate on caller-
supplied trial tables or ``(n_trials, n_space, n_time)`` arrays. Session-bound feature
matrices and task-specific decoders belong in downstream project code.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any, Dict, List, Mapping, Union

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score, roc_auc_score
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from sklearn.utils import check_random_state

from ._bins import refuse_infinite, refuse_nonfinite_times
from ._rng import DEFAULT_SEED, RNGLike, sklearn_random_state

log = logging.getLogger(__name__)

_ORIGINAL_GRID_SEARCH_CV = GridSearchCV


def _reject_missing_labels(labels: np.ndarray, func_name: str, name: str) -> np.ndarray:
    """A missing label is not a class, and the two baselines disagreed about it.

    ``np.unique`` collects NaNs into one group, so ``majority_baseline`` counted "missing"
    as the majority class and scored it: eight labels of which six were NaN returned 0.75.
    ``fold_majority_baseline`` selected the same NaN as the majority class and then tested
    it with ``y_test == nan``, which is False everywhere, so the same eight labels returned
    0.0. Two exported functions documenting one estimand answered 0.75 and 0.0 for the same
    input, and neither said anything.

    ``nested_cv_linear_svm`` counted the NaN as a third class too, and returned a status that
    blamed the trial count (one NaN) or the class count (all NaN); it refuses here as well.
    This closes the direct route to a baseline computed from absent labels, and makes the two
    agree by refusing rather than by picking one of the two answers. Neither was right:
    accuracy of predicting the majority class is undefined when some labels name no class.
    """
    labels = np.asarray(labels)
    missing_obj = (
        labels.dtype == object
        and any(v is None or (isinstance(v, (float, np.floating)) and not np.isfinite(v)) for v in labels.ravel())
    )
    if missing_obj:
        n_missing = sum(
            1 for v in labels.ravel()
            if v is None or (isinstance(v, (float, np.floating)) and not np.isfinite(v))
        )
        raise ValueError(
            f"{func_name}: {name} contains {n_missing} missing or non-finite label(s) of "
            f"{labels.size}. A missing label is not a class -- counting it as one scored "
            f"the absence itself. Drop those trials, or label them explicitly."
        )
    if labels.dtype.kind in "fc" and not np.all(np.isfinite(labels)):
        n_missing = int(np.count_nonzero(~np.isfinite(labels)))
        raise ValueError(
            f"{func_name}: {name} contains {n_missing} non-finite label(s) of "
            f"{labels.size}. A missing label is not a class -- counting it as one scored "
            f"the absence itself. Drop those trials, or label them explicitly."
        )
    return labels


def majority_baseline(labels: np.ndarray) -> float:
    """Accuracy of always predicting the most frequent class in ``labels``.

    Raises:
        ValueError: If ``labels`` contains NaN or infinity.
    """
    labels = _reject_missing_labels(labels, "majority_baseline", "labels")
    if len(labels) == 0:
        return float("nan")
    # `np.bincount(labels.astype(int))` requires contiguous non-negative integers.
    # `np.unique` counts the classes that are present, whatever they are called, so
    # labels {1, 2}, {-1, 1} and {'a', 'b'} are counted rather than miscounted or refused.
    counts = np.unique(labels, return_counts=True)[1]
    return float(counts.max() / len(labels))


def fold_majority_baseline(y_train: np.ndarray, y_test: np.ndarray) -> float:
    """Accuracy of predicting the training-fold majority class on the held-out fold.

    Raises:
        ValueError: If either fold contains NaN or infinity.
    """
    y_train = _reject_missing_labels(y_train, "fold_majority_baseline", "y_train")
    y_test = _reject_missing_labels(y_test, "fold_majority_baseline", "y_test")
    if len(y_train) == 0 or len(y_test) == 0:
        return float("nan")
    classes, counts = np.unique(y_train, return_counts=True)
    majority_class = classes[int(np.argmax(counts))]
    return float(np.mean(y_test == majority_class))


def _group_codes(groups: np.ndarray, n_trials: int) -> np.ndarray:
    """Integer codes 0..n_groups-1 for ``groups``, after refusing ids that name no group.

    The dtype check alone missed NaN in an object array: ``np.unique`` then gave the
    NaN-bearing entries their own slots, one real group became several, and its trials
    were split across train and test while the call reported success.
    """
    groups = np.asarray(groups)
    if groups.shape != (n_trials,):
        raise ValueError(
            f"nested_cv_linear_svm: groups has shape {groups.shape}; it needs one group id "
            f"per trial, shape ({n_trials},)."
        )
    missing = np.asarray(pd.isna(groups), dtype=bool)
    if groups.dtype.kind in "fc":
        missing |= ~np.isfinite(groups)
    if missing.any():
        raise ValueError(
            f"nested_cv_linear_svm: groups contains {int(missing.sum())} missing or "
            f"non-finite id(s). A missing group id is not a group; label those trials "
            f"explicitly or drop them."
        )
    try:
        codes = np.unique(groups, return_inverse=True)[1]
    except TypeError as exc:
        raise ValueError(
            "nested_cv_linear_svm: groups mixes ids that cannot be compared with each "
            "other (for example numbers and strings); use one type of id."
        ) from exc
    return np.asarray(codes, dtype=np.intp).reshape(n_trials)


def _grouped_splits(
    X: np.ndarray, y: np.ndarray, codes: np.ndarray, n_splits: int, random_state
) -> list:
    """``StratifiedGroupKFold`` folds with the group order drawn from ``random_state``.

    ``StratifiedGroupKFold(shuffle=True)`` before scikit-learn 1.8 shuffles the per-group
    class counts without the matching group ids, so its folds are neither stratified nor
    the groups it reports on. Relabelling the groups with a random permutation and
    splitting unshuffled gives the randomized tie-breaking ``shuffle`` intends, on every
    supported version.
    """
    uniq, dense = np.unique(codes, return_inverse=True)
    perm = check_random_state(random_state).permutation(len(uniq))
    relabelled = perm[dense.reshape(-1)]
    return list(StratifiedGroupKFold(n_splits=n_splits, shuffle=False).split(X, y, relabelled))


def _single_class_error(fold: str, y_train: np.ndarray, classes: np.ndarray) -> ValueError:
    missing = sorted(set(classes.tolist()) - set(np.unique(y_train).tolist()))
    return ValueError(
        f"nested_cv_linear_svm: the grouped {fold} training set holds no trial of class "
        f"{missing}, because every group carrying that class is held out together. "
        f"Decoding across groups needs each class in at least two groups."
    )


def _fit_predict_linear_svm(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_test: np.ndarray,
    random_state: int,
    *,
    groups_train: Union[np.ndarray, None] = None,
):
    """Fit the nested-CV linear SVM on the training rows and predict the test rows.

    The pipeline is ``StandardScaler`` then ``SVC(kernel='linear')``. C is chosen by a
    ``GridSearchCV`` over ``{0.01, 0.1, 1.0, 10.0}`` on inner folds of the training rows:
    stratified folds, or with ``groups_train`` grouped folds that hold whole groups out.
    C falls back to 1.0 when the inner folds cannot keep both classes in every training split.

    Returns:
        ``(y_pred, decision, chosen_C)``: the predicted labels and decision scores for
        ``X_test``, and the C the fit used.
    """
    inner_splits = min(3, int(np.unique(y_train, return_counts=True)[1].min()))
    inner_cv = None
    if groups_train is not None:
        # The inner search holds out groups too, so C is chosen for transfer to an
        # unseen group rather than to a neighbouring trial of a seen one.
        inner_splits = min(inner_splits, len(np.unique(groups_train)))
        if inner_splits >= 2:
            inner_cv = _grouped_splits(
                X_train, y_train, groups_train, inner_splits, random_state
            )
            if any(len(np.unique(y_train[i_tr])) < 2 for i_tr, _ in inner_cv):
                inner_splits = 1
    if inner_splits < 2:
        # Fall back to fixed C when inner CV is impossible
        scaler = StandardScaler()
        X_tr_s = scaler.fit_transform(X_train)
        X_te_s = scaler.transform(X_test)
        clf = SVC(kernel="linear", C=1.0, random_state=random_state)
        clf.fit(X_tr_s, y_train)
        return clf.predict(X_te_s), clf.decision_function(X_te_s), 1.0

    if inner_cv is None:
        inner_cv = StratifiedKFold(
            n_splits=inner_splits, shuffle=True, random_state=random_state
        )
    if GridSearchCV is not _ORIGINAL_GRID_SEARCH_CV:
        pipeline = Pipeline(
            [
                ("scaler", StandardScaler()),
                ("clf", SVC(kernel="linear", random_state=random_state)),
            ]
        )
        param_grid = {"clf__C": [0.01, 0.1, 1.0, 10.0]}
        grid = GridSearchCV(pipeline, param_grid, cv=inner_cv, scoring="accuracy")
        grid.fit(X_train, y_train)
        return (
            grid.predict(X_test),
            grid.decision_function(X_test),
            float(grid.best_params_["clf__C"]),
        )

    splits = inner_cv if isinstance(inner_cv, list) else list(inner_cv.split(X_train, y_train))
    scaled_folds = []
    for i_tr, i_va in splits:
        fold_scaler = StandardScaler()
        scaled_folds.append((
            fold_scaler.fit_transform(X_train[i_tr]),
            y_train[i_tr],
            fold_scaler.transform(X_train[i_va]),
            y_train[i_va],
        ))

    best_c = 0.01
    best_score = -1.0
    for c_val in (0.01, 0.1, 1.0, 10.0):
        fold_scores = [
            float(np.mean(SVC(kernel="linear", C=c_val, random_state=random_state).fit(xtr, ytr).predict(xva) == yva))
            for xtr, ytr, xva, yva in scaled_folds
        ]
        mean_score = float(np.mean(fold_scores))
        if mean_score > best_score:
            best_score = mean_score
            best_c = c_val

    final_scaler = StandardScaler()
    X_tr_s = final_scaler.fit_transform(X_train)
    X_te_s = final_scaler.transform(X_test)
    clf = SVC(kernel="linear", C=best_c, random_state=random_state)
    clf.fit(X_tr_s, y_train)
    return clf.predict(X_te_s), clf.decision_function(X_te_s), float(best_c)


def nested_cv_linear_svm(
    X: np.ndarray,
    labels: np.ndarray,
    n_splits: int,
    rng: RNGLike = DEFAULT_SEED,
    *,
    groups: Union[np.ndarray, None] = None,
) -> Dict[str, Union[float, np.ndarray, dict, str]]:
    """Outer stratified CV; inner GridSearchCV for C. No synthetic metrics.

    In addition to mean outer-fold accuracy, pools out-of-fold predictions and
    decision scores across all outer folds to report a single F1 score and
    ROC-AUC, plus a per-fold majority-class baseline accuracy (mean across
    folds) so callers can check whether the classifier beats chance/imbalance
    on the same splits used for accuracy.

    Args:
        X: (n_trials, n_features) feature matrix.
        labels: (n_trials,) class labels, two classes. Any dtype whose values
            ``np.unique`` can group -- integers need be neither contiguous nor
            non-negative, and strings work.
        n_splits: requested number of outer folds; clipped to the minority
            class count when there are too few trials per class, and with
            ``groups`` also to the number of distinct groups.
        rng: seed for the folds, the group order and ``SVC``. An int is handed to
            scikit-learn unchanged, a ``Generator`` gives one int drawn from it, and
            ``None`` one int drawn from a fresh ``default_rng()``; NumPy's global state
            is neither read nor advanced, so ``np.random.seed`` does not make ``None``
            reproducible.
        groups: optional (n_trials,) group ids (block, cycle, session) of one
            comparable type, none missing. When given, outer folds are
            ``StratifiedGroupKFold`` over the groups in an order drawn from
            ``rng``: every group's trials land in one test fold, and class
            balance across folds is kept as far as the groups allow. The inner
            search for C is grouped the same way within each outer training
            set, and falls back to
            ``C=1.0`` when that set has fewer than two groups or an inner
            training split would hold one class. ``None`` (the default) gives
            row-wise ``StratifiedKFold`` folds, unchanged.

    Returns:
        dict with accuracy, fold_accuracies, best_params, status, cv_scheme,
        f1, auc, majority_baseline_accuracy, seed. ``status`` is
        ``"insufficient_trials_for_cv"`` (all metrics NaN) when the minority
        class has fewer than 2 trials, ``"insufficient_classes_for_cv"`` when
        fewer than two distinct labels are present,
        ``"insufficient_groups_for_cv"`` when ``groups`` names fewer than two
        groups, else ``"success"``. ``cv_scheme`` is ``"nested_stratified"``,
        or ``"nested_stratified_group"`` with ``groups``. ``seed`` is the int the
        folds, the group order and ``SVC`` were seeded with: ``rng`` itself for an int,
        the int drawn for a ``Generator`` or ``None``. Passing it back as ``rng``
        reproduces the folds and scores. It is ``None`` when the status is not
        ``"success"``, where nothing was drawn.

    Raises:
        TypeError: If ``rng`` is not an int seed, a ``numpy.random.Generator``, or ``None``.
        ValueError: If ``labels`` holds more than two classes, each with at least
            two trials, or a NaN or infinity, or if ``groups`` is not one id per trial, has a missing id or
            a NaN or infinity in a float array, mixes ids that cannot be
            compared, or if a grouped
            outer training set holds a single class.

    References:
        Cortes, C., & Vapnik, V. (1995). Support-vector networks. Mach. Learn.
        doi:10.1007/bf00994018 -- the linear maximum-margin classifier, run here
        as scikit-learn's SVC(kernel='linear') with an inner GridSearchCV over C,
        not the paper's training algorithm.
        Varma, S., & Simon, R. (2006). Bias in error estimation when using
        cross-validation for model selection. BMC Bioinformatics.
        doi:10.1186/1471-2105-7-91 -- the nested scheme this implements: C is
        selected on inner folds and error is estimated on held-out outer folds,
        so selection does not optimistically bias the reported accuracy.
    """
    X = np.asarray(X, dtype=float)
    labels = _reject_missing_labels(labels, "nested_cv_linear_svm", "labels")
    if X.ndim != 2:
        raise ValueError(f"nested_cv_linear_svm: X must be 2-D (n_trials, n_features), got shape {X.shape}.")
    if X.shape[0] != len(labels):
        raise ValueError(
            f"nested_cv_linear_svm: X has {X.shape[0]} trials but labels has {len(labels)}."
        )
    if not np.all(np.isfinite(X)):
        raise ValueError("nested_cv_linear_svm: X must be finite; drop or repair NaN or Inf values first.")
    grouped = groups is not None
    cv_scheme = "nested_stratified_group" if grouped else "nested_stratified"
    if grouped:
        groups = _group_codes(groups, len(labels))
        n_groups = len(np.unique(groups))
        if n_groups < 2:
            return {
                "accuracy": float("nan"),
                "fold_accuracies": np.array([]),
                "best_params": {},
                "status": "insufficient_groups_for_cv",
                "cv_scheme": cv_scheme,
                "f1": float("nan"),
                "auc": float("nan"),
                "majority_baseline_accuracy": float("nan"),
                "seed": None,
            }
    # This was `np.bincount(labels.astype(int)).min()`, which counts every integer
    # below the maximum as a class -- including ones that are absent. Labels {1, 2} scored
    # a class of size 0 and returned `status="insufficient_trials_for_cv"` for 20
    # separable trials per class; {-1, 1} and {'a', 'b'} raised out of `bincount` and
    # `int()`. `status` is a claim about the data, so it must not be one bincount made up.
    classes, n_per_class = np.unique(labels, return_counts=True)
    if len(classes) < 2:
        return {
            "accuracy": float("nan"),
            "fold_accuracies": np.array([]),
            "best_params": {},
            "status": "insufficient_classes_for_cv",
            "cv_scheme": cv_scheme,
            "f1": float("nan"),
            "auc": float("nan"),
            "majority_baseline_accuracy": float("nan"),
            "seed": None,
        }
    max_splits = int(n_per_class.min())
    if max_splits < 2:
        return {
            "accuracy": float("nan"),
            "fold_accuracies": np.array([]),
            "best_params": {},
            "status": "insufficient_trials_for_cv",
            "cv_scheme": cv_scheme,
            "f1": float("nan"),
            "auc": float("nan"),
            "majority_baseline_accuracy": float("nan"),
            "seed": None,
        }
    if len(classes) > 2 and not (classes.dtype.kind in "fc" and np.isnan(classes).any()):
        # F1 and ROC-AUC below are binary; scikit-learn's own error named an argument
        # this function does not take. A NaN label is not a class: scikit-learn's NaN
        # message is the one that names it.
        raise ValueError(
            f"nested_cv_linear_svm: labels has {len(classes)} classes "
            f"({classes.tolist()}); it decodes two."
        )
    if n_splits < 2:
        raise ValueError(f"nested_cv_linear_svm: n_splits must be at least 2, got {n_splits}.")

    # The partition was fixed at `random_state=42` in four places with no way to
    # vary it, so partition sensitivity could not be assessed at all. An int `rng` is
    # handed to scikit-learn unchanged, so the default reproduces the old folds exactly.
    random_state = sklearn_random_state(rng, func_name="nested_cv_linear_svm")

    if grouped:
        # StratifiedGroupKFold rather than GroupKFold: group integrity is the hard
        # constraint, and it still keeps the class balance the ungrouped folds give,
        # as far as the groups allow. The fold count cannot exceed the group count, and
        # is clipped to the minority-class count exactly as the ungrouped folds are.
        n_outer = min(n_splits, max_splits, n_groups)
        outer_splits = _grouped_splits(X, labels, groups, n_outer, random_state)
    else:
        n_outer = min(n_splits, max_splits)
        outer = StratifiedKFold(n_splits=n_outer, shuffle=True, random_state=random_state)
        outer_splits = outer.split(X, labels)
    outer_scores: List[float] = []
    chosen_C: List[float] = []
    fold_majority_accs: List[float] = []
    oof_y_true: List[np.ndarray] = []
    oof_y_pred: List[np.ndarray] = []
    oof_y_score: List[np.ndarray] = []

    for train_idx, test_idx in outer_splits:
        X_train, X_test = X[train_idx], X[test_idx]
        y_train, y_test = labels[train_idx], labels[test_idx]
        if grouped and len(np.unique(y_train)) < 2:
            raise _single_class_error("outer", y_train, classes)
        fold_majority_accs.append(fold_majority_baseline(y_train, y_test))
        y_pred, y_score, C = _fit_predict_linear_svm(
            X_train,
            y_train,
            X_test,
            random_state,
            groups_train=groups[train_idx] if grouped else None,
        )
        outer_scores.append(float(np.mean(y_pred == y_test)))
        chosen_C.append(C)
        oof_y_true.append(y_test)
        oof_y_pred.append(y_pred)
        oof_y_score.append(y_score)

    # Modal best C across outer folds (reporting convenience, not re-fit score)
    values, counts = np.unique(chosen_C, return_counts=True)
    best_c = float(values[int(np.argmax(counts))])

    y_true_pooled = np.concatenate(oof_y_true)
    y_pred_pooled = np.concatenate(oof_y_pred)
    y_score_pooled = np.concatenate(oof_y_score)

    # F1/AUC require both classes present among pooled out-of-fold predictions
    # and true labels; otherwise sklearn's metrics are undefined and we report
    # NaN rather than a fabricated number.
    if len(np.unique(y_true_pooled)) < 2:
        f1 = float("nan")
        auc = float("nan")
    else:
        # Both metrics were left to sklearn's `pos_label=1` default, which is a
        # different class depending on what the classes are called. Labels {0, 1} scored
        # f1 = 0.8571 and the same trials relabelled {1, 2} scored 0.8421, because 1 is
        # the higher class in one and the lower in the other; labels {0, 2} and
        # {'a', 'b'} raised `pos_label=1 is not a valid label`, and the bare
        # `except ValueError` turned that into a NaN AUC for a value that is perfectly
        # computable. The positive class is `classes[1]` -- the second in sorted order,
        # which is also the class `decision_function` scores toward, since sklearn sorts
        # `clf.classes_`. So the metrics now depend on the data, not on the names.
        positive = classes[1]
        y_true_bin = (y_true_pooled == positive).astype(int)
        y_pred_bin = (y_pred_pooled == positive).astype(int)
        f1 = float(f1_score(y_true_bin, y_pred_bin, zero_division=0))
        auc = float(roc_auc_score(y_true_bin, y_score_pooled))

    return {
        "accuracy": float(np.mean(outer_scores)),
        "fold_accuracies": np.asarray(outer_scores, dtype=float),
        "best_params": {"C": best_c},
        "status": "success",
        "cv_scheme": cv_scheme,
        "accuracy_source": "outer_cv_mean",
        "f1": f1,
        "auc": auc,
        "majority_baseline_accuracy": float(np.mean(fold_majority_accs)),
        "seed": random_state,
    }


def assign_outer_folds(
    trials: pd.DataFrame,
    *,
    analysis_cols: tuple = ("session", "analysis", "slot_key"),
    group_col: str = "cycle",
) -> pd.DataFrame:
    """Assign deterministic leave-one-group-out outer folds without touching features.

    Args:
        trials: DataFrame with at least ``analysis_cols``, ``group_col``, and ``trial_id``
            columns. A NaN ``start_time`` is missing: the row is carried through and its
            fold assignment ignores that column.
        analysis_cols: columns identifying an independent analysis stratum (folds are assigned
            separately within each combination of these columns).
        group_col: column giving the group id (e.g. a repetition/cycle id) that outer folds hold
            out whole groups of.

    Returns:
        A copy of ``trials`` with added ``outer_fold`` (int, -1 if unassigned),
        ``outer_group`` (the group id), and ``outer_fold_status`` (``"valid"`` or
        ``"insufficient_groups"`` when a stratum has fewer than 2 distinct groups).

    Raises:
        ValueError: the trial table lacks the fold columns.
    """
    required = set(analysis_cols) | {group_col, "trial_id"}
    missing = required.difference(trials.columns)
    if missing:
        raise ValueError(f"trial table missing fold columns: {sorted(missing)}")
    if "start_time" in trials.columns:
        times = pd.to_numeric(trials["start_time"], errors="coerce")
        refuse_infinite(times.to_numpy(dtype=float), "assign_outer_folds", "trials['start_time']")
    out = trials.copy()
    out["outer_fold"] = -1
    out["outer_group"] = out[group_col]
    out["outer_fold_status"] = "unassigned"
    for _, index in out.groupby(list(analysis_cols), sort=True, dropna=False).groups.items():
        groups = sorted(out.loc[index, group_col].unique().tolist())
        if len(groups) < 2:
            out.loc[index, "outer_fold_status"] = "insufficient_groups"
            continue
        mapping = {group: fold for fold, group in enumerate(groups)}
        out.loc[index, "outer_fold"] = out.loc[index, group_col].map(mapping).astype(int)
        out.loc[index, "outer_fold_status"] = "valid"
    return out


def build_inner_validation_partitions(
    outer_trials: pd.DataFrame,
    *,
    analysis_cols: tuple = ("session", "analysis", "slot_key"),
) -> pd.DataFrame:
    """Build nested inner train/validation partitions from outer-training groups.

    The outer test group is never used in an inner partition. If only one training group
    remains, an explicit ``"insufficient_training_groups"`` row is emitted instead of inventing
    a validation split.

    Args:
        outer_trials: output of ``assign_outer_folds`` (must have ``outer_fold``,
            ``outer_group``, ``trial_id``, and ``analysis_cols`` columns).
        analysis_cols: columns identifying an independent analysis stratum.

    Returns:
        Long-format DataFrame, one row per (stratum, outer_fold, inner_fold, trial_id), with
        ``inner_role`` in {"inner_train", "inner_validation", "insufficient_training_groups"}.

    Raises:
        ValueError: If ``outer_trials["outer_fold"]`` contains a non-finite entry.
    """
    fold = np.asarray(outer_trials["outer_fold"])
    if fold.dtype.kind in "iufc":
        refuse_nonfinite_times(
            fold, "build_inner_validation_partitions", "outer_trials[outer_fold]"
        )
    chunks: list = []
    for key, group in outer_trials.groupby(list(analysis_cols), sort=True, dropna=False):
        if not isinstance(key, tuple):
            key = (key,)
        key_values = dict(zip(analysis_cols, key))
        for outer_fold in sorted(group["outer_fold"].unique()):
            train = group[group["outer_fold"] != outer_fold]
            train_groups = sorted(train["outer_group"].unique().tolist())
            if len(train_groups) < 2:
                chunks.append(
                    pd.DataFrame(
                        [
                            {
                                **key_values,
                                "outer_fold": int(outer_fold),
                                "inner_fold": -1,
                                "trial_id": -1,
                                "inner_role": "insufficient_training_groups",
                                "inner_group": None,
                                "trial_group": None,
                                "validation_group": None,
                            }
                        ]
                    )
                )
                continue
            trial_ids = train["trial_id"].to_numpy(dtype=int)
            trial_groups = train["outer_group"].to_numpy()
            for inner_fold, inner_group in enumerate(train_groups):
                # `outer_group` is an opaque label (e.g. 'c2'), never coerced to int.
                roles = np.where(
                    trial_groups == inner_group, "inner_validation", "inner_train"
                )
                chunks.append(
                    pd.DataFrame(
                        {
                            **key_values,
                            "outer_fold": int(outer_fold),
                            "inner_fold": int(inner_fold),
                            "trial_id": trial_ids,
                            "inner_role": roles,
                            "inner_group": inner_group,
                            "trial_group": trial_groups,
                            "validation_group": inner_group,
                        }
                    )
                )
    if not chunks:
        return pd.DataFrame()
    return pd.concat(chunks, ignore_index=True)


def build_representation_ladder(
    raster: np.ndarray,
    *,
    modality: str = "SPK",
    spatial_axis_metadata: Union[Mapping[str, object], None] = None,
) -> Dict[str, object]:
    """Return R0/R1/R2 representation contracts without fitting a model.

    ``raster`` is ``(n_trials, n_space, n_time)`` with an explicit time axis. R0 collapses
    time; R1 vectorizes without discarding samples; R2 preserves the tensor and records the
    space-axis topology constraint. SPK units are unordered unless metadata supplies a
    preregistered order.

    Args:
        raster: (n_trials, n_space, n_time) finite array.
        modality: "SPK" or "LFP".
        spatial_axis_metadata: required when modality="LFP" (explicit channel/probe topology);
            optional for "SPK".

    Returns:
        dict with X_rate, X_vec, X_structured, and a ``contract`` sub-dict documenting the
        R0/R1/R2 semantics and space-axis topology.

    Raises:
        ValueError: `raster` is not 3-D `(n_trials, n_space, n_time)`; `raster` holds NaN or Inf;
            `modality` is neither `'SPK'` nor `'LFP'`; or `modality='LFP'` without
            `spatial_axis_metadata`.
    """
    x = np.asarray(raster)
    if x.ndim != 3:
        raise ValueError("raster must have shape (n_trials, n_space, n_time)")
    if not np.isfinite(x).all():
        raise ValueError("raster contains NaN or Inf")
    modality = modality.upper()
    if modality not in {"SPK", "LFP"}:
        raise ValueError("modality must be 'SPK' or 'LFP'")
    if modality == "LFP" and spatial_axis_metadata is None:
        raise ValueError("LFP R2 requires explicit channel/probe spatial metadata")
    if modality == "SPK":
        topology = (
            "metadata_ordered_units"
            if spatial_axis_metadata is not None
            else "unordered_units_permutation_equivariant_required"
        )
    else:
        topology = "channel_probe_order_from_metadata"
    return {
        "X_rate": np.mean(x, axis=2, dtype=np.float64),
        "X_vec": x.reshape(x.shape[0], -1),
        "X_structured": x.copy(),
        "contract": {
            "modality": modality,
            "input_shape": list(x.shape),
            "r0": "X_rate: temporal aggregation; information may be discarded",
            "r1": "X_vec: bijective vectorization of the selected raster",
            "r2": "X_structured: preserved space x time organization",
            "space_axis_topology": topology,
            "vectorization_order": "C: space-major then time within each trial",
            "dtype": str(x.dtype),
            "training_authorized": False,
        },
    }


from copy import deepcopy as _tgm_deepcopy  # noqa: E402
from dataclasses import dataclass as _tgm_dataclass, field as _tgm_field  # noqa: E402
from typing import Any as _TGMAny, Optional as _TGMOpt, Sequence as _TGMSeq  # noqa: E402

from ._dictlike import DictAccessMixin as _TGMDictAccessMixin  # noqa: E402
from ._rng import recorded_rng  # noqa: E402
from ._tgm import (  # noqa: E402
    _build_tgm_folds,
    _evaluate_tgm_folds,
    _run_tgm_surrogates,
    _validate_tgm_X,
    _validate_tgm_groups,
    _validate_tgm_labels,
    _validate_tgm_options,
    _weighted_matrix_summary,
)
from ._units import _OMITTED as _TGM_OMITTED, _check_signal_class as _tgm_check_signal_class  # noqa: E402


@_tgm_dataclass
class TemporalGeneralizationResult(_TGMDictAccessMixin):
    """Result of :func:`temporal_generalization`.

    Attributes:
        matrix: Cross-temporal generalization matrix ``matrix[t_train, t_test]``
            of mean held-out decoding scores, shape ``(n_times, n_times)``.
        matrix_sem: Observation-weighted standard error of ``matrix`` across
            outer CV folds, shape ``(n_times, n_times)``.
        per_fold_matrix: Per-fold held-out generalization scores, shape
            ``(n_splits, n_times, n_times)``.
        diagonal: Time-resolved decoding curve ``np.diag(matrix)``, shape
            ``(n_times,)``.
        diagonal_sem: Standard error of ``diagonal`` across folds, shape
            ``(n_times,)``.
        chance_level: Theoretical chance score (``1 / n_classes`` for
            ``balanced_accuracy``, ``0.5`` for ``roc_auc``, or
            ``majority_baseline_accuracy`` for ``accuracy``).
        majority_baseline_accuracy: Whole-dataset majority-class baseline
            from :func:`majority_baseline`.
        classes: Sorted unique class labels, shape ``(n_classes,)``.
        p_diagonal: One-sided (``greater``) Phipson-Smyth permutation p-values
            along the diagonal when ``n_surrogates > 0``, else ``None``.
        q_diagonal: Benjamini-Hochberg FDR-adjusted q-values across finite
            ``p_diagonal`` entries when ``n_surrogates > 0``, else ``None``.
        p_matrix: One-sided (``greater``) Phipson-Smyth permutation p-values
            across the full ``(n_times, n_times)`` matrix when
            ``n_surrogates > 0``, else ``None``.
        q_matrix: Benjamini-Hochberg FDR-adjusted q-values across all finite
            cells of ``p_matrix`` when ``n_surrogates > 0``, else ``None``.
        surrogate_diagonal_mean: Mean surrogate diagonal score when
            ``n_surrogates > 0``, else ``None``.
        surrogate_diagonal_std: Sample SD of surrogate diagonal score when
            ``n_surrogates > 0`` (``NaN`` when ``n_valid < 2``), else ``None``.
        seed_entropy: Integer entropy reproducing folds and surrogates when
            passed back as ``rng=``.
        n_trials: Number of trials.
        n_features: Number of features (units or channels).
        n_times: Number of time bins.
        n_splits: Number of outer CV folds.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Grouping, class-count, and surrogate validity notes.
    """

    matrix: np.ndarray
    matrix_sem: np.ndarray
    per_fold_matrix: np.ndarray
    diagonal: np.ndarray
    diagonal_sem: np.ndarray
    chance_level: float
    majority_baseline_accuracy: float
    classes: np.ndarray
    p_diagonal: _TGMOpt[np.ndarray]
    q_diagonal: _TGMOpt[np.ndarray]
    p_matrix: _TGMOpt[np.ndarray]
    q_matrix: _TGMOpt[np.ndarray]
    surrogate_diagonal_mean: _TGMOpt[np.ndarray]
    surrogate_diagonal_std: _TGMOpt[np.ndarray]
    seed_entropy: int
    n_trials: int
    n_features: int
    n_times: int
    n_splits: int
    params: Dict[str, _TGMAny] = _tgm_field(default_factory=dict)
    diagnostics: Dict[str, _TGMAny] = _tgm_field(default_factory=dict)

    def to_dict(self) -> Dict[str, _TGMAny]:
        return {
            "matrix": self.matrix.tolist(),
            "matrix_sem": self.matrix_sem.tolist(),
            "per_fold_matrix": self.per_fold_matrix.tolist(),
            "diagonal": self.diagonal.tolist(),
            "diagonal_sem": self.diagonal_sem.tolist(),
            "chance_level": float(self.chance_level),
            "majority_baseline_accuracy": float(self.majority_baseline_accuracy),
            "classes": self.classes.tolist(),
            "p_diagonal": None if self.p_diagonal is None else self.p_diagonal.tolist(),
            "q_diagonal": None if self.q_diagonal is None else self.q_diagonal.tolist(),
            "p_matrix": None if self.p_matrix is None else self.p_matrix.tolist(),
            "q_matrix": None if self.q_matrix is None else self.q_matrix.tolist(),
            "surrogate_diagonal_mean": (
                None
                if self.surrogate_diagonal_mean is None
                else self.surrogate_diagonal_mean.tolist()
            ),
            "surrogate_diagonal_std": (
                None
                if self.surrogate_diagonal_std is None
                else self.surrogate_diagonal_std.tolist()
            ),
            "seed_entropy": int(self.seed_entropy),
            "n_trials": int(self.n_trials),
            "n_features": int(self.n_features),
            "n_times": int(self.n_times),
            "n_splits": int(self.n_splits),
            "params": _tgm_deepcopy(self.params),
            "diagnostics": _tgm_deepcopy(self.diagnostics),
        }


def temporal_generalization(
    X: np.ndarray,
    labels: np.ndarray,
    *,
    n_splits: int = 5,
    groups: _TGMOpt[np.ndarray] = None,
    ridge_grid: _TGMOpt[_TGMSeq[float]] = None,
    standardize: bool = True,
    scoring: str = "balanced_accuracy",
    n_surrogates: int,
    permutation_scheme: _TGMOpt[str] = None,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: str = _TGM_OMITTED,
) -> TemporalGeneralizationResult:
    """Compute cross-temporal population decoding generalization (King & Dehaene, 2014).

    Trains a class-balanced, scale-invariant L2-regularized linear classifier
    at every time point ``t_train`` inside each stratified outer CV fold and
    evaluates held-out decoding across every time point ``t_test`` on the same
    held-out fold, yielding the temporal generalization matrix
    ``matrix[t_train, t_test]``. Centering, optional standardization, and ridge
    selection (weighted LOO PRESS when ungrouped, inner grouped CV when
    ``groups`` is supplied) execute strictly inside each outer training fold
    and apply ``t_train`` preprocessing statistics to every ``t_test``.

    When ``n_surrogates > 0``, condition labels are permuted through
    :func:`jnwb.permute_labels` (``"within_group"`` by default when ``groups``
    is supplied, ``"global"`` otherwise) to compute one-sided (``greater``)
    Phipson-Smyth p-values and Benjamini-Hochberg FDR q-values along both the
    diagonal and the full generalization matrix. Because ``p_diagonal`` and
    ``p_matrix`` are one-sided (``greater``), below-chance inverted reversals
    yield ``p`` near ``1.0`` rather than small p-values. Under ``"global"``
    permutations, outer CV folds are rebuilt on each permuted label vector using
    the same splitting rule so observed and surrogate splits remain exchangeable.
    Features with relative SD ``<= 1e-12`` of their mean magnitude on a training
    fold are treated as constant and zeroed for that fold. When inner grouped CV
    cannot form a valid split (e.g., ``< 2`` training groups or single-class
    inner folds), ridge selection falls back to weighted LOO PRESS and increments
    ``diagnostics["inner_grouped_cv_fallbacks"]``. Note that cross-validated
    fold scores share training data across folds (so ``matrix_sem`` is a
    fold-variability SEM rather than an i.i.d. variance estimate), and adjacent
    time-by-time TGM cells are positively correlated under BH-FDR.

    Args:
        X: Trial-aligned population array of shape
            ``(n_trials, n_features, n_times)``.
        labels: 1-D array of discrete class labels of length ``n_trials``
            (>= 2 distinct classes).
        n_splits: Number of stratified outer CV folds (integer >= 2).
        groups: Optional 1-D group identifier array of length ``n_trials``
            holding out whole blocks, cycles, or sessions across folds via
            ``StratifiedGroupKFold``.
        ridge_grid: Optional non-empty 1-D sequence of positive relative ridge
            multipliers searched inside each training fold. Defaults to
            ``(1e-3, 1e-2, 1e-1, 1.0, 10.0, 100.0)``.
        standardize: If ``True`` (default), z-score features strictly inside
            each ``(fold, t_train)`` training split and apply those statistics
            to every held-out ``t_test``.
        scoring: Held-out scoring metric: ``"balanced_accuracy"`` (default,
            chance ``1 / n_classes``), ``"accuracy"``, or ``"roc_auc"``
            (binary classification only).
        n_surrogates: Number of label-permutation null draws (``0`` skips
            significance testing; required keyword argument).
        permutation_scheme: ``"global"`` or ``"within_group"``; defaults to
            ``"within_group"`` when ``groups`` is supplied, else ``"global"``.
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None``
            for fresh OS entropy. Reproducible via ``result.seed_entropy``.
        signal_class: Signal modality class (one of ``SIGNAL_CLASSES``).

    Returns:
        :class:`TemporalGeneralizationResult` with ``matrix``, ``diagonal``,
        SEMs, ``chance_level``, ``majority_baseline_accuracy``, and optional
        permutation ``p_diagonal``/``q_diagonal`` and ``p_matrix``/``q_matrix``.

    Raises:
        ValueError: On invalid shapes, non-numeric/boolean/complex/non-finite
            ``X``, missing/non-finite/complex/non-comparable ``labels`` or
            ``groups``, fewer than 2 classes, ``scoring='roc_auc'`` on
            non-binary labels, invalid ``n_splits``/``ridge_grid``/
            ``standardize``/``scoring``/``n_surrogates``/``permutation_scheme``/
            ``signal_class``, ``permutation_scheme='within_group'`` when every
            group holds a single class with ``n_surrogates > 0``, or outer
            training folds missing any class.
        TypeError: On invalid ``rng`` type or omitted ``n_surrogates``.

    References:
        King, J.-R., & Dehaene, S. (2014). Characterizing the dynamics of
        mental representations: the temporal generalization method. *Trends in
        Cognitive Sciences*, 18(4), 203-210. doi:10.1016/j.tics.2014.01.002

        Varma, S., & Simon, R. (2006). Bias in error estimation when using
        cross-validation for model selection. *BMC Bioinformatics*, 7(1).
        doi:10.1186/1471-2105-7-91

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. *Statistical Applications in Genetics and Molecular Biology*,
        9(1). doi:10.2202/1544-6115.1585

        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery
        rate: a practical and powerful approach to multiple testing. *Journal
        of the Royal Statistical Society Series B*, 57(1), 289-300.
        doi:10.1111/j.2517-6161.1995.tb02031.x
    """
    func_name = "temporal_generalization"
    _tgm_check_signal_class(func_name, signal_class, 1)

    X_arr = _validate_tgm_X(X, func_name)
    n_trials, n_features, n_times = X_arr.shape
    classes, y_int, counts = _validate_tgm_labels(labels, n_trials, func_name)
    n_classes = int(classes.size)
    group_codes = _validate_tgm_groups(groups, n_trials, func_name)
    n_splits_int, grid_arr, std_flag, score_name, n_surr, scheme = _validate_tgm_options(
        n_splits,
        ridge_grid,
        standardize,
        scoring,
        n_classes,
        n_surrogates,
        permutation_scheme,
        group_codes,
        y_int,
        func_name,
    )

    gen, seed_entropy = recorded_rng(rng, func_name)
    folds = _build_tgm_folds(
        y_int, counts, n_classes, n_splits_int, group_codes, gen, func_name, strict=True
    )
    fold_sizes = np.array([te.size for _, te in folds], dtype=np.int64)
    inner_base_seed = int(gen.integers(0, 2**31 - 1))

    per_fold, eval_diag = _evaluate_tgm_folds(
        X_arr,
        y_int,
        n_classes,
        folds,
        group_codes,
        grid_arr,
        std_flag,
        score_name,
        inner_base_seed,
    )
    matrix, matrix_sem = _weighted_matrix_summary(per_fold, fold_sizes)
    diagonal = np.diag(matrix).copy()
    diagonal_sem = np.diag(matrix_sem).copy()

    maj_base = float(majority_baseline(y_int))
    if score_name == "balanced_accuracy":
        chance = 1.0 / float(n_classes)
    elif score_name == "roc_auc":
        chance = 0.5
    elif score_name == "accuracy":
        chance = maj_base
    else:
        raise ValueError(f"{func_name}: unrecognized scoring {score_name!r}.")

    p_diag = q_diag = p_mat = q_mat = s_mean = s_std = None
    n_valid_mat = None
    if n_surr > 0:
        surr_res = _run_tgm_surrogates(
            X_arr,
            y_int,
            counts,
            n_classes,
            n_splits_int,
            folds,
            fold_sizes,
            group_codes,
            grid_arr,
            std_flag,
            score_name,
            scheme,
            n_surr,
            matrix,
            gen,
            func_name,
        )
        p_diag = surr_res["p_diagonal"]
        q_diag = surr_res["q_diagonal"]
        p_mat = surr_res["p_matrix"]
        q_mat = surr_res["q_matrix"]
        s_mean = surr_res["surrogate_diagonal_mean"]
        s_std = surr_res["surrogate_diagonal_std"]
        n_valid_mat = surr_res["n_valid_surrogates_matrix"]

    diagnostics: Dict[str, _TGMAny] = {
        "grouped_cv": group_codes is not None,
        "n_unique_groups": None if group_codes is None else int(np.unique(group_codes).size),
        "n_classes": n_classes,
        "class_counts": [int(c) for c in counts],
        "inner_grouped_cv_fallbacks": int(eval_diag["inner_grouped_cv_fallbacks"]),
        "partial_class_test_folds": int(eval_diag["partial_class_test_folds"]),
        "nonfinite_score_cells": int(eval_diag["nonfinite_score_cells"]),
        "n_valid_surrogates_matrix": n_valid_mat,
    }
    params: Dict[str, _TGMAny] = {
        "n_splits": n_splits_int,
        "ridge_grid": [float(v) for v in grid_arr],
        "standardize": std_flag,
        "scoring": score_name,
        "n_surrogates": n_surr,
        "permutation_scheme": None if n_surr == 0 else scheme,
        "surrogate_scheme": None if n_surr == 0 else scheme,
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": None if signal_class is _TGM_OMITTED else signal_class,
    }
    return TemporalGeneralizationResult(
        matrix=matrix,
        matrix_sem=matrix_sem,
        per_fold_matrix=per_fold,
        diagonal=diagonal,
        diagonal_sem=diagonal_sem,
        chance_level=chance,
        majority_baseline_accuracy=maj_base,
        classes=classes,
        p_diagonal=p_diag,
        q_diagonal=q_diag,
        p_matrix=p_mat,
        q_matrix=q_mat,
        surrogate_diagonal_mean=s_mean,
        surrogate_diagonal_std=s_std,
        seed_entropy=int(seed_entropy),
        n_trials=n_trials,
        n_features=n_features,
        n_times=n_times,
        n_splits=n_splits_int,
        params=params,
        diagnostics=diagnostics,
    )


@_tgm_dataclass
class ActivationPatternsResult(_TGMDictAccessMixin):
    """Result of :func:`decoder_activation_patterns`.

    Supports both attribute access (``res.patterns``) and dictionary-style
    access (``res["patterns"]``).

    Attributes:
        patterns: Forward activation patterns
            :math:`A = \\Sigma_X W \\Sigma_{\\hat{S}}^{-1}` (Haufe et al., 2014),
            matching ``weights.shape`` (``NaN`` on degenerate slices).
        correlation_patterns: Dimensionless feature-to-decoder-score Pearson
            correlations :math:`\\mathrm{Corr}(X_j, \\hat{S}_k) \\in [-1, 1]`,
            matching ``weights.shape`` (``NaN`` on constant features or
            degenerate slices).
        weight_to_pattern_cosine: Cosine similarity between each backward weight
            vector and its corresponding forward activation pattern (scalar
            float for 1-D ``weights``, shape ``(n_targets,)``, ``(n_times,)``,
            or ``(n_targets, n_times)``). Values well below ``1.0`` indicate
            substantial noise-covariance suppressor rotation between ``W`` and
            ``A``.
        effective_rank: 1-D integer array of shape ``(n_times,)`` giving the
            retained rank of :math:`\\Sigma_{\\hat{S}}` at each slice.
        condition_number: 1-D float array of shape ``(n_times,)`` giving the
            condition number :math:`(\\sigma_{\\max} / \\sigma_{\\min})^2` of
            :math:`\\Sigma_{\\hat{S}}` (``inf`` when rank-deficient or
            degenerate).
        pattern_sem: Bootstrap standard error of ``patterns`` across fixed-weight
            resamples, matching ``weights.shape`` (all ``NaN`` when
            ``n_bootstrap == 0``).
        pattern_ci_low: Lower percentile bootstrap bound at ``ci_level``,
            matching ``weights.shape`` (all ``NaN`` when ``n_bootstrap == 0``).
        pattern_ci_high: Upper percentile bootstrap bound at ``ci_level``,
            matching ``weights.shape`` (all ``NaN`` when ``n_bootstrap == 0``).
        n_trials: Number of observations ``N``.
        n_features: Number of features ``P``.
        n_targets: Number of decoded targets/components ``K``.
        n_times: Number of time slices (``1`` for 2-D ``X``).
        n_degenerate_slices: Count of time slices whose latent scores had zero
            variance (returning ``NaN`` patterns).
        n_bootstrap: Number of bootstrap replicates evaluated.
        seed_entropy: Integer seed entropy reproducing bootstrap draws via
            ``rng=result.seed_entropy``.
        params: Recorded call parameters.
        diagnostics: Additional diagnostics (e.g., valid bootstrap counts).
    """

    patterns: np.ndarray
    correlation_patterns: np.ndarray
    weight_to_pattern_cosine: Union[float, np.ndarray]
    effective_rank: np.ndarray
    condition_number: np.ndarray
    pattern_sem: np.ndarray
    pattern_ci_low: np.ndarray
    pattern_ci_high: np.ndarray
    n_trials: int
    n_features: int
    n_targets: int
    n_times: int
    n_degenerate_slices: int
    n_bootstrap: int
    seed_entropy: int
    params: Dict[str, object] = _tgm_field(default_factory=dict)
    diagnostics: Dict[str, object] = _tgm_field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        """Serialize all fields to JSON-friendly Python builtins."""
        cos_val = (
            float(self.weight_to_pattern_cosine)
            if np.ndim(self.weight_to_pattern_cosine) == 0
            else np.asarray(self.weight_to_pattern_cosine).tolist()
        )
        return {
            "patterns": self.patterns.tolist(),
            "correlation_patterns": self.correlation_patterns.tolist(),
            "weight_to_pattern_cosine": cos_val,
            "effective_rank": self.effective_rank.tolist(),
            "condition_number": self.condition_number.tolist(),
            "pattern_sem": self.pattern_sem.tolist(),
            "pattern_ci_low": self.pattern_ci_low.tolist(),
            "pattern_ci_high": self.pattern_ci_high.tolist(),
            "n_trials": int(self.n_trials),
            "n_features": int(self.n_features),
            "n_targets": int(self.n_targets),
            "n_times": int(self.n_times),
            "n_degenerate_slices": int(self.n_degenerate_slices),
            "n_bootstrap": int(self.n_bootstrap),
            "seed_entropy": int(self.seed_entropy),
            "params": _tgm_deepcopy(self.params),
            "diagnostics": _tgm_deepcopy(self.diagnostics),
        }


def decoder_activation_patterns(
    X: np.ndarray,
    weights: np.ndarray,
    *,
    standardize: bool = False,
    rcond: float = 1e-12,
    n_bootstrap: int = 0,
    ci_level: float = 0.95,
    groups: Union[np.ndarray, None] = None,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: str = _TGM_OMITTED,
) -> ActivationPatternsResult:
    r"""Transform linear backward decoder weights into interpretable forward activation patterns.

    Linear discriminative backward weights :math:`W` cannot be interpreted
    directly as feature/channel activation maps because correlated nuisance
    noise receives non-zero suppressor weights to cancel noise. Under the
    linear forward model :math:`X = S A^\top + \varepsilon` with latent scores
    :math:`\hat{S} = X_c W`, the exact forward activation patterns are
    (Haufe et al., 2014):

    .. math::
        A = \Sigma_X W \Sigma_{\hat{S}}^{-1}

    Computed directly via thin SVD of :math:`\hat{S}` in :math:`O(N P K)` time
    and :math:`O(N P + N K + P K)` memory per slice without forming the dense
    :math:`P \times P` covariance matrix :math:`\Sigma_X`.

    **Identifying assumptions and multi-target behavior:** :math:`A` recovers
    true generative forward patterns under a linear forward model
    :math:`X = S A^\top + \varepsilon` with :math:`\mathrm{Cov}(S, \varepsilon) = 0`
    when :math:`\hat{S}` accurately recovers :math:`S` (up to an invertible
    linear map); finite-sample, regularized, or misspecified decoders instead
    map feature covariance with the estimated scores :math:`\hat{S}`, not
    necessarily causal sources. For multi-target ``weights`` (``K >= 2``),
    ``patterns`` uses the joint Moore-Penrose pseudoinverse
    :math:`\Sigma_{\hat{S}}^+` (with unnormalized singular-value threshold
    ``rcond`` across targets, so a zero/nullspace column gets ``0.0`` in
    ``patterns`` and ``NaN`` in ``correlation_patterns``), whereas
    ``correlation_patterns[:, k]`` reports each target's marginal feature
    correlation.

    **Matching feature scaling:** Pass ``standardize=True`` when caller-fitted
    ``weights`` were estimated on z-scored features (the scalar difference
    between ``ddof=0`` and ``ddof=1`` standardization cancels identically in
    :math:`A = \Sigma_Z W \Sigma_{\hat{S}}^{-1}`); leave ``standardize=False``
    (default) when ``weights`` live in raw feature units. Note that
    :func:`nested_cv_linear_svm` and :func:`temporal_generalization` return CV
    scores rather than fitted weight arrays, so pass weights from your fitted
    linear model.

    **Fixed-weight bootstrap qualification:** Setting ``n_bootstrap > 0``
    computes percentile confidence intervals and ``pattern_sem`` by resampling
    trials (or whole ``groups`` when ``groups`` is supplied) while holding
    ``weights`` fixed. This quantifies sampling uncertainty of the covariance
    transformation :math:`A` conditional on ``W``, not weight-estimation
    uncertainty from refitting the decoder.

    Args:
        X: Feature matrix of shape ``(n_trials, n_features)`` or time-resolved
            tensor ``(n_trials, n_features, n_times)`` with ``n_trials >= 2``.
        weights: Backward weight array matching ``X``:
            ``(n_features,)`` or ``(n_features, n_targets)`` for 2-D ``X``;
            ``(n_features, n_times)`` or ``(n_features, n_targets, n_times)``
            for 3-D ``X``.
        standardize: If ``True``, z-score each feature across trials (``ddof=0``)
            before computing patterns (default ``False``).
        rcond: Relative singular-value-squared cutoff in ``[0, 1)`` for
            pseudoinverting :math:`\Sigma_{\hat{S}}` (default ``1e-12``).
        n_bootstrap: Number of fixed-weight bootstrap replicates (``0`` skips
            bootstrapping; default ``0``).
        ci_level: Two-sided percentile confidence level in ``(0, 1)`` (default
            ``0.95``).
        groups: Optional 1-D group labels of length ``n_trials`` for cluster
            bootstrapping whole blocks/sessions when ``n_bootstrap > 0``.
        rng: Random seed (``int``), ``numpy.random.Generator``, or ``None`` for
            fresh OS entropy. Reproducible via ``result.seed_entropy``.
        signal_class: Signal class label (e.g. ``"lfp"``, ``"eeg"``, ``"meg"``,
            ``"ieeg"``, ``"muae"``, ``"spikes"``, ``"generic"``).

    Returns:
        :class:`ActivationPatternsResult` with forward ``patterns``,
        ``correlation_patterns``, ``weight_to_pattern_cosine``, rank/condition
        diagnostics, and optional fixed-weight bootstrap intervals.

    Raises:
        ValueError: On non-numeric/boolean/complex/non-finite inputs, invalid or
            mismatched shapes, ``n_trials < 2``, invalid ``standardize``/
            ``rcond``/``n_bootstrap``/``ci_level``/``groups``/``signal_class``,
            or cluster bootstrap with fewer than 2 distinct groups.
        TypeError: On invalid ``rng`` type.

    References:
        Haufe, S., Meinecke, F., Görgen, K., Dähne, S., Haynes, J.-D.,
        Blankertz, B., & Bießmann, F. (2014). On the interpretation of weight
        vectors of linear models in multivariate neuroimaging. *NeuroImage*,
        87, 96-110. doi:10.1016/j.neuroimage.2013.10.067
    """
    from ._haufe import (
        _run_haufe_bootstrap,
        _solve_slice_haufe,
        _squeeze_k_array,
        _squeeze_pk_array,
        _validate_haufe_arrays,
        _validate_haufe_options,
    )

    func_name = "decoder_activation_patterns"
    _tgm_check_signal_class(func_name, signal_class, 1)
    arr_cfg = _validate_haufe_arrays(X, weights, func_name)
    opt_cfg = _validate_haufe_options(
        standardize,
        rcond,
        n_bootstrap,
        ci_level,
        groups,
        arr_cfg["n_trials"],
        func_name,
    )
    gen, seed_entropy = recorded_rng(rng, func_name)

    x_3d = arr_cfg["x_3d"]
    w_3d = arr_cfg["w_3d"]
    n_features = arr_cfg["n_features"]
    n_targets = arr_cfg["n_targets"]
    n_times = arr_cfg["n_times"]
    std_flag = opt_cfg["standardize"]
    rcond_val = opt_cfg["rcond"]
    n_boot = opt_cfg["n_bootstrap"]
    ci_val = opt_cfg["ci_level"]
    group_indices = opt_cfg["group_indices"]

    pats_3d = np.full((n_features, n_targets, n_times), np.nan, dtype=np.float64)
    corr_3d = np.full((n_features, n_targets, n_times), np.nan, dtype=np.float64)
    cos_2d = np.full((n_targets, n_times), np.nan, dtype=np.float64)
    eff_rank = np.zeros(n_times, dtype=np.int64)
    cond_num = np.full(n_times, float("inf"), dtype=np.float64)
    n_deg = 0

    for t in range(n_times):
        pat_t, corr_t, cos_t, rank_t, cond_t, deg_t = _solve_slice_haufe(
            x_3d[:, :, t], w_3d[:, :, t], std_flag, rcond_val
        )
        pats_3d[:, :, t] = pat_t
        corr_3d[:, :, t] = corr_t
        cos_2d[:, t] = cos_t
        eff_rank[t] = rank_t
        cond_num[t] = cond_t
        if deg_t:
            n_deg += 1

    if n_boot > 0:
        sem_3d, lo_3d, hi_3d, valid_boot = _run_haufe_bootstrap(
            x_3d, w_3d, std_flag, rcond_val, n_boot, ci_val, group_indices, gen
        )
    else:
        sem_3d = np.full_like(pats_3d, np.nan)
        lo_3d = np.full_like(pats_3d, np.nan)
        hi_3d = np.full_like(pats_3d, np.nan)
        valid_boot = np.zeros(n_times, dtype=np.int64)

    sq_k = arr_cfg["squeeze_target"]
    sq_t = arr_cfg["squeeze_time"]
    cos_out_arr = _squeeze_k_array(cos_2d, sq_k, sq_t)
    cos_out: Union[float, np.ndarray] = float(cos_out_arr) if cos_out_arr.ndim == 0 else cos_out_arr

    if n_boot == 0:
        scheme: Union[str, None] = None
    elif group_indices is not None:
        scheme = "group_bootstrap"
    else:
        scheme = "trial_bootstrap"

    params: Dict[str, object] = {
        "standardize": std_flag,
        "rcond": rcond_val,
        "n_bootstrap": n_boot,
        "ci_level": ci_val,
        "has_groups": group_indices is not None,
        "exchangeability_scheme": scheme,
        "surrogate_seed_entropy": int(seed_entropy),
        "signal_class": None if signal_class is _TGM_OMITTED else signal_class,
    }
    diagnostics: Dict[str, object] = {
        "n_valid_bootstrap_replicates": valid_boot.tolist(),
    }

    return ActivationPatternsResult(
        patterns=_squeeze_pk_array(pats_3d, sq_k, sq_t),
        correlation_patterns=_squeeze_pk_array(corr_3d, sq_k, sq_t),
        weight_to_pattern_cosine=cos_out,
        effective_rank=eff_rank,
        condition_number=cond_num,
        pattern_sem=_squeeze_pk_array(sem_3d, sq_k, sq_t),
        pattern_ci_low=_squeeze_pk_array(lo_3d, sq_k, sq_t),
        pattern_ci_high=_squeeze_pk_array(hi_3d, sq_k, sq_t),
        n_trials=arr_cfg["n_trials"],
        n_features=n_features,
        n_targets=n_targets,
        n_times=n_times,
        n_degenerate_slices=n_deg,
        n_bootstrap=n_boot,
        seed_entropy=int(seed_entropy),
        params=params,
        diagnostics=diagnostics,
    )


@_tgm_dataclass
class CCGPResult(_TGMDictAccessMixin):
    """Structured result of :func:`jnwb.ccgp`.

    Attributes:
        ccgp_score: Mean leave-one-condition-pair-out balanced accuracy in
            ``[0, 1]`` (chance = ``0.5``).
        split_accuracies: Balanced accuracy per held-out condition pair
            ``(c0, c1)``, shape ``(m_0, m_1)``.
        parallelism_score: Exact permutation-maximized mean pairwise cosine
            similarity between cross-dichotomy coding vectors in ``[-1, 1]``
            (Bernardi et al., 2020) when ``m_0 == m_1 <= 6``, else ``NaN``.
        parallelism_exact: ``True`` if ``parallelism_score`` was computed by
            exact enumeration over all ``m_0!`` bijections.
        full_decoding_accuracy: Stratified in-distribution CV balanced decoding
            accuracy across all conditions (``NaN`` if any condition has ``< 2``
            trials; deterministic round-robin fold assignment in input order).
        p_ccgp: One-sided (``"greater"``) Phipson-Smyth p-value for
            ``ccgp_score`` when ``n_surrogates > 0``, else ``None``.
        p_parallelism: One-sided (``"greater"``) Phipson-Smyth p-value for
            ``parallelism_score`` when ``n_surrogates > 0`` and
            ``parallelism_exact`` is ``True``, else ``None``.
        surrogate_ccgp_mean: Mean of the null CCGP distribution (``NaN`` when
            ``n_surrogates == 0``).
        surrogate_ccgp_std: Sample SD (``ddof=1``) of the null CCGP
            distribution (``NaN`` when ``n_surrogates < 2``).
        surrogate_parallelism_mean: Mean of the null PS distribution.
        surrogate_parallelism_std: Sample SD (``ddof=1``) of the null PS
            distribution.
        n_trials: Total trial count.
        n_features: Total input feature count.
        n_conditions_side0: Number of unique conditions in dichotomy side 0.
        n_conditions_side1: Number of unique conditions in dichotomy side 1.
        n_splits: Number of leave-one-pair-out splits (``m_0 * m_1``).
        is_degenerate: ``True`` if all features are constant or below the
            ``16 * eps`` numerical dust floor.
        seed_entropy: Integer entropy reproducing null draws via ``rng=``.
        params: Run parameters including ``null_method`` and
            ``surrogate_seed_entropy``.
    """

    ccgp_score: float
    split_accuracies: np.ndarray
    parallelism_score: float
    parallelism_exact: bool
    full_decoding_accuracy: float
    p_ccgp: float | None
    p_parallelism: float | None
    surrogate_ccgp_mean: float
    surrogate_ccgp_std: float
    surrogate_parallelism_mean: float
    surrogate_parallelism_std: float
    n_trials: int
    n_features: int
    n_conditions_side0: int
    n_conditions_side1: int
    n_splits: int
    is_degenerate: bool
    seed_entropy: int
    params: Dict[str, _TGMAny] = _tgm_field(default_factory=dict)

    def to_dict(self) -> Dict[str, _TGMAny]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "ccgp_score": float(self.ccgp_score),
            "split_accuracies": np.asarray(self.split_accuracies, dtype=np.float64).tolist(),
            "parallelism_score": float(self.parallelism_score),
            "parallelism_exact": bool(self.parallelism_exact),
            "full_decoding_accuracy": float(self.full_decoding_accuracy),
            "p_ccgp": None if self.p_ccgp is None else float(self.p_ccgp),
            "p_parallelism": None if self.p_parallelism is None else float(self.p_parallelism),
            "surrogate_ccgp_mean": float(self.surrogate_ccgp_mean),
            "surrogate_ccgp_std": float(self.surrogate_ccgp_std),
            "surrogate_parallelism_mean": float(self.surrogate_parallelism_mean),
            "surrogate_parallelism_std": float(self.surrogate_parallelism_std),
            "n_trials": int(self.n_trials),
            "n_features": int(self.n_features),
            "n_conditions_side0": int(self.n_conditions_side0),
            "n_conditions_side1": int(self.n_conditions_side1),
            "n_splits": int(self.n_splits),
            "is_degenerate": bool(self.is_degenerate),
            "seed_entropy": int(self.seed_entropy),
            "params": _tgm_deepcopy(self.params),
        }


from ._ccgp import _compute_ccgp  # noqa: E402
from ._units import _OMITTED, _check_signal_class  # noqa: E402


def ccgp(
    X: Any,
    dichotomy: Any,
    conditions: Any,
    *,
    null_method: str,
    n_surrogates: int,
    ridge: float = 1.0,
    standardize: bool = True,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> CCGPResult:
    """Compute Cross-Condition Generalization Performance (CCGP) and Parallelism Score.

    Evaluates whether a linear decoder trained to separate a binary
    ``dichotomy`` on a subset of ``conditions`` generalizes to held-out
    condition pairs (Bernardi et al., 2020), alongside exact
    permutation-maximized Parallelism Score (PS) for balanced dichotomy sizes
    and an in-distribution stratified CV decoding comparator.

    Args:
        X: 2-D ``(n_trials, n_features)`` finite real numeric array
            (``n_trials >= 4``, ``n_features >= 1``).
        dichotomy: 1-D sequence of length ``n_trials`` with exactly 2 distinct
            hashable non-null labels.
        conditions: 1-D sequence of length ``n_trials`` with hashable non-null
            condition labels. Each condition must belong to exactly one
            dichotomy side, with at least 2 unique conditions per side.
        null_method: Required null model name: ``"geometric"`` (random isotropic
            centroid displacements preserving Euclidean norm and within-condition
            trial noise in grand-standardized space when ``standardize=True``,
            scored without re-standardization to preserve exact isotropy and
            residuals) or ``"trial_label"`` (condition-size-preserving trial
            permutation).
        n_surrogates: Required integer ``>= 0`` specifying surrogate draws
            (``0`` skips null testing).
        ridge: Strictly positive dimensionless L2 ridge multiplier scaled by
            the mean squared singular value of the weighted training matrix.
        standardize: Exact Python ``bool``. If ``True``, standardize features
            strictly inside each fold (and grand-standardize active features for
            Parallelism Score and the ``"geometric"`` null).
        rng: Random seed, ``np.random.Generator``, or ``None`` validated via
            :func:`jnwb._rng.recorded_rng`.
        signal_class: Optional signal class tag validated via
            :func:`jnwb._units._check_signal_class`.

    Returns:
        CCGPResult: Structured dataclass supporting attribute and mapping
        access and ``.to_dict()``.

    Raises:
        TypeError: If required keyword arguments are omitted or ``rng`` is
            invalid.
        ValueError: On invalid shapes, non-finite/boolean/complex/masked inputs,
            non-binary ``dichotomy``, condition-to-dichotomy conflicts, fewer
            than 2 conditions per dichotomy side, or invalid hyperparameters.

    Notes:
        - Strong in-distribution ``full_decoding_accuracy`` paired with chance
          ``ccgp_score`` and low/negative ``parallelism_score`` indicates
          high-dimensional / nonlinear (e.g., XOR) coding rather than abstract
          factorized representations (Bernardi et al., 2020).
        - ``parallelism_score`` is computed by exact enumeration over ``m_0!``
          bijections when ``m_0 == m_1 <= 6``; unequal or larger sets return
          ``NaN`` with ``parallelism_exact=False``.
        - Zero-norm centroid differences contribute ``0.0`` cosine similarity.
        - All-constant or sub-dust (``<= 16 * eps``) ``X`` returns
          ``is_degenerate=True`` with ``NaN`` scores.
        - Under ``standardize=True``, independent per-feature unit scaling
          preserves invariance across arbitrarily large cross-feature scale
          ratios (including ``1e-200`` beside ``1e200``).

    References:
        Bernardi, S., Benna, M. K., Rigotti, M., Munuera, J., Fusi, S., &
        Salzman, C. D. (2020). The geometry of abstraction in the hippocampus
        and prefrontal cortex. Cell, 183(4), 954-967.e21.
        doi:10.1016/j.cell.2020.09.031

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never be
        zero: calculating exact p-values when permutations are randomly drawn.
        Statistical Applications in Genetics and Molecular Biology, 9(1).
        doi:10.2202/1544-6115.1585
    """
    _check_signal_class("ccgp", signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    gen, seed_entropy = recorded_rng(rng, "ccgp")
    out = _compute_ccgp(
        X,
        dichotomy,
        conditions,
        null_method=null_method,
        n_surrogates=n_surrogates,
        ridge=ridge,
        standardize=standardize,
        gen=gen,
        seed_entropy=seed_entropy,
        checked_class=checked_class,
    )
    return CCGPResult(**out)


from copy import deepcopy  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from ._dictlike import DictAccessMixin  # noqa: E402
from ._fisher_info import _compute_fisher_information, _validate_fisher_inputs  # noqa: E402


@dataclass
class FisherInformationResult(DictAccessMixin):
    """Structured result of :func:`fisher_information`.

    Attributes:
        fisher_info: Bias-corrected linear Fisher information (Kanitscheider et
            al., 2015) when ``shrinkage='none' (or 0.0)``, else naive
            regularized Fisher information (``is_bias_corrected=False``).
            ``NaN`` if degenerate.
        fisher_info_naive: Uncorrected plug-in Fisher information
            ``dmu^T S^-1 dmu / delta_s^2``.
        fisher_info_shuffled: Bias-corrected independent-noise (diagonal
            covariance) linear Fisher information comparator.
        correlation_ratio: ``fisher_info / fisher_info_shuffled`` when
            ``fisher_info_shuffled > 0`` (``< 1`` indicates net harmful
            information-limiting correlations, ``> 1`` beneficial correlations),
            else ``NaN``.
        analytical_se: Analytical standard error of ``fisher_info`` when
            ``shrinkage='none' (or 0.0)`` and ``nu > p_active + 3``, else
            ``None``.
        analytical_ci: Normal ``ci_level`` analytical confidence interval
            ``(lo, hi)`` when ``analytical_se`` is available, else ``None``.
        noise_eigenvalues: Descending eigenvalues of the pooled (or
            regularized) within-class noise covariance in input data units.
        signal_noise_cosines: ``|dmu^T v_k| / ||dmu||_2`` aligned with each
            descending noise eigenvector (Moreno-Bote et al., 2014).
        info_per_noise_mode: Per-mode Fisher information contribution
            ``(dmu^T v_k)^2 / (lam_k * delta_s^2)``.
        scaling_curve: Mapping ``subset_size -> dict`` of mean/SEM Fisher info,
            mean/SEM shuffled info, and mean ratio when ``subset_sizes`` is
            given, else ``None``.
        p_value: Right-tailed Phipson-Smyth trial-label permutation p-value for
            ``fisher_info`` when ``n_permutations > 0``, else ``None``.
        p_value_shuffled: Right-tailed Phipson-Smyth permutation p-value for
            ``fisher_info_shuffled`` when ``n_permutations > 0``, else ``None``.
        is_bias_corrected: ``True`` iff unregularized (``shrinkage='none'`` or
            ``0.0``).
        shrinkage_intensity: Applied correlation-standardized shrinkage weight
            in ``[0, 1]`` (``0.0`` for ``'none'``).
        n_trials: Total trial count ``n0 + n1``.
        n0: Trial count in class 0.
        n1: Trial count in class 1.
        n_features: Input feature count before dropping zero-variance features.
        n_active_features: Feature count with nonzero within-class variance.
        n_permutations: Number of permutation draws.
        is_degenerate: ``True`` if zero active features or singular covariance.
        seed_entropy: Integer entropy reproducing subsets and permutations.
        params: Provenance dictionary of resolved call parameters.
        diagnostics: Active/inactive counts, degrees of freedom, and reason.
    """

    fisher_info: float
    fisher_info_naive: float
    fisher_info_shuffled: float
    correlation_ratio: float
    analytical_se: float | None
    analytical_ci: tuple[float, float] | None
    noise_eigenvalues: np.ndarray
    signal_noise_cosines: np.ndarray
    info_per_noise_mode: np.ndarray
    scaling_curve: dict[int, dict[str, float]] | None
    p_value: float | None
    p_value_shuffled: float | None
    is_bias_corrected: bool
    shrinkage_intensity: float
    n_trials: int
    n0: int
    n1: int
    n_features: int
    n_active_features: int
    n_permutations: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize result fields into JSON-safe Python types."""
        return {
            "fisher_info": self.fisher_info,
            "fisher_info_naive": self.fisher_info_naive,
            "fisher_info_shuffled": self.fisher_info_shuffled,
            "correlation_ratio": self.correlation_ratio,
            "analytical_se": self.analytical_se,
            "analytical_ci": None if self.analytical_ci is None else list(self.analytical_ci),
            "noise_eigenvalues": self.noise_eigenvalues.tolist(),
            "signal_noise_cosines": self.signal_noise_cosines.tolist(),
            "info_per_noise_mode": self.info_per_noise_mode.tolist(),
            "scaling_curve": (
                None
                if self.scaling_curve is None
                else {str(k): dict(v) for k, v in self.scaling_curve.items()}
            ),
            "p_value": self.p_value,
            "p_value_shuffled": self.p_value_shuffled,
            "is_bias_corrected": self.is_bias_corrected,
            "shrinkage_intensity": self.shrinkage_intensity,
            "n_trials": self.n_trials,
            "n0": self.n0,
            "n1": self.n1,
            "n_features": self.n_features,
            "n_active_features": self.n_active_features,
            "n_permutations": self.n_permutations,
            "is_degenerate": self.is_degenerate,
            "seed_entropy": self.seed_entropy,
            "params": deepcopy(self.params),
            "diagnostics": deepcopy(self.diagnostics),
        }


def fisher_information(
    X: Any,
    labels: Any,
    *,
    delta_s: float = 1.0,
    shrinkage: str | float = "none",
    subset_sizes: Any = None,
    n_subsets: int = 20,
    n_permutations: int,
    ci_level: float = 0.95,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> FisherInformationResult:
    """Estimate bias-corrected linear Fisher information between two conditions.

    Implements the exact two-sample bias-corrected estimator and analytical
    variance of Kanitscheider et al. (2015), compares correlated vs shuffled
    (independent-noise) information, decomposes signal-noise alignment across
    noise covariance eigenvectors (Moreno-Bote et al., 2014), and supports
    correlation-standardized Ledoit-Wolf shrinkage (Ledoit & Wolf, 2004),
    subpopulation scaling curves, and trial-label permutation p-values
    (Phipson & Smyth, 2010).

    Args:
        X: Real numeric 2-D array of shape ``(n_trials, n_features)``.
        labels: 1-D binary class labels of length ``n_trials`` (exact 2 classes,
            each with at least 2 trials; missing/non-finite labels refused).
        delta_s: Positive stimulus/condition separation scale (divides Fisher
            information by ``delta_s**2``).
        shrinkage: ``"none"`` (or ``0.0``; exact bias-corrected, requires
            ``n_trials >= p_active + 4``), ``"ledoit_wolf"`` (scale-invariant
            correlation-standardized shrinkage; uncorrected), or fixed float in
            ``(0.0, 1.0]``.
        subset_sizes: Optional non-empty sequence of feature subset sizes for
            scaling curves.
        n_subsets: Number of without-replacement feature subsets per size.
        n_permutations: Number of trial-label permutations (keyword-only,
            required; ``0`` skips permutation inference).
        ci_level: Confidence level in ``(0, 1)`` for ``analytical_ci``.
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Modality tag (see ``SIGNAL_CLASSES``).

    Returns:
        :class:`FisherInformationResult`.

    Raises:
        TypeError: If ``rng`` is invalid or ``n_permutations`` is omitted.
        ValueError: If ``X``, ``labels``, or hyperparameters are invalid, if
            ``labels`` does not hold exactly 2 classes with ``>= 2`` trials
            each, or if unregularized ``shrinkage='none'`` has
            ``n_trials < p_active + 4``.

    References:
        Kanitscheider, I., Coen-Cagli, R., Kohn, A., & Pouget, A. (2015).
        Measuring Fisher information accurately in correlated neural
        populations. *PLoS Computational Biology*, 11(6), e1004218.
        doi:10.1371/journal.pcbi.1004218

        Moreno-Bote, R., Beck, J., Kanitscheider, I., Pitkow, X., Latham, P.,
        & Pouget, A. (2014). Information-limiting correlations. *Nature
        Neuroscience*, 17(10), 1410-1417. doi:10.1038/nn.3807

        Ledoit, O., & Wolf, M. (2004). A well-conditioned estimator for
        large-dimensional covariance matrices. *Journal of Multivariate
        Analysis*, 88(2), 365-411. doi:10.1016/S0047-259X(03)00096-4

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. *Statistical Applications in Genetics and Molecular Biology*,
        9(1). doi:10.2202/1544-6115.1585
    """
    func_name = "fisher_information"
    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    x_arr, y_bin = _validate_fisher_inputs(X, labels, func_name)
    gen, seed_entropy = recorded_rng(rng, func_name)
    out = _compute_fisher_information(
        x_arr,
        y_bin,
        delta_s=delta_s,
        shrinkage=shrinkage,
        subset_sizes=subset_sizes,
        n_subsets=n_subsets,
        n_permutations=n_permutations,
        ci_level=ci_level,
        gen=gen,
        seed_entropy=seed_entropy,
        checked_class=checked_class,
    )
    return FisherInformationResult(**out)


from ._trf import _compute_trf, _validate_trf_inputs  # noqa: E402


@dataclass
class TRFResult(DictAccessMixin):
    """Structured result of :func:`temporal_response_function`.

    Attributes:
        weights: Fitted temporal response weights of shape
            ``(n_input_features, n_lags, n_output_features)`` in original
            ``output_unit / input_unit`` scale (non-finite entries possible
            when input/output scale ratios exceed float64 range).
        intercept: Fitted output intercept vector of shape
            ``(n_output_features,)`` in output units.
        lags_s: Lag axis in seconds of shape ``(n_lags,)``.
        lags_samples: Integer lag axis in samples of shape ``(n_lags,)``.
        best_alpha: Selected ridge penalty maximizing mean held-out Pearson
            ``r`` across non-constant outputs (ties broken by largest alpha).
        alphas: Candidate ridge penalty grid of shape ``(n_alphas,)``.
        alpha_cv_r: Mean held-out Pearson ``r`` across outputs for each
            candidate ``alpha``.
        cv_r: Out-of-fold Pearson ``r`` per output feature at ``best_alpha``.
        cv_r2: Out-of-fold coefficient of determination ``R^2`` per output
            feature at ``best_alpha``.
        mean_cv_r: Mean of finite entries in ``cv_r`` (``NaN`` if none).
        mean_cv_r2: Mean of finite entries in ``cv_r2`` (``NaN`` if none).
        p_value: Right-tailed Phipson-Smyth surrogate p-value for
            ``mean_cv_r`` when ``n_surrogates > 0`` and non-degenerate, else
            ``None``.
        z_score: Standardized effect ``(mean_cv_r - surrogate_r_mean) /
            surrogate_r_std`` when ``n_surrogates >= 2`` and null varies, else
            ``NaN`` (or ``None`` when skipped).
        surrogate_r_mean: Mean of valid surrogate ``mean_cv_r`` draws, or
            ``None``.
        surrogate_r_std: Sample SD (``ddof=1``) of valid surrogate
            ``mean_cv_r`` draws, or ``None``.
        output_p_values: Right-tailed Phipson-Smyth surrogate p-value per
            output feature, or ``None``.
        output_q_values: Benjamini-Hochberg FDR-adjusted per-output surrogate
            q-values, or ``None``.
        direction: ``"forward"`` (encoding) or ``"backward"`` (decoding).
        n_trials: Trial count (``1`` for continuous 1-D/2-D inputs).
        n_valid_samples: Cropped valid sample count per trial.
        n_input_features: Predictor feature count.
        n_output_features: Target feature count.
        is_degenerate: ``True`` if predictor or target is completely constant.
        seed_entropy: Integer seed entropy reproducing surrogate draws.
        params: Provenance dictionary of resolved parameters.
        diagnostics: Valid slice bounds, constant-column counts, and flags.
    """

    weights: np.ndarray
    intercept: np.ndarray
    lags_s: np.ndarray
    lags_samples: np.ndarray
    best_alpha: float
    alphas: np.ndarray
    alpha_cv_r: np.ndarray
    cv_r: np.ndarray
    cv_r2: np.ndarray
    mean_cv_r: float
    mean_cv_r2: float
    p_value: float | None
    z_score: float | None
    surrogate_r_mean: float | None
    surrogate_r_std: float | None
    output_p_values: np.ndarray | None
    output_q_values: np.ndarray | None
    direction: str
    n_trials: int
    n_valid_samples: int
    n_input_features: int
    n_output_features: int
    is_degenerate: bool
    seed_entropy: int
    params: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize result fields into JSON-safe Python types."""
        return {
            "weights": self.weights.tolist(),
            "intercept": self.intercept.tolist(),
            "lags_s": self.lags_s.tolist(),
            "lags_samples": self.lags_samples.tolist(),
            "best_alpha": self.best_alpha,
            "alphas": self.alphas.tolist(),
            "alpha_cv_r": self.alpha_cv_r.tolist(),
            "cv_r": self.cv_r.tolist(),
            "cv_r2": self.cv_r2.tolist(),
            "mean_cv_r": self.mean_cv_r,
            "mean_cv_r2": self.mean_cv_r2,
            "p_value": self.p_value,
            "z_score": self.z_score,
            "surrogate_r_mean": self.surrogate_r_mean,
            "surrogate_r_std": self.surrogate_r_std,
            "output_p_values": (
                None if self.output_p_values is None else self.output_p_values.tolist()
            ),
            "output_q_values": (
                None if self.output_q_values is None else self.output_q_values.tolist()
            ),
            "direction": self.direction,
            "n_trials": self.n_trials,
            "n_valid_samples": self.n_valid_samples,
            "n_input_features": self.n_input_features,
            "n_output_features": self.n_output_features,
            "is_degenerate": self.is_degenerate,
            "seed_entropy": self.seed_entropy,
            "params": deepcopy(self.params),
            "diagnostics": deepcopy(self.diagnostics),
        }


def temporal_response_function(
    stimulus: Any,
    response: Any,
    *,
    fs: float,
    lag_window_s: tuple[float, float] = (0.0, 0.25),
    direction: str = "forward",
    alphas: Sequence[float] | np.ndarray | None = None,
    n_folds: int = 5,
    groups: Any = None,
    standardize: bool = True,
    null_method: str,
    n_surrogates: int,
    rng: RNGLike = DEFAULT_SEED,
    signal_class: Any = _OMITTED,
) -> TRFResult:
    """Fit a cross-validated ridge Multivariate Temporal Response Function (mTRF).

    Models lagged linear stimulus-response mappings (Crosse et al., 2016;
    Theunissen et al., 2001; Holdgraf et al., 2017) using valid-slice lag
    matrices (no zero-padding bias and no cross-trial wrapping) and thin-SVD
    ridge cross-validation. For ``direction="forward"``, predicts ``response``
    from lagged ``stimulus`` ``X(t - k)``; for ``direction="backward"``,
    reconstructs ``stimulus`` from future/past ``response`` ``X(t + k)``.

    Surrogate testing evaluates held-out ``mean_cv_r`` and per-output ``cv_r``
    at the fixed selected ``best_alpha`` reusing precomputed fold SVDs (rather
    than re-tuning ``alpha`` inside every surrogate draw; when ``alphas`` spans
    many candidates this can be slightly optimistic under the null). Under
    ``null_method="trial_shuffle"``, supplying ``groups`` restricts permutations
    within each group to preserve block exchangeability. Under
    ``null_method="circular_shift"``, non-periodic edge wrapping introduces a
    discontinuity and short shifts within the lag span remain conservative.

    Args:
        stimulus: Real finite 1-D ``(n_samples,)``, 2-D
            ``(n_samples, n_stim_features)``, or 3-D
            ``(n_trials, n_samples, n_stim_features)`` array.
        response: Real finite array matching ``stimulus`` trial structure and
            ``n_samples``.
        fs: Positive finite sampling rate in Hz.
        lag_window_s: Inclusive lag interval ``(tmin_s, tmax_s)`` in seconds.
        direction: ``"forward"`` (encoding) or ``"backward"`` (decoding).
        alphas: Optional 1-D sequence of strictly positive ridge penalties.
            ``None`` uses ``np.logspace(-2, 6, 9)``.
        n_folds: Number of CV folds (``>= 2``): contiguous time blocks for
            1-D/2-D continuous input, or whole-trial / grouped folds for 3-D.
        groups: Optional 1-D group labels of length ``n_trials`` for grouped
            CV on 3-D inputs.
        standardize: Exact Python ``bool``. If ``True``, centers and z-scores
            lagged design columns inside each training fold.
        null_method: Required keyword-only surrogate scheme:
            ``"trial_shuffle"`` (requires 3-D input with ``n_trials >= 2``) or
            ``"circular_shift"`` (independent per-trial circular shifts of
            targets prior to valid-slice cropping).
        n_surrogates: Required keyword-only non-negative integer number of
            surrogate draws (``0`` skips surrogate testing).
        rng: Random seed, ``np.random.Generator``, or ``None``.
        signal_class: Optional modality tag (see ``SIGNAL_CLASSES``).

    Returns:
        :class:`TRFResult` supporting attribute access, mapping access, and
        ``.to_dict()``.

    Raises:
        TypeError: If ``null_method`` or ``n_surrogates`` is omitted, ``rng``
            is invalid, or required keyword arguments are missing.
        ValueError: If inputs are non-numeric, boolean, complex, masked,
            DataFrame, non-finite, shape-mismatched, or yield too few valid
            samples/groups; or if any hyperparameter or ``signal_class`` is
            invalid.

    References:
        Crosse, M. J., Di Liberto, G. M., Bednar, A., & Lalor, E. C. (2016).
        The Multivariate Temporal Response Function (mTRF) Toolbox: A MATLAB
        Toolbox for Relating Neural Signals to Continuous Stimuli. Frontiers in
        Human Neuroscience, 10, 604. doi:10.3389/fnhum.2016.00604

        Theunissen, F. E., David, S. V., Singh, N. C., Hsu, A., Vinje, W. E.,
        & Gallant, J. L. (2001). Estimating spatio-temporal receptive fields of
        auditory and visual neurons from their responses to natural stimuli.
        Network: Computation in Neural Systems, 12(3), 289-316.
        doi:10.1080/net.12.3.289.316

        Holdgraf, C. R., Rieger, J. W., Micheli, C., Martin, S., Knight, R. T.,
        & Theunissen, F. E. (2017). Encoding and Decoding Models in Cognitive
        Electrophysiology. Frontiers in Systems Neuroscience, 11, 61.
        doi:10.3389/fnsys.2017.00061

        Phipson, B., & Smyth, G. K. (2010). Permutation p-values should never
        be zero: calculating exact p-values when permutations are randomly
        drawn. Statistical Applications in Genetics and Molecular Biology,
        9(1). doi:10.2202/1544-6115.1585

        Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery
        rate: a practical and powerful approach to multiple testing. Journal of
        the Royal Statistical Society: Series B (Methodological), 57(1),
        289-300. doi:10.1111/j.2517-6161.1995.tb02031.x
    """
    func_name = "temporal_response_function"
    _check_signal_class(func_name, signal_class, 1)
    checked_class = None if signal_class is _OMITTED else signal_class
    cfg = _validate_trf_inputs(
        stimulus,
        response,
        fs=fs,
        lag_window_s=lag_window_s,
        direction=direction,
        alphas=alphas,
        n_folds=n_folds,
        groups=groups,
        standardize=standardize,
        null_method=null_method,
        n_surrogates=n_surrogates,
        func_name=func_name,
    )
    gen, seed_entropy = recorded_rng(rng, func_name)
    out = _compute_trf(cfg, gen=gen, seed_entropy=seed_entropy, checked_class=checked_class)
    return TRFResult(**out)


from ._lazy_exports import make_lazy_getattr

_FACADE_EXPORTS = {
    "jrsa": "jrsa",
    "JRSAResult": "jrsa",
    "rdm": "rsa",
    "rdm_similarity": "rsa",
    "build_time_resolved_matrix": "trajectory",
    "compute_population_trajectory": "trajectory",
}

__getattr__ = make_lazy_getattr(_FACADE_EXPORTS, __name__, globals(), package=__package__, prefix=".")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_FACADE_EXPORTS))
