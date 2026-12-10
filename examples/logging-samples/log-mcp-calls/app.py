"""
A sample application that shows how to log MCP server calls as tool spans.

This code is described in the Log MCP Server Tool Calls how-to guide in the Splunk AO documentation:
https://agent-observability-docs.splunk.com/how-to-guides/basics/log-mcp-server-calls/log-mcp-server-calls
"""

import asyncio
import json
import os
from datetime import datetime

from anthropic import Anthropic, omit
from anthropic.types import Message, MessageParam
from dotenv import load_dotenv
from mcp_client import MCPClient

from splunk_ao import splunk_ao_context

load_dotenv()  # load environment variables from .env

anthropic = Anthropic()
message_history: list[MessageParam] = []
mcp_client = MCPClient()


def call_llm(messages: list[MessageParam], use_tools: bool = True) -> Message:
    """
    Call the LLM with the provided query and return
    the response text
    """
    splunk_ao_logger = splunk_ao_context.get_logger_instance()

    # Capture the current time in nanoseconds for logging
    start_time_ns = datetime.now().timestamp() * 1_000_000_000

    # Call the LLM
    response = anthropic.messages.create(
        model=os.environ["ANTHROPIC_MODEL"],
        max_tokens=1000,
        messages=messages,
        tools=mcp_client.tools if use_tools else omit,
    )

    # Log the LLM call
    for content in [c for c in response.content if c.type == "text"]:
        splunk_ao_logger.add_llm_span(
            input=messages,
            output=content.text,
            model=os.environ["ANTHROPIC_MODEL"],
            num_input_tokens=response.usage.input_tokens,
            num_output_tokens=response.usage.output_tokens,
            total_tokens=response.usage.input_tokens + response.usage.output_tokens,
            duration_ns=int((datetime.now().timestamp() * 1_000_000_000) - start_time_ns),
        )

    return response


async def process_query(query: str) -> str:
    """Process a query using Claude"""
    # Capture the current time in nanoseconds for logging
    start_time_ns = datetime.now().timestamp() * 1_000_000_000

    # Start a Splunk AO Logger trace
    splunk_ao_logger = splunk_ao_context.get_logger_instance()
    splunk_ao_logger.start_trace(name="MCP Chatbot Query")
    splunk_ao_logger.add_workflow_span(input=query, name="Process MCP chatbot query")

    try:
        message_history.append({"role": "user", "content": query})

        # Call the LLM
        response = call_llm(message_history)

        # Process the response
        final_text = []

        for content in response.content:
            if content.type == "text":
                # Save the text response to the message history
                message_history.append({"role": "assistant", "content": content.text})
                final_text.append(content.text)
            elif content.type == "tool_use":
                # Get the tool start time
                tool_start_time_ns = datetime.now().timestamp() * 1_000_000_000

                # Execute tool call
                result = await mcp_client.call_tool(content.name, content.input)

                # Log the tool call
                splunk_ao_logger.add_tool_span(
                    input=json.dumps(content.input),
                    output=result.content[0].text,
                    name=content.name,
                    tool_call_id=content.id,
                    duration_ns=int((datetime.now().timestamp() * 1_000_000_000) - tool_start_time_ns),
                )

                final_text.append(f"[Calling tool {content.name}" + f"with args {content.input}]")

                # Create a copy of the messages
                # And add the tool response
                messages = message_history.copy()
                if hasattr(content, "text") and content.text:
                    messages.append({"role": "assistant", "content": content.text})
                messages.append({"role": "user", "content": result.content})

                # Call the LLM without tools for the final response
                response = call_llm(messages, use_tools=False)

                # Add the response to the original message history
                message_history.append({"role": "assistant", "content": response.content[0].text})

                final_text.append(response.content[0].text)

        result_text = "\n".join(final_text)
    except (Exception, asyncio.CancelledError) as exc:
        splunk_ao_logger.conclude(output=str(exc), status_code=500)
        raise
    else:
        splunk_ao_logger.conclude(
            output=result_text, duration_ns=int((datetime.now().timestamp() * 1_000_000_000) - start_time_ns)
        )
        return result_text
    finally:
        splunk_ao_logger.conclude()
        splunk_ao_logger.flush()


async def main() -> None:
    """Main function to run the chat loop"""
    # Connect to the MCP server
    await mcp_client.connect_to_server()

    # Start a Splunk AO Logger session
    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    splunk_ao_context.start_session(f"MCP Chatbot Session - {current_time}")

    while True:
        query = (await asyncio.to_thread(input, "\nQuery: ")).strip()
        if query.lower() == "quit":
            break

        print(await process_query(query))


if __name__ == "__main__":
    asyncio.run(main())
