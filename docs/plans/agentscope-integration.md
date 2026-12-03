# AgentScope integration for Diffbot: plan

> **Status:** plan only. Written 2026-12-03. **Audience:** the implementer (🛠) and Andrew (🅰).
> This PR adds no code, no scaffold, no package, and no published artifacts. Nothing here has been posted to `agentscope-ai/agentscope`, `agentscope-ai/agentscope-samples`, `agentscope-ai/docs`, PyPI, or any hub.
> Sources, raw findings, quotes, and things that could not be verified: [agentscope-research-notes.md](./agentscope-research-notes.md).
> Sibling plans: [Langflow](./langflow-integration.md) (conventions reused here), [Microsoft Agent Framework](./microsoft-agent-framework-integration.md), [Dependabot audit](./dependabot-audit.md).

Legend: 🅰 Andrew must act or approve · 🛠 implementer · 🅹 Jerome (only where a Diffbot API fact needs confirming)

---

## 0. TL;DR

- **Ship a Diffbot-owned PyPI package, `agentscope-diffbot`** (import `agentscope_diffbot`), published by Diffbot (`Diffbot <support@diffbot.com>`) from a new repo `diffbot/agentscope-diffbot`. Andrew creates the repo; it does not exist yet. AgentScope has no plugin registry or entry-point mechanism for tools. Users install the package and pass its tools to `Toolkit(tools=[...])`. That is the documented way to add any tool, and the one third-party vendor package we found (`agentscope-datacircle`) works the same way.
- **Target AgentScope 2.x only** (`agentscope>=2.0.3,<3`, Python ≥3.11). The current release is 2.0.12 (2026-11-16). The 1.x line stopped at 1.0.21 (2026-05-25). The often-linked `doc.agentscope.io` tutorial documents **v1.0** (`register_tool_function`, `preset_kwargs`), which 2.x no longer uses. The current docs are at `docs.agentscope.io/en/versions/2.0.12/…`.
- **v0.1 = 7 read-only, synchronous, single-request tools**, each a `ToolBase` subclass: Web Search, Page Extract, Organization Search, Person Search, News Search, KG DQL Query, and LLM Ask. Organization Enhance and Person Enhance are **deferred** (decided 2026-12-02, same as Langflow and n8n). Every tool sets `is_read_only = True` and `is_concurrency_safe = True`, and its `check_permissions` returns `ALLOW`. This follows the docs' own `WebSearch` example: the agent can call these tools without a confirmation prompt, while deny and ask rules still apply.
- **Reuse the official SDK as-is.** Depend on `diffbot>=3.4.1,<4` and use `DiffbotAsync`. All 7 operations map to `web_search`, `extract`, `dql`, and `ask` / `ask_json`, so **no SDK change is needed**. The structured Org, Person, and News DQL builders, with escaping, live in the integration.
- **Auth:** the token is a constructor argument (`DiffbotTools(token=...)` → `DiffbotAsync(token=...)`). AgentScope's `agentscope.credential` classes cover model providers only, not tools. The documented pattern for vendor keys is the application reading its own env var or secret store and passing the value in. Never call `resolve_token()` and never read `~/.diffbot/credentials`.
- **Upstream into AgentScope core: no.** Core built-in tools are coding and system tools only (Bash, file tools, tasks, AskUser), and the one open PR adding a web-search built-in (#2931) has sat unreviewed since 2026-09-28. **AgentScope's hubs don't apply:** the MCP Hub lists MCP servers and the Skill Hub lists `SKILL.md` skills, so neither distributes Python tools. A later sample in `agentscope-samples` is optional and needs Andrew's go.
- **Gate:** Andrew creates `diffbot/agentscope-diffbot` and sets up PyPI trusted publishing. Until then, the M1 spike runs locally with no repo and no publish.

---

## 1. AgentScope requirements (as of 2026-12-03)

**Official repo:** `github.com/agentscope-ai/agentscope`. `modelscope/agentscope` now redirects there; the GitHub API returns `agentscope-ai/agentscope` for both names. Licence Apache-2.0. **Current stable:** `agentscope` **2.0.12** on PyPI (2026-11-16), with `main` at `2.0.13dev`. `requires-python >=3.11`.

### 1.1 Sources actually opened

| # | Title | URL |
| --- | --- | --- |
| 1 | Tool tutorial (legacy site, **v1.0**) | https://doc.agentscope.io/tutorial/task_tool.html |
| 2 | Tool overview (2.0.12) | https://docs.agentscope.io/en/versions/2.0.12/building-blocks/tool/overview (source: `agentscope-ai/docs` `en/versions/2.0.12/building-blocks/tool/overview.mdx`) |
| 3 | Python Tool (2.0.12) | https://docs.agentscope.io/en/versions/2.0.12/building-blocks/tool/python-tool |
| 4 | Meta Tool / tool groups (2.0.12) | https://docs.agentscope.io/en/versions/2.0.12/building-blocks/tool/manage-tools |
| 5 | MCP (2.0.12) | https://docs.agentscope.io/en/versions/2.0.12/building-blocks/tool/mcp |
| 6 | MCP Hub (2.0.12) | https://docs.agentscope.io/en/versions/2.0.12/deploy/hub/mcp-hub |
| 7 | Skill Hub (2.0.12) | https://docs.agentscope.io/en/versions/2.0.12/deploy/hub/skill-hub |
| 8 | Repo metadata, tree, branches, and releases | https://github.com/agentscope-ai/agentscope |
| 9 | `CONTRIBUTING.md` | https://github.com/agentscope-ai/agentscope/blob/main/CONTRIBUTING.md |
| 10 | `src/agentscope/tool/` (`__init__.py`, `_base.py`, `_toolkit.py`, `_adapters.py`, `_tool_group.py`, `_response.py`, `_types.py`) | https://github.com/agentscope-ai/agentscope/tree/main/src/agentscope/tool |
| 11 | `src/agentscope/permission/` (`_engine.py`, `_types.py`) | https://github.com/agentscope-ai/agentscope/tree/main/src/agentscope/permission |
| 12 | `src/agentscope/credential/` (`_base.py`, `_openai.py`) | https://github.com/agentscope-ai/agentscope/tree/main/src/agentscope/credential |
| 13 | `src/agentscope/agent/_agent.py` (`Agent.__init__`) | https://github.com/agentscope-ai/agentscope/blob/main/src/agentscope/agent/_agent.py |
| 14 | `pyproject.toml` | https://github.com/agentscope-ai/agentscope/blob/main/pyproject.toml |
| 15 | PR #2931 "add WebSearch and Python builtin tools" (open) | https://github.com/agentscope-ai/agentscope/pull/2931 |
| 16 | `agentscope-samples` tree and `deep_research/agent_deep_research/main.py` (Tavily via MCP) | https://github.com/agentscope-ai/agentscope-samples |
| 17 | `agentscope-runtime` tree (ModelStudio search tools plus an AgentScope tool adapter) | https://github.com/agentscope-ai/agentscope-runtime |
| 18 | `agentscope-bricks` (archived) | https://github.com/agentscope-ai/agentscope-bricks |
| 19 | Third-party package `agentscope-datacircle` (repo and PyPI) | https://github.com/waynehamadi/agentscope-datacircle · https://pypi.org/project/agentscope-datacircle/ |
| 20 | PyPI JSON for `agentscope`, `agentscope-runtime`, `agentscope-bricks`, `agentscope-diffbot` (404), and other guessed vendor names (all 404) | https://pypi.org/pypi/agentscope/json |
| 21 | Official MCP Registry entry `io.github.diffbot/diffbot-mcp` | https://registry.modelcontextprotocol.io/v0/servers?search=diffbot |

### 1.2 Requirements that shape the design

- **Tool protocol (2.x).** A tool is any `ToolBase` subclass (`agentscope.tool`). It declares the class attributes `name`, `description`, `input_schema` (JSON Schema), `is_concurrency_safe`, and `is_read_only`. It implements `async check_permissions(tool_input, context) -> PermissionDecision` and `async call(**kwargs) -> ToolChunk | AsyncGenerator[ToolChunk, None]`. Do not override `__call__`, which runs the middleware chain (2, 3, 10).
- **Registration.** `Toolkit(tools=[...], tool_groups=[...], mcps=[...], skills_or_loaders=[...])`, or `await toolkit.add_tool(tool, group_name="basic")`. Tools in the reserved `"basic"` group are always exposed. Each extra `ToolGroup(name, description, instructions, tools=...)` becomes a boolean on the auto-registered `reset_tools` meta tool, which the agent uses to activate groups. `Agent(name, system_prompt, model, toolkit=...)` takes the toolkit as "the sole source" of tools (4, 10, 13).
- **Duplicate names overwrite.** `add_tool` logs "Duplicate tool name … overwriting it" and replaces the existing tool (10). Tool names must therefore be namespaced (`diffbot_*`).
- **`FunctionTool` defaults to ASK.** "Wrapped functions default to `ASK` permission behavior: the user must explicitly allow each call. Subclass `ToolBase` directly when you need custom permission logic" (3). This is the main reason to subclass `ToolBase` rather than wrap functions.
- **Read-only fast path.** On `main` (and since at least v2.0.8), the permission engine auto-allows any invocation whose `check_read_only()` is `True` in every mode, after deny and ask rules (11). The docs' mode table still says DEFAULT mode asks unless an allow rule matches (§1.3). Returning `ALLOW` from `check_permissions` as well makes behaviour the same on both.
- **Results.** A tool returns a `ToolChunk(content=[TextBlock|DataBlock], state=…, metadata={…})`. On error it sets `state=ToolResultState.ERROR`. `Toolkit.call_tool` accumulates chunks into a `ToolResponse`, so "the tool functions only need to return/yield the ToolChunk objects in an incremental manner" (10). Streaming is first-class: `call` may be an async generator.
- **Async.** `ToolBase.call` is `async`, which matches `DiffbotAsync` directly. **`call` as the override point appeared in v2.0.3.** In v2.0.0–2.0.2, `__call__` was the method to override (`_base.py` at tags). This sets the floor of `agentscope>=2.0.3`.
- **Credentials.** `agentscope.credential.CredentialBase` subclasses (OpenAI, Anthropic, DashScope, and others) must implement `get_chat_model_class()` and similar methods. They are tied to models, and there is no tool-credential type (12). Docs and samples pass vendor keys directly: an `HttpMCPConfig(headers={"Authorization": "Bearer xxx"})` (5), and `env={"TAVILY_API_KEY": os.getenv("TAVILY_API_KEY", "")}` (16).
- **Dependencies and imports.** Python `>=3.11` (14). CONTRIBUTING enforces lazy imports for optional deps in core (9). That rule only matters if we ever upstream.
- **No tool plugin mechanism.** The repo has no `entry_points` group and no tool registry. A GitHub code search for `entry_points` in the repo returns nothing (8, 14). Distribution means "pip install, then import".

### 1.3 What changed recently (docs vs repo; repo is ground truth)

- [x] **Two doc sites.** `doc.agentscope.io` (the task's starting URL) still serves the **v1.0** tutorial. It uses `toolkit.register_tool_function(fn, preset_kwargs={"api_key": "xxx"})`, `ToolResponse`-returning functions, `create_tool_group` / `update_tool_groups`, and `reset_equipped_tools`. None of these is the 2.x API. The 2.x docs live at `docs.agentscope.io` (PyPI's "Documentation" URL), sourced from the `agentscope-ai/docs` repo.
- [x] **The repo moved** from `modelscope/agentscope` to `agentscope-ai/agentscope` (redirect).
- [x] **`preset_kwargs`** survives only as a stale docstring in `_types.py` and `Toolkit.get_tool_schemas`. There is no registration API for it in 2.x. Secrets go into the tool's constructor instead.
- [x] **Read-only handling.** The docs' `PermissionMode` table (and `permission/_types.py`) says DEFAULT mode asks for Read/Glob/Grep unless a rule allows them. `_engine.py` on `main` has a shared `_check_read_only_fast_path` "auto-allowed in every PermissionMode", and the MCP doc says `readOnlyHint` tools "in DEFAULT … still ASK". We follow the docs' `WebSearch` example and return `ALLOW` explicitly, so the outcome doesn't depend on which description is right.
- [x] **`ToolBase.call`** exists from v2.0.3. Before that (2.0.0–2.0.2), tools overrode `__call__`. `agentscope-datacircle` carries a shim for this.
- [x] **v1 is frozen in practice.** There is a `v1` branch, but the last 1.x release on PyPI is 1.0.21 (2026-05-25), the same day as 2.0.0.

---

## 2. Scope

### 2.1 First ship (v0.1): 7 read-only, synchronous, single-request tools

| Tool name (model-visible) | Class | Diffbot endpoint | SDK today |
| --- | --- | --- | --- |
| `diffbot_web_search` | `DiffbotWebSearch` | `GET llm.diffbot.com/api/v1/web_search` (`text`, `size`, `snippetLength`, `maxTokens`; Bearer) | `web_search()` ✅ |
| `diffbot_extract` | `DiffbotExtract` | `GET api.diffbot.com/v3/{analyze\|article\|product\|discussion\|job\|image\|video\|list\|event}` (`url`, `timeout`); Markdown via `analyze` + `mode=llm` | `extract(url, api, fmt)` ✅ |
| `diffbot_organization_search` | `DiffbotOrganizationSearch` | `POST kg.diffbot.com/kg/v3/dql`, `type:Organization` built from name, homepage, industry, city/country, employee/revenue ranges, public/private | `dql()` ✅ + builder (integration) |
| `diffbot_person_search` | `DiffbotPersonSearch` | DQL `type:Person` from name, employer, title, city/country | `dql()` ✅ + builder |
| `diffbot_news_search` | `DiffbotNewsSearch` | DQL `type:Article` from mentions, text, title, publisher, language, since/until | `dql()` ✅ + builder |
| `diffbot_kg_query` | `DiffbotKGQuery` | `POST kg/v3/dql` with raw query, `size`, `from` | `dql(query, size=, from_=)` ✅ |
| `diffbot_llm_ask` | `DiffbotLLMAsk` | `POST llm.diffbot.com/rag/v1/chat/completions` (`diffbot-small-xl`, SSE, optional `response_format` json_schema) | `ask()` / `ask_json()` ✅ |

Verified in this checkout (`diffbot` 3.4.1): `DiffbotAsync(token: str, …)` raises `ValidationError` on an empty token and does not call `resolve_token()`. It exposes `extract`, `ask`, `ask_json`, `web_search`, `dql`, `dql_parallel`, `crawl*`, `account`, `verify_token`, `entities`, `nlp`, ontology helpers, and `request()`. There are no structured DQL builders and no Enhance wrapper (`grep -i enhance src/diffbot` finds only a comment in `types.py`).

All 7 are read-only, single-request, and suit agent tool calls.

### 2.2 Deferred, with reasons

| Capability | Why deferred |
| --- | --- |
| Organization Enhance, Person Enhance | **Deferred from v0.1 (Andrew accepted 2026-12-02).** This matches Jerome's 2026-11-17 view that Enhance is "bloat for the LLM", and matches Dify's scope. No SDK Enhance wrapper is needed. Revisit only if users ask for enrichment. Nothing about AgentScope argues otherwise. |
| Crawl (`crawl*`) | An async, multi-minute job. A single tool call would block the ReAct loop. AgentScope has a background/external-execution pattern (`is_external_tool`), but that hands execution to a human or external system, which doesn't fit. Revisit as a start/poll pair if asked. |
| Bulk Enhance | Async job plus polling, the same problem as crawl. |
| Account / usage as a tool | Not an agent task. `verify_token()` may back a `DiffbotTools.check()` helper for app developers, which is not model-visible. |
| Ontology fetch as a tool | Metadata, not data. The builders embed field enums instead. |
| NLP / entities | Not in the n8n / Langflow v0.1 surface. Parity first. |
| Streaming Ask tokens as incremental `ToolChunk`s | AgentScope supports async-generator tools, so streaming is cheap. v0.1 still returns one chunk to keep the tests simple. The M1 spike checks whether streaming shows up usefully in the AgentScope console or web UI (Q6). |
| A `DiffbotCredential` class | `CredentialBase` is model-oriented (§1.2). Subclassing it for a tool would misuse the type. |
| Model provider (Diffbot LLM as a `ChatModelBase`) | A different contract: per CONTRIBUTING it needs a credential, model card YAML, and two formatters, and lands in core. "Ask" as a tool is enough for v0.1. |

---

## 3. Dependency decision: reuse the `diffbot` SDK

**Decision: depend on `diffbot>=3.4.1,<4` and use `DiffbotAsync`.** Do not hand-roll HTTP. No SDK release is needed for v0.1.

Why:

- `ToolBase.call` is `async` (1.2), and `DiffbotAsync` mirrors every method we need. No thread offloading is required, unlike `agentscope-datacircle`, which runs a sync GET via `asyncio.to_thread`.
- The SDK already handles the details we'd otherwise duplicate: Bearer vs `token=` auth per host, `snippetLength=FULL` → `rerank=none`, Markdown extract via `mode=llm`, the DQL JSON body, SSE parsing and tool-call-leak checks in `ask`, `json_schema_format`, retries, timeouts, and typed errors.
- Small footprint: `httpx` (already an `agentscope` dependency), `click`, and `rich`.
- Python compatibility: the SDK supports `>=3.9` and AgentScope `>=3.11`, so the package declares `requires-python >=3.11`.

Gaps and how to close them:

| Gap | Decision |
| --- | --- |
| Structured DQL builders + escaping | **Live in the integration** (`agentscope_diffbot/_dql.py`, with table tests). This is the same decision as Langflow. The field mapping is integration UX. Promote it to the SDK only if a second Python consumer needs it, and even then as a separate, Andrew-approved change. |
| Token resolution | Pass the token explicitly to `DiffbotAsync(token=…)`. Never call `resolve_token()`: its fallback to `DIFFBOT_API_TOKEN` / `~/.diffbot/credentials` reads machine-local state from whatever process hosts the agent. In AgentScope's multi-user Agent Service, that would leak one operator's token to every user. |
| User-Agent attribution | The SDK sends `diffbot-python/<ver>`, and there is no option to extend it. v0.1 ships with that. A distinct UA suffix is open question Q7, and would be a separate SDK option that doesn't block v0.1. |

---

## 4. Tool design

### 4.1 Seven tools vs one toolkit tool

**Recommendation: seven focused `ToolBase` subclasses, plus a small factory that returns them, plus an optional `ToolGroup` helper.**

- AgentScope's unit of model-visible behaviour is one `ToolBase` with one `input_schema` (2, 3). A single "diffbot" tool with an `operation` enum would give the model a union of unrelated arguments. The n8n and Langflow designs split for the same reason.
- `ToolGroup` is AgentScope's native way to bundle related tools that "can be activated or deactivated as a unit" (4). Offering a ready-made `diffbot` group gives agents with many tools a cheap way to hide Diffbot until it's needed. It's optional, and users who want the tools always-on pass the list to `Toolkit(tools=...)`.
- Separate classes let `is_read_only`, permissions, and descriptions be tuned per tool. They also let a future Enhance tool be added without touching the others.

### 4.2 Layout

- Distribution `agentscope-diffbot` → import package `agentscope_diffbot` (src layout, hatchling, `py.typed`), matching `agentscope-runtime` / `agentscope_runtime` and `agentscope-datacircle` / `agentscope_datacircle` (§5).
- `src/agentscope_diffbot/`:
  - `__init__.py` exports the 7 classes, `DiffbotTools`, and `__version__`.
  - `_client.py`: a shared `DiffbotAsync` holder, plus error mapping that never echoes the token.
  - `_dql.py`: builders and escaping.
  - `_base.py`: `DiffbotToolBase(ToolBase)`, which sets `is_read_only = True` and `is_concurrency_safe = True`, makes `check_permissions` return `PermissionDecision(behavior=ALLOW, …)`, and formats results.
  - One module per tool.
- `pyproject.toml`: `requires-python >=3.11`; dependencies `agentscope>=2.0.3,<3` and `diffbot>=3.4.1,<4`; authors `Diffbot <support@diffbot.com>`; licence MIT (Q2). There are no entry points, because AgentScope has none to register with.

### 4.3 User-facing API (sketch for the implementer, not code to ship in this PR)

- `DiffbotTools(token: str, *, timeout: float = 30.0, include_kg_query: bool = False)`:
  - `.tools()` returns a list of tool instances that share one client.
  - `.tool_group(name="diffbot")` returns a `ToolGroup` with a description and usage `instructions`.
  - `await .close()` closes the client. `DiffbotTools` is also an async context manager.
- Each tool class can also be built on its own: `DiffbotWebSearch(token=...)`.
- Usage in the README: `Toolkit(tools=DiffbotTools(token=os.environ["DIFFBOT_API_TOKEN"]).tools())`, then `Agent(..., toolkit=toolkit)`. The other form is `Toolkit(tool_groups=[diffbot.tool_group()])`.
- **KG Query is opt-in** (`include_kg_query=False` by default), because models write poor DQL. The class is still exported for power users. The default is open question Q4.

### 4.4 Auth and credentials

- **The token is a required constructor argument.** The package never reads `~/.diffbot/credentials` and never calls `resolve_token()`.
- **Recommended setup (README):** the application reads `DIFFBOT_API_TOKEN` from its own environment or secret manager and passes it in. This is the same pattern AgentScope's samples use for vendor keys (`os.getenv("TAVILY_API_KEY")`) and the same pattern its docs use for MCP headers (5, 16).
- **Env fallback:** if `token` is omitted, `DiffbotTools` *may* read `os.environ["DIFFBOT_API_TOKEN"]` directly and raise a clear error when it's unset. It would read the env var only, never the file. This convenience is open question Q3. The default recommendation is to require the argument explicitly, which is safest for AgentScope's multi-user Agent Service.
- The token is never part of any `input_schema`, so it is never model-visible. Error messages and `ToolChunk.metadata` never contain it.

### 4.5 Inputs, outputs, permissions

- **`input_schema`**: hand-written JSON Schema (or Pydantic `ParamsBase` models exported via `model_json_schema()`, which AgentScope provides to strip `title`) (10). Keep it small:
  - Web Search: `query` and an optional `num_results`.
  - Extract: `url` and an optional `page_type` enum.
  - Org / Person / News: a few structured fields, with enums for industry, country, language, public/private, and size buckets.
  - Ask: `question` and an optional `json_schema`.
  - KG Query: `query`, `size`, and `from`.

  Numeric knobs not meant for the model (`timeout`, `max_tokens`) are constructor options, not schema fields.
- **Descriptions are the routing signal.** Make them concrete about what Diffbot is good at. For example: "Find companies in the Diffbot Knowledge Graph by name, website, industry, location or size. Returns firmographics."
- **Output:** one `ToolChunk` with a `TextBlock`:
  - Search and KG results: compact JSON text, with long fields trimmed to a configurable character budget.
  - Extract: the Markdown body plus title and URL.
  - Ask: the answer text, or JSON when a schema is given.

  The full structured result goes in `ToolChunk.metadata`, which is "accessed within the agent" without re-parsing.
- **Errors:** map `diffbot.errors` to `ToolChunk(state=ToolResultState.ERROR, content=[TextBlock("Diffbot returned 401: check the Diffbot API token")])`, so the model can recover and retry. Don't raise for API errors. Do raise for programmer errors such as a missing token at construction.
- **Permissions:** `is_read_only = True`, so the engine's read-only fast path auto-allows these tools in every mode on current `main`. `check_permissions` also returns `ALLOW`, as the docs' `WebSearch` example does, so older 2.0.x versions behave the same. User-configured deny and ask rules still take precedence. Whether calls that spend Diffbot credits should default to ASK instead is open question Q5.

### 4.6 Structured search → DQL (injection-safe)

- Free-text values become quoted DQL string literals with `\` and `"` escaped. They are never concatenated as raw clauses. Newlines are rejected or normalised.
- Enumerated fields are validated against fixed lists. These are the same lists as the JSON Schema `enum`, so the model sees them too.
- Numbers are range-checked. `since`/`until` are parsed as ISO-8601 and re-serialised.
- Exact DQL field names come from the n8n v0.1 implementation, the same source the Langflow plan uses. 🅹 confirms them only if that source and the current ontology disagree.
- Table tests include hostile inputs: `foo" OR type:Person`, backslashes, unicode, and empty strings.

### 4.7 Client lifecycle

- `DiffbotTools` creates one `DiffbotAsync` lazily on first call and shares it across its tools. That's safe because the tools are concurrency-safe and `httpx.AsyncClient` supports concurrent requests.
- `close()` / `async with` let app developers release it. The README shows both.
- *To verify in the M1 spike:* that a lazily created client is safe across AgentScope Agent Service requests, which may run on one event loop or on several. If not, fall back to creating a client per call (`async with DiffbotAsync(...)`).

### 4.8 Icons

Not applicable. AgentScope's Python tools have no icon field. Hub entries have an `icon_url`, but hubs don't distribute Python tools (§5.4).

### 4.9 Testing

- **Unit tests (offline, always):** pytest + `pytest-asyncio`. Use `DiffbotAsync(transport=httpx.MockTransport(...))` (the SDK accepts a `transport`), or patch the client at the module.
  - Each tool's `input_schema` validates as JSON Schema.
  - `await Toolkit(tools=…).get_tool_schemas()` lists all 7 (or 6, without KG Query) names.
  - `await tool(**kwargs)` returns a `ToolChunk` with the expected text, metadata, and state.
  - Errors produce `state=ERROR`, and the token never appears in output or logs.
  - `check_permissions` returns `ALLOW`, and `check_read_only` returns `True`.
- **DQL builder table tests**, including the injection cases above.
- **Agent smoke test (CI):** an `Agent` with a scripted or fake chat model that emits one tool call per tool, to confirm the tools work inside the ReAct loop under the DEFAULT permission mode. *M1 checks* whether AgentScope ships a test or mock model we can use. If it doesn't, a minimal `ChatModelBase` stub is acceptable in tests.
- **Version matrix:** the floor (`agentscope==2.0.3`) and the latest 2.x, on Python 3.11–3.13. A weekly job also runs against `main` of `agentscope` to catch API drift.
- **Live tests (manual or scheduled, opt-in):** a few calls using a repo secret `DIFFBOT_API_TOKEN`. Never on fork PRs.

### 4.10 CI

GitHub Actions in the Diffbot-owned repo:

- `tests.yml` runs on push and PR: `uv sync --frozen`, ruff, pyright, and pytest across the matrix.
- Dependabot follows the cross-repo policy in [dependabot-audit.md](./dependabot-audit.md): allow-list `diffbot` on uv, plus monthly grouped github-actions. `agentscope` stays out of the allow list. No floor bumps unless needed.

### 4.11 Docs

- README covering:
  - Install: `pip install agentscope-diffbot` or `uv add agentscope-diffbot`.
  - Token setup.
  - The `Toolkit(tools=…)` and `ToolGroup` forms.
  - One section per tool.
  - Permission notes: read-only, auto-allowed, and how to add an ask rule if wanted.
  - A full example agent: Web Search + Extract + Organization Search.
  - An "already using MCP?" note pointing to `diffbot-mcp` as an alternative (§5.2).
- Link the README from this repo's README only after the first release (separate PR, Andrew's call).

### 4.12 Release and publish

- Copy Diffbot's usual `release.yml` from this repo: tag-triggered, **PyPI trusted publishing (OIDC)** with no stored token, plus a `workflow_dispatch` dry run.
- **No RC process.** `agentscope-diffbot` is a new PyPI package with no dependent repos. Under Diffbot's policy, RC tags are for npm packages whose dependents need syncing. It ships a stable `0.1.0` directly once Andrew gives the go. AgentScope imposes no publishing requirements of its own: no registry, no provenance requirement.
- SemVer 0.x until tool names and schemas settle. Tool `name`s are the model-facing contract, so renaming one is a breaking change.
- Author `Diffbot <support@diffbot.com>`, MIT licence (confirm, Q2). No paid listing tiers.

---

## 5. Peer comparison and distribution path

### 5.1 Search / extract / KG analogues in the AgentScope ecosystem

| Peer | Where | Shape | Auth | Notes |
| --- | --- | --- | --- | --- |
| **Core built-ins** | `agentscope.tool` | `Bash`, `PowerShell`, `Read`, `Write`, `Edit`, `Glob`, `Grep`, `Task*`, `AskUser` | n/a | **No web search, extract, or KG tool in core.** Built-ins are local/coding tools. |
| **Docs' `WebSearch` example** | Python Tool page (3) | `ToolBase` subclass, `is_read_only = True`, `check_permissions` → `ALLOW`, `call` → `ToolChunk` | not shown | The pattern we copy. |
| **PR #2931** (DuckDuckGo `WebSearch` built-in) | core, **open** since 2026-09-28 | built-in tool | none (keyless) | Unreviewed. The repo's PR-guard bot flagged it for not linking an issue. Evidence that core doesn't readily take search tools. |
| **Tavily** in `agentscope-samples` deep research | samples repo | **MCP**: `StdIOStatefulClient(… "tavily-mcp@latest" …, env={"TAVILY_API_KEY": os.getenv(...)})` | env var passed by the app | The official samples consume vendor search through MCP, not a Python package. |
| **ModelStudio Search / SearchLite** | `agentscope-runtime` (`agentscope_runtime.tools.searches`) with an `agentscope_tool_adapter` | Alibaba first-party components adapted to AgentScope, LangGraph, and AutoGen | DashScope key | First-party only. The runtime repo was last pushed 2026-06-04. 2.x compatibility not verified. |
| **`agentscope-bricks`** | archived 2026-01 | ModelStudio search components | — | Archived, so not a model to follow. |
| **`agentscope-datacircle`** (third party) | PyPI + `waynehamadi/agentscope-datacircle` | 4 read-only `ToolBase` subclasses plus a `tools()` factory; also supports 1.x via `register(toolkit)` | keyless API | **Closest structural peer:** a vendor-style `agentscope-<vendor>` package, `ToolBase` subclasses that return `ALLOW`, used via `Toolkit(tools=…)`. Only one such package was found, so this is weak evidence and only one data point. |
| **AgentScope Java Harness** (`web_search` / `web_fetch`, Tavily) | `agentscope-java` | built-in, opt-in (PR #4103) | `TAVILY_API_KEY` | Java only, out of scope. Shows the Java line is moving web tools to opt-in. |

### 5.2 Diffbot already reachable via MCP

`diffbot-mcp` is listed in the **official MCP Registry** as `io.github.diffbot/diffbot-mcp` (v0.2.1). It has a PyPI stdio package and a remote `https://mcp.diffbot.com/mcp` endpoint. AgentScope users can already connect it with `MCPClient(..., mcp_config=HttpMCPConfig(url=..., headers={"Authorization": "Bearer …"}))` (5).

**Why a native package anyway:**

- The tools are typed and read-only, so they are auto-allowed. The MCP doc says MCP tools with `readOnlyHint` still ASK in DEFAULT mode, and the engine code disagrees (§1.3).
- No stdio subprocess, and no dependency on a remote MCP endpoint.
- Structured, injection-safe Org/Person/News search, which matches the n8n and Langflow surface.
- Native `ToolGroup` support.

Whether the GitHub MCP Registry (the one `GitHubMCPHub` reads) lists `diffbot-mcp` was **not verified**: the search parameter didn't filter. Any listing work belongs to `diffbot-mcp`, not this plan.

### 5.3 How vendors package for AgentScope

- AgentScope-owned packages use `agentscope-<thing>` → `agentscope_<thing>` (`agentscope-runtime`, `agentscope-bricks`).
- The one third-party vendor-style package uses the same shape (`agentscope-datacircle`).
- No PyPI or GitHub policy reserving the `agentscope-` prefix was found. CONTRIBUTING doesn't mention third-party packages.
- Vendors mostly reach AgentScope through MCP (Tavily in samples). No vendor-maintained search/extract package for AgentScope was found on PyPI: `agentscope-{tavily,exa,firecrawl,serpapi,brightdata,jina,apify,composio,…}` are all 404. So Diffbot would be early, with little precedent either way.

**Name recommendation: `agentscope-diffbot`** (import `agentscope_diffbot`). It follows the framework's own `agentscope-*` naming and the one vendor peer, and `agentscope-diffbot` is unclaimed on PyPI (404, checked 2026-12-03). It also mirrors the Langflow choice of framework prefix + `diffbot` (`lfx-diffbot`). The alternative `diffbot-agentscope` (also 404) would sort with Diffbot packages but goes against the AgentScope-side precedent.

---

### 5.4 Distribution: where the tools live

**Recommendation: (1) a Diffbot-owned `agentscope-diffbot` package on PyPI.**

| Option | Verdict | Why |
| --- | --- | --- |
| **1. Diffbot-owned PyPI package** (`agentscope-diffbot`, repo `diffbot/agentscope-diffbot`) | ✅ **Primary** | This is how any tool reaches an AgentScope agent: construct `ToolBase` instances and pass them to `Toolkit` (2, 3). No plugin registry or entry point exists, so a package is all that's needed. Diffbot controls releases and fixes, there's no coupling to AgentScope's release cadence, and no outward PR is needed to ship. The only vendor-style peer does exactly this. |
| **2. Upstream into `agentscope-ai/agentscope` core** (`agentscope.tool`) | ❌ Not now | Core built-ins are local/coding tools only. CONTRIBUTING has no guide for adding tools and says that for other modules contributors should "open an issue first so we can coordinate". It also says "Don't add dependencies casually", so a `diffbot` dependency is a hard sell. The only web-search built-in PR (#2931) is unreviewed after two months. Credentials in core are model-only. This would be an outward issue/PR that needs Andrew's go, with a low chance of acceptance. |
| **3. AgentScope hubs** (MCP Hub, Skill Hub) | ❌ Not a path for these tools | The MCP Hub is "a catalog of MCP servers", backed by the GitHub MCP Registry. The Skill Hub is "a catalog of skills" (a `SKILL.md` folder), backed by ClawHub (6, 7). Neither distributes Python tools. Getting `diffbot-mcp` into the GitHub MCP Registry would be a separate `diffbot-mcp` task, outward and gated. It isn't part of this plan. |
| **4. Examples / docs contribution** | Later, optional, gated | CONTRIBUTING routes "complete, production-style applications" to `agentscope-samples`, and keeps `examples/` in core for framework-feature demos. The 2.x docs have no integrations or partners page. A Diffbot research-agent sample in `agentscope-samples` using `agentscope-diffbot`, opened after an issue, is the realistic first public step **after** 0.1.0 ships. Andrew's explicit go is required. |
| **5. `agentscope-runtime` adapter tools** | ❌ No | Alibaba first-party ModelStudio components. No documented third-party intake process exists. |

**Where code lives before the repo exists:** nowhere public. The M1 spike runs in a local scratch directory. No integration code goes into `diffbot-python`: its `release.yml` tags `v*` for the SDK, and mixing packages would complicate releases.

---

## 6. Phased milestones

| # | Milestone | Who | Exit criteria |
| --- | --- | --- | --- |
| **M0** | Decisions: distribution path (Q1), name/repo/author/licence (Q2), confirm the v0.1 7-tool scope, auth fallback (Q3), KG Query default (Q4), permission default (Q5), upstream authorization (Q8). | 🅰 | Answers recorded in this doc. |
| **M1** | **Local spike** (no repo, no publish). Build `diffbot_web_search` and `diffbot_extract` as `ToolBase` subclasses on `agentscope` 2.0.12 (and 2.0.3), Python 3.11. Run them inside an `Agent` in DEFAULT permission mode. Confirm: no confirmation prompt; `ToolChunk` and metadata render in the console; shared-client lifecycle; whether streaming Ask chunks are useful; and a test or mock model for CI. | 🛠 locally | Findings appended to the research notes; §4 amended if needed. |
| **M2** | **Repo + scaffold.** Create `diffbot/agentscope-diffbot`, enable Actions, add a PyPI trusted publisher (a pending publisher for the new project name), branch protection, and Dependabot per policy. | 🅰 creates repo + PyPI publisher; 🛠 scaffolds via PR | `tests.yml` green on an empty package. |
| **M3** | **v0.1 tools.** All 7 tools, DQL builders + injection tests, `DiffbotTools` factory + `ToolGroup` helper, README with an example agent. | 🛠 PRs; 🅰 reviews and merges (no bot merges) | Unit + agent-smoke CI green on the matrix; manual live run recorded. |
| **M4** | **Release 0.1.0** (stable, no RC). Tag → trusted publishing → GitHub release. | 🅰 go to tag; 🛠 tags | `pip install agentscope-diffbot` works in a clean venv with `agentscope` 2.x. |
| **M5** | SDK README link to the new package (separate PR in `diffbot-python`). | 🛠 drafts; 🅰 merges | Linked. |
| **M6** | *(Optional, gated)* Upstream visibility: an issue on `agentscope-ai/agentscope-samples` (or `agentscope-ai/agentscope`) proposing a Diffbot research-agent sample, then the PR if maintainers agree. | 🅰 **explicit go required** before any post; 🛠 drafts | Maintainers' decision. |
| — | DQL field names disagree with the n8n source or the ontology | 🅹 only if triggered | Confirmed field list. |

---

## 7. Open questions for Andrew

1. **Primary distribution path:** approve a Diffbot-owned PyPI package (§5.4, option 1), with no core PR and the hubs out of scope?
2. **Name, repo, author, licence:** `agentscope-diffbot` (import `agentscope_diffbot`), repo `diffbot/agentscope-diffbot` (🅰 creates), author `Diffbot <support@diffbot.com>`, MIT? The alternative name is `diffbot-agentscope`.
3. **Auth fallback:** should the token be strictly explicit (recommended), or may `DiffbotTools()` fall back to reading the `DIFFBOT_API_TOKEN` env var (never `~/.diffbot/credentials`)?
4. **KG Query in the default tool list:** exclude it by default (recommended, since models write poor DQL) with an `include_kg_query=True` opt-in, or include it?
5. **Permission default:** auto-allow all 7 tools (read-only, `ALLOW`; recommended, matching AgentScope's own `WebSearch` example), or return PASSTHROUGH so that DEFAULT mode asks the user before spending Diffbot credits?
6. **Streaming Ask:** keep v0.1 as one `ToolChunk`, or stream the answer incrementally (AgentScope supports it)? This is decided after the M1 spike.
7. **Attribution:** a distinct User-Agent (for example `agentscope-diffbot/0.1 diffbot-python/3.4`)? It would be a separate small SDK option and doesn't block v0.1.
8. **Upstream authorization:** once this plan is accepted, is an issue or PR on `agentscope-ai/agentscope-samples` (or core) authorized? This needs explicit go and happens no earlier than M6.
9. **Other public paths:** do you want `diffbot-mcp` checked or listed in the GitHub MCP Registry, so that AgentScope's `GitHubMCPHub` can install it? This is a separate task for `diffbot-mcp`, outward, and gated.
10. **Minimum AgentScope version:** `>=2.0.3` (the first release with `ToolBase.call`), or simply the latest 2.0.x at implementation time?

---

## 8. Recommended first milestone

**M0 + M1.** Andrew answers Q1–Q5 and Q8. The implementer runs the local spike: `diffbot_web_search` and `diffbot_extract` as `ToolBase` subclasses backed by `DiffbotAsync` from the released `diffbot` 3.4.x, inside an AgentScope 2.0.12 `Agent` in DEFAULT permission mode. The spike confirms no confirmation prompt, readable `ToolChunk` output, a safe client lifecycle, and a CI-friendly way to drive an agent without a real LLM. Findings go into the research notes and §4. This needs no new repo, no SDK change, and no outward post. Meanwhile 🅰 creates `diffbot/agentscope-diffbot` and the PyPI pending publisher so M2 can start as soon as the spike lands.

---

## 9. Outward-facing steps (each is a gate; none is done by this PR)

Each item below needs **Andrew's explicit go** at the milestone listed. This plan's PR does none of them.

| Step | Milestone | Notes |
| --- | --- | --- |
| Create the public repo `diffbot/agentscope-diffbot` | M2 | 🅰 (or 🅹 if org-owner rights are needed). |
| Register the PyPI pending trusted publisher for `agentscope-diffbot` | M2 | This reserves the project name on publish. |
| Publish `agentscope-diffbot` 0.1.0 to PyPI and create the GitHub release | M4 | Stable, no RC. |
| Link the package from the `diffbot-python` README | M5 | Separate PR, merged by Andrew. |
| Open an issue on `agentscope-ai/agentscope-samples` or `agentscope-ai/agentscope` proposing a sample | M6 | Issue before PR, per CONTRIBUTING. |
| Open a sample PR on `agentscope-ai/agentscope-samples` | M6 | Only after the maintainers respond. |
| Open a docs PR on `agentscope-ai/docs` | M6+ | Only if maintainers ask; the 2.x docs have no integrations page today. |
| Open a core PR adding Diffbot tools to `agentscope.tool` | not recommended | Listed for completeness. |
| Post in AgentScope Discussions, Discord, or DingTalk; star the repo; any other announcement | any | Each needs a go. |
| List `diffbot-mcp` in the GitHub MCP Registry / AgentScope MCP Hub | separate `diffbot-mcp` task | Out of scope here (Q9). |
