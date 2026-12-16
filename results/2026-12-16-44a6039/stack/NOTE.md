# How this stack run was made

This run used the code at commit 44a6039 with a small uncommitted driver. The driver moved every
`543xx` port to `553xx` and port `8083` to `18083`, because another local Supabase stack held the
standard ports. It then called `leakyrag.stack.main()` unchanged. The CI job `leakyrag-stack` runs
the same code on the standard ports.
