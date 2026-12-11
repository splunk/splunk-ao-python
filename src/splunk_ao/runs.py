import json
import logging

from splunk_ao.config import SplunkAOConfig
from splunk_ao.exceptions import ConflictError
from splunk_ao.resources.api.run_scorer_settings import (
    upsert_scorers_config_projects_project_id_runs_run_id_scorer_settings_patch,
)
from splunk_ao.resources.models import (
    HTTPValidationError,
    MetricSettingsConflictResponse,
    RunScorerSettingsPatchRequest,
    RunScorerSettingsResponse,
    RuntimeScorerConfig,
    SegmentFilter,
)
from splunk_ao.resources.types import UNSET

logger = logging.getLogger(__name__)


class Runs:
    config: SplunkAOConfig

    def __init__(self) -> None:
        self.config = SplunkAOConfig.get()

    def update_scorer_settings(
        self,
        project_id: str,
        run_id: str,
        scorers: list[RuntimeScorerConfig],
        segment_filters: list[SegmentFilter] | None = None,
    ) -> RunScorerSettingsResponse:
        # UNSET omits signals_novelty_enabled, so the API keeps the current Signals setting. The generated default
        # (False) would turn online Signals scoring off at each update.
        body = RunScorerSettingsPatchRequest(
            run_id=str(run_id), scorers=scorers, segment_filters=segment_filters, signals_novelty_enabled=UNSET
        )

        response = upsert_scorers_config_projects_project_id_runs_run_id_scorer_settings_patch.sync(
            client=self.config.api_client, project_id=str(project_id), run_id=str(run_id), body=body
        )

        if isinstance(response, HTTPValidationError):
            raise ValueError(response.detail)
        if isinstance(response, MetricSettingsConflictResponse):
            raise ConflictError(409, json.dumps(response.to_dict()).encode())
        if not response:
            raise ValueError("Failed to update scorer settings")

        return response


def update_scorer_settings(
    project_id: str, run_id: str, scorers: list[RuntimeScorerConfig], segment_filters: list[SegmentFilter] | None = None
) -> RunScorerSettingsResponse:
    """Updates the scorer settings for a specific run.

    Parameters
    ----------
    project_id
        The unique identifier of the project.
    run_id
        The unique identifier of the run.
    scorers
        A list of scorer configurations to apply to the run.
    segment_filters
        A list of segment filters to apply to the run.

    Returns
    -------
    RunScorerSettingsResponse
        A RunScorerSettingsResponse object containing the updated settings.

    Raises
    ------
    ValueError
        If the API rejects the request body, or returns no settings.
    ConflictError
        If the API rejects the settings with HTTP 409.
    """
    return Runs().update_scorer_settings(
        project_id=project_id, run_id=run_id, scorers=scorers, segment_filters=segment_filters
    )
