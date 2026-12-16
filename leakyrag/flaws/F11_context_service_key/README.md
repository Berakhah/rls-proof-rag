# F11: the context builder reads with the service key

- **Mechanism:** search obeys RLS, then the answer step adds the documents pinned in the request and
  reads them with the service key. Any document id in the request ends up in the LLM's context.
  Re-reading only documents that the search returned would not leak in this schema, because a chunk
  is readable only if its document is.
- **Path:** LLM context. Judged by canary tokens in the assembled text; no LLM runs.
- **Twin:** context comes only from `match_sections` rows.
- **Expected:** finding F-CONTEXT-BYPASS; static S10.
- **Source:** https://supabase.com/docs/guides/api/api-keys
