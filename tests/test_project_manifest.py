import pytest

from project_manifest import (
    ProjectManifestError,
    assert_manifest_contains_no_secrets,
)


def test_manifest_secret_scan_accepts_tos_uris() -> None:
    assert_manifest_contains_no_secrets(
        {
            "final_video_ref": (
                "tos://cineagent-test-content/"
                "cineagent/projects/cine_test/final/video.mp4"
            ),
            "task_id": "task-test",
        }
    )


@pytest.mark.parametrize(
    "secret_fragment",
    [
        {"api_key": "secret"},
        {"url": "https://example.com?a=1&X-Tos-Signature=secret"},
        {"authorization": "Bearer secret"},
        {"session_token": "temporary-token"},
    ],
)
def test_manifest_secret_scan_rejects_sensitive_fields(
    secret_fragment,
) -> None:
    with pytest.raises(
        ProjectManifestError,
        match="敏感字段",
    ):
        assert_manifest_contains_no_secrets(secret_fragment)
