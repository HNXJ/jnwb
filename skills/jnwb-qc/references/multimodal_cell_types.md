### Multimodal unit graph (PhysMAP)

Lee et al. (2026) apply the weighted-nearest-neighbor method of Hao et al. (2021) to units measured in several ways: each unit gets one weight per measure and the units are linked by the weighted affinity. `physmap` needs the `wavemap` extra (`pip install jnwb[wavemap]`) and raises `ImportError` naming it; the other two need only NumPy and SciPy. `docs/06_spikes_psth_and_onset_dynamics.md` section 7 walks through it.

- `jnwb.prepare_modality(x, *, n_components=None, scale=True)`: Centers and scales the features of one `(n_units, n_features)` measure and returns its principal-component scores. A feature equal in every unit contributes nothing; NaN and infinity are refused, never filled.
- `jnwb.modality_weights(modalities, *, n_neighbors=20, eps=1e-4)`: `(n_units, n_modalities)` weights, columns in the mapping's order, rows summing to 1. Takes a mapping of name to `(n_units, n_features)` with two or more entries over the same units.
- `jnwb.physmap(modalities, *, resolution, n_neighbors=20, knn_range=200, embedding=True, rng=...)`: Louvain `labels` (0 the largest cluster), `n_clusters`, `modularity`, `weights`, the symmetric `graph`, each unit's `neighbors`, the display-only `embedding` and the seeds used, as a `PhysMAPResult`. `resolution` is required, larger meaning fewer clusters; compare several and state the one used.
- `jnwb.PhysMAPResult(labels, n_clusters, modularity, resolution, weights, graph, embedding, neighbors, parameters)`: The frozen record `physmap` builds; read it, do not build one by hand. `labels[i]` is the cluster of input row `i`; report `parameters` with every clustering.

A cluster is a group of units with similar measures. It is not a proven cell type: naming one needs independent evidence, such as tagged units. A weight compares the measures for one unit and says nothing about how much either tells about cell type.
