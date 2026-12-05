### Result records

- `jnwb.Result(question, statistics, provenance, lineage)`: An immutable analysis output that
  carries its question, provenance and lineage; it cannot be built without all four.
  `to_dict()` returns a plain nested `dict` and converts no value, so `json.dumps` of NumPy
  statistics needs a hook such as `lambda o: o.tolist()`.
- `jnwb.Provenance(software_version, backend, timestamp, random_seed, git_commit, parameters, environment)`:
  What ran. `jnwb_version` and `jnwb_path` are read from the executing package and cannot be
  passed; `software_version` is the caller's claim, and `version_claim_matches_execution` says
  whether the two agree (when False, it names a version that did not run, and that is reported as a failure).
- `jnwb.Lineage(source_type, source_id, parents, operation)`: Where an output came from: its
  source, the identifiers of its parents and the operation that made it. No field or method of `Result`, `Provenance` or `Lineage` holds a verdict, and a request to call a result correct from its record or an audit count is declined.
- `jnwb.ExecutionRecord(device, n_jobs)`: Names what ran where: the device string the backend resolved and the worker count the parallel loop ran with, held beside a result by the caller. The record selects nothing.
- `jnwb.cache_key(name, inputs, params)`: Builds the hex key for one operation from its name, inputs, and parameters, mixed with the jnwb version, so keys across versions never collide.
- `jnwb.cache_store(cache_dir, key, value)`: Saves one array, scalar, dict, list, or tuple under `key` in `cache_dir` as an `.npz` archive via atomic temp-file rename. Refuses values that would not load back equal: NumPy scalars or non-str dict keys raise `TypeError`; ints beyond int64, bytes holding NUL, or strs ending in NUL raise `ValueError`.
- `jnwb.cache_load(cache_dir, key)`: Reads the value stored under `key` in `cache_dir`, or `None` when absent or stale (stored key or version differs).
- `jnwb.cache_clear(cache_dir)`: Removes entries `cache_store` wrote directly under `cache_dir` and returns the removal count.
