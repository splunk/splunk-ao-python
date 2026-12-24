# Splunk Agent Observability Python SDK

<div align="center">

<strong>The Python client library for the Splunk Agent Observability product.</strong>

[![PyPI][pypi-badge]][pypi-url]
[![Python Version][python-badge]][python-url]
[![License][license-badge]][license-url]

</div>

[pypi-badge]: https://img.shields.io/pypi/v/splunk-ao.svg?style=for-the-badge
[pypi-url]: https://pypi.org/project/splunk-ao/
[python-badge]: https://img.shields.io/pypi/pyversions/splunk-ao.svg?style=for-the-badge
[python-url]: https://www.python.org/downloads/
[license-badge]: https://img.shields.io/pypi/l/splunk-ao.svg?style=for-the-badge
[license-url]: https://github.com/splunk/splunk-ao-python/blob/main/LICENSE

## Getting Started

### Installation

Install the SDK:

```shell
pip install splunk-ao
```

Install the optional integration dependencies used by your application:

```shell
pip install "splunk-ao[openai]"
pip install "splunk-ao[langchain]" langchain-openai
pip install "splunk-ao[distributed-tracing]"
```

Other available extras include `crewai`, `middleware`, and `all`.

The SDK requires OpenTelemetry 1.45.2 or later. The native Google ADK integration
requires Google ADK 2.14 or later within the 2.x series.

### Setup

Environment variables differ based on your Agent Observability deployment:
1. On-premises, standalone, and custom deployments
2. Splunk Observability (O11y) Cloud deployments

> [!CAUTION]
> Do not mix 1) on-premises and 2) o11y Cloud environment variables. The SDK detects the deployment from the environment variables that are present and rejects ambiguous configurations.

#### On-Premises Agent Observability

| Environment variable | Description |
| --- | --- |
| `SPLUNK_AO_API_KEY` | Agent Observability API key (Required) |
| `SPLUNK_AO_CONSOLE_URL` | Agent Observability Console URL (Required) |
| `SPLUNK_AO_API_URL` | Custom API URL (Optional) |

Set your Agent Observability API key and Console URL:

```shell
export SPLUNK_AO_API_KEY="your-agent-observability-api-key"
export SPLUNK_AO_CONSOLE_URL="https://console.subdomain.yourcompany.com"
```

> [!TIP]
> Logging your first trace to on-premises Agent Observability? [Visit this guide](https://agent-observability-docs.splunk.com/sdk-redirect/on-prem-first-trace).
>
> Learn how to find each environment variable in [this guide](https://agent-observability-docs.splunk.com/sdk-redirect/on-prem-keys).

#### Splunk Observability (O11y) Cloud

| Environment variable | Description |
| --- | --- |
| `SPLUNK_AO_REALM` | Splunk Observability Cloud realm (Required) |
| `SPLUNK_AO_O11Y_TOKEN` | O11y ingest token required for direct trace export to AO |
| `SPLUNK_AO_O11Y_API_TOKEN` | Dedicated O11y API token used for CRUD operations (Optional) |
| `SPLUNK_AO_O11Y_API_URL` | Override the CRUD API origin, e.g. a private or custom endpoint (Optional; origin only, no path) |

For telemetry export, set your realm and O11y ingest token:

```shell
export SPLUNK_AO_REALM="us1"
export SPLUNK_AO_O11Y_TOKEN="your-o11y-ingest-token"
```

`SPLUNK_AO_O11Y_TOKEN` is required to export telemetry. It is also used for CRUD
operations when it contains the necessary API permissions and no dedicated API
token is configured.

You may configure a separate token for CRUD operations:

```shell
export SPLUNK_AO_O11Y_API_TOKEN="your-o11y-api-token"
```

When both tokens are set, `SPLUNK_AO_O11Y_API_TOKEN` is preferred for CRUD and
`SPLUNK_AO_O11Y_TOKEN` is used for telemetry ingestion. For CRUD-only use, set
`SPLUNK_AO_REALM` and `SPLUNK_AO_O11Y_API_TOKEN`; an ingest token is not
required for API calls. Direct SDK-to-AO export requires `SPLUNK_AO_O11Y_TOKEN`.

The SDK derives the console, API (`api.<realm>`) and OTLP ingest endpoints from the
realm. `SPLUNK_AO_O11Y_API_URL` overrides only the CRUD API origin. Do not set `SPLUNK_AO_CONSOLE_URL` or `SPLUNK_AO_API_URL` for O11y
Cloud.

#### Export via OpenTelemetry

Set `SPLUNK_AO_USE_OTEL_PIPELINE=true` to send traces to an OTLP receiver such as an
OpenTelemetry Collector or an OTLP gateway. The flag accepts case-insensitive
`true` and `false` and defaults to `false` when unset. The SDK continues to make AO
API calls for operations such as project, agent stream, and session management.

Keep the API credentials for your deployment. For standalone AO:

```shell
export SPLUNK_AO_CONSOLE_URL=https://console.example.com
export SPLUNK_AO_API_KEY="YOUR_API_KEY"
```

For O11y Cloud:

```shell
export SPLUNK_AO_REALM=us1
export SPLUNK_AO_O11Y_API_TOKEN="YOUR_API_TOKEN"
```

Configure trace delivery for either deployment:

```shell
export SPLUNK_AO_USE_OTEL_PIPELINE=true
export OTEL_EXPORTER_OTLP_TRACES_PROTOCOL=http/protobuf
export OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=https://gateway.example.com/v1/traces
# If the receiver requires authorization
export OTEL_EXPORTER_OTLP_TRACES_HEADERS="authorization=Bearer%20YOUR_GATEWAY_TOKEN"
```

Use the HTTP receiver's complete path in `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`.
With the generic `OTEL_EXPORTER_OTLP_ENDPOINT`, the HTTP exporter appends
`/v1/traces`. Set the protocol to `grpc` to use a gRPC receiver. Omitting the
protocol uses the Python OTLP default of gRPC. Omitting the endpoint uses the
selected exporter's local default, `localhost:4317` for gRPC or
`http://localhost:4318/v1/traces` for HTTP/protobuf. The upstream exporter reads
generic and traces-specific headers, TLS (including client certs where supported),
timeout, and compression settings. [OpenTelemetry OTLP settings](https://opentelemetry.io/docs/specs/otel/protocol/exporter/)

AO credentials authorize API calls from the SDK. Configure the receiver's own
authentication through OTLP settings. The Collector or gateway owns onward
delivery and its AO ingestion credentials. Use OTLP/HTTP for delivery to
standalone AO. SDK routing is carried in the `splunk_ao.*` Resource attributes
for project, agent stream, or experiment. Configure the forwarder to translate
those attributes into downstream routing headers when the destination requires them.

Logger, decorator, and handler spans use the opt-in automatically. Native
`start_splunk_ao_span()` calls can use the SDK's private OTel provider.
When wiring a provider with `add_splunk_ao_span_processor()`, its exporter also follows
the opt-in. To reuse a provider and processor you already configured, enter
`splunk_ao.otel.use_opentelemetry_pipeline(provider, processor)` before creating the
SDK loggers. Register the processor on the provider once and shut the provider
down from your application. Set AO routing on that provider's Resource for native
spans. Logger spans retain the SDK's own routing. Use the processor to customize
export in this mode.

See the [OTLP gateway logging example](examples/logging-samples/otel-pipeline).

#### Routing

Routing configuration is shared by both deployments:

| Environment variable | Description |
| --- | --- |
| `SPLUNK_AO_PROJECT` | Project name |
| `SPLUNK_AO_AGENT_STREAM` | Agent Stream name |

Configure Project and Agent Stream routing by name:

```shell
export SPLUNK_AO_PROJECT="your-project-name"
export SPLUNK_AO_AGENT_STREAM="your-agent-stream-name"
```

Explicit SDK arguments take precedence over the active `splunk_ao_context`,
which takes precedence over environment variables. The deprecated
`SPLUNK_AO_LOG_STREAM` variable remains a compatibility alias; use
`SPLUNK_AO_AGENT_STREAM` in new applications.

Routing is captured when an OTLP exporter is constructed and remains fixed for
that exporter's lifetime. Use a separate processor and exporter for each
additional destination.

Routing is SDK configuration, not a general OpenTelemetry Resource setting. Do
not set Agent Observability routing in `OTEL_RESOURCE_ATTRIBUTES`. Use the
supported SDK arguments, context, or `SPLUNK_AO_*` environment variables.

Set a meaningful OpenTelemetry service name when you want traces to appear
under a recognizable service in APM:

```shell
export OTEL_SERVICE_NAME="checkout-agent"
export OTEL_RESOURCE_ATTRIBUTES="deployment.environment.name=production,service.version=1.2.0"
```

`OTEL_SERVICE_NAME` is optional. If it is absent, the standard OpenTelemetry
unknown-service fallback is used. Other non-routing
`OTEL_RESOURCE_ATTRIBUTES` are preserved.

Set `SPLUNK_AO_LOGGING_DISABLED=true` to disable telemetry collection and
export.

### Usage

#### Logging traces

```python
import os

from splunk_ao import splunk_ao_context
from splunk_ao.openai import openai

# Skip this when SPLUNK_AO_PROJECT and SPLUNK_AO_AGENT_STREAM are set.
splunk_ao_context.init(project="your-project-name", agent_stream="your-agent-stream-name")

client = openai.OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

def call_openai() -> str | None:
    chat_completion = client.chat.completions.create(
        messages=[{"role": "user", "content": "Say this is a test"}], model="gpt-5.6-terra"
    )
    return chat_completion.choices[0].message.content

print(call_openai())

# This finite example waits for its completed span to be delivered.
splunk_ao_context.flush()
```

Completed spans enter the SDK's OpenTelemetry batch processor immediately and
are exported on its schedule. Long-running applications do not need to flush
after each operation. The explicit flush above is only to make the finite
example wait for delivery before it exits.

Use the `@log` decorator to capture application operations. Every independent
top-level decorated call owns and concludes its trace. Nested decorated calls
become children of the outer operation. Captured function arguments and return
values are preserved as the operation input and output, including supported
structured and multimodal content:

```python
from splunk_ao import log, splunk_ao_context

@log
def make_nested_call() -> None:
    call_openai()
    call_openai()

splunk_ao_context.init(
    project="your-project-name",
    agent_stream="your-agent-stream-name",
)

make_nested_call()
```

Pass `@log(name="Checkout")` or a `name` to a Logger span method to set the
display name in Splunk AO. Exported OpenTelemetry spans retain their GenAI names.

If a decorated function, synchronous generator, or asynchronous generator
raises, the SDK finalizes its telemetry and re-raises the original exception.

A decorated agent or workflow that returns `None` uses its last child's output
when available. This supports an operation that prints an instrumented model's
answer without returning it; the SDK does not capture arbitrary standard output.
Explicit return values, including an empty string, take precedence. Failed
operations do not inherit a successful child's answer.

The OpenAI Chat Completions wrapper preserves provider-reported finish reasons,
including terminal streaming chunks. Manual `add_llm_span()` and
`add_single_llm_span_trace()` calls can supply `finish_reason="stop"` (or another
provider-reported value). Enclosing agent and workflow messages use the terminal
LLM's finish reason when their output matches that child's answer. Without a
reported reason, the SDK retains `unknown` rather than assuming completion.

Create a retriever span:

```python
from splunk_ao import log

@log(span_type="retriever")
def retrieve_documents(query: str) -> list[str]:
    return ["doc1", "doc2"]

retrieve_documents(query="history")
```

When logging a retriever manually with `add_retriever_span()`, pass
`redacted_output` to include a redacted document list alongside the retrieved
documents. Omitting it or passing `None` leaves the redacted output unset.
An explicit empty list records an empty redacted result.

Create a tool span:

```python
from splunk_ao import log

@log(span_type="tool")
def lookup_weather(city: str) -> str:
    return f"The weather in {city} is sunny."

lookup_weather("Seattle")
```

Use `splunk_ao_context` to scope routing or session state for a block. It does
not create an extra operation around the block:

```python
from splunk_ao import splunk_ao_context

with splunk_ao_context(project="gen-ai-project", agent_stream="production"):
    make_nested_call()
```

For manual logging, conclude every trace or span that you start. In finite
scripts and jobs, call `terminate()` during teardown so the final queued batch
is delivered:

```python
from splunk_ao.logger import SplunkAOLogger

logger = SplunkAOLogger(project="gen-ai-project", agent_stream="production")
try:
    logger.start_trace(name="Test conversation")
    logger.add_llm_span(
        input="Say this is a test",
        output="Hello, this is a test",
        model="gpt-5.6-terra",
        num_input_tokens=10,
        num_output_tokens=3,
        total_tokens=13,
        duration_ns=1000,
    )
    logger.conclude()
finally:
    logger.terminate()
```

`flush()` and `async_flush()` only drain completed spans already waiting in the
batch processor. They do not conclude an active operation and are not required
for normal scheduled export. `terminate()` drains completed spans and shuts
down resources owned by `SplunkAOLogger`; it does not turn unfinished manual
spans into completed spans.

On the OTLP path, `start_trace()` declares optional `name`, `metadata`, `tags`,
`dataset_input`, `dataset_output`, and `dataset_metadata` for the current OTel
trace. The first explicit call freezes supplied values, including explicit
empty values, as version 1 `splunk_ao.trace.*` attributes. Backend trace-field
projection requires compatible Go OTel ingestion.

With no active trace, `start_trace()` opens a local envelope. Call
`conclude()` to close it. Top-level operations in that envelope share a trace
ID and have no OTel parent. Each exports the same frozen declaration, so
either can supply the trace fields when ingested separately. Nested operations
keep their parent and export their own operation attributes.

When the SDK already owns an open root, `start_trace()` sets its fields and
returns `None`. The code that opened the root still owns its lifecycle.

When the logger has no open root in the active trace, `start_trace()` logs a
warning only if it skips supplied declaration fields. If the logger has no
local scope, it opens one for operations such as `add_llm_span()` and returns
it for the caller to close with `conclude()`. Those operations join the
existing trace.

Supply actual input, output, and any redacted versions on operation spans.
The backend derives the trace's operation I/O from its real spans. For OTLP,
`start_trace(input=..., redacted_input=...)` and passing `output` or
`redacted_output` to `conclude()` when closing a manually started trace are
deprecated. Loggers using an `ingestion_hook` still open and return an
envelope that accepts those I/O arguments.
Dataset context supplied when opening an envelope also uses the ordinary
span dataset attributes inherited by operations. A declaration on an already
open root sets dataset fields only on the trace. Give span-level evaluators
ground truth through the ordinary span dataset attributes.

Declare trace fields before any parentless operation exports. On an SDK-owned
trace, a call with every field omitted still creates an empty declaration.
A duplicate declaration on that open trace logs a warning and returns
`None`. This also applies when `@log` or an integration opened the SDK root.

The `start_trace()` arguments `created_at`, `duration_ns`, and `external_id`
are deprecated and ignored, including with an `ingestion_hook`. Actual operation
timing APIs are unchanged. The backend uses the OTel trace ID for correlation;
put business identifiers in metadata instead. No artificial span, sampling
override, or separate network call is added. Without an exported real operation,
the declaration is not delivered.

#### Using Agent Observability context with Agent Control

If you use Agent Control hosted by Splunk, initialize Agent Control with the
current Agent Observability Agent Stream as the runtime target:

```python
import agent_control

from splunk_ao import splunk_ao_context, get_agent_control_target

# Configure SPLUNK_AO_PROJECT and SPLUNK_AO_AGENT_STREAM_ID before startup.
splunk_ao_context.init()

target = get_agent_control_target()

agent_control.init(
    agent_name="my-agent",
    target_type=target.target_type,
    target_id=target.target_id,
    # server_url, api_key, and api_key_header can be passed here or configured
    # through the Agent Control SDK environment variables.
)
```

Agent Control requires the Agent Stream target ID; the project can still be
configured by name with `SPLUNK_AO_PROJECT`. The helper resolves an explicit
Agent Stream ID, `SPLUNK_AO_AGENT_STREAM_ID` (or the deprecated
`SPLUNK_AO_LOG_STREAM_ID` alias), or an already-initialized
`splunk_ao_context` logger with resolved IDs. It does not import the Agent
Control SDK or resolve Agent Stream names over the network. If you use a direct
Agent Control client instead of `agent_control.init(...)`, pass
`target.target_type` and `target.target_id` on each evaluation call.

`splunk_ao.agent_control` resolves targets for Agent Control calls.
`splunk_ao.handlers.agent_control` bridges Agent Control telemetry into Agent
Observability logging.

OpenAI streaming example:

```python
import os

from splunk_ao.openai import openai

client = openai.OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

stream = client.chat.completions.create(
    messages=[{"role": "user", "content": "Say this is a test"}], model="gpt-5.6-terra", stream=True,
)

# This will create a single span trace with the OpenAI call
for chunk in stream:
    print(chunk.choices[0].delta.content or "", end="")
```

#### Using OpenTelemetry instrumentations

You can connect standard OpenTelemetry or OpenInference instrumentations to
Agent Observability without constructing an exporter yourself:

```python
from opentelemetry import trace
from opentelemetry.sdk import trace as trace_sdk
from splunk_ao import otel

tracer_provider = trace_sdk.TracerProvider()
processor = otel.add_splunk_ao_span_processor(tracer_provider)
trace.set_tracer_provider(tracer_provider)

# Configure each instrumentation library with this provider, or let it use the
# global provider set above.

# At application shutdown:
tracer_provider.shutdown()
```

`add_splunk_ao_span_processor()` reads the same deployment and routing
configuration described in [Setup](#setup). It registers a
`SplunkAOSpanProcessor`, which uses a standard OpenTelemetry
`BatchSpanProcessor`. Default logger-owned and caller-owned processors honor
the standard `OTEL_BSP_*` batch processor environment variables.

The OTLP HTTP exporter drops an entire batch if its serialized request exceeds
64 MiB before compression. Batches are limited by span count, so a few large
spans can cause other spans in the same batch to be dropped. To reduce the
number of spans per batch, set `OTEL_BSP_MAX_EXPORT_BATCH_SIZE` before starting
your application, for example:

```bash
export OTEL_BSP_MAX_EXPORT_BATCH_SIZE=128
```

The default is 512 spans. Choose a value that works for your span sizes; a
smaller batch does not help if a single span exceeds the request size limit.
In that case, reduce the amount of data recorded on the span.

If your application needs another processor or exporter, register it through
the standard OpenTelemetry extension points. For example, to send the same
spans to an additional custom exporter:

```python
from opentelemetry.sdk.trace.export import BatchSpanProcessor

# custom_exporter is your SpanExporter implementation.
tracer_provider.add_span_processor(BatchSpanProcessor(custom_exporter))
```

The application owns a `TracerProvider` that it constructs, so it must call
`tracer_provider.shutdown()` during teardown. A `SplunkAOLogger` created
elsewhere owns a separate provider and should be terminated separately.

##### Automatic HTTP distributed tracing

The `distributed-tracing` extra provides a supported one-time setup for
upstream OpenTelemetry FastAPI/Starlette, Requests, HTTPX sync/async, and
aiohttp-client instrumentation. The high-level helper creates an application-owned
provider, registers Splunk AO export, and configures those transports together:

```python
from fastapi import FastAPI
from splunk_ao import configure_distributed_tracing

app = FastAPI()
provider = configure_distributed_tracing(app=app)
```

The application owns the returned `provider` and calls `provider.shutdown()`
during process teardown. The helper never replaces the process-global provider.
Pass an existing OpenTelemetry SDK `TracerProvider` through the
`tracer_provider` argument when other OpenTelemetry/OpenInference agent or model
instrumentations should use that same provider and join the trace.

For advanced composition, `add_splunk_ao_span_processor()` remains the
export-only API and `instrument_distributed_tracing()` remains the supported
transport-only API. Do not also directly instrument a client or application
component that is owned by the high-level helper; each component should have one
instrumentation owner.

Both automatic setup helpers wrap the process-global OpenTelemetry text-map
propagator so an explicit Splunk AO session can travel as W3C baggage. If the
application uses a custom propagator (for example, a composite that also supports
B3), install it before calling the Splunk AO helper. Replacing the global
propagator afterward removes the session adapter; call the helper again after
that replacement if session propagation is still required. This does not replace
the process-global tracer provider.

After this startup call, supported inbound requests extract W3C context and
supported outbound clients inject it automatically. Application code does not
call `get_tracing_headers()` for each request and does not install
`TracingMiddleware`. Those APIs remain supported for transports and frameworks
outside the automatic support matrix.

SDK-owned authentication, health-check, Project, Agent Stream, and other
control-plane HTTP requests are scoped out of automatic client instrumentation.
They therefore do not appear as application traces, while HTTP requests made by
the application remain instrumented normally.

An explicit SDK session propagates as the standard
`gen_ai.conversation.id` W3C baggage member. Project, Agent Stream,
experiment, deployment, authentication, model, workflow, and agent identity
remain local and are never added to baggage by the SDK.

Explicit session selection is ambient within the current thread or async
execution context. Setting a session through any logger in that context selects
the conversation for subsequently started telemetry and outbound propagation
from that context. `clear_session()` explicitly masks an inbound conversation
for later telemetry and outbound propagation in the same execution context. Use
separate execution contexts for independent sessions.

Incoming W3C sampling decisions are honored. If an inbound `traceparent` has
the sampled flag unset (`sampled=0`), its Splunk AO descendants retain the trace
identity for propagation but are not exported. Configure upstream head sampling
accordingly when Agent Observability telemetry must be retained for every request.

#### Export diagnostics

The SDK does not change your application's global logging configuration.
Configure Python logging to surface standard OpenTelemetry transport,
authentication, retry, and HTTP errors, as well as Agent Observability
successful-response rejection diagnostics:

```python
import logging

logging.basicConfig(level=logging.INFO)
logging.getLogger("opentelemetry.exporter.otlp.proto.http.trace_exporter").setLevel(logging.WARNING)
logging.getLogger("splunk_ao.exporter").setLevel(logging.INFO)
```

A successful HTTP response can still acknowledge that some or all spans were
rejected. The SDK emits a sanitized, rate-limited error for those
acknowledgements and one informational message after recovery. Export failures
never fail the instrumented application or business request.

The SDK treats HTTP redirects as export failures. Configure the final OTLP
endpoint URL for collectors behind a proxy. An explicit OTLP CA bundle takes
precedence over `REQUESTS_CA_BUNDLE` and `CURL_CA_BUNDLE`.

The processor returned by `add_splunk_ao_span_processor()` exposes the latest
receiver acknowledgement as `processor.export_health`. Its `healthy` value is:

- `None` before an acknowledgement, or after a transport or non-2xx failure.
- `True` after an accepted 2xx response.
- `False` after a 2xx response that rejects telemetry.

This is advisory diagnostic state, not a delivery guarantee.

#### Framework handlers

Using the LangChain callback handler:

```python
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from splunk_ao.handlers.langchain import SplunkAOCallback

callback = SplunkAOCallback()
llm = ChatOpenAI(model="gpt-3.5-turbo", temperature=0.7, callbacks=[callback])

messages = [HumanMessage(content="What is LangChain and how is it used with OpenAI?")]
response = llm.invoke(messages)

print(response.content)
```

Splunk AO displays the names reported by the LangChain callback. To name a child runnable, use
`child.with_config(run_name="Normalize order ID")`. A tool uses the name from its definition.
To override the root display name, pass `config={"metadata": {"name": "Checkout"}}` to
`invoke` or `ainvoke`.

Handlers conclude traces that they own when their framework run ends. They do
not close a trace that was started by the caller. In short-lived jobs, ensure
the owning logger or provider is terminated or shut down after framework work
finishes.

For normal OTLP export, LangChain, CrewAI, Google ADK, and OpenAI Agents
handlers enqueue each operation into the existing `BatchSpanProcessor` when
that operation's end callback runs. A child can therefore enter a scheduled
or size-based export batch while its parent remains active. This is immediate
enqueue, not one network request per span, and no per-trace `flush()` is
required. The deprecated `ingestion_hook` compatibility path still constructs
one mutable whole-tree payload at trace completion.

`start_new_trace` controls ownership, not whether distributed tracing works.
Keep its default `True` for a standalone handler. Set it to `False` only when
the handler is intentionally placed beneath caller-owned active logger state;
the handler emits its own subtree and does not conclude the caller.

#### Datasets

Create a dataset:

```python
from splunk_ao.datasets import create_dataset

create_dataset(
    name="names",
    content=[
        {"name": "Lola"},
        {"name": "Jo"},
    ]
)
```

Get a dataset:

```python
from splunk_ao.datasets import get_dataset

dataset = get_dataset(name="names")
```

List all datasets:

```python
from splunk_ao.datasets import list_datasets

datasets = list_datasets()
```

> **Dataset Record Fields:**
>
> - **`generated_output`**: New field for storing model-generated outputs separately from ground truth. This allows you to track both the expected output (ground truth) and the actual model output in the same dataset record. In the UI, this field is displayed as "Generated Output".
>
>   Example:
>   ```python
>   from splunk_ao.schema.datasets import DatasetRecord
>
>   record = DatasetRecord(
>       input="What is 2+2?",
>       output="4",  # Ground truth
>       generated_output="The answer is 4"  # Model-generated output
>   )
>   ```
>
> - **`output` / `ground_truth`**: The existing `output` field is displayed as "Ground Truth" in the Agent Observability UI. The SDK accepts both `output` and `ground_truth` when creating records. Both are stored as `output` internally, and the value is also accessible through the `ground_truth` property.
>
>   Example:
>   ```python
>   from splunk_ao.schema.datasets import DatasetRecord
>
>   # Using 'output' (backward compatible)
>   record1 = DatasetRecord(input="What is 2+2?", output="4")
>   assert record1.ground_truth == "4"  # Property accessor
>
>   # Using the equivalent 'ground_truth' input name
>   record2 = DatasetRecord(input="What is 2+2?", ground_truth="4")
>   assert record2.output == "4"  # Normalized internally
>   assert record2.ground_truth == "4"  # Property accessor
>   ```

#### Experiments

Run an experiment with a prompt template:

```python
from splunk_ao import Message, MessageRole
from splunk_ao.datasets import get_dataset
from splunk_ao.experiments import run_experiment
from splunk_ao.prompts import create_prompt

prompt = create_prompt(
    name="my-prompt",
    project_name="new-project",
    template=[
        Message(role=MessageRole.system, content="you are a helpful assistant"),
        Message(role=MessageRole.user, content="why is sky blue?")
    ]
)

results = run_experiment(
    "my-experiment",
    dataset=get_dataset(name="storyteller-dataset", project_name="new-project"),
    prompt_template=prompt,
    metrics=["correctness"],
    project="new-project",
)
```

Run an experiment with a runner function with local dataset:

```python
import openai
from splunk_ao.experiments import run_experiment


dataset = [
    {"name": "Lola"},
    {"name": "Jo"},
]

def runner(input):
    return openai.chat.completions.create(
        model="gpt-5.6-terra",
        messages=[
            {"role": "user", "content": f"Say hello: {input['name']}"}
        ],
    ).choices[0].message.content

run_experiment(
    "test experiment runner",
    project="awesome-new-project",
    dataset=dataset,
    function=runner,
    metrics=['output_tone'],
)
```

#### Simulations

A simulation run executes one scenario against your agent. Each session of the run plays one actor brief. The
simulated actor sends messages, and your agent answers them.

```python
from splunk_ao import Message, MessageRole, simulations

run = simulations.start_run(project_name="my-project", scenario_name="Refund request", agent_version="1.4.0")
try:
    for _ in range(run.actor_brief_count):
        session = simulations.start_session(run)
        messages: list[Message] = []
        with simulations.session_context(session):
            while True:
                generated = simulations.generate_message(session, messages=messages)
                if generated.conversation_ended and not generated.message.content:
                    break  # The conversation used its last turn. There is no message to answer.
                messages.append(generated.message)
                reply = my_agent.answer(generated.message.content)  # Your agent keeps its own state.
                messages.append(Message(role=MessageRole.assistant, content=reply))
                if generated.conversation_ended:
                    break
        simulations.end_session(session)
finally:
    simulations.end_run(run)  # Also ends a session that an error left active.
```

- When `generated.conversation_ended` is `True`, the session loop stops after this message:
  - If `generated.message` has content, it is the actor's last message. Your agent answers it.
  - If `generated.message` is empty, the conversation used its last turn. Do not send the empty message to your agent.
- `end_session(session)` ends a session, and `end_run(run)` ends a run and each active session of the run. An ended
  run takes no new sessions. A message or tool call in an ended session raises `ConflictError`. For a short time
  after an end, a message or tool call can still succeed.
- The end of a conversation does not end its session. Call `end_session()` when the session is complete.
- If `end_run()` raises in the `finally` block, its error replaces the error that the loop raised. The traceback
  still shows the loop's error, but an `except` block for that error type no longer catches it. To keep the loop's
  error, catch the `end_run()` error inside the `finally` block.
- Ending a run or a session that has ended succeeds and changes nothing, so a retried end does not fail.
- With an empty `messages` list, the actor speaks first. If your agent opens the conversation, start `messages` with
  its greeting as an `assistant` message.
- `simulate_tool_call(session, tool_name="lookup_order", arguments={"id": 7})` returns the simulated output of a
  scenario tool. The result is a `StringToolResult`, `BooleanToolResult`, `NumberToolResult` or `ObjectToolResult`.
- Use `with simulations.session_context(session)` to route SDK logger spans by project and agent stream ID. SDK logger
  and Splunk AO span processor spans carry the simulation run and scenario IDs. The session ID is
  `gen_ai.conversation.id`. The span processor exports to its configured destination.
- An explicit `splunk_ao_context` inside `session_context` can select a different destination for SDK logger spans.
  Spans keep the simulation run and scenario IDs. They also keep the current conversation ID unless the nested
  scope supplies a session ID.
- The default OpenAI Agents processor selects the active logger when a trace starts inside `session_context`,
  even if you registered the processor earlier. An explicitly supplied logger keeps its configured destination.
- LangChain callbacks and middleware, CrewAI listeners, and Google ADK callbacks and plugins keep the logger
  selected when you create them. For LangChain, create the callback inside `session_context` for that invocation.
- Use one `session_context` block per conversation to batch its spans. The outer block synchronously flushes the
  scenario logger on exit. A nested `splunk_ao_context` manages the flush for its own logger.
- A simulation gets a separate trace context inside a logged SDK call or a manual trace on the scenario logger.
  The caller's trace resumes when the simulation block exits.
- Each simulation endpoint has an `async_` variant, for example `await simulations.async_generate_message(...)`.
  The same `with` block works in async code. The exit flush can block the event loop while it drains spans.
- `start_run()` takes `project_name` or `project_id`. Without either, it uses `SPLUNK_AO_PROJECT_ID` or
  `SPLUNK_AO_PROJECT`. It takes `scenario_name` or `scenario_id`. Project and scenario IDs must be version 4 UUIDs.
- The SDK caches each resolved project and scenario name in memory for `simulations.NAME_CACHE_TTL_SECONDS` (default
  300). Set it to `0` to disable the cache. Each configuration has its own cache, so a new configuration, for example
  after `SplunkAOConfig.reset()`, starts with an empty cache.
- A new session can take a short time to become visible. `generate_message()`, `simulate_tool_call()` and
  `end_session()` retry after each delay in `simulations.SESSION_LOOKUP_RETRY_DELAYS_SECONDS`.
- Invalid inputs raise `ValueError` before the SDK sends a request. API failures raise the SDK API
  errors, for example `NotFoundError` or `ConflictError`. A response that breaks the API contract raises
  `InvalidResponseError`.
- Deploy the Agent Observability API that returns the project, scenario, and agent stream IDs and names before
  upgrading to this SDK. Run start raises `InvalidResponseError` if the API omits the required fields.
- The API must also serve the Simulation routes under `/projects/{project_id}/simulation-scenarios`. An earlier API
  answers them with HTTP 404, so each simulation call raises `NotFoundError`.
- Your credentials need permission to create simulation runs in the project. A project name lookup also needs read
  access to projects, and a scenario name lookup needs read access to scenarios.

##### Session state

A session can keep state documents. Each document is a JSON object, stored under a key in a named collection. The
simulated tool reads the session's state, so the output of `simulate_tool_call()` can depend on it.

```python
from splunk_ao import PreconditionFailedError, simulations

session = simulations.start_session(run, initial_state={"orders": {"order-7": {"status": "shipped", "total": 42}}})
order = simulations.get_state_document(session, collection="orders", key="order-7")
try:
    simulations.patch_state_document(
        session, collection="orders", key="order-7", patch={"status": "refunded"}, if_version=order.version
    )
except PreconditionFailedError:
    ...  # The document changed after you read it. Read it again, then retry.
```

- `start_session(run, initial_state=...)` creates the documents together with the session. The shape is
  `{collection: {key: value}}`, with at most 10,000 documents in all collections. Without `initial_state`, the
  session starts with an empty state.
- The request of `start_session()` must fit in the API's request body limit. A larger request raises
  `BadRequestError`. Start the session with fewer documents, then write the others with `create_state_document()` or
  `put_state_document()`.
- `create_state_document()` creates a document. Without `key`, the API generates a UUID key. If the collection
  already has a document with the key, the call raises `ConflictError`.
- `put_state_document()` creates or replaces a document. `delete_state_document()` deletes a document.
- `patch_state_document()` applies a JSON Merge Patch (RFC 7396). A `None` member deletes the name, and a mapping
  member merges into the old value.
- Each write gives the document a new `version`. Pass `if_version` to `put`, `patch` or `delete` to write only while
  the document has that version. If the version does not match, the call raises `PreconditionFailedError`. A `put`
  with `if_version` also raises it when the document does not exist. Without `if_version`, the last write wins.
- `list_state_documents()` returns one page of a collection's documents, in key order. To get the next page, pass
  the page's `next_starting_after` as `starting_after`. On the last page, `next_starting_after` is `None`.
- The state of an ended session stays readable. A write to an ended session raises `ConflictError`.
- A collection name has 1 to 128 characters from `A-Z`, `a-z`, `0-9`, `_`, `.` and `-`. A key has 1 to 256
  characters from the same set and `:`. Neither can be `.` or `..`.
- A value is a JSON object with `str` keys at every level. The SDK sends a `dict` or any other mapping, at any level,
  as a JSON object. The SDK raises `ValueError` for a value with NaN, an infinite number, or an object or array
  nested deeper than 64 levels. The API rejects numbers outside the 64-bit integer range, non-zero numbers closer to
  zero than 1e-15, and the character U+0000.
- A document holds at most 1 MiB. A larger document raises `BadRequestError`.
- The state of a session holds at most 10 MiB and 10,000 documents. A write over this quota raises `ConflictError`.
  An `initial_state` with more than 10,000 documents raises `ValueError`, and the SDK does not send it. An
  `initial_state` larger than 10 MiB raises `BadRequestError` (API error 13864). An API version without error 13864
  raises `ConflictError` instead.
- If the state is larger than 128 KiB as compact JSON, `simulate_tool_call()` raises `BadRequestError`.
- The state functions find a new session at once, so they do not retry when the API does not find the session.

### Sessions

Sessions group related traces under the same conversation. To explicitly create
a named session:

```python
from splunk_ao import SplunkAOLogger

logger = SplunkAOLogger(project="gen-ai-project", agent_stream="my-agent-stream")
try:
    session_id = logger.start_session(name="my-session-name")
    # Log and conclude operations here.
finally:
    logger.terminate()
```

`start_session()` uses session CRUD in both deployment modes and requires
complete Project plus Agent Stream or experiment routing. The O11y Cloud
telemetry logger requires `SPLUNK_AO_O11Y_TOKEN`; session CRUD uses
`SPLUNK_AO_O11Y_API_TOKEN` when configured, otherwise the ingest token must
also include API permissions. Standalone uses its configured API credentials.

You can continue a previous session by using the same session ID that was
previously generated:

```python
from splunk_ao import SplunkAOLogger

logger = SplunkAOLogger(project="gen-ai-project", agent_stream="my-agent-stream")
try:
    logger.set_session(session_id="123e4567-e89b-12d3-a456-426614174000")
    # Log and conclude operations here.
finally:
    logger.terminate()
```

`set_session()` selects an existing session ID locally; it does not create or
validate a backend session.

You can create a session through the shared `splunk_ao_context` helper, which
uses the active context or environment routing:

```python
from splunk_ao import splunk_ao_context

session_id = splunk_ao_context.start_session(name="my-session-name")
```

To scope SDK logging and caller-wired OpenTelemetry spans to an existing
session, provide the session ID on the context:

```python
from splunk_ao import splunk_ao_context

with splunk_ao_context(
    project="gen-ai-project",
    agent_stream="my-agent-stream",
    session_id="123e4567-e89b-12d3-a456-426614174000",
):
    # Run related operations here.
    ...
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup and guidelines and
[ARCHITECTURE.md](ARCHITECTURE.md) for repository structure, telemetry paths, and component ownership.
