### Repository path roots

- `jnwb.paths.describe()`: Configured data roots and resolution state for a **project**
  checkout, not a substitute for `jnwb.inspect(path_or_nwb)`.
- `jnwb.nwb_fingerprint(path, *, groups=None, include_attrs=True, chunk_bytes=8388608)`: Streaming SHA-256 content fingerprint over HDF5 groups and attributes; copies keep the fingerprint while dataset or attribute edits change it, and bare string `groups` raises `TypeError`.
