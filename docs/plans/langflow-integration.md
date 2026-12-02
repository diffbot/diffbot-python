# Langflow integration for Diffbot: plan

> **Status:** plan only. Written 2026-12-02. **Audience:** the implementer (🛠) and Andrew (🅰).
> This PR adds no code, no scaffold, no package, and no published artifacts. Nothing here has been posted to `langflow-ai/langflow`, PyPI, or the Langflow Store.
> Sources, raw findings, and pages that could not be opened: [langflow-research-notes.md](./langflow-research-notes.md).
> **Revised 2026-12-02** after Andrew's decisions (see §0.1): v0.1 is 7 components (no Enhance), no SDK change, and the package name is `lfx-diffbot`.

Legend: 🅰 Andrew must act or approve · 🛠 implementer · 🅹 Jerome (only where a Diffbot API fact needs confirming)

---

## 0. TL;DR

- **Ship a Diffbot-owned Langflow Extension Bundle on PyPI.** Package `lfx-diffbot` (decided), bundle name `diffbot`, published by Diffbot from `diffbot/lfx-diffbot`. It ships an `extension.json` manifest and registers the `langflow.extensions` entry point. Langflow 1.13 documents this as the normal third-party path: `lfx extension init` → `validate` → `dev` → publish to PyPI → users run `uv pip install lfx-diffbot` and restart. No core PR is needed to ship.
- **The package layout copies Langflow's own standalone bundles** (`src/bundles/exa`, which is `lfx-exa`). Saved flows then reference `ext:diffbot:<Class>@official`. If Langflow later hosts the bundle upstream under the same bundle name, existing flows keep working.
- **v0.1 = 7 read-only, synchronous components in one `diffbot` bundle:** Web Search, Page Extract, Organization Search, Person Search, News Search, KG DQL Query, LLM Ask. This is the n8n v0.1 surface minus Org/Person Enhance (decided). Each component works on the canvas and in Agent **Tool Mode**. Org, Person, and News search build DQL from structured fields with escaping. Raw DQL is the power-user escape hatch.
- **Reuse the official SDK as-is** (`diffbot` 3.4.x, async `DiffbotAsync`). All 7 operations are covered today by `web_search`, `extract`, `dql`, and `ask` / `ask_json`. **No SDK change is needed.** The structured DQL query builders live in the integration.
- **Auth:** a required `SecretStrInput` bound to a Langflow **Global Variable** of type Credential. Env sourcing goes through `LANGFLOW_VARIABLES_TO_GET_FROM_ENVIRONMENT=DIFFBOT_API_TOKEN`. Never use `resolve_token()` or `~/.diffbot/credentials` on a Langflow server.
- **Upstream PR to `langflow-ai/langflow` comes later, needs Andrew's explicit go, and is optional.** It would be a branded SVG icon, a `SIDEBAR_BUNDLES` entry, and a docs and bundle-list entry. Do not use the Langflow Store as a distribution channel.
- **Gate:** Andrew creates `diffbot/lfx-diffbot` (it does not exist yet) and sets up PyPI trusted publishing. Until then, the M1 spike runs locally against `LANGFLOW_COMPONENTS_PATH`, and its findings go back into this plan.

### 0.1 Decisions recorded (Andrew, 2026-12-02)

| Decision | Detail | Reason / evidence |
| --- | --- | --- |
| **Drop Org Enhance and Person Enhance from v0.1** | Ship 7 components: Web Search, Page Extract, Org Search, Person Search, News Search, KG DQL Query, LLM Ask. Revisit only if users ask for enrichment. | Matches Jerome's Nov 17 view that Enhance is "bloat for the LLM" and Dify's scope. No SDK change needed. |
| **Package name `lfx-diffbot`**, published by Diffbot | Author `Diffbot <support@diffbot.com>`. Source repo `diffbot/lfx-diffbot` (🅰 to create). Manifest `id` `lfx-diffbot`, bundle name `diffbot`. | Langflow's extensions quickstart uses `lfx-<name>`, and the manifest reference calls it the convention (6, 7). The `lfx-` prefix is not reserved for Langflow: `lfx-exa` is published by Langflow itself, but vendors publish their own (`lfx-keenable` by Keenable, `lfx-olostep` by Olostep, `lfx-boldrouter` by BoldRouter) (22). |

The naming decision means Diffbot publishes the package itself, which is distribution option 3 in §6. Andrew confirms this in M0.

---

## 1. Langflow requirements (as of 2026-12-02)

Current stable: **Langflow 1.13.5 / lfx 1.13.5** (PyPI, uploaded 2026-12-01). Docs show 1.13.x as current and 1.14.x as "Next" (unreleased). `BUNDLE_API_VERSION` = `1`.

### 1.1 Sources actually opened

| # | Title | URL |
| --- | --- | --- |
| 1 | Contribute bundles | https://docs.langflow.org/contributing-bundles |
| 2 | Contribute components | https://docs.langflow.org/contributing-components |
| 3 | Contribute component tests | https://docs.langflow.org/contributing-component-tests |
| 4 | Create custom Python components | https://docs.langflow.org/components-custom-components |
| 5 | Bundle list (1.13.0) | https://docs.langflow.org/extensions-bundle-list |
| 6 | Build your first extension | https://docs.langflow.org/extensions-quickstart |
| 7 | Manifest reference | https://docs.langflow.org/extensions-manifest |
| 8 | Global variables | https://docs.langflow.org/configuration-global-variables |
| 9 | API keys and authentication | https://docs.langflow.org/api-keys-and-authentication |
| 10 | Environment variables | https://docs.langflow.org/environment-variables |
| 11 | Agents | https://docs.langflow.org/agents |
| 12 | Configure tools for agents (1.13.x) | https://docs.langflow.org/agents-tools |
| 13 | Configure tools for agents (1.14.x, Next) | https://docs.langflow.org/next/agents-tools |
| 14 | `BUNDLE_API.md` | https://github.com/langflow-ai/langflow/blob/main/BUNDLE_API.md |
| 15 | `CONTRIBUTING.md` | https://github.com/langflow-ai/langflow/blob/main/CONTRIBUTING.md |
| 16 | `src/bundles/PORTING.md` | https://github.com/langflow-ai/langflow/blob/main/src/bundles/PORTING.md |
| 17 | `lfx-bundles` README | https://github.com/langflow-ai/langflow/blob/main/src/bundles/lfx-bundles/README.md |
| 18 | `lfx-exa` `pyproject.toml`, `extension.json`, component, and tests | https://github.com/langflow-ai/langflow/tree/main/src/bundles/exa |
| 19 | Tavily component (`lfx-bundles`) | https://github.com/langflow-ai/langflow/blob/main/src/bundles/lfx-bundles/src/lfx_bundles/tavily/tavily_search.py |
| 20 | `styleUtils.ts` (`SIDEBAR_BUNDLES`) and `lazyIconImports.ts` | https://github.com/langflow-ai/langflow/blob/main/src/frontend/src/utils/styleUtils.ts |
| 21 | Store API router | https://github.com/langflow-ai/langflow/blob/main/src/backend/base/langflow/api/v1/store.py |
| 22 | PyPI JSON for `lfx-bundles`, `lfx-exa`, `lfx-firecrawl`, `lfx`, `langflow`, and other `lfx-*` packages, including vendor-published `lfx-keenable`, `lfx-olostep`, `lfx-boldrouter` | https://pypi.org/project/lfx-exa/ (JSON: https://pypi.org/pypi/lfx-exa/json, and so on) |
| 23 | Third-party example: `langflow-fxmacrodata` | https://github.com/fxmacrodata/langflow-fxmacrodata |

### 1.2 Requirements that shape the design

- **Component API:** subclass `Component` (`lfx.custom.custom_component.component`). Use inputs from `lfx.io` (`SecretStrInput`, `MessageTextInput`, `IntInput`, `DropdownInput`, `BoolInput`, and so on), `Output`, and the schema types `Data` / `DataFrame` / `Message` (14). Use only symbols listed in `BUNDLE_API.md`: anything else "may move or break between releases" (6).
- **Stability rules:** keep class names and `name` stable. Don't remove fields or outputs; deprecate them or mark components `legacy = True` instead (2). Saved flows key on `ext:<bundle>:<Class>@<slot>` (7, 14).
- **Prefer async methods** (2).
- **Tool Mode:** add `tool_mode=True` to at least one supported input (`MessageTextInput`, `MultilineInput`, `DropdownInput`, `DataInput`, `DataFrameInput`, `PromptInput`). The user enables Tool Mode in the header and connects the Tool/Toolset output to the Agent's **Tools** port. "Each tool can have multiple actions." Users can edit an action's **Description** and **Slug** and toggle **Enabled**, but **Name** "cannot be changed" (11, 12).
- **Manifest:** `extension.json` (or `[tool.langflow.extension]`) has `id` (convention `lfx-<name>`), SemVer `version`, `name`, `lfx.compat: ["1"]`, and **at most one** bundle (`name` in snake_case, `path` relative). Unknown fields are rejected. There is **no manifest icon field** for bundles (7).
- **Discovery:** an installed distribution with a manifest registers at the `@official` slot. `LANGFLOW_COMPONENTS_PATH` directories register at `@extra`. When bundle names collide, "manifest always wins" (`installed > seed > lfx_bundles > dev > inline`) (14).
- **Python:** `lfx` / `lfx-bundles` require `>=3.10`. This SDK supports `>=3.9`, so it is compatible.
- **Default install (1.12+/1.13):** `uv pip install langflow` installs a curated set of standalones (amazon, anthropic, azure, cohere, datastax, docling, google, ibm, microsoft, ollama, openai, openai-compatible, oracle, slack, toolguard, vllm). Search and extract peers are opt-in: `lfx-bundles[tavily]`, `lfx-bundles[serpapi]`, `lfx-exa`, `lfx-firecrawl`. Users then restart Langflow (5). Diffbot is not listed.
- **Credentials:** component API keys are not Langflow API keys. Store them as Global Variables, either Generic or Credential (both encrypted; Credential is masked). Variables can come from the environment via `LANGFLOW_VARIABLES_TO_GET_FROM_ENVIRONMENT` and are imported as Credential type, per user. `LANGFLOW_REMOVE_API_KEYS=True` strips keys from stored flow data (8, 9).
- **Upstream contribution:** fork the repo and open the PR against the **active `release-X.Y.Z` branch, not `main`**. Use semantic-commit PR titles (15). Component docs go in `docs/docs/Components/…mdx`. Custom icons need SVG + JSX + `index.tsx`, an entry in `lazyIconImports.ts`, and an entry in `SIDEBAR_BUNDLES` (1, 20). Licensing: the docs don't state a contributor licence requirement. Langflow and all `lfx-*` packages are MIT (22).

### 1.3 What changed recently (docs vs repo; repo is ground truth)

- [x] **Bundle location.** `contributing-bundles` still says to add `src/lfx/src/lfx/components/<bundle>/`. On `main`, provider code lives in `src/bundles/<provider>/` (standalone `lfx-<provider>`) or `src/bundles/lfx-bundles/src/lfx_bundles/<provider>/` (metapackage). `src/lfx/src/lfx/components/tavily/` and `…/exa/` now contain only `__init__.py` shims.
- [x] **Adding to `lfx-bundles`:** "Providers are moved here by `scripts/migrate/consolidate_bundles.py` … Do not hand-edit the extras block" (17). No documented path exists for a brand-new third-party provider to land there by PR.
- [x] **Flow ID format** is `ext:<bundle>:<Class>@official` (single colon segments), not `ext::<name>@official`.
- [x] **Test location.** `contributing-component-tests` says `src/backend/tests/unit/components/<category>/` with `ComponentTestBase*`. Standalone bundles (for example `src/bundles/exa/tests/test_exa_search_component.py`) use plain pytest that patches the vendor client, with tests shipped next to the bundle.
- [x] **Peer components subclass `Component`** (Tavily, Exa). The docs example subclasses `LCToolComponent`.
- [x] **`lfx extension list` does not enumerate manifest-less `lfx-bundles` providers** (14), although the bundle-list page says to use it to confirm installs. A manifest-shipping `lfx-diffbot` *would* show up.
- [x] **Pin floors drift ahead of stable.** The latest `lfx-exa` 0.2.1 / `lfx-firecrawl` 0.2.1 on PyPI require `lfx>=1.14.0.dev0`, while stable is 1.13.5. The repo's `pyproject.toml` says `lfx>=1.13.0.dev0`. We should pin `lfx>=1.13,<2` and test against stable.
- [x] **Tool output naming** is inconsistent in the docs ("Tool" vs "Toolset"). It's the same port.
- [x] **`LANGFLOW_VARIABLES_TO_GET_FROM_ENVIRONMENT`** is documented on the Global variables page, not on the Environment variables page.
- [x] **`https://docs.langflow.org/extensions`** (linked from every `lfx-*` PyPI page) returns 404. The working pages are `extensions-quickstart`, `extensions-manifest`, and `extensions-bundle-list`.

---

## 2. Scope

### 2.1 First ship (v0.1): 7 read-only, synchronous, single-request operations

| Component (bundle `diffbot`) | Diffbot endpoint | SDK today |
| --- | --- | --- |
| **Diffbot Web Search** | `GET llm.diffbot.com/api/v1/web_search` (`text`, `size`, `snippetLength`, `maxTokens`; Bearer) | `web_search()` ✅ |
| **Diffbot Extract** | `GET api.diffbot.com/v3/{analyze\|article\|product\|discussion\|job\|image\|video\|list\|event}` (`url`, `timeout`); Markdown via `analyze` + `mode=llm` | `extract(url, api, fmt)` ✅ |
| **Diffbot Organization Search** | `POST kg.diffbot.com/kg/v3/dql`, `type:Organization` built from name, homepage, industry, city/country, employee/revenue ranges, public/private | `dql()` ✅ + builder (integration) |
| **Diffbot Person Search** | DQL `type:Person` from name, employer, title, city/country | `dql()` ✅ + builder |
| **Diffbot News Search** | DQL `type:Article` from mentions, text, title, publisher, language, since/until | `dql()` ✅ + builder |
| **Diffbot KG Query (DQL)** | `POST kg/v3/dql` with raw query, `size`, `from` | `dql(query, size=, from_=)` ✅ |
| **Diffbot LLM Ask** | `POST llm.diffbot.com/rag/v1/chat/completions` (`diffbot-small-xl`, SSE, optional `response_format` json_schema) | `ask()` / `ask_json()` ✅ |

Verified in this checkout (`diffbot` 3.4.1): `Diffbot` / `DiffbotAsync` expose `extract`, `ask`, `ask_json`, `web_search`, `dql`, `dql_parallel`, `crawl*`, `account`, `verify_token`, `entities`, `nlp`, ontology helpers, and a public `request()` that uses the client's retry policy and timeout. There are no structured DQL builders. There is no `enhance` wrapper either, which no longer matters because v0.1 has no Enhance component.

All 7 are read-only. They suit canvas flows (Data/DataFrame/Message outputs) and Agent Tool Mode.

### 2.2 Deferred, with reasons

| Capability | Why deferred |
| --- | --- |
| Crawl (`crawl*`) | Async, multi-minute job lifecycle. A blocking component times out, and Langflow has no job-polling idiom for third-party bundles. Revisit with Langflow triggers (`BaseTriggerComponent`) or as a separate "start/get job" pair. |
| Organization Enhance, Person Enhance | **Dropped from v0.1 by Andrew (2026-12-02).** Jerome (Nov 17) considers Enhance "bloat for the LLM", and it is outside Dify's scope. Org/Person Search already find entities by name or website. Revisit only if users ask for enrichment. If it comes back, it would need either an SDK `enhance()` or a call through `DiffbotAsync.request()`; decide then. |
| Bulk Enhance | Async job plus polling, the same problem as crawl. |
| Account / usage as an op | Not a workflow step. `verify_token()` may be used internally for a "test connection" affordance later. |
| Ontology fetch as a step | Metadata, not data. The builders may embed field enums at build time instead. |
| NLP / entities | Not in the n8n v0.1 surface. Keep parity first. |
| Streaming Ask tokens into the Playground | v0.1 collects the SSE stream into one `Message`. Token streaming is a v0.2 nicety once we confirm how lfx exposes streaming for non-model components. |
| A single "Diffbot Toolkit" component (Exa-style one node → many actions) | Attractive for agents, but it is a second surface to maintain. Decide after v0.1 usage (open question Q7). |
| Model provider (`providers[]`) registration for Diffbot LLM | The manifest supports it, but it is a different contract (`model_class`, catalog loader). Ask as a component is enough for v0.1. |

---

## 3. Dependency decision: reuse the `diffbot` SDK

**Decision: depend on `diffbot>=3.4.1,<4` and use `DiffbotAsync`.** Do not hand-roll HTTP. The SDK already covers every v0.1 operation, so the integration needs no SDK release.

Why:

- Langflow lets bundles declare runtime dependencies in `pyproject.toml`. Every peer does this (`exa-py`, `firecrawl-py`, `google-search-results`). n8n's no-dependency constraint does not apply here.
- The SDK already handles the details we'd otherwise duplicate: Bearer vs `token=` auth per host, `snippetLength=FULL` → `rerank=none`, Markdown extract via `mode=llm`, DQL JSON body, SSE parsing and tool-call-leak checks in `ask`, `json_schema_format`, retries, typed errors.
- Langflow says to prefer async (2). `DiffbotAsync` mirrors every method we need.
- Footprint is small: `httpx` (already an lfx dependency), `click`, `rich` (already an lfx dependency).

Gaps and how to close them:

| Gap | Decision |
| --- | --- |
| **Structured DQL builders + escaping** | **Live in the integration** (a small `dql_builder` module with its own unit tests). The field-to-DQL mapping is a UX choice specific to this integration, and n8n has its own TypeScript copy. Promote it to the SDK later only if a second Python consumer needs it. |
| **Token resolution** | Pass the token explicitly: `DiffbotAsync(token=<SecretStrInput value>)`. **Never** call `resolve_token()` in a component. Its fallback reads `DIFFBOT_API_TOKEN` and `~/.diffbot/credentials` from the *server* process, which leaks one operator's token to every Langflow user. |
| **User-Agent attribution** | The SDK sends `diffbot-python/<ver>`, and v0.1 ships with that. Whether Diffbot wants a `lfx-diffbot/<ver>` suffix for usage attribution is open question Q8. If yes, it's a small, separate SDK option that doesn't block v0.1. |

---

## 4. Component design

### 4.1 Bundle vs one multi-operation component

**Recommendation: one `diffbot` bundle with 7 focused components**, not one component with an operation dropdown.

- Langflow peers split by operation: Tavily has Search + Extract, Firecrawl has Crawl/Map/Scrape/Search, and MrScraper has Account/Scraper/Web Search (17, 20).
- In Tool Mode, a component's `tool_mode=True` inputs become the action's arguments, and the Description/Slug shown to the agent is per action (12). A dropdown-driven mega-component would give the agent one tool with a union of irrelevant arguments. The n8n design hit the same problem and also split by resource and operation.
- Stability rules (2) make reshaping a mega-component's fields costly later. Separate classes can each evolve or go `legacy` on their own.
- The manifest allows only one bundle per distribution (7). One `diffbot` bundle with 7 classes fits exactly.

### 4.2 Layout (mirrors `src/bundles/exa` and the PORTING.md recipe)

- Distribution `lfx-diffbot` → import package `lfx_diffbot` → `src/lfx_diffbot/extension.json` (`id: lfx-diffbot`, `name: Diffbot`, `lfx.compat: ["1"]`, `bundles: [{name: diffbot, path: components/diffbot}]`).
- `src/lfx_diffbot/components/diffbot/`: one file per component (`web_search.py`, `extract.py`, `org_search.py`, `person_search.py`, `news_search.py`, `dql_query.py`, `llm_ask.py`), plus a shared `_client.py` (build `DiffbotAsync` from the token and map SDK errors to user-readable messages) and `_dql.py` (builders and escaping).
- `pyproject.toml`: hatchling. Dependencies `lfx>=1.13,<2` and `diffbot>=3.4.1,<4`. Authors `Diffbot <support@diffbot.com>`. Entry point `[project.entry-points."langflow.extensions"] lfx-diffbot = "lfx_diffbot"`. The wheel includes `extension.json` and `components/**/*.py` (PORTING.md §1a warns the bundle is skipped otherwise). `requires-python >=3.10`.
- Class names are permanent IDs: `DiffbotWebSearch`, `DiffbotExtract`, `DiffbotOrganizationSearch`, `DiffbotPersonSearch`, `DiffbotNewsSearch`, `DiffbotDqlQuery`, `DiffbotLlmAsk`. If Enhance returns later, it gets new classes (`DiffbotOrganizationEnhance`, `DiffbotPersonEnhance`), and none of these change.

### 4.3 Auth and credentials

- Every component has `SecretStrInput(name="api_key", display_name="Diffbot API Token", required=True)`, the same pattern as Tavily (19). `info` text points users to Settings → Global Variables.
- **Recommended setup (README):** create a Global Variable named `DIFFBOT_API_TOKEN`, type **Credential**, and use *Apply To Fields* on "Diffbot API Token". For server or Docker deployments, set `LANGFLOW_VARIABLES_TO_GET_FROM_ENVIRONMENT=DIFFBOT_API_TOKEN` with `DIFFBOT_API_TOKEN` in the container env. Langflow imports it per user as a Credential (8).
- Recommend `LANGFLOW_REMOVE_API_KEYS=True` for shared instances. Tell users to omit keys when exporting flows (9).
- The token is never a `tool_mode` input, so it is never model-visible.
- *To verify in the M1 spike:* whether a `SecretStrInput` can default to a global variable name (`load_from_db`-style) through the public BUNDLE_API. The docs don't say. Also whether an upstream PR could add `DIFFBOT_API_TOKEN` to Langflow's auto-imported variable list (`constants.py`, per (8)). That list is upstream-only.

### 4.4 Inputs, outputs, Tool Mode

- **Tool-mode inputs** (the agent-facing arguments) are only the natural-language ones. Web Search: `query`. Extract: `url` and optionally the `page_type` dropdown. Org/Person/News search: name/homepage/employer/title/text/mentions and a few dropdowns. Ask: `prompt`. Numeric knobs (`size`, `from`, `max_tokens`, `timeout`) are `advanced=True` and not tool-mode, to keep agent schemas small.
- **Descriptions are the agent's routing signal** (11). Write them per component, and make them concrete about what Diffbot is better at. Example: "Find companies in the Diffbot Knowledge Graph by name, website, industry, location, or size. Returns firmographics." The **DQL Query** description says it expects valid DQL and is for experts. The README recommends leaving it out of agent toolsets, since models write poor DQL.
- **Outputs:**
  - Search and DQL produce `Data` (list) and `DataFrame` outputs, as Tavily does.
  - Extract produces `Data` plus a `Message` with the Markdown body.
  - Ask produces a `Message` (text). With a JSON schema set, it produces `Data`.
  - Output methods are `async def` and use `DiffbotAsync` (2). *Verify in the M1 spike* that async output methods work under the current `test_latest_version` harness and in Tool Mode. Tavily's methods are sync, so peers don't prove this.
- **Errors:** map `diffbot.errors` to a clear `ValueError` / status message ("Diffbot returned 401: check the Diffbot API Token global variable"). Never echo the token.

### 4.5 Structured search → DQL (injection-safe)

- Free-text values become quoted DQL string literals with `\` and `"` escaped. They are never concatenated as raw clauses. Newlines are rejected or normalised.
- Enumerated fields (industry, country, language, public/private, employee/revenue buckets) come from `DropdownInput` with a fixed option list and are validated against it before use.
- Numbers come from `IntInput` and are range-checked. Dates (`since`/`until`) are parsed as ISO-8601 and re-serialised.
- Exact DQL field names (for example `industries`, `location.country.name`, `nbEmployeesMin`, `pageUrl`, `publisher`) are copied from the n8n v0.1 implementation. 🅹 confirms them only if the n8n source and the current ontology disagree.
- Unit tests include hostile inputs: `foo" OR type:Person`, backslashes, unicode, empty.

### 4.6 Icons

- **v0.1 (out of tree):** `icon` is a Lucide icon name string (2), for example `"search"`, `"file-text"`, `"building-2"`, `"user"`, `"newspaper"`, `"database"`, `"message-square"`. A branded Diffbot SVG needs SVG + JSX + `index.tsx` in `src/frontend/src/icons/`, an entry in `lazyIconImports.ts`, and a `SIDEBAR_BUNDLES` entry, all in the Langflow core repo (1, 20). The manifest has no icon field (7).
- **Later (M6, Andrew-gated):** an upstream PR adding `Diffbot` to `lazyIconImports.ts` and `{ display_name: "Diffbot", name: "diffbot", icon: "Diffbot" }` to `SIDEBAR_BUNDLES`. Components then switch `icon = "Diffbot"`. Only the `icon` attribute changes, so this is non-breaking.

### 4.7 Testing

- **Unit tests (always, offline):** pytest with `DiffbotAsync` patched at the component module, as `lfx-exa`'s tests patch `Exa`. Use `httpx.MockTransport` where SDK-level behaviour matters. Coverage:
  - Every component builds (`to_frontend_node()`), and inputs/outputs and `tool_mode` flags are as designed.
  - Every output returns non-`None` with mocks. This mirrors Langflow's `test_latest_version` rule that "an output that opens a network connection fails the test" (3).
  - DQL builder and escaping table tests.
  - Error mapping, and confirmation that the token is never logged.
- **Manifest test:** `lfx extension validate src/lfx_diffbot` in CI (6). This is a static check; do not use `--execute-imports` in CI.
- **Install smoke test (CI, not every push if slow):** build the wheel, install it into a fresh venv with `langflow==1.13.*`, and assert the bundle is discovered (`lfx extension list --format json` contains `diffbot`).
- **Live tests (manual / scheduled, opt-in):** a few calls with a repo secret `DIFFBOT_API_TOKEN`, as in this repo's `live-tests.yml`. Never on PRs from forks.
- **If upstreamed later:** port to `ComponentTestBaseWithoutClient` under the path Langflow assigns, with the `component_class`, `default_kwargs`, and `file_names_mapping` fixtures. Use `skipped_outputs` only where mocking is impractical (3).

### 4.8 CI (GitHub Actions in the Diffbot-owned repo)

- `tests.yml` on push and PR: `uv sync --frozen`, ruff, pyright (matching this repo), and pytest on Python 3.10–3.13 against `lfx` 1.13.x. A weekly job runs against the latest `lfx` and the `langflow` pre-release to catch BUNDLE_API drift.
- No full Langflow test suite. The mocks, `extension validate`, and one install smoke test are enough.

### 4.9 Docs

- README covering:
  - Install: `uv pip install lfx-diffbot`, then restart Langflow. Also Docker (`pip install` in a derived image, or a `LANGFLOW_COMPONENTS_PATH` mount for prototypes).
  - Token setup via a Global Variable, the env var, and `LANGFLOW_VARIABLES_TO_GET_FROM_ENVIRONMENT`.
  - One section per component.
  - **Tool Mode** walkthrough: enable it, connect the Toolset to Agent Tools, edit tool actions, and disable DQL.
  - A **starter flow JSON**: Chat Input → Agent with Diffbot Web Search + Extract + Organization Search tools → Chat Output.
  - Troubleshooting: `lfx extension list`, and `bundle-shadowed` if two copies are installed.
- Link the README from this repo's README only after the first final release (separate PR, Andrew's call).
- If upstreamed: a `docs/docs/Components/bundles-diffbot.mdx` page and a bundle-list entry, following Langflow's docs PR process (2).

### 4.10 Release and publish

- Diffbot's usual `release.yml`, copied from this repo: tag-triggered, PyPI **trusted publishing (OIDC)** with no stored token, and a `workflow_dispatch` dry run.
- **RCs:** `0.1.0rc0` → tag `v0.1.0rc0` → PyPI pre-release (`uv pip install --pre lfx-diffbot` or `==0.1.0rc0`) plus a GitHub pre-release. **Final `0.1.0` only after Andrew's go.**
- Version sync check: `pyproject.toml` version == `extension.json` `version` == tag. Add a CI step, because Langflow reads the manifest version separately.
- SemVer: 0.x until the component IDs and fields settle. After 1.0, removing or renaming a field or class is a major bump. Follow the deprecate-don't-remove rule (2).
- Package `lfx-diffbot`, author `Diffbot <support@diffbot.com>` (decided). Published from `diffbot/lfx-diffbot`. MIT licence, matching this repo and the Langflow ecosystem (confirm, Q2). No paid listing tiers.

---

## 5. Peer comparison (Langflow 1.13)

| Peer | Package (opt-in) | Shape | HTTP / SDK | Auth input | Icon | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| **Tavily** | `lfx-bundles[tavily]` | 2 components: Search, Extract | raw `httpx`, sync | `SecretStrInput api_key` | custom `TavilyIcon` in core | Data + DataFrame outputs; `query` is the tool-mode input |
| **Exa** | `lfx-exa` (standalone, Langflow-authored) | 1 **toolkit** component → `Tool` output with `search` + `get_contents` actions | `exa-py` SDK | secret input; legacy `metaphor_api_key` kept hidden for old flows | custom `Exa` in core | Tests patch the SDK client; best reference for layout |
| **Firecrawl** | `lfx-firecrawl` (standalone) | 4 components: Crawl, Map, Scrape, Search | `firecrawl-py` SDK | secret input | custom in core | Ships crawl as a blocking component; we defer crawl instead |
| **SerpAPI** | `lfx-bundles[serpapi]` | search component(s) | `google-search-results` | secret input | `SerpSearch` in core | Component count not verified |
| **MrScraper** (closer analogue) | `lfx-bundles[mrscraper]` | 3: Account, Scraper API (HTML/Markdown), Web Search | vendor SDK 0.6.x | secret token | — | Vendor-driven redesign removed 7 legacy components: a reminder to get v0.1 IDs right |
| **Serply / SerpingAPI** | `lfx-serply`, `lfx-serpingapi` (standalone) | search | `httpx` only | secret input | — | Small standalone `lfx-*` packages, Langflow-authored |
| **Vendor-published `lfx-*`** | `lfx-keenable` (Keenable, repo `keenableai/lfx-keenable`), `lfx-olostep` (Olostep, repo `olostep-api/lfx-olostep`), `lfx-boldrouter` (BoldRouter) | extension bundles | own clients | not inspected | not inspected | **Closest model for Diffbot:** vendor-owned repo, vendor-published `lfx-<name>` on PyPI. Only PyPI metadata checked. |
| **Third-party, out of tree** | e.g. `langflow-fxmacrodata` (source install) | extension bundle | own client | password field backed by a global secret; "credentials are never model-visible tool parameters" | not documented | Shows the Diffbot-owned path in practice |

Takeaways: split by operation (most peers do). Depend on the vendor SDK (Exa, Firecrawl, SerpAPI, MrScraper do). Use a secret input bound to a global variable. Branded icons only come with a core PR. The `lfx-` prefix is shared: Langflow publishes the packages in its own repo (exa, firecrawl, duckduckgo, serply, and others, author `contact@langflow.org`), and vendors publish their own (keenable, olostep, boldrouter). That supports the decided name `lfx-diffbot`.

---

## 6. Distribution: where the components live

**Recommendation: (3) a Diffbot-owned extension package on PyPI, laid out exactly like (2).** The naming decision (§0.1) puts this into practice: `lfx-diffbot`, published by Diffbot from `diffbot/lfx-diffbot`.

| Option | Verdict | Why |
| --- | --- | --- |
| **3. Diffbot-owned package on PyPI** with `extension.json` and the `langflow.extensions` entry point | ✅ **Primary** | Officially documented for anyone (6): "Build with `python -m build` … `twine upload` … Users install with `pip install lfx-my-extension`." Vendors already do this under the `lfx-` prefix (`lfx-keenable`, `lfx-olostep`, `lfx-boldrouter`). No core PR, no Langflow release coupling, and Diffbot controls fixes and releases. It registers at `@official`, the same slot as Langflow's own bundles, so flows are portable to (2) later. Use the manifest-shipping form, not the manifest-less `lfx.bundles` entry point: `lfx.bundles` is the metapackage mechanism, is invisible to `lfx extension list`, and loses to any manifest package (14). |
| **2. Standalone `lfx-diffbot` hosted in `langflow-ai/langflow` `src/bundles/`** | Later, optional | Gives the official bundle list, a custom icon, and `langflow[bundles]` inclusion. But the 28 standalones in Langflow's `src/bundles/` are Langflow-authored and published, so Langflow would own releases. There's no documented intake process for new vendors. And it needs an outward PR (Andrew's go). If it happens, keep the bundle name `diffbot`: with "manifest always wins", Diffbot's package and an upstream one would collide as `bundle-shadowed`, so the plan must be **one or the other** (Q5). |
| **1. Upstream into `lfx-bundles`** (`src/lfx_bundles/diffbot/`) | ❌ Not now | Providers are "moved here by `consolidate_bundles.py`"; hand edits are discouraged (17). This tier is for "providers that do not warrant standalone distribution", and Langflow controls the release cadence. The legacy path in `contributing-bundles` (`src/lfx/src/lfx/components/<bundle>/`) is stale (§1.3). |
| **4. Custom components only** (`LANGFLOW_COMPONENTS_PATH`, Docker `-v` mount) | Prototype only | Good for the M1 spike and for users who can't pip-install. But it registers at `@extra` (different flow IDs from the shipped package), has no dependency management, and has no upgrade path. Document it as a fallback in the README. |
| **5. Langflow Store** (`POST /api/v1/store/components/`, Store API key) | ❌ No | The endpoints exist in `store.py`, but they share individual component *code* with no dependency install and no `@official` identity. That's not the bundle list, and the docs we opened don't present the Store as a provider distribution path. Submitting would also be an outward post needing Andrew's go. |

**Where the code lives before the repo exists:** `diffbot/lfx-diffbot` is the decided repo, but it does not exist yet. 🅰 creates it and configures PyPI trusted publishing. Until then:

- No SDK work is needed. v0.1 has no `diffbot-python` prerequisite.
- The M1 spike runs locally against a `LANGFLOW_COMPONENTS_PATH` directory, and its findings go back into this plan.
- No integration code lands in `diffbot-python`. Its `release.yml` tags `v*` for the SDK, and mixing two packages would complicate releases.

---

## 7. Phased milestones

| # | Milestone | Who | Exit criteria |
| --- | --- | --- | --- |
| **M0** | Remaining §8 decisions: confirm distribution path (Q1), upstream authorization (Q5), minimum Langflow version (Q6). Scope, name, and the no-SDK-prerequisite question are already decided (§0.1). | 🅰 | Answers recorded in this doc |
| **M1** | **Spike** (no publish): two components (Web Search, Extract) under `LANGFLOW_COMPONENTS_PATH` on Langflow 1.13.5. Confirm async outputs, Tool Mode action naming, global-variable binding, and `lfx extension validate` / `dev` with a draft `lfx-diffbot` manifest | 🛠 locally | Findings appended to research notes; §4 amended if needed |
| **M2** | **Repo + scaffold:** create `diffbot/lfx-diffbot`, enable Actions, PyPI trusted publisher (pending publisher for the new `lfx-diffbot` project), branch protection | 🅰 creates; 🛠 scaffolds via PR | `tests.yml` green on empty components; `extension validate` passes |
| **M3** | **v0.1 components:** the 7 components, DQL builders + injection tests, README, starter flow | 🛠 PRs; 🅰 reviews + merges (no bot merges) | Unit + install-smoke CI green; manual Tool Mode check recorded |
| **M4** | **RC:** `v0.1.0rc0` → PyPI pre-release; smoke test on Langflow 1.13.x (pip + Docker); fix → `rc1`… | 🛠 prepares; 🅰 go to tag | RC installs and works in a clean Langflow |
| **M5** | **Final 0.1.0** | 🅰 go; 🛠 tags | Published; README linked from SDK README (separate PR) |
| **M6** | *(Optional, gated)* Upstream: issue first, then PR to `langflow-ai/langflow` targeting the active `release-X.Y.Z` branch, adding the Diffbot icon + `SIDEBAR_BUNDLES` entry + bundle-list/docs entry (and, only if Langflow asks, hosting under `src/bundles/diffbot`) | 🅰 **explicit go required** before any post; 🛠 drafts | Langflow maintainers' decision |
| — | DQL field names disagree with the n8n source or ontology | 🅹 only if triggered | Confirmed field list |

---

## 8. Open questions for Andrew

1. **Primary distribution path:** approve the Diffbot-owned package (§6), with upstream hosting as a later option, or pursue the upstream `src/bundles/diffbot` / `lfx-bundles` route first?
   *Implied by the naming decision (Diffbot publishes `lfx-diffbot`); confirm in M0.*
2. ~~**Name, repo, and author.**~~ **Closed 2026-12-02:** `lfx-diffbot`, published by Diffbot (`Diffbot <support@diffbot.com>`) from `diffbot/lfx-diffbot`. Still open: confirm MIT licence.
3. ~~**v0.1 scope.**~~ **Closed 2026-12-02:** 7 components, no Org/Person Enhance (§0.1).
4. ~~**SDK prerequisite (`enhance()`).**~~ **Closed 2026-12-02:** not needed. Enhance is out of v0.1, and the SDK covers the other operations.
5. **Upstream authorization:** when this plan is accepted, is an issue or PR on `langflow-ai/langflow` authorized (icon + sidebar + docs)? This needs explicit go. If Langflow offers to host `lfx-diffbot` itself, do we hand over publishing or keep it?
6. **Minimum Langflow version:** support 1.13.x only (`lfx>=1.13,<2`), or try 1.12.x (Bundle API 1 exists there, per third-party examples)?
7. **Toolkit component:** also ship an Exa-style "Diffbot Toolkit" (one node exposing several agent actions) in 0.2?
8. **Attribution:** do we want a distinct User-Agent (for example `lfx-diffbot/0.1 diffbot-python/3.4`) for usage analytics? If so, it would be a small separate SDK option after v0.1. It doesn't block v0.1.
9. **Docs listing:** after final release, should we ask Langflow to list Diffbot on the bundle-list page even if hosting stays with Diffbot? This is an outward post, gated on Q5.

---

## 9. Recommended first milestone

**M0 + M1:** Andrew confirms Q1, Q5, and Q6. The implementer runs the local spike: Web Search and Extract as custom components under `LANGFLOW_COMPONENTS_PATH` on Langflow 1.13.5, using `DiffbotAsync` from the released `diffbot` 3.4.x. The spike confirms async outputs, Tool Mode action naming, Global Variable binding, and that a draft `lfx-diffbot` manifest passes `lfx extension validate`. Findings go into the research notes and §4. This needs no new repo, no SDK change, and no outward post. Meanwhile 🅰 creates `diffbot/lfx-diffbot` so M2 can start as soon as the spike lands.
