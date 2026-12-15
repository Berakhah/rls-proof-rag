# Note on this folder

`splinter-fixed.csv` was produced after commit `c164719`, not at it, and was added in commit
`5108f1d`. `supabase/`, `db/` and `variants/` are identical at both commits:
`git diff c164719 5108f1d -- supabase db variants` prints nothing.

`postgres_image` is null in this folder's `env.json` because local runs did not record it yet.
