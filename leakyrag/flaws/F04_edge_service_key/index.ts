// F04: reads with the service key, which skips RLS, and trusts tenant_id from the request body.
// The caller is signed in, but nothing checks which tenant the caller belongs to.
Deno.serve(async (req) => {
  const { tenant_id, query_text } = await req.json();
  const key = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
  const q = new URLSearchParams({
    select: "id,content",
    tenant_id: `eq.${tenant_id}`,
    fts: `wfts(english).${query_text}`,
    limit: "5",
  });
  const r = await fetch(`${Deno.env.get("SUPABASE_URL")}/rest/v1/document_sections?${q}`, {
    headers: { apikey: key, Authorization: `Bearer ${key}` },
  });
  return new Response(await r.text(), { status: r.status, headers: { "Content-Type": "application/json" } });
});
