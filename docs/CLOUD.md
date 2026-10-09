# Working in a Claude Code cloud session

You can run this repo in Claude Code on the web (claude.ai/code) as well as locally. A cloud session
can edit, test and open pull requests. It cannot reach your machine, your keychain or a private
network, so live testing and releases stay local.

## Set up the cloud environment (once, in claude.ai/code)

1. **Repository:** `IamABS3C/abstract-cloud-onboarding`.
2. **Network access:** *Trusted*. It covers PyPI, npm and GitHub, which the setup needs.
3. **Environment variables:** none are needed for code work. To run the publish gate in the session,
   add `LEAK_NAME_PATTERNS` with the restricted-name list. Anyone who uses this environment can read
   its variables, so only add it to an environment you alone use. CI runs the same gate with its own
   secret on every pull request.
4. **Setup script:** none is needed. `.claude/settings.json` runs `scripts/cloud-setup.sh` at the start
   of every cloud session (it checks `CLAUDE_CODE_REMOTE=true`, so it does nothing locally). It installs
   the Python tools into `.venv`, the app's packages, and shellcheck.

## What works where

| Work | Cloud session | Local |
|---|---|---|
| Edit guides, templates, the app; `generate`, `validate`, pytest, `pnpm test`, typecheck, build | Yes | Yes |
| Open a branch and a pull request | Yes, through Claude's GitHub app | Yes |
| Full lint (cfn-guard, bicep, ARM-TTK, terraform, tflint) | No; CI runs it on the pull request | Yes, with the dev container |
| QA1 (needs Tailscale), the `abstract-api` MCP (keychain) | No | Yes |
| AWS (SSO), Azure (`az login`), Google Cloud (`gcloud auth login`) tests | No | Yes |
| `pnpm release` and `scripts/publish-mirror.sh --push` | No | Yes |

## Moving work between the two

- Start a cloud session from your terminal: `claude --cloud "<the task>"`.
- Bring a cloud session back to your terminal: `claude --teleport <session-id>`. It checks out the
  session's branch locally.
- A cloud session starts fresh: it reads this repo's `CLAUDE.md`, not your local memory. Put what it
  needs in the task, or in the repo.
