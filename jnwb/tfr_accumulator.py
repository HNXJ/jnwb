"""Poolable sufficient-statistics accumulator for complex TFR data.

Accumulates ``n``, ``mean``, ``M2`` (Chan/Golub/LeVeque parallel Welford merge -- numerically
stable, no catastrophic cancellation on TFR power's large-mean/small-variance profile) alongside
the two complex accumulators ``sum_z`` (evoked power) and ``sum_unit_z`` (ITC), decided up front
because phase cannot be recovered from power after the fact. When each trial is added with its
own baseline, ``sum_ratio`` sums the per-trial power ratios for the same reason: a mean of
ratios cannot be recovered from the trial means.

The property the whole design rests on: ``merge(A, B) == summarize(A ∪ B)`` to floating-point
tolerance. Tested in tests/test_tfr_accumulator.py.

In memory the accumulators are float64 and complex128. ``write`` halves that on the way to
disk -- ``mean``, ``M2`` and ``sum_ratio`` to float32, ``sum_z`` and ``sum_unit_z`` to complex64, ``n`` to
int32 -- so a summary that has been through HDF5 carries single-precision sufficient
statistics, and merges of reloaded groups hold to that tolerance rather than to float64's.
Assigning a read-back array to an accumulator casts it to float64/complex128, and ``n`` to
int64, so trials added after a reload accumulate at full precision and a merge of reloaded
groups does not overflow the int32 product of their counts.
The downcast is deliberate: these arrays are (channels, freqs, times) and the storage is
the binding cost. Nothing here promised otherwise, but nothing said it either.
"""

from __future__ import annotations

import warnings
import weakref
from typing import Any, Dict, Optional

import numpy as np

from ._precision import (
    WELFORD_32_BIT_TOLERANCE_BREACH,
    PrecisionNotSupportedError,
)


class _TrialAveragedPower(np.ndarray):
    """Power that has already been averaged over trials.

    ``TFRAccumulator.power()`` and ``TFRAccumulator.mean`` return the mean as this view so that
    ``aggregate_to_db`` can refuse ``how="mean_of_ratios"`` on it: a ratio of trial means is
    ratio-of-means, whatever the call names. Values are unchanged. The mark survives ufuncs,
    methods, numpy functions (``np.stack``, ``np.copy``, ...) and ``tolist()``. A plain array
    that shares memory with the registered buffer (``np.asarray``, a view through a
    ``memoryview`` or ``as_strided``) is still recognised by :func:`_is_trial_averaged`. A copy numpy makes without dispatch (``np.array``, a cast in
    ``np.asarray``, assignment into another array) and a read back from :meth:`write` carry
    no mark.
    """

    def __array_function__(self, func, types, args, kwargs):
        result = super().__array_function__(func, types, args, kwargs)
        if type(result) is np.ndarray and result.dtype.kind in "fc":
            return result.view(_TrialAveragedPower)
        return result

    def tolist(self):
        listed = super().tolist()
        return _TrialAveragedList(listed) if isinstance(listed, list) else listed


class _TrialAveragedList(list):
    """``tolist()`` of trial-averaged power, marked for the same refusal."""


# Buffers that hold an accumulator's trial mean, by id. Any array sharing memory with one is
# recognised, whatever its type and however it was reached.
_TRIAL_AVERAGED_BUFFERS: "weakref.WeakValueDictionary[int, np.ndarray]" = (
    weakref.WeakValueDictionary()
)


def _register_trial_averaged(buffer: np.ndarray) -> np.ndarray:
    if buffer.base is not None:
        raise ValueError("only a buffer that owns its memory can be registered")
    _TRIAL_AVERAGED_BUFFERS[id(buffer)] = buffer
    return buffer


def _is_trial_averaged(obj) -> bool:
    """True for accumulator trial-mean power in any form that can carry a mark."""
    if isinstance(obj, (_TrialAveragedPower, _TrialAveragedList)):
        return True
    if isinstance(obj, (list, tuple)):
        # Every level of nesting, and buffer-protocol items: `[[P[0]], [P[1]]]` and a list
        # of memoryviews were read one level deep and passed.
        return any(
            isinstance(item, (np.ndarray, list, tuple, memoryview)) and _is_trial_averaged(item)
            for item in obj
        )
    if not isinstance(obj, np.ndarray):
        obj = np.asarray(obj)  # a buffer-protocol object (memoryview, ...) becomes a view
    # Memory overlap, not the `.base` chain: a view reached through a memoryview or
    # `as_strided` has a base that is not an ndarray. `may_share_memory` compares byte bounds,
    # O(ndim) per buffer, so the check is O(number of live registered buffers). Each registered
    # buffer owns one contiguous allocation, so bounds overlap means shared memory.
    return any(np.may_share_memory(obj, buffer) for buffer in list(_TRIAL_AVERAGED_BUFFERS.values()))


def _baseline_ndim_problem(baseline_ndim: int, data_ndim: int, data_name: str) -> Optional[str]:
    """What is wrong with a baseline numpy would align with the data's trailing axes, or None.

    A per-frequency baseline of shape ``(n_freqs,)`` against ``(n_freqs, n_times)`` data lands
    on the time axis, silently whenever the two counts are equal.
    """
    if baseline_ndim in (0, data_ndim):
        return None
    return (
        f"baseline has {baseline_ndim} dimension(s) and {data_name} has {data_ndim}; numpy "
        "would align the baseline with the trailing axes, so a per-frequency baseline "
        "would divide along time. Pass a scalar or give the baseline the same number of "
        "dimensions, e.g. baseline[:, None] for a per-frequency baseline against "
        "(n_freqs, n_times)."
    )


def _refuse_baseline_ndim(baseline_ndim: int, data_ndim: int, data_name: str) -> None:
    """Raise ``ValueError`` for a baseline :func:`_baseline_ndim_problem` objects to."""
    problem = _baseline_ndim_problem(baseline_ndim, data_ndim, data_name)
    if problem is not None:
        raise ValueError(problem)


_INT64_MAX = int(np.iinfo(np.int64).max)


def _as_counts(value, name: str) -> np.ndarray:
    """``value`` as int64 counts, refusing anything a cast would change.

    A bare ``astype(int64)`` truncates 2.7 to 2, reads True as 1, wraps
    ``np.uint64(2**64 - 1)`` to -1 and accepts a negative count.
    """
    def refuse(why: str):
        return ValueError(f"{name} must hold non-negative integral counts within int64; {why}.")

    raw = np.asarray(value)  # an int beyond int64 becomes an object array, handled below
    kind = raw.dtype.kind
    if kind == "O":
        flat = raw.ravel().tolist()
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in flat):
            raise refuse(f"got {raw.dtype} values that are not all integers")
        if any(v < 0 or v > _INT64_MAX for v in flat):
            raise refuse("got a negative value or one beyond int64")
        return np.array(flat, dtype=np.int64).reshape(raw.shape)
    if kind == "b":
        raise refuse("got booleans")
    if kind not in ("f", "i", "u"):
        raise refuse(f"got {raw.dtype}")
    if kind == "f" and not (np.all(np.isfinite(raw)) and np.all(raw == np.round(raw))):
        raise refuse(f"got {raw.dtype} values that are not whole numbers")
    # Floats compare below 2**63, the first float past int64; integers compare exactly.
    top = np.max(raw) if raw.size else 0
    if (float(top) >= 2.0**63) if kind == "f" else (int(top) > _INT64_MAX):
        raise refuse("got a value beyond int64")
    if raw.size and np.min(raw) < 0:
        raise refuse("got a negative value")
    return raw.astype(np.int64)
def _refuse_infinite_baseline(infinite_reaching: np.ndarray) -> None:
    """Refuse an infinite baseline at a cell that reaches a ratio.

    ``power / inf`` is 0 and its decibels are ``-inf``: a number, where ``relative_power``
    raises on the same input.
    """
    if np.any(infinite_reaching):
        raise ValueError(
            "baseline is infinite at a cell that reaches a ratio, which would give a ratio of "
            "0 and -inf dB; relative_power refuses the same input. Exclude those cells."
        )


def _refuse_ratio_overflow(overflowed: np.ndarray) -> None:
    """Refuse a ratio that overflowed to inf from finite power and a positive baseline.

    A baseline small enough relative to the power divides it past the float64 range, or the
    mean of such ratios passes it, so the ratio is inf with only a RuntimeWarning.
    """
    if np.any(overflowed):
        raise ValueError(
            "the power / baseline ratio overflows to inf from finite power: the baseline is "
            "small enough that the ratio, or its mean, passes the float64 range. Exclude those "
            "cells or rescale power and baseline together."
        )


def _refuse_sum_overflow(overflowed: np.ndarray, name: str) -> None:
    """Refuse a sum of finite ``name`` values that overflowed to inf in a ratio of means.

    An infinite summed baseline gives a ratio of 0 and -inf dB; an infinite summed power gives
    +inf dB. Neither is a property of the data.
    """
    if np.any(overflowed):
        raise ValueError(
            f"the summed {name} overflows to inf from finite values, so the ratio of means "
            "cannot be formed in float64. Rescale power and baseline together."
        )


class TFRAccumulator:
    """Poolable sufficient statistics for complex TFR. Accumulate in float64/complex128.

    Registered ``double_only`` in :data:`jnwb._precision.PRECISION_POLICY`. A 32-bit
    request is refused rather than honoured: see :meth:`__init__`.
    """

    def __init__(self, shape: tuple, *, dtype=None):
        """Allocate the accumulators.

        Args:
            shape: ``(n_channels, n_freqs, n_times)``.
            dtype: the precision requested for accumulation. ``None`` (default) accumulates
                in float64/complex128, unchanged from before this parameter existed. A
                double request -- ``np.float64`` or ``np.complex128`` -- is accepted and is
                the same thing said explicitly. A single-precision request is **refused**.

        Raises:
            PrecisionNotSupportedError: if a 32-bit precision is requested. Welford's
                update subtracts two nearly equal numbers, and at 32 bits the surviving
                variance misses the ``rtol=1e-8`` that ``tests/test_tfr_accumulator.py``
                holds :meth:`var` to. Refusing is deliberate: returning float64 from a
                float32 request would silently substitute one precision for another, and
                offering a 32-bit path would ship a documented
                tolerance the code cannot meet.
        """
        if dtype is not None:
            requested = np.dtype(dtype)
            if requested not in (np.dtype(np.float64), np.dtype(np.complex128)):
                low, high = WELFORD_32_BIT_TOLERANCE_BREACH
                raise PrecisionNotSupportedError(
                    f"TFRAccumulator cannot accumulate in {requested.name}: it is "
                    "64-bit only. A 32-bit Welford update loses the variance to "
                    "cancellation -- measured against the 64-bit reference, the relative "
                    f"error exceeds the documented rtol=1e-8 of var() by {low}x to "
                    f"{high}x across mean-to-standard-deviation ratios of 1 to 10000, so "
                    "the breach does not depend on an unfavourable regime. Pass "
                    "dtype=np.float64, or None, and downcast after summarising; write() "
                    "already stores float32/complex64 on the way to disk."
                )
        # shape = (n_channels, n_freqs, n_times)
        self._shape = tuple(shape)
        self._n: Optional[np.ndarray] = None
        self._n_uniform: Optional[int] = 0
        self._mean = _register_trial_averaged(np.zeros(shape, np.float64))  # of |z|^2
        self.M2 = np.zeros(shape, np.float64)
        self.sum_z = np.zeros(shape, np.complex128)
        self.sum_unit_z = np.zeros(shape, np.complex128)
        # Sum of per-trial power / baseline ratios, allocated by the first add_trial that
        # passes a baseline. None means no trial carried one.
        self.sum_ratio: Optional[np.ndarray] = None

    @property
    def shape(self) -> tuple:
        return self._shape if self._n is None else self._n.shape

    def _materialize_n(self, prefix_increment_slices: int = 0) -> np.ndarray:
        """Allocate per-cell count array on demand if counts are still uniform."""
        if self._n is None:
            self._n = np.full(self._shape, self._n_uniform, np.int64)
            if prefix_increment_slices > 0:
                self._n[:prefix_increment_slices] += 1
            self._n_uniform = None
        return self._n

    @property
    def mean(self) -> np.ndarray:
        """Trial-mean power, the same values as :meth:`power`.

        Returns a copy, NaN where no trial was valid, so ``acc.mean[...] = x`` does not write
        through; assign the whole array instead. The setter stores what it is given, so a
        reload may set ``mean`` before or after ``n``; :meth:`add_trial` and :meth:`merge` start
        a cell with no valid trial from zero, so ``acc.mean = acc.mean`` leaves it fillable.
        """
        return self.power()

    @mean.setter
    def mean(self, value) -> None:
        self._mean = _register_trial_averaged(np.array(value, dtype=np.float64))

    # The other accumulators cast on assignment as `mean` does, so a summary read back from
    # `write`'s int32/float32/complex64 datasets keeps accumulating in int64/float64/complex128.
    # An int32 `n` would overflow `self.n * other.n` in `merge` from n = 46341.
    def _stored(name: str, dtype, optional: bool = False, integral: bool = False):
        attr = "_" + name

        def fget(self):
            if integral and self._n is None:
                return self._materialize_n()
            return getattr(self, attr)

        def fset(self, value):
            if optional and value is None:
                setattr(self, attr, None)
                return
            if integral:
                self._n = _as_counts(value, name)
                self._n_uniform = None
                self._shape = self._n.shape
                return
            setattr(self, attr, np.asarray(value, dtype=dtype))

        return property(fget, fset)

    n = _stored("n", np.int64, integral=True)
    M2 = _stored("M2", np.float64)
    sum_z = _stored("sum_z", np.complex128)
    sum_unit_z = _stored("sum_unit_z", np.complex128)
    sum_ratio = _stored("sum_ratio", np.float64, optional=True)
    del _stored

    def add_trial(
        self,
        z: np.ndarray,
        valid: Optional[np.ndarray] = None,
        *,
        baseline: Optional[np.ndarray] = None,
    ) -> None:
        """Add ONE trial.

        Args:
            z: complex ``(n_ch, n_freq, n_time)`` coefficients of this trial. Integer or
                boolean input is cast to complex128.
            valid: bool mask, same shape. ``None`` marks every finite coefficient valid.
            baseline: this trial's own baseline power, ratio-scale and non-negative, a
                scalar or an array with the accumulator's number of dimensions that
                broadcasts to its shape -- for example ``(n_ch, n_freq, 1)``
                from the trial's baseline window, or a full ``abs(z_baseline) ** 2``. When
                given, the trial's ``abs(z) ** 2 / baseline`` is added to :attr:`sum_ratio`
                at the cells ``valid`` marks, so :meth:`mean_of_ratios` can form the
                per-trial ratio mean without holding the trials. Either every trial carries
                a baseline or none does. A NaN baseline at a valid cell propagates NaN into
                that cell's mean, as ``aggregate_to_db`` does with ``nan_policy="propagate"``.
                A zero or infinite baseline at a cell ``valid`` excludes is ignored, as
                ``aggregate_to_db(nan_policy="omit")`` ignores one where power is NaN, so
                ``to_db(acc.mean_of_ratios())`` equals that call over the stacked trials with
                the invalid cells' power set to NaN.

        Raises:
            ValueError: if ``baseline`` is complex (pass power, not coefficients), negative,
                zero or infinite at a cell ``valid`` marks, so small at such a cell that
                finite power divided by it overflows to inf (a baseline small enough that the
                ratio overflows), neither a
                scalar nor of the accumulator's
                number of dimensions, not
                broadcastable, or if this trial and earlier ones disagree on carrying a
                baseline.
        """
        z = np.asarray(z)
        if z.shape != self.shape:
            raise ValueError(f"z shape {z.shape} must match accumulator shape {self.shape}")
        if z.dtype.kind not in "fc":
            # Cast before any state changes: an integer z raised in the ITC update, after the
            # running mean had already taken the trial.
            z = z.astype(np.complex128)
        if baseline is not None:
            b = np.asarray(baseline)
            if np.iscomplexobj(b):
                raise ValueError(
                    "baseline is complex; pass baseline power (abs(z_baseline) ** 2), not "
                    "coefficients"
                )
            _refuse_baseline_ndim(b.ndim, len(self.shape), "the accumulator")
            b = np.broadcast_to(b.astype(np.float64, copy=False), self.shape)
            if np.any(b < 0):
                raise ValueError(
                    "baseline contains negative values, so it is not ratio-scale power; "
                    "decibels are never accumulated"
                )
            has_prior = (
                (self._n_uniform > 0)
                if self._n_uniform is not None
                else bool(np.any(self._n > 0))
            )
            if self.sum_ratio is None and has_prior:
                raise ValueError(
                    "earlier trials were added without a baseline, so a per-trial ratio "
                    "mean over all trials cannot be formed; pass baseline= to every trial"
                )
        elif self.sum_ratio is not None:
            raise ValueError(
                "earlier trials carried a baseline; pass baseline= to every trial so the "
                "per-trial ratio mean covers the same trials as power()"
            )

        if z.ndim >= 2 and z.size >= 65536:
            self._add_trial_chunked(z, valid, b if baseline is not None else None)
            return

        if valid is None:
            valid = np.isfinite(z.real) & np.isfinite(z.imag)
        mag = np.abs(z)
        p = mag * mag
        ratio = None
        if baseline is not None:
            if np.any(valid & (b == 0)):
                raise ValueError(
                    "baseline is zero at a valid cell, so the ratio is infinite there; "
                    "relative_power and aggregate_to_db refuse the same input. Mark those "
                    "cells invalid with valid= instead."
                )
            _refuse_infinite_baseline(valid & np.isinf(b))
            with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
                elementwise = p / b
            _refuse_ratio_overflow(valid & np.isinf(elementwise) & np.isfinite(p))
            ratio = np.where(valid, elementwise, 0.0)

        self._update_slice(
            slice(None),
            z,
            valid,
            p,
            mag,
            ratio,
        )

    def _update_flat_uniform(
        self,
        sel: slice,
        z128: np.ndarray,
        p: np.ndarray,
        mean_1d: np.ndarray,
        m2_1d: np.ndarray,
        sum_z_1d: np.ndarray,
        sum_unit_1d: np.ndarray,
        n_prev: int,
        inv_n: float,
        delta: np.ndarray,
        diff: np.ndarray,
        mag_in_diff: bool,
    ) -> None:
        """Apply fast scalar-count Welford + ITC update to an all-valid 1D chunk."""
        if n_prev == 0:
            mean_1d[sel].fill(0.0)
        sum_z_1d[sel] += z128

        if not mag_in_diff:
            np.sqrt(p, out=diff)
        if float(diff.min()) > 0.0:
            np.divide(z128.real, diff, out=z128.real)
            np.divide(z128.imag, diff, out=z128.imag)
        else:
            mask = diff > 0.0
            np.divide(z128.real, diff, out=z128.real, where=mask)
            np.divide(z128.imag, diff, out=z128.imag, where=mask)
            z128[~mask] = 0.0
        sum_unit_1d[sel] += z128

        np.subtract(p, mean_1d[sel], out=delta)
        np.multiply(delta, inv_n, out=diff)
        mean_1d[sel] += diff
        np.subtract(p, mean_1d[sel], out=diff)
        diff *= delta
        m2_1d[sel] += diff

    def _update_flat_masked(
        self,
        z_1d: np.ndarray,
        valid_1d: np.ndarray | None,
        start_pos: int,
        chunk: int,
    ) -> None:
        """Finish remaining 1D chunks after uniform-count fallback."""
        total = z_1d.size
        n_1d = self.n.reshape(-1)
        mean_1d = self._mean.reshape(-1)
        m2_1d = self.M2.reshape(-1)
        sum_z_1d = self.sum_z.reshape(-1)
        sum_unit_1d = self.sum_unit_z.reshape(-1)
        buf_len = min(chunk, total - start_pos)
        z128_buf = np.empty(buf_len, dtype=np.complex128)
        mag_buf = np.empty(buf_len, dtype=np.float64)
        p_buf = np.empty(buf_len, dtype=np.float64)
        unit_buf = np.empty(buf_len, dtype=self.sum_unit_z.dtype)

        for pos in range(start_pos, total, chunk):
            k = min(chunk, total - pos)
            sel = slice(pos, pos + k)
            z_raw = z_1d[sel]
            z_c = z128_buf[:k]
            np.copyto(z_c, z_raw)
            v_c = (np.isfinite(z_c.real) & np.isfinite(z_c.imag)) if valid_1d is None else valid_1d[sel]
            mag = mag_buf[:k]
            p = p_buf[:k]
            np.abs(z_c, out=mag)
            np.multiply(mag, mag, out=p)

            n_c = n_1d[sel]
            mean_c = mean_1d[sel]
            mean_c[n_c == 0] = 0.0
            n_new = n_c + v_c
            with np.errstate(invalid="ignore", divide="ignore"):
                delta = np.where(v_c, p - mean_c, 0.0)
                inc = np.divide(delta, n_new, out=np.zeros_like(delta), where=n_new > 0)
                mean_c += inc
                m2_1d[sel] += np.where(v_c, delta * (p - mean_c), 0.0)
            n_c[...] = n_new
            sum_z_1d[sel] += np.where(v_c, z_c, 0)
            u = unit_buf[:k]
            u.fill(0)
            mask = v_c & (mag > 0)
            with np.errstate(invalid="ignore", divide="ignore"):
                np.divide(z_c.real, mag, out=u.real, where=mask)
                np.divide(z_c.imag, mag, out=u.imag, where=mask)
            sum_unit_1d[sel] += u

    def _add_trial_flat_uniform(self, z: np.ndarray, valid: np.ndarray | None) -> None:
        """Process C-contiguous uniform-count trial in L2/L3-friendly 1D chunks."""
        z_1d = z.reshape(-1)
        mean_1d = self._mean.reshape(-1)
        m2_1d = self.M2.reshape(-1)
        sum_z_1d = self.sum_z.reshape(-1)
        sum_unit_1d = self.sum_unit_z.reshape(-1)
        valid_1d = None if valid is None else valid.reshape(-1)

        total = z_1d.size
        chunk = 32768
        buf_len = min(chunk, total)
        z128_buf = np.empty(buf_len, dtype=np.complex128)
        p_buf = np.empty(buf_len, dtype=np.float64)
        delta_buf = np.empty(buf_len, dtype=np.float64)
        diff_buf = np.empty(buf_len, dtype=np.float64)
        n_prev = self._n_uniform
        inv_n = 1.0 / (n_prev + 1)
        is_c64 = z.dtype == np.complex64
        fallback_pos: int | None = None

        for pos in range(0, total, chunk):
            k = min(chunk, total - pos)
            sel = slice(pos, pos + k)
            z_c = z_1d[sel]
            if valid_1d is not None and not bool(np.all(valid_1d[sel])):
                fallback_pos = pos
                break
            z128 = z128_buf[:k]
            p = p_buf[:k]
            delta = delta_buf[:k]
            diff = diff_buf[:k]
            np.copyto(z128, z_c)
            if is_c64:
                np.multiply(z128.real, z128.real, out=p)
                np.multiply(z128.imag, z128.imag, out=diff)
                p += diff
                all_fin = bool(np.isfinite(float(p.max())))
                mag_in_diff = False
            else:
                np.abs(z128, out=diff)
                all_fin = bool(np.isfinite(float(diff.max())))
                np.multiply(diff, diff, out=p)
                mag_in_diff = True
            if valid_1d is None and not all_fin:
                fallback_pos = pos
                break
            self._update_flat_uniform(
                sel, z128, p, mean_1d, m2_1d, sum_z_1d, sum_unit_1d,
                n_prev, inv_n, delta, diff, mag_in_diff,
            )

        if fallback_pos is None:
            self._n_uniform = n_prev + 1
            return

        self._n = np.full(self._shape, n_prev, np.int64)
        if fallback_pos > 0:
            self._n.reshape(-1)[:fallback_pos] += 1
        self._n_uniform = None
        self._update_flat_masked(z_1d, valid_1d, fallback_pos, chunk)

    def _add_trial_chunked(
        self,
        z: np.ndarray,
        valid: np.ndarray | None,
        b: np.ndarray | None,
    ) -> None:
        """Process ``add_trial`` in bounded-memory chunks."""
        if (
            b is None
            and self._n_uniform is not None
            and z.flags.c_contiguous
            and self._mean.flags.c_contiguous
            and self.M2.flags.c_contiguous
            and self.sum_z.flags.c_contiguous
            and self.sum_unit_z.flags.c_contiguous
            and (valid is None or valid.flags.c_contiguous)
        ):
            self._add_trial_flat_uniform(z, valid)
            return

        n_slices = z.shape[0]
        slice_shape = z.shape[1:]
        mag_buf = np.empty(slice_shape, dtype=np.float64)
        p_buf = np.empty(slice_shape, dtype=np.float64)
        delta_buf = np.empty(slice_shape, dtype=np.float64)
        diff_buf = np.empty(slice_shape, dtype=np.float64)
        unit_buf = np.empty(slice_shape, dtype=self.sum_z.dtype)

        # Validate baseline ratios across all slices before mutating accumulator state.
        if b is not None:
            for i in range(n_slices):
                z_i = z[i]
                v_i = (np.isfinite(z_i.real) & np.isfinite(z_i.imag)) if valid is None else valid[i]
                np.abs(z_i, out=mag_buf)
                np.multiply(mag_buf, mag_buf, out=p_buf)
                b_i = b[i]
                if np.any(v_i & (b_i == 0)):
                    raise ValueError(
                        "baseline is zero at a valid cell, so the ratio is infinite there; "
                        "relative_power and aggregate_to_db refuse the same input. Mark those "
                        "cells invalid with valid= instead."
                    )
                _refuse_infinite_baseline(v_i & np.isinf(b_i))
                with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
                    np.divide(p_buf, b_i, out=delta_buf)
                _refuse_ratio_overflow(v_i & np.isinf(delta_buf) & np.isfinite(p_buf))

        ratio_buf = np.empty(slice_shape, dtype=np.float64) if b is not None else None
        for i in range(n_slices):
            z_i = z[i]
            v_i = (np.isfinite(z_i.real) & np.isfinite(z_i.imag)) if valid is None else valid[i]
            np.abs(z_i, out=mag_buf)
            np.multiply(mag_buf, mag_buf, out=p_buf)
            if b is not None:
                with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
                    np.divide(p_buf, b[i], out=ratio_buf)
                ratio_buf[~v_i] = 0.0
                r_i = ratio_buf
            else:
                r_i = None
            self._update_slice(
                i,
                z_i,
                v_i,
                p_buf,
                mag_buf,
                r_i,
                delta_buf=delta_buf,
                diff_buf=diff_buf,
                unit_buf=unit_buf,
            )

    def _update_slice(
        self,
        idx: int | slice,
        z_i: np.ndarray,
        v_i: np.ndarray,
        p_i: np.ndarray,
        mag_i: np.ndarray,
        r_i: np.ndarray | None,
        *,
        delta_buf: np.ndarray | None = None,
        diff_buf: np.ndarray | None = None,
        unit_buf: np.ndarray | None = None,
    ) -> None:
        """Apply masked Welford, ITC, and optional ratio updates to one slice."""
        n_slice = self.n[idx]
        mean_slice = self._mean[idx]
        m2_slice = self.M2[idx]
        sum_z_slice = self.sum_z[idx]
        sum_unit_slice = self.sum_unit_z[idx]

        mean_slice[n_slice == 0] = 0.0
        if bool(np.all(v_i)):
            n_slice += 1
            if delta_buf is not None and diff_buf is not None:
                np.subtract(p_i, mean_slice, out=delta_buf)
                np.divide(delta_buf, n_slice, out=diff_buf)
                mean_slice += diff_buf
                np.subtract(p_i, mean_slice, out=diff_buf)
                diff_buf *= delta_buf
                m2_slice += diff_buf
            else:
                delta = p_i - mean_slice
                mean_slice += delta / n_slice
                m2_slice += delta * (p_i - mean_slice)
            sum_z_slice += z_i
            if bool(np.all(mag_i > 0)):
                if unit_buf is not None:
                    np.divide(z_i.real, mag_i, out=unit_buf.real)
                    np.divide(z_i.imag, mag_i, out=unit_buf.imag)
                    sum_unit_slice += unit_buf
                else:
                    sum_unit_slice += (z_i.real / mag_i) + 1j * (z_i.imag / mag_i)
            else:
                u = np.zeros_like(z_i, dtype=self.sum_unit_z.dtype) if unit_buf is None else unit_buf
                u.fill(0)
                mask = mag_i > 0
                np.divide(z_i.real, mag_i, out=u.real, where=mask)
                np.divide(z_i.imag, mag_i, out=u.imag, where=mask)
                sum_unit_slice += u
        else:
            n_new = n_slice + v_i
            with np.errstate(invalid="ignore", divide="ignore"):
                delta = np.where(v_i, p_i - mean_slice, 0.0)
                inc = np.divide(delta, n_new, out=np.zeros_like(delta), where=n_new > 0)
                mean_slice += inc
                m2_slice += np.where(v_i, delta * (p_i - mean_slice), 0.0)
            n_slice[...] = n_new
            sum_z_slice += np.where(v_i, z_i, 0)
            u = np.zeros_like(z_i, dtype=self.sum_unit_z.dtype) if unit_buf is None else unit_buf
            u.fill(0)
            mask = v_i & (mag_i > 0)
            with np.errstate(invalid="ignore", divide="ignore"):
                np.divide(z_i.real, mag_i, out=u.real, where=mask)
                np.divide(z_i.imag, mag_i, out=u.imag, where=mask)
            sum_unit_slice += u

        if r_i is not None:
            if self.sum_ratio is None:
                self.sum_ratio = np.zeros(self.shape, np.float64)
            self.sum_ratio[idx] += r_i

    def merge(self, other: "TFRAccumulator") -> "TFRAccumulator":
        """Exact pooling. merge(A, B) == summarize(A union B).

        Raises:
            ValueError: if the two accumulators have different shapes, or one carries per-trial
                ratios and the other holds trials added without a baseline.
        """
        if self.shape != other.shape:
            raise ValueError(
                f"refusing to merge: accumulator shapes differ, {self.shape} vs {other.shape}"
            )
        n = self.n + other.n
        mine = np.where(self.n > 0, self._mean, 0.0)
        delta = np.where(other.n > 0, other._mean, 0.0) - mine
        w = np.divide(other.n, n, out=np.zeros_like(delta), where=n > 0)
        mean = mine + delta * w
        M2 = self.M2 + other.M2 + delta**2 * np.divide(
            self.n * other.n, n, out=np.zeros_like(delta), where=n > 0
        )
        out = TFRAccumulator(self.shape)
        out.n, out.M2 = n, M2
        out._mean = _register_trial_averaged(mean)
        out.sum_z = self.sum_z + other.sum_z
        out.sum_unit_z = self.sum_unit_z + other.sum_unit_z
        if self.sum_ratio is not None or other.sum_ratio is not None:
            for acc in (self, other):
                if acc.sum_ratio is None and np.any(acc.n > 0):
                    raise ValueError(
                        "refusing to merge: one accumulator carries per-trial ratios and the "
                        "other holds trials added without a baseline"
                    )
            none = np.zeros(self.shape, np.float64)
            out.sum_ratio = (
                (none if self.sum_ratio is None else self.sum_ratio)
                + (none if other.sum_ratio is None else other.sum_ratio)
            )
        return out

    # ---- derived quantities ----
    # A cell no valid trial reached has no estimate, so power, evoked power and ITC are NaN
    # there, as var() and sem() already were. Zero read as measured silence and entered
    # every downstream mean.
    def power(self) -> np.ndarray:
        """Trial-mean power; NaN where no trial was valid."""
        if self._n_uniform is not None:
            arr = (
                self._mean.copy()
                if self._n_uniform > 0
                else np.full(self._shape, np.nan, dtype=np.float64)
            )
            out = _register_trial_averaged(arr)
            return out.view(_TrialAveragedPower)
        out = _register_trial_averaged(np.where(self.n > 0, self._mean, np.nan))
        return out.view(_TrialAveragedPower)

    def mean_of_ratios(self) -> np.ndarray:
        """Mean over trials of each trial's ``abs(z) ** 2 / baseline``; NaN where no trial was valid.

        This is the ``how="mean_of_ratios"`` estimand of ``aggregate_to_db``, formed per trial
        as the trials stream in, so its decibels are ``to_db(acc.mean_of_ratios())``: the
        logarithm is taken once, after the mean. :meth:`power` cannot give this estimand,
        because a ratio of trial means is a ratio of means.

        Raises:
            ValueError: if no trial was added with ``baseline=``.
        """
        if self.sum_ratio is None:
            raise ValueError(
                "no trial carried a baseline; pass add_trial(z, valid, baseline=...) for "
                "every trial to form the per-trial ratio mean"
            )
        return np.divide(
            self.sum_ratio, self.n, out=np.full_like(self.sum_ratio, np.nan), where=self.n > 0
        )

    def var(self) -> np.ndarray:
        return np.divide(self.M2, self.n - 1, out=np.full_like(self.M2, np.nan), where=self.n > 1)

    def sem(self) -> np.ndarray:
        return np.sqrt(
            np.divide(self.var(), self.n, out=np.full_like(self.M2, np.nan), where=self.n > 0)
        )

    def evoked(self) -> np.ndarray:
        """Power of the trial-mean ``z``; NaN where no trial was valid."""
        return (
            np.abs(np.divide(self.sum_z, self.n, out=np.full_like(self.sum_z, np.nan), where=self.n > 0))
            ** 2
        )

    def itc(self) -> np.ndarray:
        """Inter-trial phase coherence; NaN where no trial was valid."""
        return np.abs(
            np.divide(
                self.sum_unit_z, self.n, out=np.full_like(self.sum_unit_z, np.nan), where=self.n > 0
            )
        )

    def write(self, h5group, meta: Dict, *, m2_dtype: Any = "auto") -> None:
        """Persist accumulator arrays and metadata to an HDF5 group.

        ``m2_dtype`` controls ``M2`` storage precision: ``"auto"`` (default) stores
        ``float32`` unless positive finite entries fall outside ``float32`` normal range
        (e.g. Volt-scale signals where ``M2`` scales as ``V^4``), in which case ``float64``
        is selected automatically; ``"float32"`` casts with an underflow/overflow warning;
        ``"float64"`` always stores ``float64``.

        Raises:
            ValueError: If ``m2_dtype`` is invalid.
        """
        shape = self._shape
        if not shape:
            ch = None
        elif any(d == 0 for d in shape):
            ch = True
        else:
            ch = tuple(
                min(256, d) if i == len(shape) - 1
                else (min(4, d) if i == 0 and len(shape) >= 3 else d)
                for i, d in enumerate(shape)
            )
        f32_info = np.finfo(np.float32)

        def _any_out_of_f32_range(arr: np.ndarray) -> bool:
            flat = arr.reshape(-1)
            step = 1 << 20
            for start in range(0, flat.size, step):
                chunk = flat[start:start + step]
                mask = np.isfinite(chunk) & (chunk > 0.0)
                if np.any(mask):
                    vals = chunk[mask]
                    if float(vals.min()) < f32_info.tiny or float(vals.max()) > f32_info.max:
                        return True
            return False

        out_of_f32 = _any_out_of_f32_range(self.M2) or _any_out_of_f32_range(self._mean)
        if m2_dtype == "auto":
            dt_m2 = np.float64 if out_of_f32 else np.float32
        else:
            try:
                dt_m2 = np.dtype(m2_dtype).type
            except TypeError as exc:
                raise ValueError(f"TFRAccumulator.write: invalid m2_dtype={m2_dtype!r}") from exc
            if dt_m2 not in (np.float32, np.float64):
                raise ValueError(f"TFRAccumulator.write: m2_dtype must be 'auto', float32, or float64; got {m2_dtype!r}")
            if dt_m2 is np.float32 and out_of_f32:
                warnings.warn(
                    "TFRAccumulator.write: M2/mean values fall outside float32 normal range and "
                    "will underflow to 0 or overflow to inf; pass m2_dtype='auto' or 'float64'.",
                    RuntimeWarning,
                    stacklevel=2,
                )
        dt_mean = dt_m2

        filt = dict(compression="gzip", compression_opts=1, shuffle=True)
        if self._n_uniform is not None:
            if not shape:
                h5group.create_dataset("n", data=np.int32(self._n_uniform))
            elif any(d == 0 for d in shape):
                h5group.create_dataset("n", shape=shape, dtype=np.int32, chunks=ch, **filt)
            else:
                n_ds = h5group.create_dataset("n", shape=shape, dtype=np.int32, chunks=ch, **filt)
                row_elems = int(np.prod(shape[1:])) if len(shape) > 1 else 1
                step = max(1, (1 << 20) // max(1, row_elems))
                for start in range(0, shape[0], step):
                    n_ds[start:min(start + step, shape[0])] = np.int32(self._n_uniform)
        else:
            h5group.create_dataset("n", data=self.n.astype(np.int32), chunks=ch, **filt)
        h5group.create_dataset("mean", data=self._mean.astype(dt_mean), chunks=ch, **filt)
        h5group.create_dataset("M2", data=self.M2.astype(dt_m2), chunks=ch, **filt)
        h5group.create_dataset("sum_z", data=self.sum_z.astype(np.complex64), chunks=ch, **filt)
        h5group.create_dataset(
            "sum_unit_z", data=self.sum_unit_z.astype(np.complex64), chunks=ch, **filt
        )
        if self.sum_ratio is not None:
            h5group.create_dataset(
                "sum_ratio", data=self.sum_ratio.astype(np.float32), chunks=ch, **filt
            )
        for k, v in meta.items():
            h5group.attrs[k] = v
        h5group.attrs["m2_dtype"] = np.dtype(dt_m2).name

    @classmethod
    def from_h5(cls, h5group) -> tuple["TFRAccumulator", Dict[str, Any]]:
        """Restore a :class:`TFRAccumulator` and metadata dict written by :meth:`write`."""
        n_arr = np.asarray(h5group["n"][()], dtype=np.int64)
        acc = cls(shape=n_arr.shape)
        acc.n = n_arr
        acc._mean[...] = np.asarray(h5group["mean"][()], dtype=np.float64)
        acc.M2[...] = np.asarray(h5group["M2"][()], dtype=np.float64)
        acc.sum_z[...] = np.asarray(h5group["sum_z"][()], dtype=np.complex128)
        acc.sum_unit_z[...] = np.asarray(h5group["sum_unit_z"][()], dtype=np.complex128)
        if "sum_ratio" in h5group:
            acc.sum_ratio = np.asarray(h5group["sum_ratio"][()], dtype=np.float64)
        return acc, dict(h5group.attrs)


#: Provenance attributes that must match before two summary groups may be merged. Refusing to
#: merge on mismatch is a hard assertion per the spec, not a convention -- see the rule
#: that a registry/summary with no provenance is unpoolable.
REQUIRED_MATCH = (
    "freqs", "times", "baseline_window", "baseline_method",
    "tfr_method", "preproc_version", "unit", "log_scaled",
)


def assert_mergeable(attrs_a: Dict, attrs_b: Dict) -> None:
    """Verify two accumulator attribute dicts share matching provenance metadata.

    Raises:
        KeyError: If any key in ``REQUIRED_MATCH`` is missing from ``attrs_a`` or ``attrs_b``.
        ValueError: If any key in ``REQUIRED_MATCH`` differs between ``attrs_a`` and ``attrs_b``.
    """
    for k in REQUIRED_MATCH:
        if k not in attrs_a or k not in attrs_b:
            raise KeyError(f"missing required provenance attribute: {k}")
        if not np.array_equal(attrs_a[k], attrs_b[k]):
            raise ValueError(
                f"refusing to merge: {k} differs ({attrs_a[k]!r} vs {attrs_b[k]!r})"
            )
