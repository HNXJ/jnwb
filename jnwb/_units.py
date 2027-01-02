"""Unit-suffixed parameter names, and the aliases that keep older spellings working.

A time parameter whose name carries no unit puts a 1000x error one keystroke away. The
package already has the divergence: 23 parameters end in ``_ms`` and 7 in ``_s`` -- for
example, ``examples/tutorials/01_end_to_end_analysis.py`` calls
``raster_psth(..., win_ms=(-100.0, 300.0))`` while ``compute_response_metrics`` takes
``baseline_window_s=(-0.2, 0.0)`` in seconds; both take a float 2-tuple, and only the
unit suffix says what a float means.

The remedy is the one ``band_power(fs=, sampling_rate=)`` already implements: the canonical
name carries the unit, the old spelling keeps working as an alias, and passing both
disagreeing values is an error rather than a silent precedence rule.
"""

from __future__ import annotations

import warnings
from typing import Any

import numpy as np

from ._rng import Default, REQUIRED, _Required as _RngRequired

__all__ = ["Default", "REQUIRED", "resolve_unit_alias"]


def require_positive_fs(fs, func_name: str) -> float:
    """A sampling rate is strictly positive and finite, everywhere in this package.

    This check used to be absent, so each caller failed in its own way further down --
    or not at all. `wpli(x, y, fs=0.0)` raised `ZeroDivisionError`; `fs=-1000.0` raised a
    ValueError describing a frequency grid running "0 to -500 Hz in steps of -3.90625
    Hz"; `imaginary_coherency` got a clean message only because it reached scipy's own
    guard, which names scipy's parameter rather than this contract. A NaN or Inf `fs`
    passes `fs <= 0` and reached scipy's "Wn[0] must be less than Wn[1]" in the filters.
    A string is refused even when it spells a number: callers that keep the original ``fs``
    would carry the string into arithmetic below the check.
    """
    try:
        if isinstance(fs, (bool, np.bool_, str, bytes)):
            raise TypeError(fs)
        value = float(fs)
    except (TypeError, ValueError):
        raise ValueError(
            f"{func_name}: fs must be a number in Hz; got {fs!r}."
        ) from None
    if not np.isfinite(value) or value <= 0.0:
        raise ValueError(
            f"{func_name}: fs must be finite and strictly positive (Hz); got {fs!r}."
        )
    return value


_MISSING = object()


def _values_equal(a: Any, b: Any) -> bool:
    """Compare two parameter values safely, including NumPy arrays with NaNs."""
    if a is b:
        return True
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        arr_a = np.asarray(a)
        arr_b = np.asarray(b)
        if arr_a.shape != arr_b.shape:
            return False
        if arr_a.dtype.kind in "fc" and arr_b.dtype.kind in "fc":
            return bool(np.array_equal(arr_a, arr_b, equal_nan=True))
        return bool(np.array_equal(arr_a, arr_b))
    return type(a) is type(b) and bool(a == b) if isinstance(a, (dict, set)) or isinstance(b, (dict, set)) else bool(a == b)


def _resolve_missing(fallback: Any, func_name: str, canonical_name: str, alias_name: str) -> Any:
    if isinstance(fallback, (_Required, _RngRequired)):
        raise TypeError(f"{func_name} requires {canonical_name} (or deprecated alias {alias_name}).")
    if fallback is _MISSING:
        raise ValueError(f"{func_name} requires {canonical_name} (or its alias {alias_name}).")
    return fallback


def resolve_unit_alias(
    canonical_value: Any,
    alias_value: Any,
    *,
    canonical_name: str,
    alias_name: str,
    func_name: str,
    default: Any = _MISSING,
    warn_deprecated: bool = True,
) -> Any:
    """Return the single value the caller meant, or say why there isn't one.

    Supports both ``Default(...)`` sentinels (distinguishing an omitted argument from
    an explicit ``None``) and legacy ``None``-sentinel pairs. Passing both names with
    disagreeing values raises ``ValueError``; passing the deprecated alias emits a
    ``DeprecationWarning`` when ``warn_deprecated`` is True.

    Args:
        canonical_value: What arrived under the canonical name, or ``None`` / ``Default``.
        alias_value: What arrived under the old name, or ``None`` / ``Default``.
        canonical_name: The canonical parameter name, for the message.
        alias_name: The old parameter name, for the message.
        func_name: The calling function, so the message names the caller.
        default: Used when neither was supplied (for ``None``-sentinel callers). Omit
            it to raise ``ValueError`` when neither was supplied.
        warn_deprecated: If True (default), emit ``DeprecationWarning`` when the alias
            is supplied.

    Raises:
        TypeError: If neither was supplied and the canonical default is ``REQUIRED``.
        ValueError: If both were supplied with different values, or if neither was
            supplied and no ``default`` was given.
    """
    uses_sentinel = isinstance(canonical_value, Default) or isinstance(alias_value, Default)
    if uses_sentinel:
        canonical_given = not isinstance(canonical_value, Default)
        alias_given = not isinstance(alias_value, Default)
        fallback = canonical_value.value if isinstance(canonical_value, Default) else default
    else:
        canonical_given = canonical_value is not None
        alias_given = alias_value is not None
        fallback = default

    if alias_given and warn_deprecated:
        warnings.warn(
            f"{func_name}: '{alias_name}' is deprecated; use '{canonical_name}' instead.",
            DeprecationWarning,
            stacklevel=3,
        )
    if canonical_given and alias_given:
        if not _values_equal(canonical_value, alias_value):
            raise ValueError(
                f"Conflicting values provided to {func_name}: "
                f"{canonical_name}={canonical_value!r}, {alias_name}={alias_value!r}. "
                f"They are the same quantity in the same unit; specify only one "
                f"(prefer {canonical_name}, which carries the unit)."
            )
        return canonical_value
    if canonical_given:
        return canonical_value
    if alias_given:
        return alias_value
    return _resolve_missing(fallback, func_name, canonical_name, alias_name)


class _Required:
    """Default of a window the caller must pass. Its repr is fixed, so the API page is stable."""

    def __repr__(self) -> str:
        return "_REQUIRED"


_REQUIRED = _Required()


def _window_from_positional(func_name: str, name: str, window: Any, positional: tuple) -> Any:
    """The window a call names: the keyword, or one positional value under a FutureWarning.

    ``positional`` is what ``*_positional`` collected after the leading arguments. Two values,
    or a value next to the keyword, raise TypeError; so does an omitted window.
    """
    if len(positional) > 1:
        raise TypeError(
            f"{func_name} takes one window; got {len(positional)} positional values after "
            "its leading arguments."
        )
    if positional:
        if window is not _REQUIRED:
            raise TypeError(f"{func_name} got {name} both positionally and by keyword.")
        warnings.warn(
            f"{func_name}: pass {name}= by keyword; positional use will stop working",
            FutureWarning, stacklevel=3,
        )
        window = positional[0]
    if window is _REQUIRED:
        raise TypeError(f"{func_name} requires {name}.")
    return window


#: The signal classes a ``signal_class`` argument may name. Distinct classes (including spikes and LFP) are never pooled.
SIGNAL_CLASSES = ("spikes", "lfp", "ieeg", "eeg", "meg", "muae", "generic")


class _Omitted:
    """Default of a ``signal_class`` the caller has not passed. Its repr is fixed, so the API page is stable."""

    def __repr__(self) -> str:
        return "_OMITTED"

    def __reduce__(self) -> str:
        # Pickled as a reference to the module attribute, so a worker process gets this object back.
        return "_OMITTED"


_OMITTED = _Omitted()


def _check_signal_class(func_name: str, signal_class: Any, n_inputs: int) -> None:
    """Refuse a ``signal_class`` that names an unknown class or a mix; warn when it is omitted.

    One class names every input. A pair ``(class_1, class_2)`` names each of two inputs. A pair
    of different classes is refused. Omitted, the call still runs and warns ``FutureWarning``:
    the argument becomes required.

    Raises:
        ValueError: On a value outside ``SIGNAL_CLASSES``, a pair given to a one-input operation,
            or a pair that mixes spikes and LFP.
    """
    allowed = " or ".join(repr(c) for c in SIGNAL_CLASSES)
    if signal_class is _OMITTED:
        warnings.warn(
            f"{func_name}: pass signal_class= by keyword ({allowed}); it will become required",
            FutureWarning, stacklevel=3,
        )
        return
    if isinstance(signal_class, str):
        pair = (signal_class,) * n_inputs
    elif isinstance(signal_class, tuple) and n_inputs >= 2 and len(signal_class) == n_inputs:
        pair = signal_class
    else:
        if n_inputs == 1:
            shape = "one class"
        elif n_inputs == 2:
            shape = "one class or a pair (class_1, class_2)"
        else:
            shape = f"one class or a {n_inputs}-tuple"
        raise ValueError(
            f"{func_name}: signal_class takes {shape}, each {allowed}; got {signal_class!r}."
        )
    if any(c not in SIGNAL_CLASSES for c in pair):
        raise ValueError(f"{func_name}: signal_class must be {allowed}; got {signal_class!r}.")
    if len(set(pair)) > 1:
        if set(pair) == {"spikes", "lfp"}:
            raise ValueError(
                f"{func_name}: spikes and LFP are never pooled; signal_class={signal_class!r} "
                "names both. Call once for each class."
            )
        distinct = sorted(set(pair))
        raise ValueError(
            f"{func_name}: distinct signal classes are never pooled; signal_class={signal_class!r} "
            f"mixes {distinct[0]!r} and {distinct[1]!r}. Call once for each class."
        )
