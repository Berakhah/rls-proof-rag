# F12: the low-recall "fix"

- **Mechanism:** RLS filters after the HNSW scan, so a small tenant gets too few results. Making the
  search SECURITY DEFINER returns full results by skipping RLS. This is the same mechanism as F01,
  on another function and for another reason; count them as one class when comparing tools.
- **Path:** RPC (`match_sections_vector`).
- **Twin:** SECURITY INVOKER with `hnsw.iterative_scan = relaxed_order`.
- **Expected:** finding F-RPC-BYPASS; static S01.
- **Source:** https://github.com/pgvector/pgvector#iterative-index-scans
