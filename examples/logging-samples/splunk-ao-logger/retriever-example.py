# Load environment variables from .env file
from dotenv import load_dotenv

from splunk_ao import splunk_ao_context  # The Splunk AO context manager
from splunk_ao.config import SplunkAOConfig  # For displaying the log stream URL

load_dotenv()

prompt_input_data = [
    "Explain Newton's First Law like you're a dramatic movie trailer narrator.",
    "Write a silly limerick about Newton's First Law starring a very stubborn banana.",
    "Explain Newton's First Law to a 5-year-old using toys, snacks, or animals.",
]

prompt_output_data = [
    "In a world where objects refuse to budge, Newton's First Law declares that things stay still—or keep moving—unless a force steps in to change their fate.",
    "There once was a banana so grand,\nWho lay very still on the land.\nIt stayed put all day,\nTill a force came its way,\nNow Newton would say, 'Just as planned!'",
    "Things like to keep doing what they're already doing. A toy will stay still or keep rolling until something, like your hand, makes it change.",
]

logger = splunk_ao_context.get_logger_instance()

for i in range(len(prompt_input_data)):
    prompt_output = prompt_output_data[0]

    # Start a session
    session_id = logger.start_session(name="Test session with retriever span")

    # Start a new trace
    logger.start_trace(name="Retrieval and response")
    logger.add_workflow_span(input="Who's a good bot?", name="Answer with retrieval")

    # Add a retriever span for document retrieval
    logger.add_retriever_span(
        input="Who's a good bot?",
        output=["Research shows that I am a good bot."],
        name="Document Retrieval",
        duration_ns=1000000,
    )

    # Add an LLM span for generating a response
    logger.add_llm_span(
        input="Who's a good bot?",
        output="I am!",
        model="gpt-5-mini",
        name="Response Generation",
        num_input_tokens=25,
        num_output_tokens=3,
        total_tokens=28,
        duration_ns=1000000,
    )

    # Set the workflow result and close the trace.
    logger.conclude(output="I am!")
    logger.conclude()

    # Add another trace and span
    logger.start_trace(name="Response only")

    logger.add_llm_span(input=prompt_input_data[i], output=prompt_output_data[i], model="gpt-5-mini")

    logger.conclude()


# Show link to Splunk AO log stream
config = SplunkAOConfig.get()
project_url = f"{config.console_url}project/{logger.project_id}"
log_stream_url = f"{project_url}/log-streams/{logger.agent_stream_id}"

print("🚀 Splunk AO Log Stream:")
print(log_stream_url)
