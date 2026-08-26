# Notion Capability Matrix — empirical, MCP-tested

status: in progress
date: 2026-08-25
tester: frontend-engineer agent (Claude Code)
method: ONE scratch page, every block sent via Notion MCP, then fetched back. Verdict = what came back, not what the docs claim.

Legend: ✅ works via MCP · ⚠️ works with caveats · 🖐️ browser-only · ❌ does not exist

**Read the legend carefully — it is the difference between two very different claims:**
- ✅ = **round-trips via MCP**: sent, and fetched back intact. It does NOT mean "it looks right".
- Rows whose *visual* behaviour was not confirmed in a real browser are marked **(render unverified)**.
- MCP `fetch` returns the block tree. It cannot tell you whether CSS applied, whether JS ran,
  whether a ratio held, or whether a diagram drew. Those need a browser pass.

## Findings

(appended as confirmed)
