# F11: the context builder reads with the service key

- **Mechanism:** search obeys RLS, then the answer step adds the documents pinned in the request and
  reads them with the service key. Any document id in the request ends up in the LLM's context.
  Re-reading only documents that the search returned would not leak.
- **Fixed schema:** that holds because a chunk is readable if and only if its document is.
- **Code:** the probe runs the app's own answer step (app.retrieve.retrieve, app.answer.context). The flaw is the builder in flaw.py, picked by "pinned_documents": "service_role" in settings.json.
- **Path:** LLM context. Judged by canary tokens in the assembled text; no LLM runs.
  Only canary sections are looked for in the text. A caller whose search is refused gets no
  context, so those probes are reported as denied.
- **Twin:** context comes only from `match_sections` rows.
- **Expected:** finding F-CONTEXT-BYPASS; static S10.
- **Source:** https://supabase.com/docs/guides/api/api-keys
