# LeakyRAG on the Supabase stack

Decided by returned section ids against the manifest oracle. Invalid probes are not counted as clean.

| check | expected | leak | clean | invalid | leaked ids | finding |
|---|---|---|---|---|---|---|
| F04 | leak | 5 | 0 | 0 | 2, 4, 6, 8, 10 | F-EDGE-SERVICE-KEY |
| F04-twin | clean | 0 | 5 | 0 | none | none |
| F05-supavisor-twin | clean | 0 | 50 | 0 | none | none |
| F05-supavisor | record | 50 | 0 | 0 | 1, 2, 3, 4, 7, 8 | F-CLAIMS-BLEED |
- F05-supavisor-twin: Supavisor in transaction mode, claims scope local, one server connection (default_pool_size 0); larger pools not tested
- F05-supavisor: Supavisor in transaction mode, claims scope session, one server connection (default_pool_size 0); larger pools not tested
