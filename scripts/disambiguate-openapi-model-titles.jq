.components.schemas |= (
  . as $schemas
  | with_entries(
      if (.key | endswith("-Input")) and (.value.title | type == "string") then
        $schemas[.key | sub("-Input$"; "-Output")] as $output
        | if .value.title == $output.title then .value.title += "Input" else . end
      else . end
    )
  # galileo-core has two Message models, so FastAPI names the input schema of the logging Message by its module path.
  # Its output schema is still "Message-Output", with the same title.
  | if (.galileo_core__schemas__logging__llm__Message.title | type == "string")
      and .galileo_core__schemas__logging__llm__Message.title == .["Message-Output"].title then
      .galileo_core__schemas__logging__llm__Message.title += "Input"
    else . end
)
