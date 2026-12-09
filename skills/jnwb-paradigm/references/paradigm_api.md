### Event rows

- `jnwb.resolve_interval_table(path_or_nwb, table=None)` → table name using `trials` → sole table → `AmbiguousIntervalTableError` when several tables and `table` omitted.
- `jnwb.events(path_or_nwb, table=None, code_column="codes", onset_column="start_time")` → `EventTable` with all rows from one interval table. Onsets in **seconds**.
- `jnwb.EventTable(table, path, code_column, onset_column, time_unit, codes, onsets, stop_times)`: The record `events` builds; construct one by hand only to test code that reads it. `codes` holds the column's stored values in row order, and no field carries a name for any of them.

### Epochs

- `jnwb.epoch_continuous(data, onsets, *, win_s, fs)` → `(epochs, time_axis_s)` extracting fixed-window epochs from continuous signals aligned to event onsets.
- `jnwb.EpochCollection(aligned_dataset, condition, phase, correct_only, epochs_df)`: An immutable set of trials filtered from an `AlignedDataset`, keeping each trial's identity. `condition` is the label the caller's documented mapping gives; jnwb assigns none.

### Recording structure

- `jnwb.detect_trial_cycles(epochs_df, gap_factor=10.0)` and `jnwb.assign_subblock_quartiles(epochs_df, n_quantiles=4)`: Recording-structure labels: cycle boundaries from a gap threshold, and temporal quantile buckets by `start_time` order. Both are grouping variables for `permute_labels` and `cluster_permutation_test`, not results.
