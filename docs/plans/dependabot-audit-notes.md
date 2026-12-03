# Dependabot audit: raw evidence

> Companion to [dependabot-audit.md](./dependabot-audit.md). Collected 2026-12-03 with read-only `gh` (token scope: maintain/push on `diffbot-python`, not admin). The `gh` invocations below are the exact ones used; outputs are trimmed. No secrets appear here; job-definition JSON from logs is omitted.

## 1. Config presence and history

```sh
gh api repos/diffbot/<r>/contents/.github/dependabot.yml --jq .content | base64 -d
gh api "repos/diffbot/<r>/commits?path=.github/dependabot.yml"
```

| Repo | Commit | Date (UTC) | Message |
| --- | --- | --- | --- |
| ai-sdk | da4d727 | 2026-11-28 05:48 | Add Dependabot config for Diffbot packages and GitHub Actions |
| langchain-diffbot-typescript | 448dcff | 2026-11-28 05:48 | same |
| diffbot-pi | 7dfa7b7 | 2026-11-28 05:48 | same |
| langchain-diffbot | 43404cb | 2026-11-28 05:48 | same |
| diffbot-mcp | bb779ef | 2026-11-28 05:48 | same |
| dify-diffbot | 9bd3fe4 | 2026-11-28 05:48 | same |
| diffbot-skills | b700179 | 2026-11-28 05:48 | Add Dependabot config for GitHub Actions |
| diffbot-typescript | 62a78ca | 2026-11-28 05:48 | same |
| diffbot-python | d12c72e | 2026-11-28 05:48 | same |

All files have the same header comment ("Diffbot-owned packages and GitHub Actions only, kept low-noise. Floor rule: …"). Each package ecosystem is `weekly`/`monday`, has `open-pull-requests-limit: 5`, `versioning-strategy: increase-if-necessary`, an `allow` list (`@diffbot/*` or `diffbot`), and a `diffbot` group. `github-actions` is `monthly`, has `open-pull-requests-limit: 2`, and a `github-actions` group `"*"`. `langchain-diffbot-typescript` uses `directories:` (4 entries) with `group-by: dependency-name` inside the `diffbot` group. Directories: `dify-diffbot` pip uses `/diffbot`. Comments in `diffbot-mcp` and `dify-diffbot` already note the deploy-on-merge and two-file exact-pin cautions.

## 2. Dependabot runs (dynamic workflow)

```sh
gh api repos/diffbot/<r>/actions/workflows --jq '.workflows[] | select(.path|test("dependabot"))'
gh api "repos/diffbot/<r>/actions/workflows/<id>/runs?per_page=20"
```

(`gh run list --workflow dependabot-updates` does not find the dynamic workflow by name, so use the workflow id.)

| Repo | Workflow id | Total runs | Runs (UTC, conclusion) |
| --- | --- | --- | --- |
| ai-sdk | 433456745 | 6 | 11-28 ×4 ✅ (npm ×2, actions ×2) · npm 11-30 14:23 ✅ · actions 12-01 14:51 ✅ |
| langchain-diffbot-typescript | 433456631 | 6 | 11-28 ×4 ✅ · npm "in /., /examples/company-research, /examples/dql-explorer, /fixtures/worker" 11-30 13:56 ✅ · actions 12-01 ✅ |
| diffbot-pi | 433456757 | 6 | 11-28 ×4 ✅ · npm 11-30 05:55 ✅ · actions 12-01 05:45 ✅ |
| langchain-diffbot | 433456714 | 6 | **uv 11-28 06:01 ❌ ×2** · actions 11-28 ×2 ✅ · **uv 11-30 18:47 ✅** · actions 12-01 19:11 ✅ |
| diffbot-mcp | 433456782 | 7 | pip 11-28 ×2 ✅ · actions 11-28 ×2 ✅ · pip 11-30 ✅ · actions 12-01 ×2 ✅ (one is a PR refresh "for actions/checkout, burnett01/rsync-deployments, sigstore/cosign-installer, astral-sh/setup-uv, actions/setup-python") |
| dify-diffbot | 433456679 | 6 | pip `/diffbot` 11-28 ×2 ✅ · actions 11-28 ×2 ✅ · pip 11-30 ✅ · actions 12-01 ✅ |
| diffbot-skills | 433456663 | 3 | actions 11-28 ×2 ✅ · 12-01 ✅ |
| diffbot-typescript | 433456684 | 3 | actions 11-28 ×2 ✅ · 12-01 ✅ |
| diffbot-python | 283747365 (+ 283746242 "Dependency Graph") | 18 | actions 11-28 ✅, 12-01 ✅. Before: pip `requests` 2026-05-26 ❌; uv `pytest` / `anyio` 2026-06-12 → 10-26 ❌ ×13; uv `certifi` 2026-10-26 04:03 ✅ (opened PR #9) |

2026-11-30 is a Monday (weekly schedule), and 2026-12-01 is the first monthly slot.

### 2.1 `langchain-diffbot` uv failure (run 46114724232)

```sh
gh run view 46114724232 --repo diffbot/langchain-diffbot --log-failed
```

```
ERROR <job_1735797879> Error during file fetching; aborting: The following path based dependencies could not be retrieved: "langchain-core" at /pyproject.toml, "langchain-tests" at /pyproject.toml
| path_dependencies_not_reachable | "\"langchain-core\" at /pyproject.toml", ...
##[error]Dependabot encountered an error performing the update
```

Fix commit: `930ef78` 2026-11-29 23:17 "Remove the [tool.uv.sources] table so Dependabot can run (#8)". Current `pyproject.toml` has no `[tool.uv.sources]` and keeps `diffbot>=3.4.0,<4`, `langchain-core>=1.0,<2.0`, and dev `langchain-tests>=1.0,<2.0`.

### 2.2 `diffbot-python` old uv failures (run 40274317551, 40299670596)

These are security-update jobs (`"command":"security"` in the job definition), not version updates:

```
Handled error whilst updating pytest: dependency_file_not_resolvable
error: No solution found when resolving dependencies for split (markers: python_full_version == '3.9.*')
cause: Because the requested Python version (>=3.9) does not satisfy Python>=3.10 and pytest==9.0.3 depends on Python>=3.10 ...
```

`anyio` failed the same way.

## 3. Dependabot PRs and branches

```sh
gh pr list --repo diffbot/<r> --author app/dependabot --state all --limit 20
gh api repos/diffbot/<r>/branches --paginate --jq '.[].name | select(startswith("dependabot"))'
```

| Repo | PRs | `dependabot/*` branches |
| --- | --- | --- |
| ai-sdk | #7 MERGED (actions, 3 updates) | — |
| langchain-diffbot-typescript | #9 MERGED (actions, 5) | — |
| diffbot-pi | #6 MERGED (actions, 2) | — |
| langchain-diffbot | **#9 OPEN** 2026-11-30 "bump diffbot from 3.4.0 to 3.4.1 in the diffbot group" (files: `uv.lock` only; checks lint+typing, unit py3.10, py3.13 ✅; MERGEABLE) · #7 MERGED (actions, 4) | `dependabot/uv/diffbot-e8b783c7d2` |
| diffbot-mcp | **#11 OPEN** 2026-11-28 "Bump the github-actions group with 5 updates" (files: `.github/workflows/{main,mcpb,publish-mcp-registry,release,tests}.yml`; checks validate, pytest 3.10/3.12, check ✅, release skipped; MERGEABLE; updated 12-01) | `dependabot/github_actions/github-actions-b1d8d6e90e` |
| dify-diffbot | #7 MERGED (actions, 4) | — |
| diffbot-skills | #4 MERGED (actions, 3) | — |
| diffbot-typescript | #11 MERGED (actions, 3) | — |
| diffbot-python | #17 MERGED (actions, 4) · #9 CLOSED 2026-10-26 (certifi 2026.5.20 → 2026.10.19, uv) · #7 CLOSED 2019-11-04 (requests, pip) | **`dependabot/uv/certifi-2026.10.19`** (stale) |

`diffbot-mcp` `.github/workflows/main.yml` has `on: push: branches: [main]` with a `deploy` job. `mcpb.yml`, `tests.yml`, and `version-check.yml` also run on push to `main`.

## 4. Why "no PR" is correct for most package jobs

| Package | Latest (2026-12-03) | Repo ranges |
| --- | --- | --- |
| `diffbot` (PyPI) | 3.4.1 | langchain-diffbot `>=3.4.0,<4` (lock was 3.4.0 → PR #9) · diffbot-mcp `>=3.4.1,<4` · dify-diffbot `==3.4.1` (requirements.txt line 2, pyproject.toml line 9) · diffbot-skills Markdown `'diffbot>=3.4.0,<4'` |
| `@diffbot/typescript` (npm) | 0.6.0 (`latest` and `next`) | ai-sdk, diffbot-pi, langchain-diffbot-typescript (root peer + dev, fixtures/worker, both examples): all `^0.6.0` |

## 5. Security side and access limits

```sh
gh api "repos/diffbot/<r>/dependabot/alerts?state=open" --jq length
gh api repos/diffbot/<r> --jq .security_and_analysis
```

- Alerts: 8 repos returned `0`. `diffbot-python` returned `403 "Dependabot alerts are disabled for this repository."`
- `security_and_analysis`: `langchain-diffbot-typescript` and `diffbot-typescript` show `dependabot_security_updates: disabled` (secret scanning disabled too). The other 7 return `null` (needs admin).
- Token: `permissions` on `diffbot-python` = maintain/push/triage/pull, not admin. `orgs/diffbot/repos` shows 67 repos, 0 private.
- `repos/diffbot/diffbot-dev-docs` → 404 (local-only repo; not read).
- No browser, so the Insights → Dependency graph → Dependabot UI was not opened. The Actions-run API above shows the same jobs.

## 6. Other org repos (not in scope)

Active since 2026-09 and without `dependabot.yml`: `codegpt-pi` ("CodeGPT provider for Pi"), `code-gpt-docs` ("Docusaurus page"). `diffbot-openclaw` was deliberately not inspected (standing policy).
