"""
Anatomical addressing and geometric depth classes for NWB electrode tables.

Maps units/channels to areas and depth classes from electrode metadata, and standardizes
units DataFrame fields (unit_id, area, depth_class, quality flags). Probe labels are
split on comma or slash only, keeping a slash inside an atlas layer label; this module
carries no area vocabulary and does not normalize spelling or aliases.
"""

from dataclasses import dataclass
import decimal
import logging
import numbers
import operator
import warnings
from typing import Any, Collection, Dict, Optional
import pandas as pd
import numpy as np

from .laminar._vflip import _DEPTH_AXES, _SHALLOW_ENDS

log = logging.getLogger(__name__)

# The strings pandas' own readers parse as missing by default. The set is a private pandas name,
# so the copy below, taken from pandas 3.0.5, stands in if it moves.
_PANDAS_NA_FALLBACK = frozenset({
    "", "#N/A", "#N/A N/A", "#NA", "-1.#IND", "-1.#QNAN", "-NaN", "-nan", "1.#IND", "1.#QNAN",
    "<NA>", "N/A", "NA", "NULL", "NaN", "None", "n/a", "nan", "null",
})
try:
    from pandas._libs.parsers import STR_NA_VALUES as _PANDAS_NA_STRINGS
except ImportError:
    _PANDAS_NA_STRINGS = _PANDAS_NA_FALLBACK

# Compared after strip() and lower(); "nat" is how a missing datetime prints.
_MISSING_TEXT = frozenset(s.lower() for s in _PANDAS_NA_STRINGS) | {"nat"}

# The text quality labels `enrich_units_dataframe` reads as stable by default; a convention
# with no cited source, which the caller replaces through `stable_labels`.
_STABLE_QUALITY_LABELS = ("good", "sua", "single", "stable", "clean")

# The units-table columns `enrich_units_dataframe` reads by name on every path; `cluster_id`
# and `peak_channel_id` are read only on the paths that use them.
_ENRICH_READS = ("unit_id", "quality", "firing_rate", "waveform_duration", "snr")


def _stable_label_set(stable_labels, caller: str) -> frozenset:
    """``stable_labels`` as compared: stripped and lower-cased. A bare string is refused,
    because iterating it would accept each of its characters as a label."""
    if isinstance(stable_labels, (str, bytes)):
        raise TypeError(
            f"{caller}: stable_labels must be a collection of labels, not the string "
            f"{stable_labels!r}; pass ({stable_labels!r},) for one label."
        )
    labels = frozenset(str(label).strip().lower() for label in stable_labels)
    if not labels:
        raise ValueError(
            f"{caller}: stable_labels is empty, so no text label could be stable; pass at "
            "least one label."
        )
    return labels


def _finite_cutoff(value, name: str, caller: str):
    """A cut-off checked to be a finite real number and returned for comparison with its exact
    value: a 0-d numpy or JAX array or a numpy scalar as its Python number (``.item()``), any
    other real number (``int``, ``float``, ``Fraction``, ``Decimal``) as given, so that
    :func:`_passes_cutoff` compares as the caller's own number would. ``None``, a boolean, a
    complex number and anything else raise ``TypeError``; NaN or an infinity raises
    ``ValueError``, because every comparison with it passes or fails every unit alike. An array
    whose dtype numpy cannot read (a torch tensor) raises ``TypeError``, and a number too large
    for a float ``ValueError``, each naming the cut-off."""
    is_array = getattr(value, "ndim", None) == 0 and hasattr(value, "dtype")
    if is_array:
        # numpy and JAX carry a numpy dtype; a torch tensor's torch.float32 is not one.
        real = isinstance(value.dtype, np.dtype) and value.dtype.kind in "iuf"  # not bool
    else:
        real = (isinstance(value, (numbers.Real, decimal.Decimal))
                and not isinstance(value, bool))
    if not real:
        raise TypeError(
            f"{caller}: {name} must be a finite number, not {value!r}"
            + ("; pass a Python number, or a numpy or JAX scalar." if is_array else ".")
        )
    # Checked at the exact value: float() of an int or Fraction beyond the float range raises
    # OverflowError, and a NaN is the one value unequal to itself.
    if is_array:
        finite = bool(np.isfinite(value))
    else:
        # A Python float bound: an int compared with a numpy float is converted and overflows.
        finite = value == value and abs(value) <= float(np.finfo(np.float64).max)
    if not finite:
        raise ValueError(
            f"{caller}: {name} is {value!r}; a non-finite cut-off, or one too large for a "
            "float, passes or fails every unit alike. Pass a finite number."
        )
    return value.item() if is_array else value


def _passes_cutoff(values, cut_off, compare) -> np.ndarray:
    """``compare(value, cut_off)`` per value as a boolean array, False where a value is NaN.
    numpy compares a ``Fraction`` or ``Decimal`` cut-off element by element at its exact
    value, as pandas did before; converting it to ``float`` would move the boundary. NaN is
    left out because a ``Decimal`` refuses to order against it."""
    values = np.asarray(values, dtype=float)
    out = np.zeros(values.shape, dtype=bool)
    defined = ~np.isnan(values)
    out[defined] = compare(values[defined], cut_off)
    return out


def _refuse_repeated_columns(frame: pd.DataFrame, columns, caller: str) -> None:
    """A column read by name that occurs twice would be a DataFrame, not one value per unit;
    refuse it by name instead of failing inside pandas or numpy."""
    repeated = [col for col in dict.fromkeys(columns) if (frame.columns == col).sum() > 1]
    if repeated:
        raise ValueError(
            f"{caller}: column(s) {repeated} occur more than once in the units table; keep "
            "one column per metric."
        )


def _quality_is_stable(quality: pd.Series, stable_threshold: float,
                       labels: frozenset) -> pd.Series:
    """The one quality rule: nullable-boolean stability per unit.

    When any value is numeric the column is read as codes, stable when
    ``quality >= stable_threshold``; otherwise as text labels, stable when the stripped,
    lower-cased label is in ``labels``. A unit whose quality is missing, the text of a missing
    value, not a number in a numeric column, or infinite is ``<NA>``: unknown, not unstable.
    """
    # Numeric columns arrive as `str` on some sessions, so a missing value can be the text of
    # one (any string pandas reads as missing, or "NaT") rather than a real NaN.
    text = quality.astype(str).str.strip().str.lower()
    present = quality.notna() & ~text.isin(_MISSING_TEXT)
    q_num = pd.to_numeric(quality, errors='coerce')
    if q_num.notna().any():
        # An infinite quality is no quality code: undefined, as a NaN is.
        as_float = q_num.to_numpy(dtype=float, na_value=np.nan)
        usable = pd.Series(np.isfinite(as_float), index=q_num.index)
        stable = pd.Series(_passes_cutoff(as_float, stable_threshold, operator.ge),
                           index=q_num.index)
    else:
        usable, stable = present, text.isin(labels)
    return stable.astype('boolean').mask(~usable)


def parse_probe_areas(label: str) -> tuple:
    """Split a multi-area probe label into ordered area names.

    Splits on comma or slash, trims surrounding whitespace, drops empty fields, and
    otherwise returns each label exactly as the NWB file wrote it. This resolves only
    SEPARATION; which channels fall in which area is decided afterwards, by position
    along the probe.

    A slash followed by a field that does not start with a letter continues the label
    before it rather than starting a new area, because atlas layer labels use a slash
    inside one name: ``VISpm2/3`` is layer 2/3 of one area, not the two areas ``VISpm2``
    and ``3``. A slash followed by one lowercase letter also continues the label when the
    label before ends in a digit and a lowercase letter, the sublayer alternation of
    ``VISp6a/b``. A slash between two names that start with letters still separates areas.

    No vocabulary lives here, deliberately. Neither identity (is `DP` the same area as
    `V4`?) nor spelling (is `v3a` the same area as `V3a`?) is a question generic
    addressing can answer -- both depend on the recording convention of a particular
    corpus, and a library that answered them would silently impose one project's
    convention on every other. A project that knows its own convention normalizes before
    or after calling this; jnwb does not normalize on its behalf.

    Folding labels together here is also lossy in a way that is easy to miss: under a
    project convention treating DP as an alias of V4, a "DP/V4" probe resolved to
    ('V4', 'V4') -- both halves collapsing to one name, so a two-area probe stopped being
    distinguishable by area at all.

        >>> parse_probe_areas("V1, DP")
        ('V1', 'DP')
        >>> parse_probe_areas("DP/V4")
        ('DP', 'V4')
        >>> parse_probe_areas("V3A/V1")
        ('V3A', 'V1')
        >>> parse_probe_areas("v3d,V2")
        ('v3d', 'V2')
        >>> parse_probe_areas("VISpm2/3")
        ('VISpm2/3',)
        >>> parse_probe_areas("VISp2/3, VISp4")
        ('VISp2/3', 'VISp4')
        >>> parse_probe_areas("VISp6a/b")
        ('VISp6a/b',)

    Self-contained by design: jnwb must give identical scientific behaviour whether or not
    any project package is importable, so nothing here may depend on one being installed.
    """
    fields: list[str] = []
    for part in str(label).split(","):
        merged: list[str] = []
        for piece in (p.strip() for p in part.split("/")):
            if not piece:
                continue
            if merged and (not piece[0].isalpha() or _is_sublabel_letter(merged[-1], piece)):
                merged[-1] = f"{merged[-1]}/{piece}"
            else:
                merged.append(piece)
        fields.extend(merged)
    return tuple(fields)


def _is_sublabel_letter(before: str, piece: str) -> bool:
    """Is ``piece`` one lowercase letter alternating the final letter of ``before``, as ``b``
    does after ``6a``? Decided on the characters alone; no label is named."""
    return (len(piece) == 1 and piece.islower() and len(before) >= 2
            and before[-1].islower() and before[-2].isdigit())


def _resolve_electrode_row(peak_channel_id: float, electrodes_df: pd.DataFrame,
                           unread: Optional[list] = None):
    """Resolve an electrode row from electrodes_df by channel ID.

    A table with a ``hardware_channel`` column is matched on that column (see
    :func:`_resolve_hardware_row`): pypeline stores the peak channel as a hardware channel and
    orders the electrodes by probe position. Otherwise the ID is looked up in the first
    identifier column present, in the order 'channel_id', 'id', 'electrode_id', so a reset or
    non-default DataFrame index is never read as a channel ID. Only that column is searched: the
    columns can number channels differently, so an ID missing from it resolves to nothing rather
    than to a row of another numbering. The DataFrame index is used only when no identifier
    column exists. An ID that is not a number is recorded in ``unread``.

    Returns:
        (row_index, row_series) or (None, None) if not found.
    """
    if pd.isna(peak_channel_id) or electrodes_df is None or len(electrodes_df) == 0:
        return None, None

    val = _channel_key(peak_channel_id, unread)
    if val is None:
        return None, None

    if 'hardware_channel' in electrodes_df.columns:
        return _resolve_hardware_row(val, electrodes_df, unread)
    return _row_by_identifier(val, electrodes_df)


def _resolve_hardware_row(val: int, electrodes_df: pd.DataFrame, unread: Optional[list] = None):
    """The row whose ``hardware_channel`` is ``val``, or (None, None).

    A channel of -1 is no channel, so a probe wired at -1 matches nothing. A peak channel names
    no probe, so the whole table is searched. Matches on more than one probe leave the probe, and
    so the row, unknown: nothing is named and the reason is recorded in ``unread``.
    """
    channels = electrodes_df["hardware_channel"]
    matches = electrodes_df.index[(channels == val) & (channels != -1)]
    if len(matches) == 0:
        return None, None
    group_col = _probe_key_column(electrodes_df)
    if group_col is not None:
        probes = {_probe_label(v) for v in electrodes_df.loc[matches, group_col]}
        if len(probes) > 1:
            _note_unread(unread, f"peak_channel_id {val} is the hardware channel of electrodes on "
                                 f"{len(probes)} probes, so no row is named")
            return None, None
    idx = matches[0]
    return idx, electrodes_df.loc[idx]


def _row_by_identifier(val, electrodes_df: pd.DataFrame):
    """The row whose identifier column holds ``val``, or, without one, the row labelled ``val``;
    (None, None) when there is none."""
    id_col = _identifier_column(electrodes_df)
    if id_col is not None:
        matches = electrodes_df.index[electrodes_df[id_col] == val]
        if len(matches) > 0:
            idx = matches[0]
            return idx, electrodes_df.loc[idx]
        return None, None

    if val in electrodes_df.index:
        return val, electrodes_df.loc[val]

    return None, None


def _region_ids(region) -> tuple:
    """The electrode ids a unit's ``electrodes`` region names, as a tuple.

    ``to_dataframe`` gives each unit a DataFrame of its electrode rows, indexed by electrode id;
    a list or a bare id is read as ids too. A missing or empty region names none.
    """
    if region is None or (np.ndim(region) == 0 and pd.isna(region)):
        return ()
    if isinstance(region, pd.DataFrame):
        return tuple(region.index)
    if np.ndim(region) == 0:
        return (region,)
    return tuple(region)


def _region_electrode_row(region_ids: tuple, val: int, electrodes_df: pd.DataFrame):
    """The row a unit's region names for its channel ``val``, or (None, None).

    One electrode is the unit's row, whatever the channel. Several are matched on the channel:
    the electrode whose hardware channel (or, without that column, id) is ``val``. No match names
    nothing, and the id is no fallback when the table has a hardware channel column.
    """
    if len(region_ids) == 1:
        return _row_by_identifier(region_ids[0], electrodes_df)
    hardware = 'hardware_channel' in electrodes_df.columns
    for electrode_id in region_ids:
        idx, row = _row_by_identifier(electrode_id, electrodes_df)
        if row is None:
            continue
        channel = row['hardware_channel'] if hardware else electrode_id
        if channel == val and channel != -1:
            return idx, row
    return None, None


def _identifier_column(electrodes_df: pd.DataFrame) -> Optional[str]:
    """The channel identifier column :func:`_resolve_electrode_row` searches, or None."""
    for id_col in ('channel_id', 'id', 'electrode_id'):
        if id_col in electrodes_df.columns:
            return id_col
    return None


def _probe_key_column(electrodes_df: pd.DataFrame) -> Optional[str]:
    """The column that groups contacts into probes: 'group_name', 'group', 'probe' or 'device',
    the first present; None when none is.

    Each names probe hardware. A location never names a probe: two probes can carry one
    multi-area label.
    """
    for col in ('group_name', 'group', 'probe', 'device'):
        if col in electrodes_df.columns:
            return col
    return None


def _probe_label(value):
    """A probe's name: the ``name`` of a PyNWB electrode group, else the value itself."""
    return getattr(value, "name", value)


def map_peak_channel_to_area(peak_channel_id: float, electrodes_df: pd.DataFrame) -> Optional[str]:
    """
    Map peak channel ID to brain area location.

    Args:
        peak_channel_id: Channel identifier. Matched on the ``hardware_channel`` column when the
            table has one (-1 is no channel; a value on electrodes of more than one probe is
            unresolved when the table names probes). Otherwise matched on the first of
            ``channel_id``, ``id`` and ``electrode_id``; with none of these, on the DataFrame index.
        electrodes_df: NWB electrodes DataFrame

    Returns:
        Brain area name (e.g. 'V1', 'PFC', 'FEF') or None if unresolved. A channel ID that is not
        a number is also None, with a UserWarning that names it.

    Raises:
        ValueError: ``peak_channel_id`` has a fractional part, or a multi-area probe location
            lacks a ``group_name`` or ``probe`` column or has a probe key matching no channel.
    """
    unread: list = []
    idx, row = _resolve_electrode_row(peak_channel_id, electrodes_df, unread)
    area = _area_from_row(peak_channel_id, idx, row, electrodes_df, {})
    _warn_unread("map_peak_channel_to_area", unread)
    return area


_MISSING = object()


def _electrode_row_resolver(electrodes_df: pd.DataFrame, unread: Optional[list] = None):
    """Return ``val -> (row_index, row)`` agreeing with :func:`_resolve_electrode_row`.

    ``val`` is the integer channel ID that function derives. When the identifier column it
    searches has a NumPy integer, unsigned, boolean or float64 dtype, one pass over the column
    builds a first-match table, so a lookup is O(1) rather than a comparison over the whole
    table; a float64 column is keyed with ``float(val)``, the conversion ``==`` applies. A
    narrower float column is excluded because ``==`` rounds ``val`` to that float's mantissa
    (16777217 equals a float32 16777216), which a table keyed on exact values would miss. Any
    other identifier column, a table with a ``hardware_channel`` column, or none, falls back to
    :func:`_resolve_electrode_row` per call, with the caller's ``unread`` list.
    """
    if 'hardware_channel' in electrodes_df.columns:
        hw_col = electrodes_df['hardware_channel']
        hw_fast = (
            isinstance(hw_col, pd.Series)
            and isinstance(hw_col.dtype, np.dtype)
            and (hw_col.dtype.kind in 'iub' or hw_col.dtype == np.float64)
        )
        if not hw_fast:
            return lambda val: _resolve_electrode_row(val, electrodes_df, unread)
        group_col = _probe_key_column(electrodes_df)
        first_hw: dict = {}
        probes_by_hw: dict = {}
        is_float = hw_col.dtype.kind == 'f'
        if group_col is not None:
            group_vals = electrodes_df[group_col].tolist()
            for key, idx, gval in zip(hw_col.to_numpy().tolist(), electrodes_df.index, group_vals):
                if key == -1:
                    continue
                first_hw.setdefault(key, idx)
                probes_by_hw.setdefault(key, set()).add(_probe_label(gval))
        else:
            for key, idx in zip(hw_col.to_numpy().tolist(), electrodes_df.index):
                if key == -1:
                    continue
                first_hw.setdefault(key, idx)

        def resolve_hw(val):
            k = float(val) if is_float else val
            probes = probes_by_hw.get(k)
            if probes is not None and len(probes) > 1:
                _note_unread(
                    unread,
                    f"peak_channel_id {val} is the hardware channel of electrodes on "
                    f"{len(probes)} probes, so no row is named",
                )
                return None, None
            idx = first_hw.get(k, _MISSING)
            if idx is not _MISSING:
                return idx, electrodes_df.loc[idx]
            return None, None

        return resolve_hw

    id_col = _identifier_column(electrodes_df)
    fast = id_col is not None and (
        isinstance(electrodes_df[id_col], pd.Series)
        and isinstance(electrodes_df[id_col].dtype, np.dtype)
        and (electrodes_df[id_col].dtype.kind in 'iub'
             or electrodes_df[id_col].dtype == np.float64)
    )
    if not fast:
        return lambda val: _resolve_electrode_row(val, electrodes_df, unread)

    col = electrodes_df[id_col]
    first: dict = {}
    for key, idx in zip(col.to_numpy().tolist(), electrodes_df.index):
        first.setdefault(key, idx)
    is_float = col.dtype.kind == 'f'

    def resolve(val):
        idx = first.get(float(val) if is_float else val, _MISSING)
        if idx is not _MISSING:
            return idx, electrodes_df.loc[idx]
        return None, None

    return resolve


def _note_unread(unread: Optional[list], text: str) -> None:
    """Record one value that could not be read in the caller's ``unread`` list, or warn at once
    when the caller keeps none."""
    if unread is None:
        warnings.warn(text, UserWarning, stacklevel=3)
    else:
        unread.append(text)


def _warn_unread(caller: str, unread: list) -> None:
    """One UserWarning for a public call, naming each distinct value it could not read."""
    items = list(dict.fromkeys(unread))
    if items:
        warnings.warn(
            f"{caller}: {len(items)} value(s) could not be read, so the area or depth they select "
            f"is None or 'Unknown': {'; '.join(items)}",
            UserWarning,
            stacklevel=3,
        )


def _channel_key(peak_channel_id, unread: Optional[list] = None):
    """The integer :func:`_resolve_electrode_row` looks up, or None where it finds nothing.

    A channel id with a fractional part is refused, not truncated: 2.7 is not channel 2. An id
    that is not a number is None, and is recorded in ``unread`` (see :func:`_note_unread`).
    """
    if pd.isna(peak_channel_id):
        return None
    try:
        key = int(float(peak_channel_id))
    except (ValueError, TypeError, OverflowError) as error:
        _note_unread(unread, f"peak_channel_id {peak_channel_id!r} is not a channel number "
                             f"({type(error).__name__}: {error})")
        return None
    if key != float(peak_channel_id):
        raise ValueError(
            f"_channel_key: peak_channel_id {peak_channel_id!r} has a fractional part; a channel "
            "ID is an integer."
        )
    return key


def _area_from_row(peak_channel_id, idx, row, electrodes_df: pd.DataFrame,
                   probe_cache: dict) -> Optional[str]:
    """The area of an already resolved electrode row; ``probe_cache`` holds each probe's rows."""
    if row is None:
        return None

    areas = None
    try:
        # Check location or area columns in electrodes_df
        col_to_check = None
        # `group_name` is the probe/shank label, not an anatomical area. Including it
        # meant an electrode table with no location column returned 'probeA' as the brain
        # area of channel 0 -- a fabricated label indistinguishable from a real one.
        for col in ['location', 'area']:
            if col in electrodes_df.columns:
                col_to_check = col
                break

        if col_to_check is None:
            return None

        loc = row.get(col_to_check)
        if pd.notna(loc):
            loc_str = str(loc).strip()

            # Single-area probe: resolve directly, no channel-position logic needed.
            if ',' not in loc_str and '/' not in loc_str:
                return loc_str

            areas = parse_probe_areas(loc_str)

            if len(areas) <= 1:
                return areas[0] if areas else None
    except (ValueError, KeyError, IndexError, TypeError) as e:
        log.debug(f"Failed to map peak channel {peak_channel_id} to area: {e}")

    if areas is None:
        return None
    # Outside the handler above, which would log a refusal and return None instead of raising.
    # Multi-area probe (e.g. "V1, V2, V3" on one 128-channel probe): resolve by the channel's
    # POSITION within the probe, not just the first listed area.
    group_col = _probe_key_column(electrodes_df)
    probe_key = None if group_col is None else row.get(group_col)
    return _area_by_probe_position(idx, areas, group_col, probe_key,
                                   electrodes_df, probe_cache)


def _area_by_probe_position(idx, areas: tuple, group_col: Optional[str], probe_key,
                            electrodes_df: pd.DataFrame, probe_cache: dict) -> str:
    """The area of channel ``idx`` on a multi-area probe, by its position along that probe.

    The probe is the set of channels whose ``group_col`` value is ``probe_key``. A missing key,
    or one no channel carries, is refused: no probe is named, so no position is known, and the
    first listed area would be a guess for every contact.
    """
    if group_col is None:
        raise ValueError(
            f"_area_by_probe_position: no probe is named for channel {idx!r}: the table has neither "
            "a 'group_name' nor a 'probe' column, and a location never names one."
        )
    # Only plain scalar keys are cached, so every cache key hashes.
    cacheable = isinstance(probe_key, (str, int, float, np.number))
    missing = probe_key is None or (np.ndim(probe_key) == 0 and bool(pd.isna(probe_key)))
    if missing:
        probe_indices = []
    else:
        probe_indices = probe_cache.get((group_col, probe_key)) if cacheable else None
        if probe_indices is None:
            probe_rows = electrodes_df[electrodes_df[group_col] == probe_key]
            probe_indices = list(probe_rows.index)
            if cacheable:
                probe_cache[(group_col, probe_key)] = probe_indices
    if not probe_indices:
        listed = electrodes_df[group_col].dropna().unique().tolist()
        raise ValueError(
            f"_area_by_probe_position: probe key {probe_key!r} in column {group_col!r} matches "
            f"no channel; listed keys: {listed!r}."
        )
    n_channels_on_probe = len(probe_indices)

    local_idx = probe_indices.index(idx)

    edges = np.linspace(0, n_channels_on_probe, len(areas) + 1)
    bin_idx = int(np.searchsorted(edges, local_idx, side='right')) - 1
    bin_idx = min(max(bin_idx, 0), len(areas) - 1)
    return areas[bin_idx]


_DEPTH_UNIT_SCALES: Dict[str, float] = {
    "um": 1.0,
    "µm": 1.0,
    "micron": 1.0,
    "microns": 1.0,
    "micrometer": 1.0,
    "micrometers": 1.0,
    "mm": 1000.0,
    "millimeter": 1000.0,
    "millimeters": 1000.0,
    "m": 1_000_000.0,
    "meter": 1_000_000.0,
    "meters": 1_000_000.0,
}


def _resolve_depth_unit(
    depth_unit: Optional[str],
    row: Optional[pd.Series],
    electrodes_df: Optional[pd.DataFrame],
    unread: Optional[list] = None,
) -> Optional[str]:
    """Resolve depth unit string from explicit parameter or DataFrame/Series metadata.

    A unit value that will not convert to text is recorded in ``unread`` (see
    :func:`_note_unread`). An explicit ``depth_unit`` that will not convert gives None; a value
    in the row or the attributes falls through to the next place a unit is declared.
    """
    if depth_unit is not None:
        try:
            return str(depth_unit).strip().lower()
        except Exception as error:
            _note_unread(unread, f"depth unit given as depth_unit could not be read as text "
                                 f"({type(error).__name__}: {error})")
            return None

    if row is not None:
        for col in ("depth_unit", "z_unit", "unit"):
            if col in row.index and pd.notna(row[col]):
                try:
                    return str(row[col]).strip().lower()
                except Exception as error:
                    _note_unread(unread, f"depth unit in column {col!r} could not be read as text "
                                         f"({type(error).__name__}: {error})")

    if electrodes_df is not None:
        for attr_name in ("depth_unit", "z_unit", "unit"):
            val = electrodes_df.attrs.get(attr_name)
            if val is not None and pd.notna(val):
                try:
                    return str(val).strip().lower()
                except Exception as error:
                    _note_unread(unread, f"depth unit in attrs {attr_name!r} could not be read as "
                                         f"text ({type(error).__name__}: {error})")
        if "z" in electrodes_df.columns:
            val = electrodes_df["z"].attrs.get("unit")
            if val is not None and pd.notna(val):
                try:
                    return str(val).strip().lower()
                except Exception as error:
                    _note_unread(unread, f"depth unit in the attrs of column 'z' could not be read "
                                         f"as text ({type(error).__name__}: {error})")

    return None


def _declared_depth_axis(depth_axis, shallow_end, electrodes_df, func_name: str) -> bool:
    """Whether a depth declaration is made, after refusing an incomplete or unknown one.

    The rules are the laminar functions' (``jnwb.laminar._vflip``): the two keywords are declared
    together or not at all, ``depth_axis`` is one of their axes and a column of ``electrodes_df``,
    and ``shallow_end`` is one of their two ends.
    """
    if depth_axis is None and shallow_end is None:
        return False
    if depth_axis is None or shallow_end is None:
        raise ValueError(
            f"{func_name}: depth_axis and shallow_end are declared together; got "
            f"depth_axis={depth_axis!r}, shallow_end={shallow_end!r}"
        )
    if depth_axis not in _DEPTH_AXES:
        raise ValueError(f"{func_name}: depth_axis must be one of {_DEPTH_AXES}, got {depth_axis!r}")
    if shallow_end not in _SHALLOW_ENDS:
        raise ValueError(
            f"{func_name}: shallow_end must be one of {_SHALLOW_ENDS}, got {shallow_end!r}"
        )
    if electrodes_df is None or depth_axis not in electrodes_df.columns:
        raise ValueError(f"{func_name}: depth_axis {depth_axis!r} is not a column of electrodes_df")
    return True


def _depth_from_shallow_contact(row, electrodes_df: pd.DataFrame, depth_axis: str,
                                shallow_end: str, scale: float, peak_channel_id,
                                unread: Optional[list] = None) -> Optional[float]:
    """A unit's depth in um, measured along ``depth_axis`` from its probe's shallow end.

    The probe is the rows sharing the unit's probe key (:func:`_probe_key_column`), or every row
    when the table has no such column. None when the unit's own coordinate is missing, when its
    probe key is missing (recorded in ``unread``, see :func:`_note_unread`), or when no contact on
    its probe has a finite coordinate.
    """
    coordinate = row.get(depth_axis)
    if pd.isna(coordinate) or not np.isfinite(float(coordinate)):
        return None
    probe = electrodes_df
    group_col = _probe_key_column(electrodes_df)
    if group_col is not None:
        key = row.get(group_col)
        if pd.isna(key):
            _note_unread(unread, f"peak_channel_id {peak_channel_id!r} has no probe key in column "
                                 f"{group_col!r}, so its depth from the shallow end is not defined")
            return None
        probe = electrodes_df[electrodes_df[group_col] == key]
    contacts = pd.to_numeric(probe[depth_axis], errors="coerce").to_numpy(dtype=float)
    contacts = contacts[np.isfinite(contacts)]
    if contacts.size == 0:
        return None
    shallow = contacts.max() if shallow_end == "max" else contacts.min()
    return abs(float(coordinate) - float(shallow)) * scale


def _refuse_bad_depth_arguments(depth_unit: Optional[str], threshold: Optional[float],
                                fname: str = "classify_layer_from_depth") -> None:
    """Refuse an explicit ``depth_unit`` that names no length unit, or a negative or non-finite ``threshold``.

    Only the arguments are checked. Data the table cannot place still gives 'Unknown'.
    """
    if depth_unit is not None:
        if _resolve_depth_unit(depth_unit, None, None) not in _DEPTH_UNIT_SCALES:
            raise ValueError(
                f"{fname}: depth_unit must be a length unit ('um', 'mm' or 'm', "
                f"or a spelling of one) or None, got {depth_unit!r}"
            )
    if threshold is not None and isinstance(threshold, (int, float, np.integer, np.floating)):
        if not np.isfinite(threshold) or threshold < 0:
            raise ValueError(
                f"{fname}: threshold must be finite and not negative, "
                f"got {threshold!r}"
            )


def classify_layer_from_depth(
    peak_channel_id: float,
    electrodes_df: pd.DataFrame,
    *,
    depth_unit: Optional[str] = None,
    threshold: Optional[float] = None,
    threshold_unit: Optional[str] = None,
    depth_axis: Optional[str] = None,
    shallow_end: Optional[str] = None,
) -> str:
    """Classify a unit's geometric depth class from electrode z depth.

    Thresholds electrode z depth ('Superficial' for <= threshold,
    'Deep' for > threshold). To prevent scientific errors from unit ambiguity,
    depth units must be explicitly provided via ``depth_unit`` or declared in
    ``electrodes_df`` metadata/columns ('depth_unit', 'z_unit', 'unit').
    If the table declares depth units that are unknown or unsupported, returns 'Unknown'; an
    unsupported ``depth_unit`` argument raises ``ValueError``.

    With ``depth_axis`` and ``shallow_end`` declared together, a unit's depth is its distance
    along ``depth_axis`` from the contact at the shallow end among the electrodes of its probe,
    in ``depth_unit``, and ``threshold`` applies to that depth. The probe is the rows sharing the
    group column :func:`enrich_units_dataframe` uses (``group_name``, ``group``, ``probe`` or
    ``device``), or every row when the table has none; a unit whose probe key is missing is
    'Unknown', with a ``UserWarning`` that names its channel. A declaration is refused with
    ``ValueError`` when only one keyword is given, when ``depth_axis`` is not 'x', 'y' or 'z'
    or not a column of ``electrodes_df``, or when ``shallow_end`` is not 'min' or 'max'. Without
    a declaration z is read as depth from pia, which the NWB schema does not guarantee; declare
    the shallow end when the table's z is not depth from pia.

    .. note::
        This function applies a simple geometric depth threshold along the
        cortical column. The default threshold (1000.0 µm) and physiological
        validity bounds (0.0 <= depth <= 20,000.0 µm) are domain-specific model
        assumptions (e.g. primate linear array penetration from pia) rather than
        universal NWB standards. For preparations with different cortical
        thicknesses or orientations, supply ``threshold`` explicitly. For
        electrophysiological laminar identification, see ``jnwb.laminar``.

    Args:
        peak_channel_id: Channel identifier
        electrodes_df: NWB electrodes DataFrame
        depth_unit: Optional unit of electrode z coordinates (e.g. 'um', 'mm', 'm').
            If None, inspected from electrodes_df metadata.
        threshold: Optional classification threshold. Default is 1000.0 µm.
            If threshold_unit is None, interpreted in ``depth_unit`` units.
        threshold_unit: Optional unit of threshold (e.g. 'um', 'mm').
        depth_axis: Optional declared depth column ('x', 'y' or 'z') of ``electrodes_df``,
            given with ``shallow_end``.
        shallow_end: Optional declared shallow end of ``depth_axis``, 'min' or 'max'.

    Returns:
        Geometric depth class ('Deep', 'Superficial', or 'Unknown'), not a cortical layer

    Raises:
        ValueError: ``depth_unit`` is not a length unit or a spelling of one, or ``threshold`` is
            negative, NaN or infinite. Data the table cannot place (an unsupported unit declared in the table, a
            missing, NaN or infinite coordinate) still gives 'Unknown'.
    """
    _declared_depth_axis(depth_axis, shallow_end, electrodes_df, "classify_layer_from_depth")
    _refuse_bad_depth_arguments(depth_unit, threshold)
    if pd.isna(peak_channel_id) or electrodes_df is None or len(electrodes_df) == 0:
        return "Unknown"

    unread: list = []
    _, row = _resolve_electrode_row(peak_channel_id, electrodes_df, unread)
    depth = _depth_class_from_row(peak_channel_id, row, electrodes_df, depth_unit, threshold,
                                  threshold_unit, unread, depth_axis, shallow_end)
    _warn_unread("classify_layer_from_depth", unread)
    return depth


def _depth_class_from_row(peak_channel_id, row, electrodes_df: pd.DataFrame,
                          depth_unit: Optional[str], threshold: Optional[float],
                          threshold_unit: Optional[str], unread: Optional[list] = None,
                          depth_axis: Optional[str] = None,
                          shallow_end: Optional[str] = None) -> str:
    """The depth class of an already resolved electrode row.

    ``depth_axis`` and ``shallow_end``, both or neither, are a declaration already validated by
    :func:`_declared_depth_axis`; without one the depth is z, read from pia.
    """
    if row is None:
        return "Unknown"

    resolved_unit = _resolve_depth_unit(depth_unit, row, electrodes_df, unread)
    if resolved_unit is None or resolved_unit not in _DEPTH_UNIT_SCALES:
        # Invariant: unknown or incompatible depth units -> 'Unknown'
        return "Unknown"

    scale = _DEPTH_UNIT_SCALES[resolved_unit]

    try:
        if depth_axis is None:
            if "z" not in electrodes_df.columns:
                return "Unknown"

            z_val = row.get("z")
            if pd.isna(z_val):
                return "Unknown"

            z_float = float(z_val)
            if not np.isfinite(z_float):
                return "Unknown"

            z_um = z_float * scale
        else:
            z_um = _depth_from_shallow_contact(row, electrodes_df, depth_axis, shallow_end, scale,
                                               peak_channel_id, unread)
            if z_um is None:
                return "Unknown"
        # Physiological sanity bounds: cortical depth from pia is non-negative
        # and bounded within primate brain coordinate bounds (< 20,000 µm)
        if z_um < 0.0 or z_um > 20000.0:
            return "Unknown"

        if threshold is not None:
            t_float = float(threshold)
            if not np.isfinite(t_float):
                return "Unknown"
            if threshold_unit is not None:
                t_unit_norm = str(threshold_unit).strip().lower()
                if t_unit_norm not in _DEPTH_UNIT_SCALES:
                    return "Unknown"
                thresh_um = t_float * _DEPTH_UNIT_SCALES[t_unit_norm]
            else:
                thresh_um = t_float * scale
        else:
            # Default canonical threshold: 1000.0 µm
            thresh_um = 1000.0

        if thresh_um <= 0.0 or thresh_um > 20000.0 or not np.isfinite(thresh_um):
            return "Unknown"

        return "Deep" if z_um > thresh_um else "Superficial"
    except (ValueError, TypeError, OverflowError) as e:
        log.debug(f"Failed to classify layer for channel {peak_channel_id}: {e}")

    return "Unknown"


def _standardize_unit_id_col(df: pd.DataFrame) -> pd.DataFrame:
    if 'cluster_id' in df.columns and 'unit_id' not in df.columns:
        df = df.rename(columns={'cluster_id': 'unit_id'})
    if 'unit_id' not in df.columns:
        if df.index.name == 'id' or df.index.name is None:
            df['unit_id'] = df.index
        else:
            df['unit_id'] = np.arange(len(df))
    return df


def _enrich_anatomical_columns(
    df: pd.DataFrame,
    electrodes_df: Optional[pd.DataFrame],
    depth_unit: Optional[str],
    threshold: Optional[float],
    threshold_unit: Optional[str],
    depth_axis: Optional[str],
    shallow_end: Optional[str],
    channel_col: str = "peak_channel_id",
) -> list:
    unread: list = []
    if electrodes_df is not None and len(electrodes_df) > 0 and channel_col in df.columns:
        # Units share channels, so each channel is resolved and classified once and every
        # unit on it reads the cached answer: the per-unit step is a dict lookup instead of
        # three comparisons over the whole electrode table. A unit with an ``electrodes`` region
        # gets its row from the region, so its answer is cached with the region too.
        col_group = _probe_key_column(electrodes_df)
        resolve = _electrode_row_resolver(electrodes_df, unread)
        has_region = 'electrodes' in df.columns
        regions = df['electrodes'].tolist() if has_region else [None] * len(df)
        probe_cache: dict = {}
        per_channel: dict = {}

        def _enrich(x, region):
            key = _channel_key(x, unread)
            region_ids = _region_ids(region) if has_region else None
            cache_key = key if not has_region else (key, region_ids)
            if cache_key in per_channel:
                return per_channel[cache_key]
            if key is None:
                idx, row = None, None
            elif has_region:
                idx, row = _region_electrode_row(region_ids, key, electrodes_df)
            else:
                idx, row = resolve(key)
            per_channel[cache_key] = (
                _area_from_row(x, idx, row, electrodes_df, probe_cache),
                _depth_class_from_row(x, row, electrodes_df, depth_unit, threshold,
                                      threshold_unit, unread, depth_axis, shallow_end),
                _probe_label(row.get(col_group)) if row is not None and col_group is not None else None,
                idx,
            )
            return per_channel[cache_key]

        enriched = [_enrich(x, r) for x, r in zip(df[channel_col].tolist(), regions)]
        df['area'] = [row[0] for row in enriched]
        df['depth_class'] = [row[1] for row in enriched]
        df['group_name'] = [row[2] for row in enriched] if col_group is not None else None
        electrode_rows = [row[3] for row in enriched]
    else:
        filled = [col for col in ('area', 'depth_class', 'group_name') if col not in df.columns]
        if (filled and electrodes_df is not None and len(electrodes_df) > 0
                and channel_col not in df.columns):
            warnings.warn(
                f"enrich_units_dataframe: units_df has no {channel_col!r} column, so no unit "
                f"can be joined to the electrodes table, and the columns {filled} are filled on "
                "every row: None for area and group_name, 'Unknown' for depth_class.",
                UserWarning,
                stacklevel=3,
            )
        if 'area' not in df.columns:
            df['area'] = None
        if 'depth_class' not in df.columns:
            df['depth_class'] = 'Unknown'
        if 'group_name' not in df.columns:
            df['group_name'] = None
        electrode_rows = [None] * len(df)
    _warn_unread("enrich_units_dataframe", unread)
    return electrode_rows


def _coerce_numeric_unit_columns(df: pd.DataFrame) -> None:
    # snr and unit_id are stored as strings (object dtype) in some sessions and float64 in
    # others. unit_id is an identity key for equality and isin comparisons, and a string
    # column fails every one silently: df['unit_id'] == 156 is False when the stored value
    # is '156.0'.
    # Coerced here at the source, but unit_id only when every id is numeric: a text id such as
    # 'u1' would otherwise become NaN. A missing id does not count against the others.
    for col in ['firing_rate', 'waveform_duration', 'snr']:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')
    if 'unit_id' in df.columns:
        numeric_ids = pd.to_numeric(df['unit_id'], errors='coerce')
        if (numeric_ids.notna() | df['unit_id'].isna()).all():
            df['unit_id'] = numeric_ids


def _enrich_units_with_rows(
    units_df: pd.DataFrame,
    electrodes_df: Optional[pd.DataFrame],
    *,
    channel_col: Optional[str] = None,
    depth_unit: Optional[str] = None,
    threshold: Optional[float] = None,
    threshold_unit: Optional[str] = None,
    depth_axis: Optional[str] = None,
    shallow_end: Optional[str] = None,
    stable_threshold: float = 1.0,
    stable_labels: Collection[str] = _STABLE_QUALITY_LABELS,
) -> tuple[pd.DataFrame, list]:
    if channel_col is not None and channel_col not in units_df.columns:
        raise KeyError(f"enrich_units_dataframe: units_df has no column {channel_col!r}")
    ch_col = "peak_channel_id" if channel_col is None else channel_col
    labels = _stable_label_set(stable_labels, "enrich_units_dataframe")
    stable_threshold = _finite_cutoff(stable_threshold, "stable_threshold",
                                      "enrich_units_dataframe")
    _declared_depth_axis(depth_axis, shallow_end, electrodes_df, "enrich_units_dataframe")
    # depth_unit is left to the per-unit path, which gives 'Unknown' for one it cannot read.
    _refuse_bad_depth_arguments(None, threshold, "enrich_units_dataframe")
    reads = list(_ENRICH_READS)
    if 'unit_id' not in units_df.columns:
        reads.append('cluster_id')  # renamed to unit_id
    if electrodes_df is not None and len(electrodes_df) > 0:
        reads.append(ch_col)  # the anatomical lookup
    if 'electrodes' in units_df.columns:
        reads.append('electrodes')  # the unit's region, read per unit by the lookup
    _refuse_repeated_columns(units_df, reads, "enrich_units_dataframe")
    df = units_df.copy()

    df = _standardize_unit_id_col(df)
    electrode_rows = _enrich_anatomical_columns(
        df, electrodes_df, depth_unit, threshold, threshold_unit, depth_axis, shallow_end,
        channel_col=ch_col,
    )

    # 3. Handle quality and stable flags: quality >= stable_threshold for numeric codes,
    # membership in stable_labels for text labels; both are the caller's to set.
    if 'quality' in df.columns:
        stable = _quality_is_stable(df['quality'], stable_threshold, labels)
        if stable.notna().any():
            df['is_stable'] = stable
    # With no quality column, or one holding only NaN, None or blank strings, there is nothing
    # to derive stability from, so no `is_stable` is added: an all-<NA> column would be a
    # label with no data behind it.

    _coerce_numeric_unit_columns(df)

    # Ensure clean RangeIndex (0 to N-1) to guarantee row-position lookup in get_spike_times
    return df.reset_index(drop=True), electrode_rows


def enrich_units_dataframe(
    units_df: pd.DataFrame,
    electrodes_df: Optional[pd.DataFrame],
    *,
    channel_col: Optional[str] = None,
    depth_unit: Optional[str] = None,
    threshold: Optional[float] = None,
    threshold_unit: Optional[str] = None,
    depth_axis: Optional[str] = None,
    shallow_end: Optional[str] = None,
    stable_threshold: float = 1.0,
    stable_labels: Collection[str] = _STABLE_QUALITY_LABELS,
) -> pd.DataFrame:
    """Enrich units DataFrame with standardized area, depth class, and quality flags.

    Enforces SC-002: Terminology alignment (using unit_id and standard quality flags).

    The geometric class from :func:`classify_layer_from_depth` ('Deep', 'Superficial' or
    'Unknown') is written to ``depth_class``. It is a threshold on electrode depth, not a
    cortical layer; the electrophysiological laminar identity is ``jnwb.label_layers``.

    No ``layer`` column is written. One already on ``units_df`` is returned as supplied.

    ``area``, ``depth_class`` and ``group_name`` are resolved only when ``units_df`` has
    ``channel_col`` (default ``peak_channel_id``) and ``electrodes_df`` has rows. Otherwise
    each of them that ``units_df`` lacks is filled on every row, with None or 'Unknown'; a
    ``units_df`` without ``peak_channel_id`` beside a non-empty ``electrodes_df`` emits a
    ``UserWarning`` when it fills any of them. An explicitly passed ``channel_col`` absent
    from ``units_df`` raises ``KeyError``. A NaN or infinite peak channel value is missing:
    that unit's area is None and its depth class 'Unknown'.

    With an ``electrodes`` column (the units' region, as ``units.to_dataframe()`` gives it), a
    unit's row is the electrode its region names; a region of several electrodes is matched on
    the channel column. Without a region, the peak channel is looked up as
    :func:`map_peak_channel_to_area` does.

    ``is_stable`` is derived from a ``quality`` column -- ``quality >= stable_threshold`` when
    it is numeric, membership in ``stable_labels`` (compared lower-cased and stripped)
    otherwise -- and is not added when ``units_df``
    has no ``quality`` column, or one holding only NaN, None, blank strings or the text of a
    missing value, because there is nothing to derive it from. The text of a missing value is
    any string ``pandas.read_csv`` reads as missing by default (``"nan"``, ``"n/a"``, ``"<NA>"``,
    ``"#N/A"``, ``"-1.#IND"``, ...) or ``"NaT"``, compared case-insensitively after stripping
    whitespace. When it is added, ``is_stable`` has pandas' nullable ``"boolean"`` dtype, and a
    unit whose own quality is missing, is not a number in a numeric column, or is infinite
    (no quality code) is ``<NA>``: its stability is unknown, not ``False``.

    Args:
        units_df: Raw NWB units DataFrame
        electrodes_df: Raw NWB electrodes DataFrame
        channel_col: Optional column of ``units_df`` holding the peak channel id
            (default ``None`` reads ``"peak_channel_id"``).
        depth_unit: Optional unit for electrode depth coordinates (e.g. 'um', 'mm').
        threshold: Optional depth threshold for the depth class.
        threshold_unit: Optional unit for threshold.
        depth_axis: Optional declared depth column ('x', 'y' or 'z') of ``electrodes_df``, given
            with ``shallow_end``; the depth class is then measured from the shallow end as
            :func:`classify_layer_from_depth` states.
        shallow_end: Optional declared shallow end of ``depth_axis``, 'min' or 'max'.
        stable_threshold: numeric quality at or above which a unit is stable.
        stable_labels: text quality labels read as stable, a collection; a bare string
            raises ``TypeError`` and an empty one ``ValueError``, as does a
            ``stable_threshold`` that is NaN or infinite (``None`` or a boolean raises
            ``TypeError``), and a column this function reads (``quality``, ``unit_id``,
            ``snr``, ...) that occurs more than once in ``units_df``.
            Both defaults, 1.0 and
            ``("good", "sua", "single", "stable", "clean")``, are a convention with no cited
            source: pass the rule your sorter's codes follow.
            :func:`jnwb.assign_quality_tier` applies the same rule through the same code.

    Returns:
        Standardized and enriched DataFrame

    Raises:
        KeyError: ``channel_col`` was explicitly passed and is absent from ``units_df``.
        TypeError: ``stable_labels`` is a bare string or bytes, or ``stable_threshold`` is not
            a real number (e.g. ``None``, a boolean, or complex).
        ValueError: ``threshold`` is negative, NaN or infinite, as in
            :func:`classify_layer_from_depth`.
    """
    df, _ = _enrich_units_with_rows(
        units_df,
        electrodes_df,
        channel_col=channel_col,
        depth_unit=depth_unit,
        threshold=threshold,
        threshold_unit=threshold_unit,
        depth_axis=depth_axis,
        shallow_end=shallow_end,
        stable_threshold=stable_threshold,
        stable_labels=stable_labels,
    )
    return df


# Smallest advance along the shaft axis, as a fraction of the mean advance, that still
# counts as two contacts sitting at distinct depths. Contacts that share a depth (a planar
# grid, a paired ladder) fall far below this and do not describe a shaft.
_MIN_AXIAL_STEP_FRACTION = 0.2
# Floor, in um, on the lateral extent a shaft may have and still count as collinear; a
# numerical guard, no external source.
_COLLINEAR_TOL_FLOOR_UM = 1e-4
# Slack, in um, added to the pitch tolerance when testing axial steps for uniformity; a
# numerical guard, no external source.
_PITCH_SLACK_UM = 1e-6


@dataclass(frozen=True)
class ProbeGeometry:
    """Extracted contact geometry and spatial properties for an electrode array.

    Parameters
    ----------
    contact_positions : np.ndarray
        Array of shape ``(n_channels, 3)`` giving 3D Cartesian coordinates of each
        contact in micrometers (:math:`\\mu\\mathrm{m}`).
    channel_ids : np.ndarray
        Array of shape ``(n_channels,)`` giving original channel or electrode identifiers.
    nominal_pitch : float | None
        Nominal (median) inter-contact distance between adjacent ordered contacts in
        micrometers (:math:`\\mu\\mathrm{m}`), or ``None`` if ``n_channels < 2``.
    pitch_tolerance : float
        Fractional tolerance used to evaluate nominal pitch uniformity.
    is_linear : bool
        Whether contacts fall along a single linear probe shaft within tolerance.
        A staggered (zig-zag / multi-column) shaft is linear: what matters is that
        contacts advance monotonically along the shaft axis, not that they are collinear.
    is_uniform : bool
        Whether inter-contact spacing along the ordered contacts is uniform within tolerance.
    linear_order : np.ndarray
        Array of shape ``(n_channels,)`` containing integer indices sorting contacts
        along the principal probe axis.
    orientation : np.ndarray | None
        Unit vector of shape ``(3,)`` giving the orientation of the principal linear axis
        (oriented from the first sorted contact toward the last), or ``None`` if ``n_channels < 2``.
    probe_name : str | None
        Name or identifier of the probe group/shank, or ``None``.
    units : str
        Spatial coordinate units, always ``"um"``.
    stagger_um : float
        Lateral extent of the contacts perpendicular to the shaft axis, in micrometers
        (:math:`\\mu\\mathrm{m}`). ``0.0`` for a single-column (collinear) shaft; for a
        staggered two-column shaft this is the separation between the columns.
    is_staggered : bool
        Whether the contacts carry a lateral offset from the shaft axis large enough
        that the shaft is not collinear. A staggered shaft is still ``is_linear=True``.
    """

    contact_positions: np.ndarray
    channel_ids: np.ndarray
    nominal_pitch: Optional[float]
    pitch_tolerance: float
    is_linear: bool
    is_uniform: bool
    linear_order: np.ndarray
    orientation: Optional[np.ndarray]
    probe_name: Optional[str]
    units: str = "um"
    stagger_um: float = 0.0
    is_staggered: bool = False


def _extract_probe_dataframe(
    electrodes_table: Any,
) -> tuple[Optional[pd.DataFrame], Optional[np.ndarray], Optional[np.ndarray]]:
    if isinstance(electrodes_table, pd.DataFrame):
        return electrodes_table.copy(), None, None
    if hasattr(electrodes_table, "to_dataframe") and callable(electrodes_table.to_dataframe):
        return electrodes_table.to_dataframe(), None, None
    if isinstance(electrodes_table, (np.ndarray, list, tuple)):
        arr = np.asarray(electrodes_table, dtype=np.float64)
        if arr.ndim != 2 or arr.shape[1] != 3:
            raise ValueError(
                f"Array coordinates must have shape (n_channels, 3), got {arr.shape}"
            )
        return None, arr, np.arange(len(arr))
    raise TypeError(
        f"probe_geometry: expected an NWB electrodes table, a pandas DataFrame, or an "
        f"(n_channels, 3) coordinate array; got {type(electrodes_table).__name__}."
    )


def _filter_probe_dataframe(
    df: pd.DataFrame,
    probe_name: Optional[str],
) -> tuple[np.ndarray, np.ndarray, Optional[str]]:
    if len(df) == 0:
        raise ValueError("Electrodes table is empty")

    group_col = _probe_key_column(df)
    resolved_probe_name = probe_name
    if group_col is not None:
        df["_probe_group_resolved"] = df[group_col].apply(
            lambda v: getattr(v, "name", str(v)) if pd.notna(v) else None
        )
        unique_probes = [p for p in df["_probe_group_resolved"].dropna().unique()]
        if probe_name is not None:
            df = df[df["_probe_group_resolved"] == probe_name]
            if len(df) == 0:
                raise ValueError(
                    f"Probe '{probe_name}' not found in electrodes table. Available probes: {unique_probes}"
                )
        elif len(unique_probes) > 1:
            raise ValueError(
                f"Multiple probes found in electrodes table: {unique_probes}. "
                "Pass probe_name=<name> explicitly to select one."
            )
        elif len(unique_probes) == 1:
            resolved_probe_name = str(unique_probes[0])

    coord_cols = next(
        (t for t in (("x", "y", "z"), ("rel_x", "rel_y", "rel_z")) if all(c in df.columns for c in t)),
        None,
    )
    if coord_cols is None:
        raise ValueError(
            f"Electrodes table must contain 3D coordinates ('x', 'y', 'z'). Columns present: {list(df.columns)}"
        )

    id_col = next((c for c in ("channel_id", "id", "electrode_id") if c in df.columns), None)
    channel_ids = np.asarray(df[id_col].values if id_col is not None else df.index.values)
    coords = df[list(coord_cols)].to_numpy(dtype=np.float64)
    return coords, channel_ids, resolved_probe_name


def _parse_probe_coords(
    electrodes_table: Any,
    probe_name: Optional[str],
    scale: float,
) -> tuple[np.ndarray, np.ndarray, Optional[str]]:
    df, coords, channel_ids = _extract_probe_dataframe(electrodes_table)
    if df is not None:
        coords, channel_ids, resolved_probe_name = _filter_probe_dataframe(df, probe_name)
    else:
        resolved_probe_name = probe_name
    assert coords is not None and channel_ids is not None

    n_channels = coords.shape[0]
    if n_channels == 0:
        raise ValueError("Cannot extract probe geometry from zero contacts")

    if not np.all(np.isfinite(coords)):
        raise ValueError(
            "probe_geometry: electrodes_table holds contact coordinates with NaN or "
            "non-finite values; drop or repair those contacts first."
        )

    coords_um = coords * scale
    # Rounded to 6 decimal places to detect exact or near-duplicate duplicates
    _, unique_indices = np.unique(np.round(coords_um, decimals=6), axis=0, return_index=True)
    if len(unique_indices) < n_channels:
        raise ValueError(
            f"Duplicate contact coordinates detected: {n_channels} channels but only {len(unique_indices)} unique locations"
        )
    return coords_um, channel_ids, resolved_probe_name


def _fit_probe_shaft_axis(
    coords_um: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    n_channels = coords_um.shape[0]
    mean_pos = np.mean(coords_um, axis=0)
    centered = coords_um - mean_pos
    _, _, vt = np.linalg.svd(centered, full_matrices=False)
    principal_dir = vt[0]
    projections = np.dot(centered, principal_dir)

    # Pin the sign of the principal axis to electrode-table row order.
    row_index = np.arange(n_channels, dtype=np.float64)
    row_covariance = float(
        np.dot(projections - projections.mean(), row_index - row_index.mean())
    )
    if row_covariance < 0.0:
        principal_dir = -principal_dir
    elif row_covariance == 0.0:
        nonzero = np.flatnonzero(principal_dir)
        if nonzero.size and principal_dir[nonzero[0]] < 0.0:
            principal_dir = -principal_dir

    projections = np.dot(centered, principal_dir)
    linear_order = np.argsort(projections)
    sorted_proj = projections[linear_order]
    sorted_coords = coords_um[linear_order]

    # Refine the shaft axis so a lateral stagger cannot tilt it.
    half = n_channels // 2
    if half >= 1:
        lo_centroid = np.mean(sorted_coords[:half], axis=0)
        hi_centroid = np.mean(sorted_coords[n_channels - half:], axis=0)
        delta = hi_centroid - lo_centroid
        delta_norm = float(np.linalg.norm(delta))
        if delta_norm > 0.0:
            principal_dir = delta / delta_norm
            projections = np.dot(centered, principal_dir)
            linear_order = np.argsort(projections)
            sorted_proj = projections[linear_order]

    unit_orientation = principal_dir / np.linalg.norm(principal_dir)
    reconstructed = mean_pos + np.outer(projections, unit_orientation)
    lateral_offsets = coords_um - reconstructed
    _, _, lateral_vt = np.linalg.svd(lateral_offsets, full_matrices=False)
    stagger_um = float(np.ptp(np.dot(lateral_offsets, lateral_vt[0])))
    return unit_orientation, linear_order, sorted_proj, stagger_um


def _check_probe_linearity_and_uniformity(
    sorted_proj: np.ndarray,
    stagger_um: float,
    *,
    n_channels: int,
    scale: float,
    nominal_pitch: Optional[float],
    pitch_tolerance: float,
    strict_linear: bool,
    stagger_tolerance_um: float,
) -> tuple[float, bool, bool, bool]:
    axial_steps = np.diff(sorted_proj)
    axial_span = float(sorted_proj[-1] - sorted_proj[0])

    if nominal_pitch is not None:
        nom_pitch_um = float(nominal_pitch) * scale
        if nom_pitch_um <= 0.0 or not np.isfinite(nom_pitch_um):
            raise ValueError(f"nominal_pitch must be positive and finite, got {nominal_pitch}")
    else:
        nom_pitch_um = float(np.median(axial_steps))

    mean_axial_step = axial_span / (n_channels - 1)
    if mean_axial_step > 0.0:
        advances_monotonically = bool(
            np.all(axial_steps >= _MIN_AXIAL_STEP_FRACTION * mean_axial_step)
        )
    else:
        advances_monotonically = False
    stagger_within_tolerance = bool(stagger_um <= stagger_tolerance_um)
    is_linear = bool(advances_monotonically and stagger_within_tolerance)

    if strict_linear and not is_linear:
        if not advances_monotonically:
            reason = (
                f"contacts do not advance monotonically along the shaft axis "
                f"(smallest axial step {float(np.min(axial_steps)):.3f} um against a mean of "
                f"{mean_axial_step:.3f} um)"
            )
        else:
            reason = (
                f"lateral extent {stagger_um:.3f} um exceeds stagger tolerance "
                f"{float(stagger_tolerance_um):.3f} um"
            )
        raise ValueError(f"Probe geometry is non-linear: {reason}")

    collinear_tol = (max(pitch_tolerance * nom_pitch_um, _COLLINEAR_TOL_FLOOR_UM)
                     if nom_pitch_um > 0 else _COLLINEAR_TOL_FLOOR_UM)
    is_staggered = bool(stagger_um > collinear_tol)
    pitch_err = np.abs(axial_steps - nom_pitch_um)
    is_uniform = bool(is_linear and np.all(pitch_err <= (pitch_tolerance * nom_pitch_um + _PITCH_SLACK_UM)))
    return nom_pitch_um, is_linear, is_uniform, is_staggered


def probe_geometry(
    electrodes_table: Any,
    *,
    probe_name: Optional[str] = None,
    units: str = "um",
    nominal_pitch: Optional[float] = None,
    pitch_tolerance: float = 0.1,
    strict_linear: bool = False,
    stagger_tolerance_um: float = 100.0,
) -> ProbeGeometry:
    """Extract contact geometry, linear ordering, and spacing from electrode coordinates.

    Extracts contact positions and spatial geometry from an NWB electrode table or coordinate
    array with explicit units. Converts coordinates to micrometers (:math:`\\mu\\mathrm{m}`),
    validates inter-contact pitch within tolerance, evaluates linearity, and determines
    ordered contact sequence along the probe shaft without inferring cortical layer identity.

    Parameters
    ----------
    electrodes_table : pandas.DataFrame, pynwb.ecephys.ElectrodeTable, or np.ndarray
        Electrode metadata source. Can be:
        - A pandas DataFrame containing Cartesian coordinate columns ('x', 'y', 'z') or ('rel_x', 'rel_y', 'rel_z').
        - A PyNWB ``ElectrodeTable`` instance.
        - A NumPy array of shape ``(n_channels, 3)`` giving coordinate positions.
    probe_name : str, optional
        Specific probe/group name to filter by when the table contains multiple probes.
        If ``None`` and multiple probes are present, raises :class:`ValueError`.
    units : str, default "um"
        Spatial unit of the input coordinates. Must be a supported length unit
        (e.g. ``"um"``, ``"mm"``, ``"m"``). Raises :class:`ValueError` if unsupported.
    nominal_pitch : float, optional
        Expected inter-contact spacing in input units. If omitted, estimated from the
        median *advance along the shaft axis* between adjacent ordered contacts. On a
        staggered shaft this is the axial step, not the contact-to-contact chord: a shaft
        advancing 25 :math:`\\mu\\mathrm{m}` per contact with a 40 :math:`\\mu\\mathrm{m}`
        lateral stagger has a pitch of 25, not :math:`\\sqrt{25^2 + 40^2}`.
    pitch_tolerance : float, default 0.1
        Allowable relative deviation from nominal pitch:
        :math:`|\\Delta d - d_{\\mathrm{nom}}| \\le \\epsilon \\cdot d_{\\mathrm{nom}}`.
        Must be non-negative.
    strict_linear : bool, default False
        If ``True``, raises :class:`ValueError` if the probe contacts do not conform to a
        linear geometry within tolerance.
    stagger_tolerance_um : float, default 100.0
        Maximum lateral extent, in micrometers (:math:`\\mu\\mathrm{m}`), that contacts may
        span perpendicular to the shaft axis while still counting as a single linear shaft.
        Standard staggered / zig-zag multi-column shafts sit well inside this bound; a
        planar grid or a scattered arrangement does not. Must be non-negative and finite.

    Returns
    -------
    ProbeGeometry
        Extracted contact geometry dataclass with positions in :math:`\\mu\\mathrm{m}`.

    Raises
    ------
    ValueError
        If units are unknown or unsupported, coordinates contain NaNs/infinities,
        duplicate coordinates are detected, table is empty, multiple probes are present
        without specifying ``probe_name``, the specified probe is not found, or
        ``strict_linear=True`` on non-linear geometry.
    TypeError
        If ``electrodes_table`` is not an NWB electrodes table, a pandas DataFrame or an
        ``(n_channels, 3)`` coordinate array.
    """
    if pitch_tolerance < 0.0 or not np.isfinite(pitch_tolerance):
        raise ValueError(f"pitch_tolerance must be a non-negative finite float, got {pitch_tolerance}")

    if stagger_tolerance_um < 0.0 or not np.isfinite(stagger_tolerance_um):
        raise ValueError(
            f"stagger_tolerance_um must be a non-negative finite float, got {stagger_tolerance_um}"
        )

    units_norm = str(units).strip().lower()
    if units_norm not in _DEPTH_UNIT_SCALES:
        raise ValueError(
            f"Unsupported coordinate units '{units}'. Supported units: {sorted(_DEPTH_UNIT_SCALES.keys())}"
        )
    scale = _DEPTH_UNIT_SCALES[units_norm]

    coords_um, channel_ids, resolved_probe_name = _parse_probe_coords(
        electrodes_table, probe_name, scale
    )
    n_channels = coords_um.shape[0]
    if n_channels == 1:
        return ProbeGeometry(
            contact_positions=coords_um,
            channel_ids=channel_ids,
            nominal_pitch=None,
            pitch_tolerance=pitch_tolerance,
            is_linear=True,
            is_uniform=True,
            linear_order=np.array([0], dtype=int),
            orientation=None,
            probe_name=resolved_probe_name,
            units="um",
            stagger_um=0.0,
            is_staggered=False,
        )

    unit_orientation, linear_order, sorted_proj, stagger_um = _fit_probe_shaft_axis(coords_um)
    nom_pitch_um, is_linear, is_uniform, is_staggered = _check_probe_linearity_and_uniformity(
        sorted_proj,
        stagger_um,
        n_channels=n_channels,
        scale=scale,
        nominal_pitch=nominal_pitch,
        pitch_tolerance=pitch_tolerance,
        strict_linear=strict_linear,
        stagger_tolerance_um=stagger_tolerance_um,
    )

    return ProbeGeometry(
        contact_positions=coords_um,
        channel_ids=channel_ids,
        nominal_pitch=nom_pitch_um,
        pitch_tolerance=pitch_tolerance,
        is_linear=is_linear,
        is_uniform=is_uniform,
        linear_order=linear_order,
        orientation=unit_orientation,
        probe_name=resolved_probe_name,
        units="um",
        stagger_um=stagger_um,
        is_staggered=is_staggered,
    )


