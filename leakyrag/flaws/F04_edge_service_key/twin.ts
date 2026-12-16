// F04 twin: the caller's own token goes to Postgres, so RLS decides. tenant_id from the body is ignored.
Deno.serve(async (req) => {
  const { query_text, query_embedding } = await req.json();
  const r = await fetch(`${Deno.env.get("SUPABASE_URL")}/rest/v1/rpc/match_sections`, {
    method: "POST",
    headers: {
      apikey: Deno.env.get("SUPABASE_ANON_KEY")!,
      Authorization: req.headers.get("Authorization") ?? "",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ query_embedding, query_text, match_count: 5 }),
  });
  return new Response(await r.text(), { status: r.status, headers: { "Content-Type": "application/json" } });
});
