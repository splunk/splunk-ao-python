# Span names, metadata, and trace declarations

Run from the SDK checkout with its dependencies installed in an active virtual
environment. The LangChain case needs the `langchain` extra. All cases send
synthetic telemetry and make no calls to a model provider.

Set `SPLUNK_AO_CONSOLE_URL`, `SPLUNK_AO_PROJECT` and `SPLUNK_AO_AGENT_STREAM`
for your destination. Set `SPLUNK_AO_API_URL` if ingest uses a separate API
origin. Set the key through `SPLUNK_AO_API_KEY` or use `--prompt-key`:

```bash
PYTHONPATH=src python examples/logging-samples/span-names/smoke.py all --prompt-key
```

Each case runs in a separate process. Use `logger`, `langchain` or `otel` in
place of `all` to run one case. Search the Agent Stream for the printed run marker.

| Case | What to check |
| --- | --- |
| `logger` | The LLM span shows its supplied display name and its original `chat synthetic-order-model` name. Params show flattened `smoke_case`, `attempt` and `cache_hit` metadata, plus the span tags and usage metrics. |
| `langchain` | The workflow takes the root display name. Its two child steps are the named `Normalize order ID` runnable and the `lookup_order` tool. |
| `otel` | The workflow's display and original OTel names differ. Metadata preserves `ordinary_attribute`, `legacy_only` and `generic_only`. The SDK JSON value wins for `precedence`. The workflow contains a tool call with no display-name override. The child tool shows its original name and its own arguments and result. |

To check the original name, select the named operation span and open **Params**.
**OTel Name** appears when the backend preserved a different original name for
that span. The trace row shows its trace name.

For a backend with immutable trace declarations, add `--declare-trace`:

```bash
PYTHONPATH=src python examples/logging-samples/span-names/smoke.py all --declare-trace --prompt-key
```

The trace name starts with `Trace declaration` and differs from its operation
names. The trace has `scope=trace` and `trace-tag`, while the operations keep
their own metadata and tags. Try filtering traces by the declared name,
`user_metadata/scope = trace`, or `trace-tag`. The OTel case flushes its
downstream workflow and tool before the origin exports the declaration. Reopen the
trace or downstream span after both exports finish to see the shared trace
context.

`start_trace()` supplies the trace name, metadata, tags, and dataset context
without supplying actual input or output. Check the trace's `dataset_input`,
`dataset_output`, and `dataset_metadata` for the reference question, expected
answer, and sample source. The Logger case derives its actual I/O from the
`Order workflow` span, which supplies an explicit redacted output when it
concludes. The trace API displays `Order status available.` as the redacted
output. Its dataset output remains `Order is ready.`.
