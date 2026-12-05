"""Regression tests for 19-13 Lane C complexity and bug fixes."""
from __future__ import annotations

import numpy as np
import pytest

from jnwb.unit_quality import waveform_spread


def test_waveform_spread_flat_after_channel_zero_raises_value_error():
    """Raise ValueError when every site left after dropping channel 0 has zero amplitude."""
    w = np.zeros((4, 30), dtype=float)
    w[0, 10] = -100.0
    w[0, 15] = 20.0
    with pytest.raises(ValueError, match="zero amplitude"):
        waveform_spread(w, site_spacing_um=20.0)
