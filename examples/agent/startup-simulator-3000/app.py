#!/usr/bin/env python3

import asyncio
import json
import os

from agent import SimpleAgent
from agent_framework.llm.models import LLMConfig
from agent_framework.llm.openai_provider import OpenAIProvider
from agent_framework.utils.logging import get_splunk_ao_logger
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, render_template, request
from flask_cors import CORS

# Load environment variables
load_dotenv()

app = Flask(__name__)
CORS(app)


@app.route("/")
def index() -> str:
    """Serve the main page"""
    return render_template("index.html")


@app.route("/api/generate", methods=["POST"])
def generate_startup() -> Response | tuple[Response, int]:
    """API endpoint to generate startup pitch with individual Splunk AO trace"""
    try:
        data = request.json
        industry = data.get("industry", "").strip()
        audience = data.get("audience", "").strip()
        random_word = data.get("randomWord", "").strip()
        mode = data.get("mode", "silly").strip()  # Default to silly mode

        # Log API request as JSON
        api_request = {
            "endpoint": "/api/generate",
            "method": "POST",
            "inputs": {"industry": industry, "audience": audience, "random_word": random_word, "mode": mode},
        }
        print(f"API Request: {json.dumps(api_request, indent=2)}")

        if not industry or not audience or not random_word:
            return jsonify({"error": "All fields are required"}), 400

        # Get the centralized Splunk AO logger instance
        logger = get_splunk_ao_logger()

        # Open a workflow for the API request
        owns_trace = logger is not None and logger.current_parent() is None
        if logger:
            if owns_trace:
                logger.start_trace(name=f"Generate startup pitch - {mode} mode")
            logger.add_workflow_span(input=json.dumps(api_request), name=f"Generate startup pitch - {mode} mode")

        try:
            # Add LLM span for request processing if logger is available
            if logger:
                logger.add_llm_span(
                    input=f"API request received for {mode} mode startup generation",
                    output="Request validated and processing started",
                    model="flask_api",
                    num_input_tokens=len(str(api_request)),
                    num_output_tokens=0,
                    total_tokens=len(str(api_request)),
                    duration_ns=0,
                )

            # Run the agent asynchronously with proper event loop handling
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                agent_result = loop.run_until_complete(run_agent(industry, audience, random_word, mode))
            finally:
                loop.close()

            # Parse the structured JSON result from agent
            try:
                parsed_result = json.loads(agent_result)
                final_output = parsed_result.get("final_output", "No output generated")
            except json.JSONDecodeError:
                # Fallback if result is not JSON
                final_output = str(agent_result)

            # Log API response as JSON
            api_response = {
                "endpoint": "/api/generate",
                "status": "success",
                "result_length": len(final_output),
                "mode": mode,
                "agent_result_preview": (
                    str(agent_result)[:200] + "..." if len(str(agent_result)) > 200 else str(agent_result)
                ),
            }
            print(f"API Response: {json.dumps(api_response, indent=2)}")

            # Add LLM span for successful completion if logger is available
            if logger:
                logger.add_llm_span(
                    input="Agent execution completed successfully",
                    output=final_output,
                    model="flask_api",
                    num_input_tokens=len(str(api_request)),
                    num_output_tokens=len(final_output),
                    total_tokens=len(str(api_request)) + len(final_output),
                    duration_ns=0,
                )

                # Record the request result on its workflow
                logger.conclude(output=final_output)
                if owns_trace:
                    logger.conclude()
                logger.flush()

            return jsonify({"result": final_output})

        except Exception as e:
            # Add LLM span for error if logger is available
            if logger:
                logger.add_llm_span(
                    input="Agent execution failed",
                    output=str(e),
                    model="flask_api",
                    num_input_tokens=len(str(api_request)),
                    num_output_tokens=len(str(e)),
                    total_tokens=len(str(api_request)) + len(str(e)),
                    duration_ns=0,
                )

                # Record the error on the workflow
                logger.conclude(output=str(e), status_code=500)
                if owns_trace:
                    logger.conclude()
                logger.flush()

            raise e

    except Exception as e:
        print(f"Error generating startup: {e}")
        return jsonify({"error": "An internal error occurred. Please try again."}), 500


async def run_agent(industry: str, audience: str, random_word: str, mode: str = "silly") -> str:
    """Run the agent to generate startup pitch"""
    # Set up LLM provider (this could be updated to use the Splunk AO-wrapped OpenAI client if desired)
    llm_provider = OpenAIProvider(config=LLMConfig(model="gpt-4", temperature=0.7))

    # Create agent instance with mode
    agent = SimpleAgent(llm_provider=llm_provider, mode=mode)

    # Create different task descriptions based on mode
    if mode == "serious":
        task = (
            f"First, get recent business news context from NewsAPI to understand current market trends, then "
            f"generate a professional startup business plan for a {industry} company targeting {audience} "
            f"that incorporates the concept '{random_word}'. Use the news context to inform market analysis "
            f"and competitive landscape. Make this extremely professional and corporate."
        )
    else:  # silly mode
        task = (
            f"First, get some inspiration from recent HackerNews stories, then "
            f"generate a startup pitch for a {industry} company targeting {audience} "
            f"that includes the word '{random_word}'. Make the pitch creative and "
            f"incorporate relevant trends from the HackerNews stories."
        )

    # Run the agent with individual parameters (the agent workflow joins the request trace)
    return await agent.run(task, industry=industry, audience=audience, random_word=random_word)


if __name__ == "__main__":
    # Verify Splunk AO configuration
    project_id = os.environ.get("SPLUNK_AO_PROJECT")
    agent_stream = os.environ.get("SPLUNK_AO_AGENT_STREAM")
    api_key = os.environ.get("SPLUNK_AO_API_KEY")

    print("🔍 Splunk AO Configuration:")
    print(f"   Project: {project_id}")
    print(f"   Log Stream: {agent_stream}")
    print(f"   API Key: {'✅ Set' if api_key else '❌ Not Set'}")

    if not os.environ.get("OPENAI_API_KEY"):
        print("Error: OPENAI_API_KEY not set. Please set this environment variable.")
        exit(1)

    if not api_key:
        print("Warning: SPLUNK_AO_API_KEY not set. Splunk AO logging will be disabled.")

    app.run(port=2021)
