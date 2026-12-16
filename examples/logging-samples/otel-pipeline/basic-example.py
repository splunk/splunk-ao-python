"""Record a simulated LLM response in AO through an OTLP receiver."""

import os

from splunk_ao import SplunkAOLogger


def main() -> None:
    os.environ["SPLUNK_AO_USE_OTEL_PIPELINE"] = "true"
    logger = SplunkAOLogger()
    try:
        logger.start_session(name="OTLP gateway example")
        logger.start_trace(name="Basic logging through OpenTelemetry")
        logger.add_llm_span(
            input="Name the capital of France.",
            output="Paris.",
            model="example-model",
            num_input_tokens=7,
            num_output_tokens=2,
            duration_ns=1000,
        )
        logger.conclude()
    finally:
        logger.terminate()


if __name__ == "__main__":
    main()
