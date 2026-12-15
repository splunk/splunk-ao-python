# Send a simulated LLM span through OpenTelemetry

This example adapts the [basic logger example](../splunk-ao-logger/basic-example.py).
It creates a session using the AO API and sends the completed model span to an OTLP receiver.

Install `splunk-ao` and configure your [standalone or O11y API credentials](../../../README.md#setup).
Set these variables for your Collector or gateway.

```sh
export SPLUNK_AO_USE_OTEL_PIPELINE=true
export SPLUNK_AO_PROJECT=your-project
export SPLUNK_AO_AGENT_STREAM=your-stream
export OTEL_SERVICE_NAME=ao-gateway-example
export OTEL_EXPORTER_OTLP_TRACES_PROTOCOL=http/protobuf
export OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=https://gateway.example.com/v1/traces
python examples/logging-samples/otel-pipeline/basic-example.py
```

If the receiver requires authentication, set `OTEL_EXPORTER_OTLP_TRACES_HEADERS` with its credentials.
Configure the receiver to forward to AO using the intended project and agent stream.
