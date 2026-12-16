import json
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
import pytest
from respx import MockRouter

from splunk_ao.exceptions import ConflictError
from splunk_ao.resources.models import RunScorerSettingsResponse, RuntimeScorerConfig
from splunk_ao.runs import update_scorer_settings

FIXED_PROJECT_ID = str(uuid4())
FIXED_RUN_ID = str(uuid4())
SCORER_ID = str(uuid4())
SETTINGS_URL = f"http://fake.test:8088/projects/{FIXED_PROJECT_ID}/runs/{FIXED_RUN_ID}/scorer-settings"


def _settings_body() -> dict:
    return {"run_id": FIXED_RUN_ID, "scorers": [{"id": SCORER_ID}]}


class TestUpdateScorerSettings:
    def test_successful_call(self, respx_mock: MockRouter) -> None:
        # Given: an API that saves the scorer settings
        route = respx_mock.patch(SETTINGS_URL).mock(return_value=httpx.Response(200, json=_settings_body()))

        # When: the scorer settings are updated
        response = update_scorer_settings(
            project_id=FIXED_PROJECT_ID, run_id=FIXED_RUN_ID, scorers=[RuntimeScorerConfig(id=SCORER_ID)]
        )

        # Then: the request names the run and the scorers, and the parsed settings come back
        sent = json.loads(route.calls.last.request.content)
        assert sent["run_id"] == FIXED_RUN_ID
        assert [scorer["id"] for scorer in sent["scorers"]] == [SCORER_ID]
        assert isinstance(response, RunScorerSettingsResponse)
        assert response.run_id == FIXED_RUN_ID

    def test_api_failure_raises_value_error(self, respx_mock: MockRouter) -> None:
        # Given: a response that parses to no settings
        respx_mock.patch(SETTINGS_URL).mock(return_value=httpx.Response(200, json=_settings_body()))
        endpoint = "splunk_ao.runs.upsert_scorers_config_projects_project_id_runs_run_id_scorer_settings_patch"

        # When / Then: the update fails
        with patch(f"{endpoint}._build_response", return_value=Mock(parsed=None)):
            with pytest.raises(ValueError, match="Failed to update scorer settings"):
                update_scorer_settings(project_id=FIXED_PROJECT_ID, run_id=FIXED_RUN_ID, scorers=[])

    def test_http_validation_error_raises_exception(self, respx_mock: MockRouter) -> None:
        # Given: an API that rejects the request with HTTP 422
        detail = [{"loc": ["body", "project_id"], "msg": "value is not a valid uuid", "type": "type_error.uuid"}]
        respx_mock.patch(SETTINGS_URL).mock(return_value=httpx.Response(422, json={"detail": detail}))

        # When / Then: the update raises ValueError with the validation errors
        with pytest.raises(ValueError, match="value is not a valid uuid"):
            update_scorer_settings(project_id=FIXED_PROJECT_ID, run_id=FIXED_RUN_ID, scorers=[])

    def test_request_keeps_signals_setting(self, respx_mock: MockRouter) -> None:
        # Given: an API that saves the scorer settings
        route = respx_mock.patch(SETTINGS_URL).mock(return_value=httpx.Response(200, json=_settings_body()))

        # When: the scorer settings are updated
        update_scorer_settings(project_id=FIXED_PROJECT_ID, run_id=FIXED_RUN_ID, scorers=[])

        # Then: the request omits the Signals flag, so the API keeps the current Signals setting
        assert "signals_novelty_enabled" not in json.loads(route.calls.last.request.content)

    @pytest.mark.parametrize(
        "response",
        [
            pytest.param(
                httpx.Response(409, json={"detail": "Finish saving the executable version."}), id="json-with-detail"
            ),
            pytest.param(httpx.Response(409, json={"message": "Stale settings revision."}), id="json-without-detail"),
            pytest.param(httpx.Response(409, text="<html>Conflict</html>"), id="not-json"),
        ],
    )
    def test_conflict_raises_conflict_error(self, respx_mock: MockRouter, response: httpx.Response) -> None:
        # Given: an API that rejects the settings with HTTP 409
        respx_mock.patch(SETTINGS_URL).mock(return_value=response)

        # When / Then: the conflict raises ConflictError, which keeps the original response body
        with pytest.raises(ConflictError) as raised:
            update_scorer_settings(project_id=FIXED_PROJECT_ID, run_id=FIXED_RUN_ID, scorers=[])
        assert raised.value.status_code == 409
        assert raised.value.content == response.content
