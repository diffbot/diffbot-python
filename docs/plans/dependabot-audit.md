# Dependabot audit across Diffbot library repos: plan and findings

> **Status:** plan only, plus read-only findings as of **2026-12-03**. **Audience:** the implementer (🛠) and Andrew (🅰).
> This PR changes no `.github/dependabot.yml`, opens no fix PRs, merges nothing, and sets up no monitoring. Every fix below is a later milestone that needs Andrew's go.
> Raw commands and trimmed outputs: [dependabot-audit-notes.md](./dependabot-audit-notes.md).

Legend: 🅰 Andrew must act or approve · 🛠 implementer

---

## 0. TL;DR

- **Healthy.** All 9 in-scope repos have `.github/dependabot.yml` on `main`. Each file was added in one commit at 2026-11-28 05:48 UTC (the 2026-11-27 approval), and all 9 match the intended shape: weekly Monday package updates allow-listed to Diffbot packages, `increase-if-necessary`, limit 5, a `diffbot` group, and monthly grouped `github-actions` with limit 2. The latest Dependabot run in every repo **succeeded**: npm, pip, uv, and the 2026-12-01 monthly actions run.
- **The `langchain-diffbot` uv job was broken and is now fixed.** Its first two uv runs (2026-11-28) failed with `path_dependencies_not_reachable` for `langchain-core` and `langchain-tests`, the predicted `[tool.uv.sources]` problem. PR #8 (`930ef78`, 2026-11-29) removed that table. The next uv run (2026-11-30) succeeded and opened **PR #9** (`diffbot` 3.4.0 → 3.4.1, `uv.lock` only, floor unchanged, CI green). **No pip fallback is needed.**
- **Two Dependabot PRs are open and waiting on Andrew.** `langchain-diffbot#9` (uv lock bump) and `diffbot-mcp#11` (actions group, 5 updates). **Caution:** `diffbot-mcp#11` edits `.github/workflows/main.yml`, and any push to `main` there deploys `mcp.diffbot.com`. Merging it is a deploy.
- **Leftover in `diffbot-python`.** Branch `dependabot/uv/certifi-2026.10.19` still exists, although its PR #9 was closed on 2026-10-26. It came from **security-update** jobs that ran before the actions-only config. Most of those uv jobs failed (`dependency_file_not_resolvable`: `requires-python >=3.9` vs pytest 9.0.3 / anyio needing 3.10). The Dependabot alerts API now says alerts are **disabled** for this repo, and no uv job has run since 2026-10-26. Deleting the branch is a later, Andrew-approved cleanup.
- **Unverified (still to watch):**
  - `dify-diffbot`'s exact pin. It will only be exercised on the next SDK release: does one PR change both `requirements.txt` and `pyproject.toml`?
  - `langchain-diffbot-typescript`'s `group-by: dependency-name` across 4 directories. Runs succeed, but there has been no `@diffbot/typescript` release since the config landed, so no PR yet.
  - Security-update and alert settings for 7 of 9 repos. These need admin access; the token can't read them.
- **Fixes that should follow (all later, all gated):** delete the stale `diffbot-python` branch; add a note to the `langchain-diffbot` repo docs that `[tool.uv.sources]` must stay out; decide the security-updates and alerts policy; a one-off check after the next SDK release. **No config edits are needed today.**
- **For Andrew:** merge or close the two open PRs when convenient (no watcher, per policy). Answer the questions in §6.

---

## 1. Method

The method is the same for each repo. Steps marked *UI* need a browser and maintainer/admin access. Every other step uses read-only `gh`.

| Step | How | What "pass" looks like |
| --- | --- | --- |
| 1. Config exists on default branch | `gh api repos/diffbot/<r>/contents/.github/dependabot.yml` | File present, `version: 2` |
| 2. Config matches policy | Diff against the canonical shape (§4). Check ecosystem names, `directory`/`directories`, `schedule`, `allow`, `groups` (`group-by`), `versioning-strategy`, `open-pull-requests-limit`. Ecosystem keys and options from (G1) | No typos. Only Diffbot packages and `github-actions` |
| 3. Config history | `gh api 'repos/diffbot/<r>/commits?path=.github/dependabot.yml'` | Matches what was approved |
| 4. Jobs actually run | Dependabot runs as a dynamic Actions workflow `dynamic/dependabot/dependabot-updates` (G3). `gh api repos/diffbot/<r>/actions/workflows` → id → `gh api repos/diffbot/<r>/actions/workflows/<id>/runs` | One run per ecosystem/directory after the config merge, then on schedule. Latest `success` |
| 5. Failure diagnosis | `gh run view <id> --repo diffbot/<r> --log-failed`, then read the `Errors` table (error type + message) | Error type explains the failure |
| 5b. *UI* | Insights → Dependency graph → Dependabot → *Recent update jobs* → *view logs* (G2). "Check for updates" re-runs a version-update job (G4) | Same as above. Use it to re-trigger after a fix |
| 6. Output | `gh pr list --repo diffbot/<r> --author app/dependabot --state all` and `gh api repos/diffbot/<r>/branches --paginate` (filter `dependabot/`) | PRs only for allow-listed deps. No orphaned branches |
| 7. "No PR" is correct | Compare the manifest range with the latest release (`pypi.org/pypi/diffbot/json`, `registry.npmjs.org/@diffbot%2ftypescript`) | Range already admits latest → no PR expected (`increase-if-necessary`, G1) |
| 8. Security side | `gh api repos/diffbot/<r>/dependabot/alerts` and `gh api repos/diffbot/<r> --jq .security_and_analysis` (admin) | State recorded. Separate from version updates (G5) |

Doc facts used (G1–G5 in §7):

- Supported ecosystems include `uv` and `pip`. `increase-if-necessary` is supported for npm, pip, and uv.
- `open-pull-requests-limit` defaults to 5 and does not apply to security updates, which have a fixed limit of 10.
- Version updates get a default **3-day cooldown**, which does not apply to security updates.
- `group-by: dependency-name` produces "a single pull request for each dependency update across all specified directories". All directories must use the same ecosystem, and it applies to version updates only.
- `allow` supports `*` wildcards.

---

## 2. Current findings (2026-12-03)

All 9 repos are public. Config commit for every repo: 2026-11-28 05:48 UTC, one commit, unchanged since.

| Repo | Config on `main` | Ecosystems (dir) | Latest Dependabot runs | Dependabot PRs | Errors / notes |
| --- | --- | --- | --- | --- | --- |
| `ai-sdk` | ✅ `da4d727` | npm `/`, actions `/` | npm 11-30 ✅, actions 12-01 ✅. 6/6 runs success | #7 actions merged | None. `^0.6.0` = latest `@diffbot/typescript` 0.6.0, so no npm PR expected |
| `langchain-diffbot-typescript` | ✅ `448dcff` | npm `/`, `/fixtures/worker`, `/examples/company-research`, `/examples/dql-explorer` (`group-by: dependency-name`), actions | npm (all 4 dirs in one job) 11-30 ✅, actions 12-01 ✅. 6/6 success | #9 actions merged | None. All 4 manifests `^0.6.0`. `group-by` not exercised yet. `dependabot_security_updates: disabled` |
| `diffbot-pi` | ✅ `7dfa7b7` | npm `/`, actions | npm 11-30 ✅, actions 12-01 ✅. 6/6 success | #6 actions merged | None |
| `langchain-diffbot` | ✅ `43404cb` | **uv** `/`, actions | uv 11-30 ✅. **uv 11-28 ❌ ×2**. actions ✅ | **#9 open**: `diffbot` 3.4.0→3.4.1 (uv.lock only, CI green, mergeable). #7 actions merged | 11-28: `path_dependencies_not_reachable` (`langchain-core`, `langchain-tests`). Fixed by #8 (removed `[tool.uv.sources]`). pyproject floor stays `diffbot>=3.4.0,<4`, which is correct under the floor rule |
| `diffbot-mcp` | ✅ `bb779ef` | pip `/` (no lockfile), actions | pip 11-30 ✅, actions 12-01 ✅. 7/7 success | **#11 open**: actions group, 5 updates (checkout, rsync-deployments, cosign-installer, setup-uv, setup-python). CI green | ⚠️ #11 touches `main.yml`, and `main.yml` deploys on push to `main`. `diffbot>=3.4.1,<4` = latest, so no pip PR |
| `dify-diffbot` | ✅ `9bd3fe4` | pip `/diffbot`, actions | pip 11-30 ✅, actions 12-01 ✅. 6/6 success | #7 actions merged | `diffbot==3.4.1` in both `diffbot/requirements.txt` and `diffbot/pyproject.toml` = latest. Two-file update unverified until the next SDK release |
| `diffbot-skills` | ✅ `b700179` | actions only | 12-01 ✅. 3/3 success | #4 actions merged | Markdown pins `'diffbot>=3.4.0,<4'` (SKILL.md files, README) already admit 3.4.1, so no hand bump needed |
| `diffbot-typescript` | ✅ `62a78ca` | actions only | 12-01 ✅. 3/3 success | #11 actions merged | `dependabot_security_updates: disabled` |
| `diffbot-python` | ✅ `d12c72e` | actions only | actions 12-01 ✅. 2 runs since config | #17 actions merged. #9 (certifi, uv) closed 2026-10-26. #7 (2019, pip) closed | **Stale branch `dependabot/uv/certifi-2026.10.19`.** 15 security-update jobs (`"command":"security"`) ran 2026-05-26 → 10-26, 14 failed (`dependency_file_not_resolvable`, py3.9 split). Alerts API: **403 "Dependabot alerts are disabled for this repository"** |

Out of scope, recorded only: `diffbot-openclaw` (left alone by policy, not inspected). `codegpt-pi` and `code-gpt-docs` have no `dependabot.yml`; they are not in the 2026-11-27 list (Q5).

### 2.1 What was blocked

- **Insights UI** (Dependency graph → Dependabot tab): no browser in the sandbox. The Actions-run API gave the same job history and logs, so nothing material is missing.
- **`security_and_analysis`**: visible for only 2 repos (`langchain-diffbot-typescript`, `diffbot-typescript`, both with security updates disabled). It returned `null` for the other 7, because the token has maintain, not admin.
- **Dependabot alerts:** `0` open for 8 repos (so alerts are enabled there). `diffbot-python` returned 403 because alerts are disabled.
- **`diffbot-dev-docs`** (`docs/conventions/dependabot.md`): not in this checkout, and `diffbot/diffbot-dev-docs` returns 404 (local-only, as expected). This audit relies on the policy in the task and the live configs.

---

## 3. Gaps and recommended fixes (later milestones, not this run)

| # | Gap | Recommended fix | Priority |
| --- | --- | --- | --- |
| F1 | `diffbot-python` stale branch `dependabot/uv/certifi-2026.10.19` (PR closed 2026-10-26) | Delete the branch. No config change: the actions-only config is right, and the uv jobs were security updates, not version updates | Low, 🅰 go |
| F2 | `langchain-diffbot` uv job depends on `[tool.uv.sources]` staying out of `pyproject.toml` | Add a one-line comment in `pyproject.toml` or the contributing doc: "no out-of-repo path sources; it breaks Dependabot uv". **Do not** switch to pip: uv works, and pip would stop relocking `uv.lock`. Keep the pip fallback documented only as a contingency | Low |
| F3 | Security updates and alerts are inconsistent: alerts disabled on `diffbot-python`; security updates disabled on at least 2 repos; unknown on 6 | Andrew decides the policy (Q3). If enabled on `diffbot-python`, expect the old py3.9 resolution failures to come back. They need either a `requires-python` decision or `ignore` entries, which belong in a separate SDK decision | Andrew's call |
| F4 | Open PRs `langchain-diffbot#9` and `diffbot-mcp#11` | Andrew merges or closes when convenient. For `diffbot-mcp#11`, treat merge as a production deploy (it edits the deploy workflow's actions) | 🅰 only |
| F5 | `dify-diffbot` exact pin in two files | After the next `diffbot` release, check once that the Dependabot PR edits both files. If it edits only one, consider pointing the pip job at a single source of truth (needs a design decision; don't pre-empt) | Check once |
| F6 | `group-by: dependency-name` in `langchain-diffbot-typescript` not yet exercised | After the next `@diffbot/typescript` release, check once that there is one PR covering all 4 directories | Check once |
| F7 | `diffbot-skills` Markdown `pip install` lines are invisible to Dependabot (known, accepted gap) | Hand-bump only when the floor rule triggers. Nothing needed now, since `>=3.4.0,<4` admits 3.4.1. **Do not** add a manifest | None now |
| F8 | No config typos, missing repos, or ecosystem errors found among the 9 | None | — |

---

## 4. Policy reminders

- **Allow list:** Dependabot is for Diffbot's own packages only: `@diffbot/*` on npm, `diffbot` on pip/uv. On top of that, one low-noise `github-actions` ecosystem (monthly, grouped, limit 2). It does not lockstep upstream dependencies.
- **Floor rule:** do not bump floors routinely. Raise a floor only when a fresh install would not pick up the latest version, or when a change in that repo actually needs the newer version. That is why configs use `versioning-strategy: increase-if-necessary`. `langchain-diffbot#9` shows this working: lockfile moves, floor stays `>=3.4.0`.
- **No automatic monitoring of Dependabot PRs** (Andrew, 2026-11-28). Check on them as needed. No watcher, digest routine, or babysitting worker. This audit is one-off.
- **The audit itself bumps nothing,** edits no configs, and merges nothing.
- **Leave `diffbot-openclaw` alone.**
- **No package manifest in `diffbot-skills`** just for Dependabot (script-free / Anthropic directory policy). Markdown `pip install` lines are bumped by hand if ever needed.
- **`diffbot-mcp`:** a merge to `main` deploys production. This audit doesn't change deploy behaviour.
- Canonical shape: package ecosystems `schedule.interval: weekly`, `day: monday`, `open-pull-requests-limit: 5`, `versioning-strategy: increase-if-necessary`, `allow` + `diffbot` group. `github-actions` monthly, `open-pull-requests-limit: 2`, group `github-actions` `"*"`. Default ~3-day cooldown (G1).

---

## 5. Phased milestones

| # | Milestone | Who | Exit criteria |
| --- | --- | --- | --- |
| **A0** | Read this audit; answer §6 | 🅰 | Answers recorded here |
| **A1** | Merge or close `langchain-diffbot#9` and `diffbot-mcp#11` (the latter as a deploy) | 🅰 only (no bot merges) | Both resolved |
| **A2** | Cleanup PR(s): delete the `diffbot-python` stale branch (F1); `langchain-diffbot` comment about `[tool.uv.sources]` (F2) | 🛠 prepares; 🅰 approves the branch deletion and merges | Branch gone; comment merged |
| **A3** | Security-updates and alerts settings per Q3 (admin settings, not YAML) | 🅰 (admin) | Settings consistent with the decision |
| **A4** | One-off re-check after the next `diffbot` PyPI release and the next `@diffbot/typescript` npm release (F5, F6), using the §1 method | 🛠 when asked | Findings appended to the notes file |
| — | Re-run this whole audit | 🛠 only when Andrew asks | No schedule, per policy |

---

## 6. Open questions for Andrew

1. **uv fallback:** the uv job on `langchain-diffbot` now works (after #8). OK to keep uv and keep pip only as a documented contingency if `[tool.uv.sources]` ever has to come back?
2. **Open PRs:** merge `langchain-diffbot#9` (lock-only `diffbot` 3.4.1) and `diffbot-mcp#11` (actions bump; merging deploys `mcp.diffbot.com`)? Your call and timing.
3. **Security updates and alerts:** alerts are disabled on `diffbot-python`, and security updates are disabled on at least `langchain-diffbot-typescript` and `diffbot-typescript`. Is that intended? If you want them on, the `diffbot-python` py3.9 split failures will likely recur and need a separate decision.
4. **Stale branch:** OK to delete `dependabot/uv/certifi-2026.10.19` in `diffbot-python`?
5. **Repo list:** should `codegpt-pi` (or any new repo, such as future integration packages like the AgentScope or Microsoft Agent Framework plans) get the same config when created? The default proposal: new Diffbot library repos get the canonical config in their scaffold PR.
6. **Re-proposing configs:** all 9 merged unchanged, so nothing needs re-proposing. Confirm no further changes are wanted to the canonical shape (for example, an explicit `cooldown`).

---

## 7. Sources opened

| # | Title | URL |
| --- | --- | --- |
| G1 | Dependabot options reference | https://docs.github.com/en/code-security/dependabot/working-with-dependabot/dependabot-options-reference |
| G2 | Viewing Dependabot job logs | https://docs.github.com/en/code-security/dependabot/troubleshooting-dependabot/viewing-dependabot-job-logs |
| G3 | About Dependabot on GitHub Actions runners | https://docs.github.com/en/code-security/dependabot/working-with-dependabot/about-dependabot-on-github-actions-runners |
| G4 | Troubleshooting Dependabot errors | https://docs.github.com/en/code-security/dependabot/troubleshooting-dependabot/troubleshooting-dependabot-errors |
| G5 | Configuring Dependabot security updates | https://docs.github.com/en/code-security/dependabot/dependabot-security-updates/configuring-dependabot-security-updates |
| — | GitHub REST API (contents, commits, actions runs, branches, dependabot alerts), via `gh api` | https://docs.github.com/rest |
