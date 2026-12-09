"""Send synthetic span-name and metadata examples to an Agent Stream."""

import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from getpass import getpass
from pathlib import Path
from uuid import uuid4

from opentelemetry import context, trace
from opentelemetry.propagate import extract, inject
from opentelemetry.sdk.trace import TracerProvider

import splunk_ao
from splunk_ao import Configuration, log, splunk_ao_context
from splunk_ao.logger import SplunkAOLogger
from splunk_ao.otel import add_splunk_ao_span_processor

CASES = ("logger", "langchain", "otel", "gateway", "automatic")


def declare(logger: SplunkAOLogger, name: str, marker: str) -> None:
    logger.start_trace(
        name=name,
        metadata={"smoke_case": marker, "scope": "trace", "sample_count": 2},
        tags=["start-trace-smoke", "trace-tag"],
        dataset_input="Reference question",
        dataset_output="Order is ready.",
        dataset_metadata={"source": "span-name-smoke"},
    )


def logger_example(marker: str, project: str, stream: str, declare_trace: bool) -> dict[str, object]:
    logger = SplunkAOLogger(project=project, agent_stream=stream)
    try:
        if declare_trace:
            declare(logger, "Logger order trace", marker)
            logger.add_workflow_span(
                input="Start the synthetic order workflow.",
                name="Order workflow",
                metadata={"scope": "workflow span"},
                tags=["operation-tag"],
            )
        add_operation = logger.add_llm_span if declare_trace else logger.add_single_llm_span_trace
        add_operation(
            input="Find TEST-200.",
            output="Ready.",
            name="Order lookup",
            model="synthetic-order-model",
            metadata={"smoke_case": marker, "scope": "LLM span", "attempt": 2, "cache_hit": False},
            tags=["span-name-smoke", "logger"],
            num_input_tokens=8,
            num_output_tokens=2,
            total_tokens=10,
            time_to_first_token_ns=1500,
        )
        if declare_trace:
            logger.conclude(output="Ready.", redacted_output="Order status available.")
            logger.conclude()
        logger.flush()
        return {
            "project_id": logger.project_id,
            "stream_id": logger.agent_stream_id,
            "accepted": logger.export_health.healthy,
        }
    finally:
        logger.terminate()


def langchain_example(marker: str, project: str, stream: str, declare_trace: bool) -> dict[str, object]:
    from langchain_core.runnables import RunnableLambda  # noqa: PLC0415
    from langchain_core.tools import tool  # noqa: PLC0415

    from splunk_ao.handlers.langchain import SplunkAOCallback  # noqa: PLC0415

    @tool
    def lookup_order(value: str) -> str:
        """Return the synthetic order status."""
        return f"{value} is ready."

    normalize = RunnableLambda(str.strip).with_config(run_name="Normalize order ID")
    flow = normalize | lookup_order
    logger = SplunkAOLogger(project=project, agent_stream=stream)
    try:
        if declare_trace:
            declare(logger, "LangChain order trace", marker)
        callback = SplunkAOCallback(splunk_ao_logger=logger, start_new_trace=not declare_trace)
        flow.invoke(
            " TEST-300 ",
            config={
                "callbacks": [callback],
                "run_name": "local-order-chain",
                "metadata": {"name": "LangChain order flow", "smoke_case": marker},
                "tags": ["span-name-smoke", "langchain"],
            },
        )
        if declare_trace:
            logger.conclude()
        logger.flush()
        return {
            "project_id": logger.project_id,
            "stream_id": logger.agent_stream_id,
            "accepted": logger.export_health.healthy,
        }
    finally:
        logger.terminate()


def otel_example(marker: str, project: str, stream: str, declare_trace: bool) -> dict[str, object]:
    provider = TracerProvider()
    order_id = "TEST-400"
    result = f"{order_id} is ready."
    origin = SplunkAOLogger(project=project, agent_stream=stream) if declare_trace else None
    try:
        processor = add_splunk_ao_span_processor(provider, project=project, agentstream=stream)
        tracer = provider.get_tracer("span-name-smoke")
        if origin is not None:
            declare(origin, "Distributed OTel order trace", marker)
            origin.add_workflow_span(
                input="Call a downstream order workflow.", name="Origin workflow", metadata={"scope": "origin span"}
            )
        with tracer.start_as_current_span("invoke_workflow raw-order-flow") as span:
            span.set_attributes(
                {
                    "gen_ai.operation.name": "invoke_workflow",
                    "gen_ai.workflow.name": "raw-order-flow",
                    "gen_ai.input.messages": json.dumps(
                        [{"role": "user", "parts": [{"type": "text", "content": f"Look up {order_id}."}]}]
                    ),
                    "gen_ai.output.messages": json.dumps(
                        [{"role": "assistant", "parts": [{"type": "text", "content": result}]}]
                    ),
                    "splunk_ao.span.name": "Native order workflow",
                    "splunk_ao.metadata": json.dumps({"smoke_case": marker, "precedence": "SDK JSON"}),
                    "galileo.metadata": json.dumps({"legacy_only": "kept", "precedence": "legacy JSON"}),
                    "metadata": json.dumps({"generic_only": "kept", "precedence": "generic JSON"}),
                    "precedence": "raw attribute",
                    "ordinary_attribute": "kept",
                    "splunk_ao.tags": ("span-name-smoke", "otel"),
                }
            )
            trace_id = f"{span.get_span_context().trace_id:032x}"
            with tracer.start_as_current_span("execute_tool unnamed_order_tool") as tool_span:
                tool_span.set_attributes(
                    {
                        "gen_ai.operation.name": "execute_tool",
                        "gen_ai.tool.name": "unnamed_order_tool",
                        "gen_ai.tool.call.arguments": json.dumps({"order_id": order_id}),
                        "gen_ai.tool.call.result": json.dumps({"status": "ready"}),
                        "splunk_ao.metadata": json.dumps({"smoke_case": marker, "kind": "unnamed"}),
                    }
                )
        if origin is not None:
            # Export the unmarked downstream spans before the origin closes its carrier.
            provider.force_flush()
            origin.conclude(output=result)
            origin.conclude()
            origin.flush()
        provider.force_flush()
        accepted = processor.export_health.healthy
        if origin is not None and origin.export_health.healthy is not True:
            accepted = False
        return {"trace_id": trace_id, "accepted": accepted}
    finally:
        provider.shutdown()
        if origin is not None:
            origin.terminate()


def gateway_example(marker: str, project: str, stream: str, _declare_trace: bool) -> dict[str, object]:
    provider = TracerProvider()
    logger = SplunkAOLogger(project=project, agent_stream=stream)
    Configuration.enable_console_logging("WARNING")
    try:
        processor = add_splunk_ao_span_processor(provider, project=project, agentstream=stream)
        tracer = provider.get_tracer("synthetic-http-gateway")
        with tracer.start_as_current_span("GET /orders", kind=trace.SpanKind.SERVER) as gateway:
            gateway.set_attributes({"http.request.method": "GET", "http.route": "/orders"})
            headers: dict[str, str] = {}
            inject(headers)
            token = context.attach(extract(headers))
            try:
                upstream = trace.get_current_span().get_span_context()
                envelope = logger.start_trace(name="Ignored gateway declaration")
                assert envelope is not None
                logger.add_llm_span(
                    input="Look up TEST-500.",
                    output="TEST-500 is ready.",
                    name="Gateway order lookup",
                    model="synthetic-order-model",
                    metadata={"smoke_case": marker},
                )
                logger.conclude()
                assert trace.get_current_span().get_span_context() == upstream
                logger.flush()
            finally:
                context.detach(token)
            trace_id = f"{gateway.get_span_context().trace_id:032x}"
        provider.force_flush()
        return {"trace_id": trace_id, "accepted": processor.export_health.healthy and logger.export_health.healthy}
    finally:
        logger.terminate()
        provider.shutdown()


def automatic_example(marker: str, project: str, stream: str, _declare_trace: bool) -> dict[str, object]:
    splunk_ao_context.init(project=project, agent_stream=stream)
    logger = splunk_ao_context.get_logger_instance()

    trace_id = ""

    @log(span_type="workflow", name="Automatic order workflow")
    def lookup(query: str) -> str:
        nonlocal trace_id
        active = trace.get_current_span().get_span_context()
        declare(logger, "Automatic order trace", marker)
        assert trace.get_current_span().get_span_context() == active
        logger.add_llm_span(input=query, output="TEST-600 is ready.", model="synthetic-order-model")
        trace_id = f"{active.trace_id:032x}"
        return "TEST-600 is ready."

    try:
        lookup("Look up TEST-600.")
        logger.flush()
        return {"trace_id": trace_id, "accepted": logger.export_health.healthy}
    finally:
        logger.terminate()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("all", *CASES))
    parser.add_argument("--marker", default=uuid4().hex[:8])
    parser.add_argument("--prompt-key", action="store_true")
    parser.add_argument("--declare-trace", action="store_true")
    args = parser.parse_args()

    if args.prompt_key:
        os.environ["SPLUNK_AO_API_KEY"] = getpass("Splunk AO API key: ")
    if args.case == "all":
        flags = ["--declare-trace"] if args.declare_trace else []
        commands = [
            [sys.executable, str(Path(__file__).resolve()), case, "--marker", f"{args.marker}-{case}", *flags]
            for case in CASES
        ]
        with ThreadPoolExecutor(max_workers=len(commands)) as pool:
            return int(any(list(pool.map(subprocess.call, commands))))

    project = os.environ["SPLUNK_AO_PROJECT"]
    stream = os.environ["SPLUNK_AO_AGENT_STREAM"]
    example = {
        "logger": logger_example,
        "langchain": langchain_example,
        "otel": otel_example,
        "gateway": gateway_example,
        "automatic": automatic_example,
    }[args.case]
    result = example(args.marker, project, stream, args.declare_trace)
    report = {"case": args.case, "marker": args.marker, "sdk_source": splunk_ao.__file__, **result}
    print(json.dumps(report), flush=True)
    return 0 if result["accepted"] is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
