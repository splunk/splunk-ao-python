# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Expose the scenario's agent stream on simulation runs and sessions. `simulations.session_context()` routes SDK
  logger spans to that stream. The SDK logger and Splunk AO span processor attach the session, run, and scenario IDs.
  The default OpenAI Agents processor selects the active logger at the start of a simulation trace.
- Add `simulations.end_session()` and `simulations.end_run()`, with the `async_` variants. `end_run()` also ends each
  active session of the run. Ending a run or a session that has ended succeeds and changes nothing.
- `simulations.generate_message()` and `simulations.simulate_tool_call()` raise `ConflictError` with a session message
  when the session has ended (API error 13857).
- Add session state to simulations: `list_state_documents()`, `create_state_document()`, `get_state_document()`,
  `put_state_document()`, `patch_state_document()` and `delete_state_document()`, with the `async_` variants. They
  return the new `StateDocument` and `StateDocumentPage` models. `list_state_documents()` returns one page per call.
- `simulations.start_session()` and `simulations.async_start_session()` take the optional `initial_state`, which
  creates state documents with the session. An `initial_state` over the state quota of a session raises
  `BadRequestError` (API error 13864). An API version without error 13864 raises `ConflictError` instead.
- Add `PreconditionFailedError` for HTTP 412, exported from `splunk_ao` and `splunk_ao.exceptions`. A state write with
  `if_version` raises it when the document has another version.
- `simulations.simulate_tool_call()` raises `BadRequestError` with a session message when the session's state is too
  large for a simulated tool call (API error 13863).

### Changed

- Deploy the Agent Observability API update before using this SDK to start simulations. Run start now requires the
  project, scenario, and agent stream IDs and names in the API response.
- Code that constructs `SimulationRun` or `SimulationSession` directly now supplies `project_name`, `scenario_name`,
  `agent_stream_id`, and `agent_stream_name`.
- Regenerate the low-level API client from the current Client API contract. The regeneration adds the run and session
  end endpoints, with `ScenarioRunEndResponse` and `SimulationSessionEndResponse`. It also changes these generated
  types:
  - `ListScenarioResponse.scenarios` holds the new `ScenarioListItem`. It adds `last_run`, `run_count`, `brief_count`,
    `agent_stream_id` and `agent_stream_name`.
  - `ScenarioResponse` is removed. Use `ScenarioListItem`.
  - `ScenarioFact` gets the optional `description`. `FeatureIntegrationCosts` gets the optional `data_points`.
  - The email login body gets the optional `cf-turnstile-response`.
- The simulation functions raise `BadRequestError` for HTTP 413, when the request body is larger than the API
  accepts. They raised `SplunkAOAPIError` before. `BadRequestError` is a subclass of `SplunkAOAPIError`. For
  `start_session()` with `initial_state`, the message says how to store a large state.
- Regenerate the low-level API client again from the current Client API contract. The regeneration adds:
  - The simulation session state endpoints, in the new `simulation_session_state` package, with their request and
    response models.
  - `SimulationSessionStartRequest`. The generated start-session `_get_kwargs()`, `sync_detailed()`, `sync()`,
    `asyncio_detailed()` and `asyncio()` now require the `body` argument. Pass `body=None` to send no body.
  - The endpoint that assigns annotation queue records to annotators, with `AssignRecordsToAnnotatorsRequest`,
    `AssignRecordsToAnnotatorsResponse` and `AssignmentAllotment`.
  - The optional `assigned_to` on span records, `simulation_run_id` on log record queries, and `decimals` on
    `ScenarioFact`. It also adds annotation queue settings, permission flags and enum values.
  - The optional `assignable` and `round_robin_eligible` on `UserAnnotationQueueCollaborator`.
- `scripts/import-openapi-yaml.sh` gives the simulation session state operations short operation IDs, such as
  `put_simulation_session_document`. The short IDs keep the generated file paths short enough for Windows.
- `scripts/import-openapi-yaml.sh` keeps `assignable` and `round_robin_eligible` optional on
  `UserAnnotationQueueCollaborator`. The SDK can then read annotation queue users from an API that does not return them.
- The simulation functions call the renamed Simulation API routes. Scenario routes now start with
  `/projects/{project_id}/simulation-scenarios`, and the tool call route ends with `tool-calls`. Deploy the API update
  before using this SDK version, because earlier API versions answer these routes with HTTP 404. Error messages show
  the new route templates.
- Regenerate the low-level API client from the Client API contract with the Simulation naming scheme. Code that
  imports these generated modules or models directly must use the new names:
  - The `scenarios` and `scenario_runs` endpoint packages are now `simulation_scenarios` and `simulation_runs`. The
    simulation session and session state endpoint modules take the new paths in their names.
  - Every scenario model takes the `Simulation` prefix, for example `SimulationScenarioListItem`,
    `SimulationScenarioFact` and `ListSimulationScenarioParams`. `ScenarioSimulatedTool` is now
    `SimulationScenarioTool`.
  - The run models are now `SimulationRunStartRequest`, `SimulationRunStartResponse`, `SimulationRunEndResponse`,
    `SimulationRunListItem`, `SimulationRunStatus`, `SimulationRunStartedVia` and `SimulationRunVerdict`.
    `SimulationRunListItem` adds `scenario_id` and `scenario_name`.
  - `SimulationToolCallSimulateRequest` and `SimulationToolCallSimulateResponse` are now `SimulationToolCallRequest`
    and `SimulationToolCallResponse`.
  - `SimulationScenarioListItem` renames `brief_count` to `actor_brief_count`, and `briefs_content_hash` to
    `actor_briefs_content_hash`.
  - The trace detail endpoint gets the optional `include_content` query parameter.
- `scripts/import-openapi-yaml.sh` finds the simulation session state operations under the new
  `simulation-scenarios` path.

## [0.10.0]

### Added

- Opt-in trace delivery through an OpenTelemetry Collector or OTLP gateway using standard HTTP/protobuf
  or gRPC exporter settings, with existing Splunk AO API configuration.
- Add `splunk_ao.simulations`, a client for scenario simulations. It has one function per endpoint: `start_run()`,
  `start_session()`, `generate_message()` and `simulate_tool_call()`. Each function has an `async_` variant.
- Resolve project and scenario names to IDs in `simulations.start_run()`. An in-memory cache keeps each resolved name
  for `simulations.NAME_CACHE_TTL_SECONDS` (default 300 seconds). Each configuration has its own cache.
- The simulations functions require version 4 UUIDs for project and scenario IDs. They raise `ValueError` before the
  request for another version. Run and session IDs can have any version.
- Simulations errors hold SDK text only. They never copy a field of the API response into the error text. `content`
  holds the response body.
- Add `InvalidResponseError`. The simulations client raises it when a successful response does not match the API
  contract. The error holds the locations and types of the violations, never the response body.
- Add the keyword-only argument `include_response` to `SplunkAOAPIError`. Set it to `False` to keep the response body
  out of the error text. `content` still holds the body.
- Add the keyword-only arguments `message` and `include_response` to the HTTP status code path of `BadRequestError`,
  `AuthenticationError`, `ForbiddenError`, `NotFoundError`, `ConflictError`, `RateLimitError` and `ServerError`. Use
  `message` to replace the default message of the error type.

### Changed

- Regenerate the low-level API client from the current Client API contract. The regeneration adds the simulation
  endpoints and `GET /crosslink/lookup`. It also changes these generated types and endpoints:
  - Request bodies that hold log messages take the new `MessageInput`. `Message` is the response model.
  - The span models that 0.9.0 dropped are back, for example `LlmSpan`, `AgentSpan` and `LogSpanUpdateRequest`. So is
    `PATCH /projects/{project_id}/spans/{span_id}`.
  - The span, session and annotation queue record endpoints parse their record types again. In 0.9.0, they parse only
    `HTTPValidationError`.
  - `Model` has the new optional field `exact_alternative_names`.

### Fixed

- Avoid event loop pool self-deadlocks during lazy project and agent stream resolution in
  `start_session()`, `async_start_session()`, and `async_ingest_traces()`.
- `update_scorer_settings()` and `ScorerSettings.create()` keep the current Signals setting again. In 0.9.0, each call
  turns online Signals scoring off.
- `update_scorer_settings()` and `ScorerSettings.create()` raise `ConflictError` on HTTP 409 again. Its `content` holds
  the original response body, also when the body has no `detail` or is not JSON. In 0.9.0, they return a
  `MetricSettingsConflictResponse`, or fail when the body has no `detail` or is not JSON.
- The control-plane API client builds a new async HTTP client for each event loop on a thread. A second
  `asyncio.run()` no longer reuses the connections of a closed event loop.

## [0.9.0]

### Added

- OTLP `start_trace()` declares optional name, metadata, tags, and dataset context. Parentless SDK operations
  export the same frozen declaration and retain their sibling relationships.

### Changed

- Use the return value of OTLP `start_trace()` to tell whether it opened a local envelope. Call `conclude()`
  to close the envelope when one is returned. With an existing SDK-owned scope, `start_trace()` returns
  `None`. It warns when a declaration already exists or it skips supplied fields because the logger has no open root.
  A bare call under an upstream root can open a local envelope without a warning.
- Regenerate the low-level API client from the Client API contract. This changes these generated types and endpoints:
  - A request model that has a different response schema now has the `Input` suffix, for example `DocumentInput`.
  - `CreateScorerRequest.defaults` and `UpdateScorerRequest.defaults` now take a `ScorerDefaultsRequest`.
  - `ScorerResponse.latest_version` and `ScorerResponse.default_version` are now `ScorerCatalogVersionResponse`.
  - `BillingUsageResponse` is removed.
  - `AnnotationTemplateDB.required` is a required field. Parsing an annotation template from a server that does not
    send it raises `KeyError`.
  - `RunScorerSettingsPatchRequest` has a new `signals_novelty_enabled` field with the default `False`. A request that
    does not set it to `UNSET` turns online Signals scoring off.
  - On HTTP 409, the generated scorer-settings and metric-settings endpoints return a `MetricSettingsConflictResponse`
    and no longer raise `ConflictError`.

### Deprecated

- On the OTLP path, passing `input` or `redacted_input` to `start_trace()`, or passing `output` or `redacted_output`
  to `conclude()` when closing a manually started trace, emits `DeprecationWarning`. Supply these values on operation
  spans. Hook-backed loggers continue to accept them on the envelope.
- Public `start_trace(created_at=..., duration_ns=..., external_id=...)` accepts but ignores these values and emits
  `DeprecationWarning`, including for hook-backed callers. Use metadata for business identifiers.

### Fixed

- Workflow and agent decorators preserve mapped metadata and tags on their operation spans, including continuations.
- `add_retriever_span()` omits the redacted output attribute when `redacted_output` is omitted or `None`.
  Explicit redacted results, including an empty list, are still exported.
- Preserve precedence for an explicit OTLP CA bundle when Requests also has an environment CA bundle.
- Report unfollowed OTLP HTTP redirects as export failures with a rate-limited diagnostic.
- Keep the SDK usable when OpenTelemetry's private acknowledgement transport hook is unavailable.

### Security

- Require OpenTelemetry 1.45.2 or later for OTLP HTTP certificate validation and W3C trace-context parsing fixes.
- Preserve OTLP rejection diagnostics with the HTTP transport introduced in OpenTelemetry 1.45.

## [0.8.1]

### Added

- Export explicitly supplied display names as `splunk_ao.span.name` while keeping the GenAI OTLP span name.
  LangChain callbacks also export framework-resolved names. Configure a child runnable with `with_config(run_name=...)`.
  For a root display name override, pass `config={"metadata": {"name": "Checkout"}}` to `invoke` or `ainvoke`.

### Changed

- Relaxed the `wrapt` dependency from `>=1.14,<2.0` to `>=1.14,<3.0` so `splunk-ao` can be installed alongside
  `splunk-opentelemetry`, which requires `wrapt>=2.2.2`.

### Removed

- Stop emitting the SDK-specific `splunk_ao.system` span attribute.

### Security

- Raised minimum `aiohttp` (3.14.4), `mcp` (1.30.0), and `filelock` (4.2.1) and refreshed the lock file for `pillow` 13.0.0, `oauthlib` 4.0.1, `pyasn1` 0.6.5, and `langgraph` 1.2.24 to pick up published vulnerability fixes (SAO-20688).

## [0.8.0]

### Added

- `SPLUNK_AO_O11Y_API_URL` optionally overrides the O11y CRUD API origin (for example a private or custom endpoint).
  It must be an `https://` origin without a path. OTLP ingest is not affected.
- The low-level API client (`splunk_ao.resources`) gains `HEAD /datasets/{dataset_id}/content`,
  `POST /datasets/{dataset_id}/versions/{version_index}/preview` and the Luna dataset preview models.

### Changed

- O11y CRUD requests now target `https://api.{realm}.observability.splunkcloud.com` instead of
  `https://app.{realm}.observability.splunkcloud.com`. The OTLP ingest endpoint and the console URL are unchanged.
- **Breaking:** the low-level API client (`splunk_ao.resources`) is regenerated from the current Client API spec:
  - The dataset preview endpoint accepts `LunaDatasetPreviewRequest | PreviewDatasetRequest`, returns
    `DatasetContent | LunaDatasetPreview | LunaDatasetPreviewErrorResponse` (no `HTTPValidationError`), and
    `limit` now defaults to unset instead of `100`.
  - `CreateJobRequest` and `CreateJobResponse` no longer have `log_metric_computing_records`.
  - `ListScorerVersionsResponse.versions` holds `ScorerVersionListItem` instead of `BaseScorerVersionResponse`.
  - `ValidResult.score_type` is a `ValidResultScoreType` enum instead of `str`.

## [0.7.0]

### Added

- The low-level API client (`splunk_ao.resources`) gains the stage rulesets
  (`GET /projects/{project_id}/stages/{stage_id}/rulesets`) and paginated stages
  (`GET /projects/{project_id}/stages/paginated`) endpoints, the decision-scorer validation endpoints (dataset,
  log record and plain), and the optional `code_sha256`, `request_id` and `validation_task_id` fields on scorer
  version responses.

### Changed

- **Breaking:** the low-level API client (`splunk_ao.resources`) is regenerated from the current Client API
  spec. Code that imports generated symbols directly may need updating:
  - `ScorerConfig` is now `RuntimeScorerConfig`. It keeps the old fields, adds new ones and makes `scorer_type`
    optional. The field order changed, so a positional `ScorerConfig(id, scorer_type)` call must become
    `RuntimeScorerConfig(id=..., scorer_type=...)`. Keyword construction now also sends the defaults
    `ground_truth=False`, `threshold=0.5` and `requires_tools_in_llm_span=False`; building one from a scorer
    with `from_dict` takes `ground_truth` from the scorer and leaves the other two unset. The server keeps an
    explicit `ground_truth`, so a keyword-built config for a ground-truth scorer turns ground truth off; build it
    from the scorer with `from_dict` or pass `ground_truth=True`.
    `Experiments.create(scorers=...)`, `update_scorer_settings()` and `create_metric_configs()` take or return
    `RuntimeScorerConfig`.
  - `CoreScorerName` is renamed to `ScorerName`. The old `ScorerName`, whose members were internal
    underscore-prefixed values (for example `ScorerName.VALUE_1 = "_context_adherence_luna"`), is gone; use the
    public names such as `ScorerName.CONTEXT_ADHERENCE`.
  - Removed endpoints: experiment metrics (`/projects/{project_id}/experiments/metrics`), experiment metric settings
    (`/projects/{project_id}/experiments/{experiment_id}/metric_settings`) and the Vegas gateway integration
    (`/integrations/vegas_gateway`).
  - Removed models: the `Customized*GPTScorer` and `*Template` scorer families, `ChunkAttributionUtilizationScorer`,
    `FineTunedScorer`, `RegisteredScorer`, `ScorerType`, `ScorersConfiguration`, `MetricCritiqueColumnar`,
    `MetricCritiqueContent`, `ExtendedSessionRecordWithChildren` (replaced by
    `ExtendedReadSessionRecordWithChildren`), `VegasGatewayIntegration` and `VegasGatewayIntegrationCreate`.
  - Removed fields:
    - `BaseScorerVersionResponse.input_type` (returned by `create_custom_llm_evaluator()` and the other evaluator
      create functions), and `input_type`, `output_type` and `scoreable_node_types` on `BaseScorerVersionDB`.
    - `BaseScorer.sub_scorers` and `ProjectCreate.create_example_templates`.
    - `scorer_type` on `MetricComputing`, `MetricError`, `MetricFailed`, `MetricNotApplicable`, `MetricNotComputed`,
      `MetricPending`, `MetricRollUp` and `MetricSuccess`, and `critique` on `MetricRollUp` and `MetricSuccess`.
    - `prompt_scorers_configuration`, `prompt_customized_scorers_configuration`,
      `prompt_finetuned_scorers_configuration`, `prompt_registered_scorers_configuration`, `sub_scorers`,
      `store_metric_ids`, `stream_metrics` and `xray` on `CreateJobRequest` and `CreateJobResponse`.
  - Removed enum members: `ProjectAction.UPDATE`, `ProjectType.LLM_MONITOR` and `ProjectType.PROMPT_EVALUATION`.

### Fixed

- The API client now knows the permission and enum values that current servers return, so reading projects and
  other resources no longer fails on them. For example, `Projects().get(id=...)` raised
  `ValueError: 'configure_rate_limit' is not a valid ControlResourceAction` (the project permission enum
  `ProjectAction` lacked `configure_rate_limit`). Values that older servers still return, `vegas_gateway` for
  integrations and task types 7, 9 and 12, are kept so reads from those servers keep working.
- CrewAI run IDs are now derived from SHA-256 (as RFC 4122 version 4 UUIDs) instead of MD5, resolving a
  SAST finding. IDs for the same inputs differ from earlier releases.

## [0.6.1]

### Fixed

- CrewAI listeners preserve lifecycle callback order and per-crew context so repeated invocations retain
  all spans and their parent relationships. Standalone calls and overlapping crews retain telemetry and token
  usage, child callback errors do not end healthy crews, and spans use original event timestamps.
- CrewAI OTLP completion flushes run outside the shared event loop when explicitly enabled. Legacy ingestion-hook
  flushes wait for active runs to finish and remain synchronous to preserve their whole-trace batches.
- Restore completed SDK operations to their caller context when framework callbacks finish in a copied async task,
  preserving caller span recording and preventing stale parents and missing telemetry on subsequent LangGraph invocations.
- LangChain callbacks record the terminal response of a LangGraph root instead of accumulated checkpoint history,
  without modifying graph state or reducing nested tool-node outputs. Turns without a response do not reuse earlier replies.
- Nested `@log(span_type="tool")` calls now retain the calling tool as their parent and expose their own active
  tracing context during execution. Tool, workflow, and agent generators restore the consumer context between
  yields and keep their own outputs when interleaved.

## [0.6.0]

### Added

- `create_decision_evaluator()` (also `Evaluators.create_decision_evaluator`) and `DecisionEvaluator` create and
  read decision-model evaluators: one typed question per evaluator, answered with probabilities. Supports
  `boolean_probability`, `categorical` and `discrete` output types; when `output_type` is omitted it is inferred
  from `answer_options`. If the version request is clearly rejected (400, 403, 404, 422) the new scorer is
  deleted; on a timeout, network error or 5xx it is kept and the raised error names its id.
- Scorer requests now send `X-Galileo-Scorer-Capabilities: decision`, and `ScorerTypes` and `ModelType` include
  `decision`, so decision scorers appear in list and get responses and decode.

### Fixed

- Require `certifi>=2026.10.19` and `uv>=0.13.4` (where used) to remove trust in the compromised
  eMudhra certificate authorities (CVE-2026-111943). Update CI tooling and example certificate bundle pins.
- `SplunkAOTracingProcessor` (OpenAI Agents) now records Responses API LLM spans, the Agents SDK
  default, as chat messages: tool calls and tool results keep their own roles instead of one JSON
  `user` message, the output is a single assistant message, and workflow/agent spans show the
  latest user message and the answer text instead of `"Workflow Step"` and raw `output_text` parts.
  Streamed Chat Completions runs (`Runner.run_streamed`), whose LLM spans hold a Responses-style
  object, now record the assistant message instead of a JSON dump of the whole response.
- Image and file parts in OpenAI Agents user messages, on both the Responses and Chat Completions
  paths, are now recorded as content blocks instead of a JSON dump of the whole message, including
  through `SplunkAOLogger(ingestion_hook=...)`.

## [0.5.0]

### Added

- Agent Control bridges now preserve all supported `applies_to` values:
  `llm_call`, `tool_call`, `retriever_call`, `trace_call`, and `session_call`.
- `SplunkAOLogger.add_llm_span()` and `add_single_llm_span_trace()` accept
  `image_input_tokens`, `audio_input_tokens`, `audio_output_tokens`, and
  `image_output_tokens`: the image/audio share of the input and output token
  counts. They export as the OpenTelemetry GenAI semantic-convention attributes
  `gen_ai.usage.{image,audio}.input_tokens` and `gen_ai.usage.{image,audio}.output_tokens`
  (a subset of the input/output totals, as the spec defines them) so models with per-modality
  pricing, such as Gemini audio input, are costed at the right rate.
- The LangChain callbacks and the Google ADK integration (`splunk-ao-adk`)
  capture this breakdown automatically when the model reports it: Gemini via
  `ChatVertexAI` or the native Google GenAI SDK. `ChatGoogleGenerativeAI`
  (`langchain-google-genai`) does not pass Gemini's breakdown through, so its
  spans keep flat-rate cost.

### Fixed

- Successful `@log` agent/workflow calls returning `None` now inherit their last
  child's output, matching manual logger behavior. Explicit empty answers and
  exception handling remain distinct from missing output.
- The OpenAI Chat Completions wrapper preserves provider finish reasons for
  normal and streaming responses. Manual LLM logger methods accept
  `finish_reason`; enclosing agent/workflow messages retain the terminal LLM's
  reason when their outputs match.
- `SplunkAOTracingProcessor` (OpenAI Agents) no longer double-encodes Chat Completions LLM span
  input and output. With Chat Completions models, workflow/agent spans without input now show the
  user message instead of a `"<Type> Step"` placeholder. The Responses API path is unchanged.

## [0.4.0]

### Added

- Added the `distributed-tracing` extra and high-level
  `configure_distributed_tracing()` setup for Splunk AO export plus supported
  upstream FastAPI/Starlette, Requests, HTTPX, and aiohttp-client instrumentation.
  The lower-level `instrument_distributed_tracing()` transport helper remains
  available for applications that configure their provider separately.
- Explicit SDK sessions now propagate across supported services as standard
  W3C `gen_ai.conversation.id` baggage. Session selection is ambient within the
  current thread or async execution context and is shared by logger instances
  in that context. SDK routing, authentication, and application identity are
  not propagated.
- Added module-level `get_tracing_headers()` and
  `extract_tracing_context()` helpers for standard W3C `traceparent` and
  `tracestate` propagation. `TracingMiddleware` now extracts and scopes that
  OpenTelemetry context for Starlette/FastAPI requests.
- SDK-owned authentication, validation, and CRUD HTTP requests are suppressed
  from automatic application HTTP instrumentation, preventing control-plane
  calls from appearing as unrelated application traces.

### Changed

- The temporarily retained `mode="batch"` and `mode="distributed"` values now
  use identical scheduled OTLP batch export and W3C propagation. Concluding an
  operation ends and queues it; a per-operation `flush()` is not required.
- Callback handlers keep a live real root during framework execution so
  outbound W3C context uses the same identity and visible hierarchy that is
  exported at commit.
- Normal LangChain, CrewAI, Google ADK, and OpenAI Agents callbacks now enqueue
  each completed operation into the existing `BatchSpanProcessor` at that
  operation's end callback. The deprecated `ingestion_hook` retains its
  whole-tree compatibility behavior.
- Incoming W3C sampling decisions are honored. A remote parent with its sampled
  flag unset continues to propagate its trace identity, but its Splunk AO
  descendants are not exported.
- Default logger-owned batching now honors standard OpenTelemetry
  `OTEL_BSP_*` configuration, matching caller-owned OTel paths. Explicit
  internal `BatchConfig` values remain authoritative when supplied.

### Removed

- **Breaking:** Removed `trace_id=` and `span_id=` from `SplunkAOLogger`, the
  logger-level proprietary `get_tracing_headers()` method, and custom
  `Splunk-AO-Trace-ID` / `Splunk-AO-Parent-ID` continuation. Use the new
  module-level W3C helpers instead.
- Removed the obsolete distributed-only REST streaming worker and task queue;
  normal telemetry in both retained modes uses the existing
  `BatchSpanProcessor` path.

### Fixed

- Automatic HTTP setup now imports only the requested optional instrumentors
  and rolls back components installed by the current call when later setup
  fails, avoiding partial ownership state.
- Explicit `clear_session()` now masks an inbound
  `gen_ai.conversation.id` for subsequent local spans and outbound propagation
  in the same execution context.
- Handler cleanup now releases unfinished OTel activations in nesting order,
  isolates malformed child telemetry from the remaining handler trace, and
  keeps async LangChain callback activation in the application's execution
  context.
- OpenAI Agents processor state is isolated per framework trace, including
  concurrent traces, and its public lifecycle path now has regression coverage.

## [0.3.0]

### Breaking Changes

- Local configuration directory renamed from `~/.galileo` to `~/.splunk`. The override environment variable is now
  `SPLUNK_AO_HOME_DIR` (previously `GALILEO_HOME_DIR`).

### Fixed

- Agent and workflow output conversion now removes confirmed repeated input
  history and keeps only the last message as the terminal output; intermediate
  tool-call and tool-response messages are no longer included in
  `gen_ai.output.messages` for full-history spans. The trim is now gated on the
  prefix-match dedup check so parallel tool-call outputs (e.g. a ToolNode with
  multiple simultaneous calls) are never collapsed to one message when the output
  does not echo the input.
- `gen_ai.output.messages` assistant entries whose parts contain a `tool_call`
  but carry no explicit `finish_reason` now receive `"tool_call"` instead of
  `"unknown"`. Explicit source finish reasons and tool-response messages are
  unaffected.

## [0.2.1] - 2026-08-07

### Fixed

- Galileo multimodal URL and base64 data blocks now export as OpenTelemetry
  GenAI `uri` and `blob` message parts for both input and output messages while
  preserving modality, MIME type, and supported extension fields.

## [0.2.0] - 2026-08-06

### Fixed

- Agent Control spans exported over OTLP now include the control discriminator
  and complete `agent_control.*` field set required for backend classification
  and Controls-card rendering.

### Changed

- **Config file renamed** (HYBIM-918): The non-secret debug snapshot written to
  `~/.galileo/` on logout/reset is now named `splunk-ao-config.json` (was
  `galileo-python-config.json`). The old file can be deleted or ignored — it is
  never read back and has no effect on authentication or config resolution.
- **Evaluator terminology alignment in docs and errors**: Updated
  `SplunkAOEvaluators` docstrings, agent stream/evaluator API docstrings, and
  user-visible error messages to use evaluator and agent stream vocabulary following
  the `SplunkAOMetrics` → `SplunkAOEvaluators` rename. Enum values are documented
  as matching scorer labels via the legacy `/scorers` API paths. The public
  `metrics=` parameter name is unchanged for API compatibility. Renamed stale
  `test_galileo_metrics_*` and `test_lookup_by_galileo_metrics_enum` test identifiers.

## [0.1.1] - 2026-08-03

### Removed

- **Breaking:** `monitor_progress()` `job_id` parameter removed (HYBIM-931).
  The deprecated `job_id` keyword argument of `Experiment.monitor_progress()`
  has been fully removed. Callers passing `job_id=` must remove that argument.

## [0.1.0] - 2026-07-31

### Added

- Added deployment-aware configuration and authentication for Splunk
  Observability Cloud and standalone Agent Observability deployments.
- Added O11y Cloud configuration through `SPLUNK_AO_REALM`,
  `SPLUNK_AO_O11Y_TOKEN`, and the optional `SPLUNK_AO_O11Y_API_TOKEN`.
- Added native OTLP trace export for SDK handlers and standard OpenTelemetry or
  OpenInference instrumentations.
- Added Project and Agent Stream routing by name or ID in both OTLP request
  headers and OpenTelemetry Resource attributes.
- Added standard OpenTelemetry Resource detection, including a valid
  `service.name` fallback and support for `OTEL_SERVICE_NAME`.
- Added structured input and output capture for workflow, agent, LLM, tool, and
  retriever spans, including supported multimodal content.

### Changed

- Completed spans are queued immediately in an OpenTelemetry
  `BatchSpanProcessor` and exported on its configured schedule.
- `flush()` and `async_flush()` now drain completed spans without concluding an
  active operation.
- Independent top-level decorated calls own separate traces, while nested calls
  remain children of their outer operation.
- Exceptions from decorated functions, synchronous generators, and asynchronous
  generators are re-raised after telemetry finalization.
- Reserved Agent Observability routing keys in `OTEL_RESOURCE_ATTRIBUTES` are
  removed so SDK routing configuration remains consistent with request headers.

### Diagnostics

- Standard OpenTelemetry exporter logging reports transport,
  authentication, retry, and non-2xx HTTP failures.
- Successful HTTP responses that reject telemetry produce sanitized,
  rate-limited SDK error logs and a recovery log after a later accepted
  response.
- Exporters expose bounded, read-only receiver-acknowledgement health. Health is
  unknown before an acknowledgement and after ordinary transport or non-2xx
  failures; it is not a delivery guarantee.

[0.10.0]: https://pypi.org/project/splunk-ao/0.10.0/
[0.9.0]: https://pypi.org/project/splunk-ao/0.9.0/
[0.8.1]: https://pypi.org/project/splunk-ao/0.8.1/
[0.8.0]: https://pypi.org/project/splunk-ao/0.8.0/
[0.7.0]: https://pypi.org/project/splunk-ao/0.7.0/
[0.6.1]: https://pypi.org/project/splunk-ao/0.6.1/
[0.6.0]: https://pypi.org/project/splunk-ao/0.6.0/
[0.5.0]: https://pypi.org/project/splunk-ao/0.5.0/
[0.4.0]: https://pypi.org/project/splunk-ao/0.4.0/
[0.3.0]: https://pypi.org/project/splunk-ao/0.3.0/
[0.2.1]: https://pypi.org/project/splunk-ao/0.2.1/
[0.2.0]: https://pypi.org/project/splunk-ao/0.2.0/
[0.1.1]: https://pypi.org/project/splunk-ao/0.1.1/
[0.1.0]: https://pypi.org/project/splunk-ao/0.1.0/
