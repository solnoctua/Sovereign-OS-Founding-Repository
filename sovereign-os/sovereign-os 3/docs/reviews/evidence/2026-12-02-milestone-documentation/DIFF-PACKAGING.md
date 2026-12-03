# Lossless reviewed-diff packaging

The original reviewer-owned diff byte streams contain patch context whitespace and Git header tabs. Publishing them as raw text can make repository whitespace checks flag the representation. These two `.diff.gz` files preserve the exact original bytes with deterministic gzip metadata; no review finding, input hash, status or source claim changes.

`diff-packaging-provenance.json` records compressed and original SHA-256 hashes and exact roundtrip verification. Keep all other review files unchanged. The original artifact manifests still identify the uncompressed names and hashes by design.

To reconstruct a selected diff outside the repository, decompress it into a newly chosen scratch file, then compare its SHA-256 to the original hash in the provenance. For example, Python's `gzip.decompress(Path(encoded_path).read_bytes())` returns the original bytes; inspect those bytes or save them only to your explicit scratch destination. Do not overwrite repository source files or apply the patch automatically.

Raw originals and original review artifacts remain unchanged in the reviewer workspace. This packaging grants no merge, data, spending or runtime authorization.
