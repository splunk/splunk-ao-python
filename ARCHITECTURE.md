# Splunk Agent Observability Python SDK Architecture

This document is the progressive-disclosure companion to `AGENTS.md`. It describes stable, public repository
architecture rather than plans or release sequencing. Read only the sections relevant to the change, then inspect the
referenced code and tests; code remains authoritative.

## Repository Topology

The repository contains four independently built and released packages:

| Package | Source | Purpose | Tooling |
|---|---|---|---|
| `splunk-ao` | `src/splunk_ao/` | Core API, logging, integrations, CRUD, OTLP export | Poetry |
| `splunk-ao-a2a` | `splunk-ao-a2a/src/splunk_ao_a2a/` | A2A client/server native OTel instrumentation | uv/Hatch |
| `splunk-ao-adk` | `splunk-ao-adk/src/splunk_ao_adk/` | Google ADK handler/plugin integration | uv/Hatch |
| `splunk-ao-migrate` | `splunk-ao-migration-tool/splunk_ao_migrate/src/splunk_ao_migrate/` | galileo → splunk-ao migration CLI | uv/Hatch |

`splunk-ao-migration-tool/` is a uv workspace; `splunk_ao_migrate/pyproject.toml` defines the `splunk-ao-migrate` package. `docs/` contains repository
documentation; generated API references are produced by `scripts/create_docs.py`.

## Core SDK Layers

| Layer | Primary locations | Responsibility |
|---|---|---|
| Public facade | `__init__.py`, `__future__/` | Stable exports and compatibility aliases |
| Object API | singular resource modules | Stateful create/get/update/delete workflows |
| Service API | plural resource modules | Procedural operations and orchestration |
| Simulations client | `simulations.py`, `schema/simulations.py` | One function per simulation endpoint, with input and response contract checks |
| Generated transport | `resources/` | OpenAPI models and HTTP calls; generated as one unit |
| Instrumentation | `logger/`, `decorator.py`, `handlers/`, `openai/` | Capture application operations and content |
| Native OTel | `otel.py` | Span creation and processor registration for OTel users |
| Conversion | `converter/attribute_mapping.py`, `converter/span_converter.py` | Internal completed steps to OTel `ReadableSpan` data |
| Export | `exporter/` | Routing, immutable normalization, OTLP transport, diagnostics |
| Configuration | `config.py`, `configuration.py`, `deployment.py` | Deployment detection, compatibility bridge, endpoint/auth selection |

Object resources use lifecycle states through `StateManagementMixin` (`SyncState.LOCAL_ONLY`, `SyncState.SYNCED`,
`SyncState.DIRTY`, `SyncState.FAILED_SYNC`, and `SyncState.DELETED`). Keep object behavior and procedural helpers
consistent. The generated transport is an implementation detail; public callers should normally enter through the SDK
APIs.

## Telemetry Data Flow

There are three supported ingress paths. They have different export wiring, ownership, and conversion rules.

```text
Path 1 (default OTLP): decorator / logger / handlers / OpenAI / ADK
        -> internal LoggedTrace + completed steps
        -> SpanConverter
        -> OTel ReadableSpan copies
        -> SDK-owned SpanSink
        -> NormalizingSpanExporter -> deployment-aware OTLP exporter -> backend

        The compatibility ingestion_hook captures Path 1 output before OTLP export.

Path 2: start_splunk_ao_span()
        -> SDK-created OTel spans on the provider in context, or the global provider
        -> processors/exporters configured on that provider

Path 3: external OTel/OpenInference + A2A
        -> caller TracerProvider
        -> add_splunk_ao_span_processor(provider)
        -> NormalizingSpanExporter -> deployment-aware OTLP exporter -> backend
```

### Path 1: internal step model

`SplunkAOLogger`, `@log`, LangChain, CrewAI, OpenAI Agents, the drop-in OpenAI wrapper, and ADK build the established
internal trace/step model. Stable OTel context is associated with actual operations. Completed steps are converted to
OTel spans; the `LoggedTrace` envelope remains an internal lifecycle container and must not become a wire span.
An explicit display name is carried as `splunk_ao.span.name`. The converter keeps the existing GenAI `Span.name`.

The first explicit OTLP `start_trace()` freezes supplied name, metadata, tags, and dataset input, output, and metadata.
The snapshot contains `splunk_ao.trace.schema_version=1`, scalar text for dataset input and output, and JSON objects
with string values for both metadata maps. The logger stores the snapshot on the open SDK root or its internal
envelope. For a trace started by the logger, direct operations remain parentless siblings with the same trace ID
and export the same snapshot. Nested operations retain their parent. Go ingestion applies the snapshot when building
the trace record. The SDK skips a first declaration once any parentless operation has exported.

The backend derives trace timing and operation I/O from real spans. Explicit input and redacted input to
`start_trace()`, and explicit output and redacted output to `conclude()` when closing a manually started trace, are
deprecated on the OTLP path. Hook-backed loggers still accept envelope I/O. Operation I/O, including redacted content,
uses the span's existing attributes. Dataset fields specified when opening an envelope continue to be inherited as
ordinary `splunk_ao.dataset.*` span attributes.

`add_retriever_span()` converts supplied results to documents for `gen_ai.retrieval.documents`. It leaves
`redacted_output` unset when omitted or `None`, so conversion omits `splunk_ao.redacted_output`. An explicit
empty list exports as JSON `[]`.

Internal integrations and decorators use unmarked `_start_trace_envelope()` bookkeeping. The low-level `add_trace()`
and single-LLM convenience path remain unmarked. Hook-backed loggers retain the existing envelope lifecycle and
payload. Deprecated public `start_trace()` timing and external-ID arguments are ignored. Private integration timing
and actual operation timing remain supported.

The open SDK root or envelope holds the declaration for duplicate detection. `start_trace()` warns on duplicates
or when it skips supplied fields because the logger has no open root. If the logger has no local scope,
it still opens an unmarked envelope so downstream operations can inherit the upstream trace ID and sampling.

Do not bypass this path when extending an existing handler. It centralizes lifecycle behavior, content conversion,
session handling, and compatibility hooks. Conversion changes must cover workflow, agent, LLM, tool, retriever, and
Agent Control kinds that they affect.

### Path 2: SDK-native OTel

`start_splunk_ao_span()` creates spans through SDK OTel support and applies SDK semantic attributes at completion. It is
useful when a caller wants explicit OTel spans without the internal step model. It does not configure export: the
provider's registered processors/exporters control where spans go. When a Splunk AO processor is registered, export
normalizes an immutable copy; never mutate an ended span.

### Path 3: caller-owned OTel

`add_splunk_ao_span_processor(provider)` attaches export to a provider supplied by the application. Standard OTel and
OpenInference instrumentations can then flow directly to the backend. A2A follows this path and manages A2A-specific
client/server wrapping and message-context propagation.

The SDK logger and `SplunkAOSpanProcessor` capture the simulation IDs and destination from local context when the
operation starts. This preserves the values when the span ends or exports in another context.
Applications with their own exporters can register `SimulationSpanProcessor` to add the run and scenario attributes.
Those exporters keep their configured destinations.
A destination-only SDK scope inside a simulation inherits the current conversation ID. The simulation detaches from
the decorator's caller trace or a manual trace on the scenario logger. It restores the caller's logging context on exit.
An SDK scope can set `include_in_simulation=False` to use its configured routing and omit run and scenario tags.

The SDK may add processors, but it must never silently replace the global tracer provider. The application owns the
provider and calls `shutdown()`; SDK-owned logger/export resources use their own termination path.

The OTLP HTTP exporter requires OpenTelemetry 1.45.2 or later. The SDK observes acknowledgements through the upstream
transport and reports unfollowed redirects as failures. For Requests, the SDK passes a configured OTLP CA bundle per
request so it takes precedence over the Requests CA environment variables. The upstream session handles proxy and
client certificate configuration, and OpenTelemetry handles retries and shutdown.
If the private transport hook is unavailable, the SDK delegates export to OpenTelemetry and reports acknowledgement
health as unknown.

### Distributed context and HTTP transports

Supported automatic propagation reuses upstream OpenTelemetry instrumentors rather than custom SDK HTTP wrappers.
`configure_distributed_tracing()` creates or accepts an OpenTelemetry SDK provider, registers Splunk AO export, and
configures FastAPI/Starlette inbound instrumentation plus Requests, HTTPX sync/async, and aiohttp-client outbound
instrumentation. It returns the application-owned provider for shutdown and never sets or replaces the global tracer
provider. `instrument_distributed_tracing()` remains the transport-only entry point for applications that manage
processor registration separately. Manual `get_tracing_headers()` and `TracingMiddleware` remain fallbacks for
unsupported transports; supported automatic instrumentation does not require either one on individual requests.

High-level setup is idempotent per provider for Splunk AO processor registration. Each process-wide client instrumentor
and each server application must still have one instrumentation owner; do not combine the helper with direct upstream
instrumentation of the same component.

Automatic setup wraps the current process-global text-map propagator with a session-aware delegate. Applications must
install custom global propagators before invoking the helper. Replacing the global propagator afterward removes the
session adapter until setup is invoked again. This propagator mutation is independent of tracer-provider ownership.

SDK-owned authentication, health-check, CRUD, routing-resolution, token-refresh, and streaming control-plane requests
execute inside OTel HTTP-instrumentation suppression. This boundary is scoped to the SDK request and must restore the
caller's context afterward; application traffic to the same host must remain instrumentable. Apply suppression at the
shared configuration/API-client boundary, never by excluding deployment URLs globally.

An explicit SDK session propagates as the standard W3C baggage member `gen_ai.conversation.id`.
The SDK must not propagate authentication, deployment, Project, Agent Stream/log stream, experiment,
endpoint, model, workflow, or agent identity in baggage.

Explicit session selection is ambient within the current thread or async execution context and is shared by logger
instances in that context. The most recent explicit selection applies to subsequently started telemetry and outbound
propagation. An explicit clear masks inbound conversation baggage for the rest of that execution context. Independent
simultaneous sessions require separate execution contexts.

Remote W3C sampling is authoritative. Descendants of a valid remote parent with `sampled=0` retain its IDs for
continuation but do not enter the Splunk AO exporter.

## Span Lifecycle and Export Ownership

`SpanSink` owns the SDK's private provider and `BatchSpanProcessor` for internal telemetry. A completed operation is
enqueued immediately, allowing scheduled export without an explicit flush.
Without an explicit internal `BatchConfig`, both SDK-owned and caller-owned processors defer to standard OTel
`OTEL_BSP_*` environment configuration.

Framework handlers register a stable operation identity at each start callback and enqueue that operation at its
matching end callback, so a child can enter `BatchSpanProcessor` while its parent remains active. The deprecated
`ingestion_hook` is the compatibility exception and retains whole-tree payload construction at trace completion.

- `flush()` / `async_flush()` drain completed work and do not end an active trace.
- `terminate()` drains completed work, shuts down SDK-owned telemetry resources, and releases unfinished state.
- Caller-owned OTel providers are not terminated by the SDK; their owner calls `shutdown()`.
- Completion, emission, and state release are separate operations. Preserve idempotency under retries and cleanup.
- Telemetry failures are diagnostic events, not reasons to fail the instrumented application.

Successful decorated agent/workflow calls that return `None` preserve the logger's last-child output fallback.
Explicit empty strings remain explicit outputs; exceptions do not substitute a successful child's answer.
Manual LLM logging and the OpenAI Chat Completions wrapper preserve provider-reported finish reasons before enqueue.
Conversion uses a terminal child's reason on an enclosing agent/workflow output only when the normalized outputs match.
Missing reasons remain unknown, including streams closed before a terminal provider chunk.

OTel `ReadableSpan` data is effectively immutable after end. `exporter/span_transform.py` creates normalized copies;
never change private span fields in place. This protects concurrent exporters and caller-owned processors.

## Attributes, Content, and Routing

Standard GenAI attributes and structured content are the interoperability contract. Preserve upstream `gen_ai.*`
values unless a documented SDK rule fills or sanitizes them. SDK-specific wire attributes belong under `splunk_ao.*`.
Export does not create SDK aliases for standard GenAI attributes.

The direct AO exporter evaluates destinations in this order.

1. The local simulation destination, when the span participates in the simulation.
2. The configured destination, using explicit arguments, active `splunk_ao_context`, and environment variables in that order.
3. The deployment default.

Resolve configured Project and Agent Stream selection by name XOR ID. Capture the configured fallback when the
exporter is built. On direct AO export, each simulation span's Resource carries the selected project and stream
IDs. Direct AO ingestion uses the Resource destination, even when the request header specifies an experiment.
Cloud and generic OTLP exporters keep the configured destination and include simulation span tags.

Resource detection removes the reserved SDK routing keys from `OTEL_RESOURCE_ATTRIBUTES`. Ordinary exports
preserve legacy routing aliases for receivers that use them to select a destination. On direct simulation export,
the SDK removes those aliases from the span and Resource before setting the simulation destination.

Direct AO ingestion reports a permanently refused destination through OTLP partial success when another
destination is accepted. The receiver stores the accepted spans. Retryable failures can apply to the whole request.
The SDK gives requests from a split simulation export one retry window. It reports the result for the whole batch
and logs recovery after a subsequent export is fully acknowledged.

The route uses the process's configured deployment and credentials. Direct OTLP ingestion requires `log_data`
permission on the scenario's project.

Changing routing requires tests for precedence, name/ID exclusivity, headers, Resource attributes, and both deployment
modes. It also requires attention to when exporters/configuration singletons are constructed and reset.

## Deployment and Configuration

`deployment.py::resolve_deployment()` selects a mode by environment-variable presence:

| Mode | CRUD auth | Telemetry auth/endpoints |
|---|---|---|
| O11y Cloud | `SPLUNK_AO_O11Y_TOKEN` when permitted, or a dedicated `SPLUNK_AO_O11Y_API_TOKEN`; host `api.<realm>`, overridable via `SPLUNK_AO_O11Y_API_URL` | realm-derived endpoint plus `SPLUNK_AO_O11Y_TOKEN` |
| Standalone | `SPLUNK_AO_API_KEY` | console/API configuration and deployment-derived OTLP endpoint |

O11y also requires `SPLUNK_AO_REALM`; standalone requires `SPLUNK_AO_CONSOLE_URL`. The primary O11y token can authorize
both telemetry and CRUD when it has the required permissions; the API token provides separate CRUD credentials when
needed. Do not combine deployment modes.

`SPLUNK_AO_USE_OTEL_PIPELINE=true` switches SDK-managed telemetry to an upstream
OTLP trace exporter and leaves the control-plane deployment selection in place.
The logger's private sink and configured Splunk AO OTel processors use the
same exporter construction. SDK-native calls without an SDK-bound provider use
a private fallback provider. An application can bind an existing provider and
registered processor with `use_opentelemetry_pipeline()`. Converted logger spans
enqueue on that processor, and the application keeps provider ownership.
The OTLP exporter reads the receiver configuration from standard OTel variables.
SDK-managed spans use Resource attributes for routing; API credentials stay on
control-plane requests.

Configuration has compatibility state in more than one layer:

- `Configuration` is the user-facing facade and synchronizes supported settings with the environment.
- `SplunkAOConfig` extends the `galileo-core` configuration and bridges selected `SPLUNK_AO_*` inputs.
- exporter and API-client instances may capture resolved settings.

Tests that mutate configuration must establish environment state before importing the SDK, then reset the environment,
configuration facades, cached singletons, and exporter state. Never read or print real developer credentials in tests.

In-memory state that depends on the active configuration lives in `_sdk_state` of the configured `ApiClient`
(`config._ControlPlaneApiClient`). Each new configuration, after `SplunkAOConfig.reset()` or from
`SplunkAOConfig.get(**kwargs)`, builds a new client, so this state never crosses to other credentials. Token refresh
keeps the client and its state. The simulations name cache uses this state:

- It maps the project name, and the `(project ID, casefolded scenario name)` pair, to IDs.
- The name lookups and the run start use the same client.
- It is a thread-safe LRU of at most 1024 entries per map. Each entry expires after `NAME_CACHE_TTL_SECONDS`.
- It never stores a failed lookup. When the API does not find a cached ID, the client evicts it and retries once.

galileo-core keeps one `httpx.AsyncClient` per thread. Its connections belong to the event loop that opened them.
`_ControlPlaneApiClient.async_client` builds a new `AsyncClient` when the running event loop of the thread changes, for
example at a second `asyncio.run()`.

## Error Model

The SDK has two intentional failure policies:

| Operation | Expected behavior |
|---|---|
| CRUD/resource operations | Raise actionable errors; callers requested the operation and need its result |
| Telemetry capture/export/flush | Contain infrastructure failures so observability does not break business code |

Containment does not mean silence. Exporters log sanitized transport/auth/rejection diagnostics, rate-limit repetitive
receiver failures, and expose bounded acknowledgement health. Do not log secrets or raw application content.

## Integration Boundaries

### LangChain, CrewAI, and OpenAI Agents

These handlers adapt framework events into the internal Path 1 model. Keep optional dependencies lazy and imports free
of surprising side effects. CrewAI is excluded on Python 3.14; code and tests must support the unavailable path.
With `start_new_trace=True`, a handler owns and concludes its local envelope and root while still inheriting an active
W3C parent. With `start_new_trace=False`, it attaches below caller-owned active state, emits only its subtree, and leaves
the caller open.

The LangChain callbacks use root metadata or each run's resolved callback name as its display name.
LangChain supplies both configured and inferred run names through the same callback argument. Child callbacks
take their display name from their own run so inherited root metadata stays separate.

The default OpenAI Agents processor resolves the logger at the start of a simulation trace. It uses that logger for
every callback on the trace. An explicitly supplied logger keeps its configured destination.

### OpenAI wrapper

`src/splunk_ao/openai/` is a drop-in wrapper. Preserve the upstream caller experience and sync/async response semantics.
Telemetry failures must not change an OpenAI call's application-visible outcome.

### A2A

A2A is independently released and native OTel (Path 3). Instrumentation and uninstrumentation must be idempotent.
Streaming, early close/cancellation, client/server parentage, and message metadata context all need focused coverage.

### ADK

ADK is independently released but handler-based (Path 1). Its plugin, observer, span tracker, manager, trace builder, and
data conversion layers share session and lifecycle state; changes must preserve concurrency and cleanup behavior.
The integration requires Google ADK 2.14 or later within the 2.x series. ADK's OpenTelemetry upper bound can constrain
the version selected when the two packages are installed together.

### Agent Control

Agent Control bridges control execution into the core telemetry model. Classification attributes and input/output fields
are a backend contract. Test its public helpers and its final OTLP representation when changing the bridge.

## Generated Client Boundary

`openapi.yaml` and the scripts under `scripts/` define regeneration. The generated `resources/` tree is replaced as a
unit and post-processed by repository scripts/templates. Never patch an individual generated file to fix a public API;
change the source contract, template, or post-processing step and regenerate only with explicit approval.

The generated client is not a deployment-aware public facade. Public operations should select deployment/auth through
SDK configuration, then call the appropriate generated transport internally.

`simulations.py` builds each request with the generated endpoint's `_get_kwargs()`. It sends the request through the
configured `ApiClient` and reads the raw `httpx.Response`. It does not use the generated response parsing, for these
reasons:

- The client needs the status code and the nested `standard_error.error_code` to map errors and decide on retries.
- The generated models keep IDs as `str` and do not check strict types, so the client validates responses itself.
- Error and contract messages hold no response body, because a body can echo prompts.

## Test Architecture

Root pytest configuration enables xdist, disables non-local sockets, injects fake credentials, and sets timeouts.
`tests/conftest.py` provides HTTP/auth fixtures, global reset logic, a fast configuration-validation fixture, and a
legacy ingestion-hook capture for compatibility tests.

For telemetry changes, select tests by path and lifecycle rather than testing only the changed function:

- Conversion: internal schema -> converter -> final OTel attributes/content.
- SDK-native OTel: start/end, exceptions, context nesting, immutable export copy.
- Caller-owned OTel/A2A: processor registration, provider ownership, propagation, streaming cleanup.
- Logger/decorator: sync, async, generator, async generator, nesting, flush, termination.
- Configuration: both deployments, precedence, invalid mixed state, singleton reset, sanitized diagnostics.
- Integrations: installed and missing optional dependency behavior; no real service calls.

Use Given/When/Then comments, deterministic IDs/clocks where needed, and explicit cleanup. A passing focused test is not
sufficient if the change crosses a package or telemetry-path boundary.

## Change-Impact Map

| Change | Inspect together | Minimum evidence to seek approval to run |
|---|---|---|
| Auth, realm, endpoints | `deployment.py`, config facades, `exporter/o11y.py`, `exporter/standalone.py` | both modes; invalid/mixed env; no secret logging |
| Routing/context | context APIs, config, exporter builder, Resource transform | precedence; name/ID; header/Resource agreement |
| Span attributes/content | schemas, `converter/attribute_mapping.py`, converter, span transform | Path 1 plus any affected native/external path |
| IDs or propagation | `tracing.py`, logger context, middleware, A2A metadata | local/nested/distributed parentage; malformed input |
| Flush/termination | logger, sink, processors/exporters | active work, completed work, failures, repeated cleanup |
| Object/service API | singular and plural modules, exports, generated transport | state transitions; sync/async; public import tests |
| Handler integration | handler, logger/converter, optional dependency tests | success/error/streaming; installed/unavailable modes |
| Generated API | `openapi.yaml`, scripts, templates, complete `resources/` diff | regeneration plus public wrapper regression tests |
| A2A or ADK | package source, package tests, package pyproject/CI | that package's targeted test, mypy, lint; core tests if shared |

## Public Compatibility Checklist

Before calling a change complete, inspect whether it changes:

- root or `__future__` imports;
- method signatures, defaults, enum values, or return types;
- environment variables, auth headers, routing, or endpoint construction;
- OTel span names, kinds, parents, attributes, events, status, or structured content;
- logger/provider ownership, flushing, shutdown, or background work;
- supported Python/framework versions or optional dependency behavior;
- examples, README guidance, generated docs, migration guidance, or changelog entries.

Public behavior changes should be documented and tested in the same change. Compatibility aliases and deprecated
parameters are still public surfaces until their removal is explicitly authorized.
