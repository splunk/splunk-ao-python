import re
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest

from splunk_ao.exceptions import ConflictError
from splunk_ao.resources.models import (
    HTTPValidationError,
    MetricSettingsConflictResponse,
    RunScorerSettingsResponse,
    RuntimeScorerConfig,
    ValidationError,
)
from splunk_ao.runs import update_scorer_settings

FIXED_PROJECT_ID = str(uuid4())
FIXED_RUN_ID = str(uuid4())


class TestUpdateScorerSettings:
    @patch("splunk_ao.runs.upsert_scorers_config_projects_project_id_runs_run_id_scorer_settings_patch.sync")
    def test_successful_call(self, mock_api_call):
        mock_response = Mock(spec=RunScorerSettingsResponse)
        mock_api_call.return_value = mock_response
        mock_scorers = [Mock(spec=RuntimeScorerConfig)]

        response = update_scorer_settings(project_id=FIXED_PROJECT_ID, run_id=FIXED_RUN_ID, scorers=mock_scorers)

        mock_api_call.assert_called_once()
        called_kwargs = mock_api_call.call_args[1]
        body = called_kwargs["body"]

        assert called_kwargs["project_id"] == FIXED_PROJECT_ID
        assert called_kwargs["run_id"] == FIXED_RUN_ID
        assert body.scorers == mock_scorers
        assert response == mock_response

    @patch("splunk_ao.runs.upsert_scorers_config_projects_project_id_runs_run_id_scorer_settings_patch.sync")
    def test_api_failure_raises_value_error(self, mock_api_call):
        mock_api_call.return_value = None
        mock_scorers = [Mock(spec=RuntimeScorerConfig)]

        with pytest.raises(ValueError, match="Failed to update scorer settings"):
            update_scorer_settings(project_id=FIXED_PROJECT_ID, run_id=FIXED_RUN_ID, scorers=mock_scorers)

        mock_api_call.assert_called_once()

    @patch("splunk_ao.runs.upsert_scorers_config_projects_project_id_runs_run_id_scorer_settings_patch.sync")
    def test_http_validation_error_raises_exception(self, mock_api_call):
        detail = [ValidationError(loc=["body", "project_id"], msg="value is not a valid uuid", type_="type_error.uuid")]
        mock_api_call.return_value = HTTPValidationError(detail=detail)
        mock_scorers = [Mock(spec=RuntimeScorerConfig)]

        with pytest.raises(ValueError, match=re.escape(str(detail))):
            update_scorer_settings(project_id=FIXED_PROJECT_ID, run_id=FIXED_RUN_ID, scorers=mock_scorers)

    @patch("splunk_ao.runs.upsert_scorers_config_projects_project_id_runs_run_id_scorer_settings_patch.sync")
    def test_request_keeps_signals_setting(self, mock_api_call: Mock) -> None:
        # Given: an API that saves the scorer settings
        mock_api_call.return_value = Mock(spec=RunScorerSettingsResponse)

        # When: the scorer settings are updated
        update_scorer_settings(project_id=FIXED_PROJECT_ID, run_id=FIXED_RUN_ID, scorers=[])

        # Then: the request omits the Signals flag, so the API keeps the current Signals setting
        assert "signals_novelty_enabled" not in mock_api_call.call_args[1]["body"].to_dict()

    @patch("splunk_ao.runs.upsert_scorers_config_projects_project_id_runs_run_id_scorer_settings_patch.sync")
    def test_conflict_raises_conflict_error(self, mock_api_call: Mock) -> None:
        # Given: an API that rejects the settings with HTTP 409
        mock_api_call.return_value = MetricSettingsConflictResponse(detail="Finish saving the executable version.")

        # When / Then: the conflict raises ConflictError, with the API detail
        with pytest.raises(ConflictError, match="Finish saving the executable version") as raised:
            update_scorer_settings(project_id=FIXED_PROJECT_ID, run_id=FIXED_RUN_ID, scorers=[])
        assert raised.value.status_code == 409
