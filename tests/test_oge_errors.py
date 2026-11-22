"""Preserve upstream failure status and return failure outcomes without secondary errors."""

from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from geonexus.adapters.oge_client import OgeClient, OgeExecutionError
from geonexus.adapters.oge_executor import OgeExecutor


def test_missing_process_id_keeps_http_status_out_of_process_id():
    client = OgeClient(endpoint="http://oge.test")
    client._http.close()
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"data": {}}))
    ) as transport:
        client._http = transport
        with pytest.raises(OgeExecutionError) as error:
            client.execute_operator("Coverage.slope", tk="synthetic-test-token")
    assert error.value.process_id is None
    assert error.value.status_code == 200


def test_poll_failure_returns_failure_outcome_and_audits_once():
    audit = Mock()
    executor = OgeExecutor(audit_callback=audit)
    executor._cred_mgr = Mock(ensure_app_key=Mock(return_value="synthetic-test-token"))
    executor._client = Mock(
        execute_operator=Mock(return_value=SimpleNamespace(process_id="job-test"))
    )
    executor._poller = Mock(
        poll_until_done=Mock(
            side_effect=OgeExecutionError("upstream task failed", process_id="job-test")
        )
    )
    result = executor.execute("Coverage.slope", request_id="test-request")
    assert result.status == "failed"
    assert result.process_id == "job-test"
    assert result.error_message == "upstream task failed"
    audit.assert_called_once()
