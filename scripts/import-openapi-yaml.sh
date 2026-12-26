#!/bin/bash

#
# Fetches the OpenAPI JSON from the provided HOST_URL and converts it to YAML.
#

# Ensure the user provides a HOST_URL
if [ -z "$1" ]; then
  echo "Usage: $0 <HOST_URL>"
  exit 1
fi

# Normalize the URL to ensure it doesn't end with a slash
HOST_URL="${1%/}"

HOME_DIR="$(pwd)"

# Fetch the OpenAPI JSON. Fail loudly (HTTP errors, unreachable host, non-JSON body) instead of
# leaving an empty openapi.yaml that later fails with a misleading "missing enum" error.
OPENAPI_JSON="$(mktemp)"
trap 'rm -f "$OPENAPI_JSON"' EXIT

if ! HTTP_INFO="$(curl -sSL --retry 3 --retry-delay 2 --max-time 60 \
  -o "$OPENAPI_JSON" -w '%{http_code} %{content_type}' "${HOST_URL}/openapi.json")"; then
  echo "Failed to fetch the OpenAPI spec from <HOST_URL>/openapi.json (host unreachable or timed out)"
  exit 1
fi

if [ "${HTTP_INFO%% *}" != "200" ]; then
  echo "Failed to fetch the OpenAPI spec: HTTP status/content-type '${HTTP_INFO}' (expected 200 application/json)"
  exit 1
fi

# Convert the OpenAPI JSON to YAML
if ! poetry run python -c 'import sys, json, yaml; yaml.safe_dump(json.load(sys.stdin), sys.stdout, default_flow_style=False, sort_keys=False)' \
  < "$OPENAPI_JSON" > "$HOME_DIR/openapi.yaml"; then
  echo "OpenAPI spec response was not valid JSON (HTTP/content-type '${HTTP_INFO}'): check that <HOST_URL>/openapi.json is reachable and unauthenticated"
  exit 1
fi

# **Patch the OpenAPI YAML to fix some schema issues**
# OpenAPI doesn't respect aliases in the router code specifically for Pydantic-based models.
#   So if two models have the same name but one is aliased as something else on import, the OpenAPI spec
#   will create two schemas with the same title, which will make client generation fail. It also doesn't handle
#   default values for query parameters in some cases.
#
#
#   The following patches fix these issues:
#   - api__schemas__project_v2__GetProjectsPaginatedResponse.title = "GetProjectsPaginatedResponseV2"
#   - galileo_core__schemas__shared__message__Message.title = "MessagesListItem"
#   - galileo_core__schemas__shared__message_role__MessageRole.title = "MessagesListItemRole"
#   - ListDatasetParams.properties.sort.default = "None"
#   - ListPromptTemplateParams.properties.sort.default = "None"
#   - ProjectCollectionParams.properties.sort.default = "None"
#   - ListAnnotationQueueParams.properties.sort.default = "None"
#   - ScorerName.enum |= unique (the server spec lists some values twice)
#   - /llm_integrations/projects/{project_id}/runs/{run_id}.get.responses[200].schema.title = "GetRunIntegrationsResponse" (Windows filename length fix)
#   - Document.properties.page_content -> Document.properties.content (Fix field name mismatch with API)
#   - Rename long schema titles to shorter ones (Windows filename length fix - prevents "Filename too long" errors):
#     - AndNode_Annotated_Union_LogRecordsIDFilter__LogRecordsDateFilter__LogRecordsNumberFilter__LogRecordsBooleanFilter__LogRecordsCollectionFilter__LogRecordsTextFilter__LogRecordsFullyAnnotatedFilter___FieldInfo_annotation_NoneType__required_True__discriminator__type____.title = "AndNodeLogRecordsFilter"
#     - FilterExpression_Annotated_Union_LogRecordsIDFilter__LogRecordsDateFilter__LogRecordsNumberFilter__LogRecordsBooleanFilter__LogRecordsCollectionFilter__LogRecordsTextFilter__LogRecordsFullyAnnotatedFilter___FieldInfo_annotation_NoneType__required_True__discriminator__type____.title = "FilterExpressionLogRecordsFilter"
#     - FilterLeaf_Annotated_Union_LogRecordsIDFilter__LogRecordsDateFilter__LogRecordsNumberFilter__LogRecordsBooleanFilter__LogRecordsCollectionFilter__LogRecordsTextFilter__LogRecordsFullyAnnotatedFilter___FieldInfo_annotation_NoneType__required_True__discriminator__type____.title = "FilterLeafLogRecordsFilter"
#     - NotNode_Annotated_Union_LogRecordsIDFilter__LogRecordsDateFilter__LogRecordsNumberFilter__LogRecordsBooleanFilter__LogRecordsCollectionFilter__LogRecordsTextFilter__LogRecordsFullyAnnotatedFilter___FieldInfo_annotation_NoneType__required_True__discriminator__type____.title = "NotNodeLogRecordsFilter"
#     - OrNode_Annotated_Union_LogRecordsIDFilter__LogRecordsDateFilter__LogRecordsNumberFilter__LogRecordsBooleanFilter__LogRecordsCollectionFilter__LogRecordsTextFilter__LogRecordsFullyAnnotatedFilter___FieldInfo_annotation_NoneType__required_True__discriminator__type____.title = "OrNodeLogRecordsFilter"
#   - StepType.enum += ["control"] |= unique: server omits this value from the spec but returns it for some log-stream columns (sc-62628); unique deduplicates if the server spec is later fixed
#   - IntegrationProvider.enum and LLMIntegration.enum += ["vegas_gateway"] |= unique, TaskType.enum += [7, 9, 12] |= unique: older servers still return these values, so dropping them breaks reads there
#   - multipart/form-data binary fields: contentMediaType = "application/octet-stream" -> format = "binary"
#   - Simulation session state operations get short operationIds, such as "put_simulation_session_document" (Windows filename length fix)
#   - UserAnnotationQueueCollaborator.required -= ["assignable", "round_robin_eligible"]: older servers do not return them, so requiring them breaks annotation queue user reads there
#
# If you run into related issues with the auto-generate-api-client.sh script, add the openapi.yaml patches here.

# The enum patches below would silently create stub schemas if the server renamed one, so check they all exist.
poetry run python -m yq -e '
  [.components.schemas | (.ScorerName, .StepType, .IntegrationProvider, .LLMIntegration, .TaskType) | .enum | type == "array"] | all
' "$HOME_DIR/openapi.yaml" > /dev/null

if [ $? -ne 0 ]; then
  echo "OpenAPI spec is missing the ScorerName, StepType, IntegrationProvider, LLMIntegration or TaskType enum: update the enum patches below"
  exit 1
fi

# Apply all patches using yq in a single command
poetry run python -m yq --in-place -Y '.components.schemas.api__schemas__project_v2__GetProjectsPaginatedResponse.title = "GetProjectsPaginatedResponseV2" | .components.schemas.galileo_core__schemas__shared__message__Message.title = "MessagesListItem" | .components.schemas.galileo_core__schemas__shared__message_role__MessageRole.title = "MessagesListItemRole" | .components.schemas.ListDatasetParams.properties.sort.default = "None" | .components.schemas.ListPromptTemplateParams.properties.sort.default = "None" | .components.schemas.ProjectCollectionParams.properties.sort.default = "None" | .components.schemas.ListAnnotationQueueParams.properties.sort.default = "None" | .components.schemas.ScorerName.enum |= unique | .paths["/llm_integrations/projects/{project_id}/runs/{run_id}"].get.responses["200"].content["application/json"].schema.title = "GetRunIntegrationsResponse" | .components.schemas.Document.properties.content = .components.schemas.Document.properties.page_content | del(.components.schemas.Document.properties.page_content) | .components.schemas.Document.properties.content.title = "Content" | .components.schemas.Document.required = ["content"] | .components.schemas["AndNode_Annotated_Union_LogRecordsIDFilter__LogRecordsDateFilter__LogRecordsNumberFilter__LogRecordsBooleanFilter__LogRecordsCollectionFilter__LogRecordsTextFilter__LogRecordsFullyAnnotatedFilter___FieldInfo_annotation_NoneType__required_True__discriminator__type____"].title = "AndNodeLogRecordsFilter" | .components.schemas["FilterExpression_Annotated_Union_LogRecordsIDFilter__LogRecordsDateFilter__LogRecordsNumberFilter__LogRecordsBooleanFilter__LogRecordsCollectionFilter__LogRecordsTextFilter__LogRecordsFullyAnnotatedFilter___FieldInfo_annotation_NoneType__required_True__discriminator__type____"].title = "FilterExpressionLogRecordsFilter" | .components.schemas["FilterLeaf_Annotated_Union_LogRecordsIDFilter__LogRecordsDateFilter__LogRecordsNumberFilter__LogRecordsBooleanFilter__LogRecordsCollectionFilter__LogRecordsTextFilter__LogRecordsFullyAnnotatedFilter___FieldInfo_annotation_NoneType__required_True__discriminator__type____"].title = "FilterLeafLogRecordsFilter" | .components.schemas["NotNode_Annotated_Union_LogRecordsIDFilter__LogRecordsDateFilter__LogRecordsNumberFilter__LogRecordsBooleanFilter__LogRecordsCollectionFilter__LogRecordsTextFilter__LogRecordsFullyAnnotatedFilter___FieldInfo_annotation_NoneType__required_True__discriminator__type____"].title = "NotNodeLogRecordsFilter" | .components.schemas["OrNode_Annotated_Union_LogRecordsIDFilter__LogRecordsDateFilter__LogRecordsNumberFilter__LogRecordsBooleanFilter__LogRecordsCollectionFilter__LogRecordsTextFilter__LogRecordsFullyAnnotatedFilter___FieldInfo_annotation_NoneType__required_True__discriminator__type____"].title = "OrNodeLogRecordsFilter" | .components.schemas.StepType.enum += ["control"] | .components.schemas.StepType.enum |= unique | .components.schemas.IntegrationProvider.enum += ["vegas_gateway"] | .components.schemas.IntegrationProvider.enum |= unique | .components.schemas.LLMIntegration.enum += ["vegas_gateway"] | .components.schemas.LLMIntegration.enum |= unique | .components.schemas.TaskType.enum += [7, 9, 12] | .components.schemas.TaskType.enum |= unique | .components.schemas["Body_create_code_scorer_version_scorers__scorer_id__version_code_post"].properties.file.format = "binary" | del(.components.schemas["Body_create_code_scorer_version_scorers__scorer_id__version_code_post"].properties.file.contentMediaType) | .components.schemas["Body_create_dataset_datasets_post"].properties.file.anyOf[0].format = "binary" | del(.components.schemas["Body_create_dataset_datasets_post"].properties.file.anyOf[0].contentMediaType) | .components.schemas["Body_manual_llm_validate_multipart_scorers_llm_validate_multipart_post"].properties.query_files.items.format = "binary" | del(.components.schemas["Body_manual_llm_validate_multipart_scorers_llm_validate_multipart_post"].properties.query_files.items.contentMediaType) | .components.schemas["Body_manual_llm_validate_multipart_scorers_llm_validate_multipart_post"].properties.response_files.items.format = "binary" | del(.components.schemas["Body_manual_llm_validate_multipart_scorers_llm_validate_multipart_post"].properties.response_files.items.contentMediaType) | .components.schemas["Body_validate_code_scorer_dataset_scorers_code_validate_dataset_post"].properties.file.format = "binary" | del(.components.schemas["Body_validate_code_scorer_dataset_scorers_code_validate_dataset_post"].properties.file.contentMediaType) | .components.schemas["Body_validate_code_scorer_log_record_scorers_code_validate_log_record_post"].properties.file.format = "binary" | del(.components.schemas["Body_validate_code_scorer_log_record_scorers_code_validate_log_record_post"].properties.file.contentMediaType) | .components.schemas["Body_validate_code_scorer_scorers_code_validate_post"].properties.file.format = "binary" | del(.components.schemas["Body_validate_code_scorer_scorers_code_validate_post"].properties.file.contentMediaType)'  "$HOME_DIR/openapi.yaml"

if [ $? -ne 0 ]; then
  echo "Failed to patch OpenAPI YAML"
  exit 1
fi

# The generator names each endpoint module, and the models of inline request bodies, after the operationId. The full
# operationIds of the session state routes make paths over 260 characters in a default Windows install, so shorten
# them. A missing path would get a stub operation, so check that each operation exists first.
STATE_OPERATIONS='
  "/projects/{project_id}/simulation-scenarios/{scenario_id}/runs/{run_id}/sessions/{session_id}/state/collections/{collection}/documents" as $documents
  | "\($documents)/{key}" as $document
  | [
      [$documents, "get", "list_simulation_session_documents"],
      [$documents, "post", "create_simulation_session_document"],
      [$document, "get", "get_simulation_session_document"],
      [$document, "put", "put_simulation_session_document"],
      [$document, "patch", "patch_simulation_session_document"],
      [$document, "delete", "delete_simulation_session_document"]
    ]'

if ! poetry run python -m yq -e "$STATE_OPERATIONS"' as $operations | . as $spec
  | [$operations[] | $spec.paths[.[0]][.[1]] | type == "object"] | all' "$HOME_DIR/openapi.yaml" > /dev/null; then
  echo "OpenAPI spec is missing a simulation session state operation: update the operationId patch"
  exit 1
fi

if ! poetry run python -m yq --in-place -Y "$STATE_OPERATIONS"' as $operations
  | reduce $operations[] as $operation (.; .paths[$operation[0]][$operation[1]].operationId = $operation[2])' \
  "$HOME_DIR/openapi.yaml"; then
  echo "Failed to shorten the simulation session state operationIds"
  exit 1
fi

# Older servers do not return these annotation queue user fields, so keep them optional. A renamed schema or field
# would make the patch below do nothing, so check that they exist first.
if ! poetry run python -m yq -e '
  .components.schemas.UserAnnotationQueueCollaborator.properties | has("assignable") and has("round_robin_eligible")
' "$HOME_DIR/openapi.yaml" > /dev/null; then
  echo "OpenAPI spec is missing UserAnnotationQueueCollaborator.assignable or round_robin_eligible: update the patch"
  exit 1
fi

if ! poetry run python -m yq --in-place -Y '
  .components.schemas.UserAnnotationQueueCollaborator.required
    |= map(select(. != "assignable" and . != "round_robin_eligible"))
' "$HOME_DIR/openapi.yaml"; then
  echo "Failed to make the UserAnnotationQueueCollaborator fields optional"
  exit 1
fi

# FastAPI can emit separate input and output schemas with the same title.
# The Python generator uses that title for the class name and skips duplicates.
# Keep the existing response class names and distinguish the request models.
if ! poetry run python -m yq --in-place -Y \
  -f "$(dirname "${BASH_SOURCE[0]}")/disambiguate-openapi-model-titles.jq" "$HOME_DIR/openapi.yaml"; then
  echo "Failed to disambiguate OpenAPI input and output model titles"
  exit 1
fi

poetry run python -m yq -e '
  [
    .components.schemas.Body_create_code_scorer_version_scorers__scorer_id__version_code_post.properties.file.format == "binary",
    (.components.schemas.Body_create_code_scorer_version_scorers__scorer_id__version_code_post.properties.file | has("contentMediaType") | not),
    .components.schemas.Body_create_dataset_datasets_post.properties.file.anyOf[0].format == "binary",
    (.components.schemas.Body_create_dataset_datasets_post.properties.file.anyOf[0] | has("contentMediaType") | not),
    .components.schemas.Body_manual_llm_validate_multipart_scorers_llm_validate_multipart_post.properties.query_files.items.format == "binary",
    (.components.schemas.Body_manual_llm_validate_multipart_scorers_llm_validate_multipart_post.properties.query_files.items | has("contentMediaType") | not),
    .components.schemas.Body_manual_llm_validate_multipart_scorers_llm_validate_multipart_post.properties.response_files.items.format == "binary",
    (.components.schemas.Body_manual_llm_validate_multipart_scorers_llm_validate_multipart_post.properties.response_files.items | has("contentMediaType") | not),
    .components.schemas.Body_validate_code_scorer_dataset_scorers_code_validate_dataset_post.properties.file.format == "binary",
    (.components.schemas.Body_validate_code_scorer_dataset_scorers_code_validate_dataset_post.properties.file | has("contentMediaType") | not),
    .components.schemas.Body_validate_code_scorer_log_record_scorers_code_validate_log_record_post.properties.file.format == "binary",
    (.components.schemas.Body_validate_code_scorer_log_record_scorers_code_validate_log_record_post.properties.file | has("contentMediaType") | not),
    .components.schemas.Body_validate_code_scorer_scorers_code_validate_post.properties.file.format == "binary",
    (.components.schemas.Body_validate_code_scorer_scorers_code_validate_post.properties.file | has("contentMediaType") | not)
  ] | all
' "$HOME_DIR/openapi.yaml" > /dev/null

if [ $? -ne 0 ]; then
  echo "Failed to patch multipart binary fields in OpenAPI YAML"
  exit 1
fi

echo "OpenAPI YAML saved to $HOME_DIR/openapi.yaml"
