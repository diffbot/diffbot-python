# Microsoft Agent Framework integration for Diffbot: plan

> **Status:** plan only. Written 2026-12-03. **Audience:** the implementer (🛠) and Andrew (🅰).
> This PR adds no code, no scaffold, no package, and no published artifacts. Nothing here has been posted to `microsoft/agent-framework`, PyPI, NuGet, or Microsoft Learn.
> Sources, raw findings, and pages that could not be opened: [microsoft-agent-framework-research-notes.md](./microsoft-agent-framework-research-notes.md).
> Sibling plans: [langflow-integration.md](./langflow-integration.md) (PR #18, conventions reused here), [agentscope-integration.md](./agentscope-integration.md), [dependabot-audit.md](./dependabot-audit.md).

Legend: 🅰 Andrew must act or approve · 🛠 implementer · 🅹 Jerome (only where a Diffbot API fact needs confirming)

---

## 0. TL;DR

- **Ship a Diffbot-owned Python package on PyPI: `agent-framework-diffbot`** (import `agent_framework_diffbot`), published by Diffbot (`Diffbot <support@diffbot.com>`) from a new repo `diffbot/agent-framework-diffbot`. This is the pattern Microsoft's own package design doc uses for connector names (`agent-framework-<vendor>`), and at least ten vendors already publish their own packages this way. Seven were checked in PyPI metadata (`agent-framework-goodmem`, `-membase`, `-mnemoverse`, `-recallic`, `-plimsoll`, `-botsrated`, `-agent-commerce`), and more are listed in Microsoft's community catalog. Every wheel inspected imports as `agent_framework_<vendor>`, not `agent_framework.<vendor>`. No core PR is needed to ship.
- **Tools are plain `FunctionTool`s.** Users pass them to `agent_framework.Agent(..., tools=[...])` or per run with `agent.run(..., tools=[...])`. The package exposes a small `DiffbotTools` class that holds one `DiffbotAsync` client and returns `list[FunctionTool]` from `.tools()`. Vendor peers (`agent-framework-recallic`, `-mnemoverse`, `-agent-commerce`) use the same factory pattern.
- **v0.1 = 7 read-only, single-request tools:** Web Search, Page Extract, Organization Search, Person Search, News Search, KG DQL Query, LLM Ask. This matches the n8n and Langflow v0.1 surface. **Org/Person Enhance are deferred** (Andrew, 2026-12-02). All tools are `async`, set `approval_mode="never_require"` because they are read-only, and validate input with Pydantic models. Org, Person, and News search build escaped DQL. Raw DQL is opt-in and left out of the default tool list.
- **Reuse the official SDK as-is:** `diffbot>=3.4.1,<4` with `DiffbotAsync`. No SDK change is needed.
- **Auth:** resolve the token with MAF's own connector convention, `agent_framework.load_settings(..., env_prefix="DIFFBOT_")`, which checks an explicit `api_token=` argument, then an opt-in `.env` file, then `DIFFBOT_API_TOKEN`. Pass the result to `DiffbotAsync(token=...)`. Never call `diffbot.resolve_token()` and never read `~/.diffbot/credentials`. Apps that keep secrets in Azure Key Vault or similar read the secret themselves and pass `api_token=`.
- **Python only for v0.1.** .NET would be a separate NuGet package. The `Microsoft.*` prefix is reserved on NuGet, so the name would be `Diffbot.*`, and Diffbot has no maintained .NET SDK. It is deferred to a later phase (Q4).
- **The first public step after release is a one-row PR to MAF's community-projects catalog** (`python/samples/community-projects.md`, "Tools" section). Microsoft syncs that file to Learn. It needs Andrew's explicit go. **An upstream package inside `microsoft/agent-framework` is not recommended:** in-repo connectors are authored and released by Microsoft, and non-trivial PRs need a maintainer-approved issue first.
- **Gate:** Andrew creates `diffbot/agent-framework-diffbot` and sets up a PyPI trusted publisher. Until then, M1 is a local spike, and its findings go back into this plan.

---

## 1. Microsoft Agent Framework requirements (as of 2026-12-03)

Current Python release: **`agent-framework` / `agent-framework-core` 1.26.0** (PyPI, 2026-11-12; GitHub release `python-1.26.0`). Core is `released` and "Production/Stable", MIT, `requires-python >=3.11`. Current .NET release: `Microsoft.Agents.AI` 1.28.0 (NuGet). Official repo: `microsoft/agent-framework` (not archived, pushed 2026-12-03). There is also a Go SDK, `microsoft/agent-framework-go`, which is out of scope.

### 1.1 Sources actually opened

| # | Title | URL |
| --- | --- | --- |
| 1 | Repo metadata and `python/packages/` listing | https://github.com/microsoft/agent-framework/tree/main/python/packages |
| 2 | Python Package design for Agent Framework | https://github.com/microsoft/agent-framework/blob/main/docs/design/python-package-setup.md |
| 3 | Python coding standard | https://github.com/microsoft/agent-framework/blob/main/python/CODING_STANDARD.md |
| 4 | `CONTRIBUTING.md` | https://github.com/microsoft/agent-framework/blob/main/CONTRIBUTING.md |
| 5 | `python/AGENTS.md` | https://github.com/microsoft/agent-framework/blob/main/python/AGENTS.md |
| 6 | `python/PACKAGE_STATUS.md` | https://github.com/microsoft/agent-framework/blob/main/python/PACKAGE_STATUS.md |
| 7 | `python/CHANGELOG.md` | https://github.com/microsoft/agent-framework/blob/main/python/CHANGELOG.md |
| 8 | Core public API (`agent_framework/__init__.py`), `_tools.py` (`FunctionTool`, `tool`), `_settings.py` (`load_settings`, `SecretString`), `exceptions.py` | https://github.com/microsoft/agent-framework/tree/main/python/packages/core/agent_framework |
| 9 | Core lazy vendor shims (`agent_framework/mem0/__init__.py`, `agent_framework/tools/__init__.py`) | https://github.com/microsoft/agent-framework/blob/main/python/packages/core/agent_framework/mem0/__init__.py |
| 10 | In-repo connector `pyproject.toml`s (core, tools, mem0, typesafe, nvidia, oracle, mongodb, cohere, mistral, monty) | https://github.com/microsoft/agent-framework/blob/main/python/packages/tools/pyproject.toml |
| 11 | Samples: `01-get-started/02_add_tools.py`, `02-agents/tools/README.md`, `02-agents/tools/tool_in_class.py` | https://github.com/microsoft/agent-framework/tree/main/python/samples/02-agents/tools |
| 12 | Python community-projects catalog | https://github.com/microsoft/agent-framework/blob/main/python/samples/community-projects.md |
| 13 | Community-project catalog review skill (eligibility rules) | https://github.com/microsoft/agent-framework/blob/main/.github/skills/community-projects/SKILL.md |
| 14 | Catalog PRs #10032, #10160, #10270, #10517 | https://github.com/microsoft/agent-framework/pull/10160 |
| 15 | Learn: Tools Overview | https://learn.microsoft.com/en-us/agent-framework/agents/tools/ |
| 16 | Learn: Agent Framework Integrations | https://learn.microsoft.com/en-us/agent-framework/integrations/ |
| 17 | Learn: Tool integrations (by component) | https://learn.microsoft.com/en-us/agent-framework/integrations/by-component/tools/ |
| 18 | Learn: Community projects for Agent Framework | https://learn.microsoft.com/en-us/agent-framework/integrations/community-projects |
| 19 | PyPI simple index (all `agent-framework*` names) and PyPI JSON for ~20 of them | https://pypi.org/simple/ · https://pypi.org/pypi/agent-framework-core/json |
| 20 | Wheels (file listing + METADATA only, not executed) of 8 vendor-published `agent-framework-*` packages | e.g. https://pypi.org/project/agent-framework-goodmem/ |
| 21 | PEP 752: Implicit namespaces for package repositories | https://peps.python.org/pep-0752/ |
| 22 | NuGet search API for `Microsoft.Agents.AI*` | https://azuresearch-usnc.nuget.org/query?q=Microsoft.Agents.AI |
| 23 | NuGet ID Prefix Reservation | https://learn.microsoft.com/en-us/nuget/nuget-org/id-prefix-reservation |
| 24 | `diffbot/diffbot-mcp` README (hosted MCP endpoint) | https://github.com/diffbot/diffbot-mcp |

### 1.2 Requirements that shape the design

- **Agent and tools API (repo is ground truth):** `from agent_framework import Agent, tool, FunctionTool`. `Agent(client=..., instructions=..., tools=[...])`. Tools can also be passed per call with `agent.run(query, tools=[...])` (11). `@tool(name=, description=, schema=, approval_mode=, max_invocations=, ...)` wraps a sync or async function. `FunctionTool(name=, description=, func=, input_model=, approval_mode=, ...)` is the direct form (8). Bound methods work as tools (`tool_in_class.py`) (11).
- **Input validation:** "Use a Pydantic model when runtime validation matters." JSON-schema dicts get only top-level checks and "must not be treated as an authorization or security boundary" (8, 11).
- **Approval:** the default is `approval_mode="never_require"`. Learn warns: "Tool calls and arguments are generated by the model. Validate and authorize them before application code performs side effects" (15). All Diffbot tools are read-only, so `never_require` fits, but we still validate inputs.
- **Duplicate tool names raise** (`_ensure_unique_tool_names` in `_tools.py`). Prefix our tool names with `diffbot_`.
- **Async:** "Use asynchronous APIs for I/O … Async code MUST NOT block the event loop with synchronous network … work" (3). Use `DiffbotAsync`.
- **Settings:** "Connector constructors MUST use `load_settings` to resolve explicit keyword arguments, an explicitly selected `.env` file, process environment variables, and defaults." An injected client must be accepted without credentials (3). `load_settings` and `SecretString` are exported from the root `agent_framework` package (8).
- **Secrets:** "Secrets, credentials, tokens, and sensitive user content MUST NOT be logged or emitted to telemetry by default" (3).
- **Errors:** core defines `ToolException` and `ToolExecutionException` (8). The coding standard maps "Tool execution failure" to the `ToolException` branch (3).
- **Package layout and naming (2):** connector packages are named `agent-framework-<vendor>[-<feature>]`. For small vendors "we can skip the feature/brand part, so `mem0`, `redis`". In-repo packages import as `agent_framework_<name>`, and core re-exports them lazily from `agent_framework.<vendor>` through a shim **that lives in core** (9). A third party cannot add `agent_framework.diffbot` without a core PR, and must not install files into core's regular (non-namespace) `agent_framework` package.
- **Python:** core requires `>=3.11` (10). This SDK supports `>=3.9`, so it is compatible.
- **Upstream contribution rules (4):** "Except for trivial changes, create or reuse an issue before starting implementation" and "Wait for a maintainer to add the `ready-for-implementation` label". Non-trivial PRs without an agreed issue "may be closed without detailed review". External PRs that touch `.github/workflows/` "will be closed". "DON'T make new APIs without filing an issue". AI-assisted contributions are allowed under `AI_CONTRIBUTIONS.md` (not opened).
- **Who publishes in-repo packages:** every in-repo `pyproject.toml` checked has `authors = [{ name = "Microsoft", email = "af-support@microsoft.com" }]`, including vendor-contributed connectors (typesafe, nvidia, oracle, mongodb) (10). The design doc says releases go "to pypi" through Microsoft's "ESRP pipeline" (2).
- **Community catalog (12, 13, 18):** a Microsoft-maintained list of "published, community-maintained projects", organized by component (`Tools`, `Context providers`, `Middleware`, …), synced to Learn. Rules: the project must already be published, use neutral wording, and have an `Issues` link to the vendor's own issue-creation URL (`/issues/new` or `/issues/new/choose`). **Excluded:** "MCP servers or gateways that only require Agent Framework's standard MCP client or tool configuration", and "Official Microsoft-owned integrations". Vendors list themselves with a direct one-row PR (PRs #10032, #10160, #10270, merged within minutes).

### 1.3 What changed recently (docs vs repo; repo is ground truth)

- [x] **`@ai_function` → `@tool`, `AIFunction` → `FunctionTool`** ([BREAKING], CHANGELOG #3413). The package design doc (2) still shows `@ai_function` and `Agent(model_client=...)`. Current samples use `@tool` and `Agent(client=...)`.
- [x] **`ChatAgent` → `Agent`, `ChatMessage` → `Message`** ([BREAKING], #3747). Some older blog posts and the task's starting notes may still say `ChatAgent`.
- [x] **`create_agent` → `as_agent`** (#3249).
- [x] **The design doc's file tree** (`agent_framework-mem0/`) is stale. Packages ship a top-level `agent_framework_<name>/` module (10, 20).
- [x] **The Learn community page still listed a "Tools" row (Engram) on 2026-11-27.** The repo catalog removed it on 2026-12-03 (PR #10517, "Remove broken community project link"). The repo **Python catalog currently has no Tools section.** A Diffbot row would recreate it. Broken links get rows removed, so the project and issue links must stay live.
- [x] **Microsoft placeholder-registered `agent-framework-*` names on PyPI** on 2025-09-30, all version `0.0.0a1` by Microsoft: `-community`, `-chroma`, `-pinecone`, `-weaviate`, `-milvus`, `-astradb`, `-google`, `-aws`, `-mongodb-atlas`, and others (19). `agent-framework-diffbot` is **not** among them and is unclaimed.
- [x] **The Learn "Tool integrations" page** (dated 2026-07-29) lists only Foundry Toolbox and Shell tools. There are no third-party search or extract tools in Microsoft-owned docs (17).

---

## 2. Scope

### 2.1 First ship (v0.1): 7 read-only, single-request tools

| Tool name (model-visible) | Diffbot endpoint | SDK today |
| --- | --- | --- |
| `diffbot_web_search` | `GET llm.diffbot.com/api/v1/web_search` (`text`, `size`, `snippetLength`, `maxTokens`; Bearer) | `web_search()` ✅ |
| `diffbot_extract` | `GET api.diffbot.com/v3/{analyze\|article\|product\|discussion\|job\|image\|video\|list\|event}` (`url`, `timeout`). Markdown via `analyze` + `mode=llm` | `extract(url, api, fmt)` ✅ |
| `diffbot_search_organizations` | `POST kg.diffbot.com/kg/v3/dql`, `type:Organization` built from name, homepage, industry, city/country, employee/revenue ranges, public/private | `dql()` ✅ + builder (integration) |
| `diffbot_search_people` | DQL `type:Person` from name, employer, title, city/country | `dql()` ✅ + builder |
| `diffbot_search_news` | DQL `type:Article` from mentions, text, title, publisher, language, since/until | `dql()` ✅ + builder |
| `diffbot_dql` *(opt-in)* | `POST kg/v3/dql` with raw query, `size`, `from` | `dql(query, size=, from_=)` ✅ |
| `diffbot_ask` | `POST llm.diffbot.com/rag/v1/chat/completions` (`diffbot-small-xl`, SSE, optional `response_format` json_schema) | `ask()` / `ask_json()` ✅ |

Verified in this checkout (`diffbot` 3.4.1, `src/diffbot/client.py`):

- `DiffbotAsync(token, *, timeout, retry, …, transport)` raises `ValidationError` on an empty token and does **not** call `resolve_token()`.
- It exposes async `extract`, `ask` (async iterator of text chunks), `ask_json`, `web_search`, `dql`, `dql_parallel`, `crawl*`, `account`, `verify_token`, `entities`, `nlp`, ontology helpers, `request()`, and `close()`.
- There are no structured DQL builders and no Enhance wrapper.
- User-Agent is fixed at `diffbot-python/<version>`.

### 2.2 Deferred, with reasons

| Capability | Why deferred |
| --- | --- |
| Organization Enhance, Person Enhance | **Deferred by Andrew (2026-12-02).** This matches Jerome's 2026-11-17 view that Enhance is "bloat for the LLM", and Dify's scope. Org/Person Search already find entities. No SDK `enhance()` is needed. Revisit only if users ask for enrichment. Research found no MAF-specific reason to change this. |
| Crawl (`crawl*`) | Async multi-minute jobs. A function tool would block the agent loop. MAF has workflows and long-running hosting, but that is a different contract. Revisit as a start/poll tool pair or a workflow executor. |
| Bulk Enhance | Async job, the same problem as crawl. |
| Account / usage as a tool | Not an agent task. `verify_token()` may back an optional `await DiffbotTools.check()` helper later (not a tool). |
| Ontology fetch as a tool | Metadata, not data. Builders embed enums at build time. |
| NLP / entities | Not in the n8n/Langflow v0.1 surface. Keep parity first. |
| Context provider (`ContextProvider` subclass that pre-fetches Diffbot results before a run) | A real MAF extension point (`agent-framework-recallic` / `-mnemoverse` ship one), but it's a different UX: automatic retrieval vs model-chosen tools. Consider for 0.2 (Q6). |
| Middleware, chat client for Diffbot LLM | The Diffbot LLM endpoint is OpenAI-compatible at the chat-completions level. If users want it as a *model*, the existing `OpenAIChatCompletionClient` with a custom base URL may already work. The catalog explicitly excludes such "OpenAI-compatible endpoint" integrations (13). v0.1 exposes Ask as a tool only. |
| Streaming Ask tokens to the caller | v0.1 collects the SSE stream into one string, because a tool result is a single value. |
| .NET package | §4.11 and Q4. |

---

## 3. Dependency decision: reuse the `diffbot` SDK

**Decision: depend on `diffbot>=3.4.1,<4` and use `DiffbotAsync`.** Do not hand-roll HTTP.

- MAF connectors depend on vendor SDKs as required dependencies. The design doc says "All dependencies for a subpackage should be required dependencies in that package" (2). Vendor peers do the same (`agent-framework-agent-commerce` depends on `agent-commerce-client`) (20).
- The SDK already handles Bearer vs `token=` per host, `snippetLength=full` → `rerank=none`, Markdown extract via `mode=llm`, the DQL JSON body, SSE parsing, `json_schema_format`, retries, and typed errors.
- The MAF coding standard requires async I/O (3). `DiffbotAsync` mirrors every method we need.
- `httpx` is the only notable transitive dependency. `click` and `rich` come with the SDK's CLI and are small.

Other dependencies: `agent-framework-core>=1.26,<2`. Depend on core, not the `agent-framework` meta package, as every vendor peer inspected does (20). Pydantic comes from core.

| Gap | Decision |
| --- | --- |
| Structured DQL builders and escaping | **Live in the integration** (`_dql.py` with table tests), as in the Langflow plan. Promote to the SDK only if a second Python consumer needs it. Standing policy: don't expand SDK coverage without a real need. |
| Token resolution | `load_settings` (MAF) → `DiffbotAsync(token=...)`. Never `resolve_token()`. |
| User-Agent attribution | The SDK sends `diffbot-python/<ver>`. MAF's own clients add `agent-framework-python` to their User-Agent (2). Whether Diffbot wants `agent-framework-diffbot/<ver>` for analytics is Q7. It would be a small, separate SDK option and doesn't block v0.1. |

---

## 4. Tool design

### 4.1 One toolkit object, several focused tools

**Recommendation: one `DiffbotTools` class whose `.tools()` returns 6 `FunctionTool`s by default (7 with `include_dql=True`).** Do not build one mega-tool with an `operation` argument.

- MAF tools are independent functions with their own schema and description. The model routes on the description (15). A single tool with an operation enum gives the model one tool with a union of irrelevant arguments. n8n and Langflow both split by operation for the same reason.
- Sharing one `DiffbotAsync` across tools needs an object that owns the client lifecycle. That is the `tool_in_class.py` pattern (11), and vendor peers return `list[FunctionTool]` from a factory: `RecallicContextProvider.tools()`, mnemoverse `_tools.py`, `agent_commerce_tools()` (20).
- Also export each tool as a standalone factory (`web_search_tool(client)`, …) so users can pick one without the class.
- Raw DQL is **opt-in** (`include_dql=True`). Models write poor DQL, and the structured search tools cover the common cases.

Intended usage (illustrative only, not code in this PR):

```python
from agent_framework import Agent
from agent_framework_diffbot import DiffbotTools

async with DiffbotTools() as diffbot:          # token from DIFFBOT_API_TOKEN or api_token=...
    agent = Agent(client=..., instructions="...", tools=diffbot.tools())
    print(await agent.run("Who is the CEO of Diffbot, and what has the company announced lately?"))
```

### 4.2 Layout

- Repo `diffbot/agent-framework-diffbot` (🅰 creates). Distribution `agent-framework-diffbot` → module `agent_framework_diffbot/`.
- Module layout follows the design doc: a folder with an `__init__.py` that exposes the public interface (`__all__`) and private `_files.py` modules (2):
  - `__init__.py`: `DiffbotTools`, `DiffbotSettings`, the per-tool factories, `__version__`.
  - `_toolkit.py`: the class, client lifecycle, and `load_settings`.
  - `_tools.py`: the 7 async functions, Pydantic input models, descriptions, and result shaping.
  - `_dql.py`: builders and escaping.
  - `_errors.py`: SDK error → `ToolExecutionException` mapping.
  - `py.typed`.
- `pyproject.toml`: hatchling (or uv_build). `requires-python >=3.11`. Dependencies `agent-framework-core>=1.26,<2` and `diffbot>=3.4.1,<4`. Authors `Diffbot <support@diffbot.com>`. MIT licence (Q2). Classifiers matching MAF peers. Project URLs include `Issues = https://github.com/diffbot/agent-framework-diffbot/issues`, which the catalog row needs.
- Logging: a single `logging.getLogger("agent_framework_diffbot")`. MAF's `get_logger` convention applies to in-repo code. Mirroring it is optional for an external package (verify in M1).

### 4.3 Auth and credentials

- `DiffbotTools(api_token: str | None = None, *, client: DiffbotAsync | None = None, env_file_path: str | None = None, timeout: float | None = None)`.
- Resolution follows the MAF coding standard's connector pattern (3), shown here as prose rather than code: call `load_settings(DiffbotSettings, env_prefix="DIFFBOT_", required_fields=[] if client else ["api_token"], api_token=api_token, env_file_path=env_file_path)`. Then build `DiffbotAsync(token=settings["api_token"].get_secret_value())`, or use the injected `client`. The env var resolves to `DIFFBOT_API_TOKEN`, the same name the rest of Diffbot's tooling uses, but here it is read by **MAF's** settings loader.
- **Never** call `diffbot.resolve_token()`, which would add a silent fallback to `~/.diffbot/credentials`. Never read machine-local credential files.
- Azure Key Vault, Foundry project secrets, or any app secret store: the app reads the secret and passes `api_token=`. The README shows this. No Azure dependency in the package.
- The token is never a tool argument, so it is never model-visible. It is held as `SecretString` until the client is built (`str()`/`repr()` mask it) (8). Never log it or put it in exception text.
- If no token is available, fail at construction with a clear message. This is before any agent run, and follows "Invalid combinations MUST fail before execution" (3).

### 4.4 Tool signatures, descriptions, results

- **Async functions with Pydantic input models.** Only natural-language arguments are model-facing:
  - `query` for web search
  - `url` plus an optional `page_type` enum for extract
  - name/homepage/industry/location/size fields for org search
  - name/employer/title/location for person search
  - mentions/text/title/publisher/language/since/until for news search
  - `question` plus an optional JSON schema for ask
  Limits like `size`, `timeout`, and `max_tokens` are constructor settings with model-facing caps, not free arguments. This keeps schemas small and stops a model from requesting 1,000 results.
- **Descriptions** are the routing signal. Write them per tool, concrete about what Diffbot is good at. The DQL description says it expects valid DQL and is for experts.
- **Results:** return compact JSON strings. Trim KG entities to a documented field subset, and give extract the Markdown body plus title/url. This keeps token use predictable. Use `result_parser` or shape the result in the function; the docstring recommends the latter (8).
- **Ask:** collect `DiffbotAsync.ask()` chunks into one string. With a schema, use `ask_json(schema=...)` and return JSON.
- **Errors:** map `diffbot.errors` (401/403 → "check DIFFBOT_API_TOKEN", 429 → rate-limited, timeouts) to `ToolExecutionException` with a short, token-free message. Confirm in M1 how MAF surfaces a raised exception to the model, versus returning an error string as in `function_tool_recover_from_failures.py` (11).
- `approval_mode="never_require"` on all tools (read-only). Users who want human review can wrap them with `ToolApprovalMiddleware` without package changes.

### 4.5 Structured search → DQL (injection-safe)

The same rules as the Langflow plan §4.5. Copy the field mapping from the n8n v0.1 implementation; 🅹 confirms only if n8n and the current ontology disagree.

- Free text becomes quoted DQL string literals with `\` and `"` escaped. Newlines are rejected.
- Enumerated fields (industry, country, language, public/private, size buckets) are `Literal`/`Enum` in the Pydantic model, so validation rejects anything else before a request is made.
- Numbers are range-checked. Dates are ISO-8601, parsed and re-serialised.
- Hostile-input table tests: `foo" OR type:Person`, backslashes, unicode, empty strings.

### 4.6 Icons

Not applicable. MAF is a code-first SDK with no tool palette. The catalog row has no icon field (12).

### 4.7 Testing

- **Unit (offline, always):** pytest + pytest-asyncio.
  - Build `DiffbotAsync(token="test", transport=httpx.MockTransport(...))` and inject it with `client=`.
  - Assert each `FunctionTool`'s name, description, and JSON schema (`FunctionTool.parameters()` or equivalent; confirm the exact accessor in M1).
  - Invoke each tool via `await tool.invoke(arguments=...)` (8) and check the request URL/params and the result shape.
  - DQL builder table tests and error mapping.
  - Confirm the token never appears in logs, `repr`, or exception text.
- **Agent loop test:** run one `Agent` turn with a stub chat client that emits a function call for `diffbot_web_search`, and check that the tool result flows back. M1 checks whether core ships a reusable test or mock chat client. Otherwise implement a minimal `SupportsChatGetResponse` stub.
- **Live tests (manual or scheduled, opt-in):** a few calls with repo secret `DIFFBOT_API_TOKEN`, following this repo's `live-tests.yml` pattern. Never on fork PRs.
- **Compat job:** weekly, against the latest `agent-framework-core` (and `--prerelease=allow`) to catch breaking renames. The CHANGELOG shows several in 2026 (§1.3).

### 4.8 CI (GitHub Actions in the Diffbot repo)

- `tests.yml` on push/PR: `uv sync --frozen`, ruff, pyright, pytest on Python 3.11–3.14. MAF runs mypy + pyright (2). Pyright alone matches this repo.
- Dependabot: follow the Diffbot convention (allow-list `diffbot` on pip/uv, plus monthly grouped github-actions). See [dependabot-audit.md](./dependabot-audit.md). Don't bump floors routinely.

### 4.9 Docs

- README covering:
  - install (`pip install agent-framework-diffbot`)
  - token setup (`DIFFBOT_API_TOKEN`, `.env` via `env_file_path`, explicit `api_token=` from Key Vault or similar)
  - one section per tool
  - the `include_dql` caveat
  - a full `Agent` example with an OpenAI or Foundry client
  - picking a subset of tools
  - an approval-middleware note
  - **"Already using MCP?"**: MAF can call Diffbot's hosted MCP server (`https://mcp.diffbot.com/mcp`) through `MCPStreamableHTTPTool` with no package (24). Explain when to prefer the package: typed tools, no MCP hop, the v0.1 subset only.
- `samples/` in the Diffbot repo: one runnable script per common scenario (research agent, company lookup).
- Link from this SDK's README only after the first release (separate PR, Andrew's call).

### 4.10 Release and publish

- Copy this repo's `release.yml`: tag-triggered, **PyPI trusted publishing (OIDC)**, no stored token, `workflow_dispatch` dry run.
- **No RC process.** The package is not on npm and has no dependent repos, so under Diffbot's policy it ships stable releases directly: `0.1.0` → tag `v0.1.0` → PyPI + GitHub release, **only after Andrew's go.** Before tagging, run `uv build` and `twine check`, and smoke-install the wheel in a clean venv.
- Version sync check: `pyproject.toml` version == tag. SemVer 0.x until tool names and schemas settle. **Tool names are a public contract** (users' prompts and approval rules reference them), so renames are breaking.
- Optional later: PEP 740 attestations come with trusted publishing via `pypa/gh-action-pypi-publish`. Nothing extra is needed.

### 4.11 Later phase: .NET (not v0.1)

- **Shape:** MAF .NET tools are `AIFunction`s from `Microsoft.Extensions.AI`, for example `AIFunctionFactory.Create(GetWeather)` passed as `tools: [...]` to `AsAIAgent(...)` (15). A Diffbot .NET package would expose `IEnumerable<AIFunction>`. That works with MAF and with anything else built on `Microsoft.Extensions.AI`.
- **Naming:** `Microsoft.Agents.AI.*` packages are owned by the `Microsoft`/`MicrosoftAgentFramework` NuGet accounts and show `verified: true` (22). NuGet rejects packages that match a reserved prefix "unless it originates from the owner(s) that reserved the ID prefix" (23). So Diffbot cannot use `Microsoft.Agents.AI.Diffbot`. Third parties use their own prefix (`CommunityToolkit.*`, `DeepSeek.Agents.AI`, `Elastic.SemanticKernel.Connectors.*`) (18, 22). Candidate: **`Diffbot.Agents.AI`** (mirrors the MAF namespace) or `Diffbot.Extensions.AI` (framework-agnostic). Decide in the .NET phase. 🅰 may want to reserve the `Diffbot.*` prefix on NuGet at that point (an outward step).
- **Blocker:** Diffbot has no maintained .NET SDK. `diffbot/diffbot-csharp-client` is a legacy repo, not evaluated. A .NET port means raw `HttpClient` or a new SDK, against the "don't expand SDK coverage unless needed" policy. A Python-only package is **not** a dead end: Python and .NET are separate catalogs (12, 13), and Python vendor packages exist without .NET twins.

---

## 5. Peer comparison

### 5.1 Search / extract / KG analogues already in MAF

| Peer | Where | Shape | Notes for Diffbot |
| --- | --- | --- | --- |
| **Hosted Web Search** (`SupportsWebSearchTool`) | core, per provider | Provider-side tool, executed by OpenAI/Foundry/Anthropic, not local code | Only on some clients (the Python matrix shows ✅ for Responses, Chat Completion, Foundry, and Anthropic, and ❌ for Ollama, Foundry Local, and GitHub Copilot) (15). Diffbot is a local function tool and works with **any** client that supports function tools. That's a selling point for Ollama and Foundry Local users. |
| **Bing Grounding / Bing Custom Search** | Foundry only, experimental/preview | Hosted | Needs an Azure resource. Diffbot needs no Azure. |
| **Foundry IQ (Azure AI Search)**, `agent-framework-azure-ai-search` | Microsoft package | Context provider / hosted | Private-index RAG, not web or KG. |
| **MCP tools** (`MCPStreamableHTTPTool`, `MCPStdioTool`) | core | Generic client | Already lets MAF users reach `diffbot-mcp` today (24). The catalog excludes MCP-only integrations (13), which is one reason to ship a native package. |
| **Shell tools**, `agent-framework-tools` | Microsoft package | Local tools | Shows Microsoft's own "tools package" layout. |

No third-party web search, extraction, or KG tool package was found in the MAF catalog or the `agent-framework-*` PyPI names (19). Diffbot would be the first in the "Tools" category with a data/search focus.

### 5.2 How vendors package MAF integrations

| Package | Publisher | Import | Shape | Catalog |
| --- | --- | --- | --- | --- |
| `agent-framework-goodmem` 0.2.0 | GoodMem (`support@goodmem.ai`), repo `bashareid/goodmem_agent-framework` | `agent_framework_goodmem` | memory | — |
| `agent-framework-membase` 0.2.1 | Membase | `agent_framework_membase` | context provider + tools | ✅ Context providers |
| `agent-framework-mnemoverse` 0.1.0 | Mnemoverse | `agent_framework_mnemoverse` | `@tool` functions → `list[FunctionTool]`; `MNEMOVERSE_API_KEY` env fallback | — |
| `agent-framework-recallic` 0.1.2 | Recallic (Apache-2.0) | `agent_framework_recallic` | context provider with `.tools() -> list[FunctionTool]` | — |
| `agent-framework-agent-commerce` 0.1.1 | ACG (Apache-2.0) | `agent_framework_agent_commerce` | `async def agent_commerce_tools() -> list[FunctionTool]` | — |
| `agent-framework-botsrated` 0.1.6 | BotsRated | `agent_framework_botsrated` | middleware + one tool | ✅ Middleware |
| `agent-framework-plimsoll` 0.32.0 | Plimsoll | `agent_framework_plimsoll` | depends on core + tools | — |
| `agent-framework-bhived`, `-dxmt`, `-memorysync`, `-acgs` | respective vendors | (not inspected) | context providers / middleware | ✅ |
| `supermemory-agent-framework` | Supermemory | (not inspected) | context provider + tools + middleware | ✅ (the only vendor-first name in the catalog) |

Takeaways:

- `agent-framework-<vendor>` with import `agent_framework_<vendor>` is the dominant vendor convention. In the current repo catalog, 6 of the 9 entries that name a package use it (bhived, dxmt, membase, memorysync, acgs, botsrated). The others are `supermemory-agent-framework`, `tracekit-ai`, and `donkey-kit`. All 7 vendor wheels inspected import as `agent_framework_<vendor>`.
- Depend on `agent-framework-core`, not the meta package.
- Expose tools as `list[FunctionTool]` from a factory or class.
- The catalog is the only Microsoft-curated listing open to vendors.

---

### 5.3 Distribution: where the code lives (primary path)

**Recommendation: (1) a Diffbot-owned `agent-framework-diffbot` on PyPI, then (3) a community-catalog row after release.**

| Option | Verdict | Why |
| --- | --- | --- |
| **1. Diffbot-owned package `agent-framework-diffbot`** | ✅ **Primary** | Follows the design doc's naming (2) and matches what vendors already do (§5.2). No core PR, no Microsoft release coupling, and Diffbot controls fixes and versions. `pip install agent-framework-diffbot` reads like a first-class connector. Name unclaimed on PyPI as of 2026-12-03 (19). PyPI does not enforce prefix ownership today. PEP 752 (accepted 2026-06-29) would let an org reserve a prefix, but its deployment on PyPI is unconfirmed, so this is a risk to watch (Q1b). |
| **2. Upstream package in `microsoft/agent-framework/python/packages/diffbot`** | ❌ Not recommended | In-repo packages are authored and published by Microsoft (`af-support@microsoft.com`, ESRP) even when vendors contribute them (typesafe, nvidia, oracle, mongodb) (2, 10). Diffbot would give up release control. It needs an issue labelled `ready-for-implementation` first (4), plus a core shim for `agent_framework.diffbot` (9). The catalog excludes "Official Microsoft-owned integrations", so this would also lose the catalog listing. The `agent-framework-*` name is not reserved, but the `agent_framework.<vendor>` import path is: it needs core's shim. Revisit only if Microsoft invites it. |
| **3. Community-projects catalog row** (`python/samples/community-projects.md` → Learn) | ✅ **After 0.1.0** (Andrew-gated) | The only Microsoft-curated listing for third parties (12, 13, 18). Eligible only once published. Neutral wording. `Issues` link `https://github.com/diffbot/agent-framework-diffbot/issues/new`. A direct one-row PR is the norm (#10032, #10160, #10270). Section: **Tools** (currently empty in the repo after #10517). |
| **4. Samples/docs-only contribution** to `microsoft/agent-framework` samples | ❌ No | Samples there demonstrate Microsoft features. A vendor sample would be "new API" or non-trivial content needing an issue first (4). The catalog is the sanctioned route. Samples live in Diffbot's repo instead. |
| **5. MCP only** (point MAF users at `diffbot-mcp` via `MCPStreamableHTTPTool`) | Interim / complementary | Works today with zero code (24). Document it in the Diffbot README and docs site. Not catalog-eligible (13). It gives a different tool set (includes crawl and entities). Not a substitute for typed in-process tools. |
| **6. `.NET` NuGet package** | Later (§4.11) | Needs a `Diffbot.*` name and an HTTP layer. Separate catalog. |

**Before the repo exists:** no SDK work is needed. The M1 spike runs in a scratch directory, not committed anywhere public. No integration code lands in `diffbot-python` (its `release.yml` tags `v*` for the SDK).

---

## 6. Phased milestones

| # | Milestone | Who | Exit criteria |
| --- | --- | --- | --- |
| **M0** | Decisions: package/repo name (Q1), licence (Q2), confirm v0.1 = 7 tools, Python only (Q3), catalog authorization (Q5) | 🅰 | Answers recorded in this doc |
| **M1** | **Local spike** (no publish, no repo): `diffbot_web_search` + `diffbot_extract` as `FunctionTool`s on `agent-framework-core` 1.26.x with `DiffbotAsync`. Confirm `load_settings`/`SecretString` usage from an external package, the schema accessor, exception-to-model behaviour, a stub chat client for the loop test, and Pydantic input models with async functions | 🛠 locally | Findings appended to research notes; §4 amended |
| **M2** | **Repo + scaffold:** create `diffbot/agent-framework-diffbot`, enable Actions, PyPI pending trusted publisher for `agent-framework-diffbot`, branch protection, enable Issues (catalog needs the issue link) | 🅰 creates; 🛠 scaffolds via PR | `tests.yml` green on the skeleton |
| **M3** | **v0.1 tools:** all 7, DQL builders + injection tests, README, samples | 🛠 PRs; 🅰 reviews and merges (no bot merges) | Unit + loop tests green; one manual live run recorded |
| **M4** | **Release 0.1.0** (stable, no RC) | 🅰 go; 🛠 tags | On PyPI; clean-venv install works with an OpenAI or Foundry client |
| **M5** | *(Gated)* Community catalog PR: one row under **Tools** in `python/samples/community-projects.md` | 🅰 **explicit go**; 🛠 drafts the row text for review first | Merged by MAF maintainers; appears on Learn after sync |
| **M6** | *(Later, optional)* Context provider (Q6), User-Agent suffix (Q7) | 🛠, 🅰 | — |
| **M7** | *(Later, optional)* .NET package (§4.11, Q4) | 🅰 decides; 🛠 | Separate plan |
| — | DQL field names disagree between n8n and the ontology | 🅹 only if triggered | Confirmed field list |

---

## 7. Open questions for Andrew

1. **Package / repo name and author.** Recommend `agent-framework-diffbot` (import `agent_framework_diffbot`, repo `diffbot/agent-framework-diffbot`, author `Diffbot <support@diffbot.com>`). The alternative `diffbot-agent-framework` (the Supermemory style) is safer if Microsoft ever enforces the prefix, but it's less discoverable and less common (1 catalog entry uses it, vs 6 for `agent-framework-<vendor>`).
   - **1b.** Accept the risk that Microsoft could later reserve `agent-framework-` under PEP 752? Its effect on existing third-party names is unverified.
2. **Licence:** MIT, matching this SDK and MAF?
3. **Confirm v0.1** = the 7 tools (raw DQL opt-in), Python only, Enhance deferred.
4. **.NET:** schedule a port at all? If yes, accept that it needs an HTTP layer (no maintained Diffbot .NET SDK), and choose `Diffbot.Agents.AI` vs `Diffbot.Extensions.AI`.
5. **Upstream authorization:** after 0.1.0, is the community-catalog PR to `microsoft/agent-framework` authorized? This needs explicit go. A core package PR is not recommended. Should we ever pursue one if Microsoft asks?
6. **Context provider in 0.2?** An automatic "ground with Diffbot before each run" provider, as memory vendors ship.
7. **Attribution:** do we want an `agent-framework-diffbot/<ver>` User-Agent suffix? It would be a small separate SDK option and doesn't block v0.1.
8. **MCP messaging:** should the README lead with the native package, or present hosted `diffbot-mcp` as the zero-install option first?

---

## 8. Recommended first milestone

**M0 + M1.** Andrew answers Q1–Q3 and Q5. The implementer runs a local spike: `diffbot_web_search` and `diffbot_extract` as async `FunctionTool`s with Pydantic input models, on `agent-framework-core` 1.26.x, using `DiffbotAsync` from released `diffbot` 3.4.x, with the token from `load_settings(env_prefix="DIFFBOT_")`. The spike confirms the settings API from an external package, exception surfacing to the model, schema inspection for tests, and a stub chat client for an offline agent-loop test. Findings go into the research notes and §4. This needs no new repo, no SDK change, and no outward post. Meanwhile 🅰 creates `diffbot/agent-framework-diffbot` so M2 can start as soon as the spike lands.

---

## 9. Outward-facing steps (each needs Andrew's explicit go; none are done in this PR)

| Step | Gate | Notes |
| --- | --- | --- |
| Create public repo `diffbot/agent-framework-diffbot` | M2, 🅰 | Org action. Public on creation. |
| Register a PyPI pending trusted publisher / claim the `agent-framework-diffbot` name | M2, 🅰 | Claims a public name. |
| Publish `agent-framework-diffbot` 0.1.0 to PyPI and create the GitHub release | M4, 🅰 | First public artifact. |
| PR adding a row to `microsoft/agent-framework` `python/samples/community-projects.md` (syncs to Learn) | M5, 🅰 | Only after 0.1.0 is live. Neutral wording. Issues link to Diffbot's repo. |
| Any issue or PR proposing an in-repo `python/packages/diffbot` or an `agent_framework.diffbot` shim | 🅰 (not recommended) | Requires a maintainer-approved issue first (4). |
| Link the package from Diffbot docs, this SDK's README, or `diffbot-mcp` docs | 🅰 | Separate PRs. |
| NuGet `Diffbot.*` prefix reservation request / .NET package publish | M7, 🅰 | Only if the .NET phase is approved. |
| Social posts, blog, stars, or Discord announcements | 🅰 | Not planned by this document. |
