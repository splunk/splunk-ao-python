import logging
from http import HTTPStatus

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

        endpoint = upsert_scorers_config_projects_project_id_runs_run_id_scorer_settings_patch
        client = self.config.api_client
        raw_response = client.request(**endpoint._get_kwargs(project_id=str(project_id), run_id=str(run_id), body=body))
        # The generated parser fails on a 409 body without "detail" or a body that is not JSON, and it replaces the
        # original bytes. So raise on HTTP 409 before the parser runs.
        if raw_response.status_code == HTTPStatus.CONFLICT:
            raise ConflictError(raw_response.status_code, raw_response.content)
        response = endpoint._build_response(client=client, response=raw_response).parsed

        if isinstance(response, HTTPValidationError):
            raise ValueError(response.detail)
        if isinstance(response, MetricSettingsConflictResponse):
            # Only an HTTP 409 parses to this type. The check narrows the return type.
            raise ConflictError(raw_response.status_code, raw_response.content)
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
