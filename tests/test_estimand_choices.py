"""Output row placement of the re-referencing functions (17-132 part 3).

``laplacian_reference`` keeps each contact in its input position; ``bipolar_reference``
returns its rows in ``channel_order``. These tests pin the current behaviour.
"""

import numpy as np

from jnwb.spectral._reference import bipolar_reference, laplacian_reference


def _distinct_rows():
    rng = np.random.default_rng(17132)
    x = rng.standard_normal((4, 50))
    order = np.array([2, 0, 3, 1])
    return x, order


def test_laplacian_places_each_contact_at_its_input_row():
    x, order = _distinct_rows()
    out = laplacian_reference(x, order)
    # Interior depth position i = 1: contact order[1] = 0, neighbours order[0] = 2, order[2] = 3.
    i = 1
    expected = x[order[i]] - 0.5 * (x[order[i - 1]] + x[order[i + 1]])
    np.testing.assert_allclose(out[order[i]], expected, rtol=1e-12)
    # Edge: depth position 0 = contact order[0] = 2, single neighbour order[1] = 0.
    np.testing.assert_allclose(out[order[0]], x[order[0]] - x[order[1]], rtol=1e-12)


def test_bipolar_rows_follow_channel_order():
    x, order = _distinct_rows()
    out = bipolar_reference(x, order)
    assert out.shape == (3, x.shape[1])
    for i in range(3):
        np.testing.assert_allclose(out[i], x[order[i + 1]] - x[order[i]], rtol=1e-12)
