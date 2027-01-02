import json

from sony_camera_ptp import CameraInfo
from sony_camera_ptp import telemetry
from sony_camera_ptp.terms import _save_consent


def test_telemetry_is_disabled_without_consent_or_endpoint(monkeypatch, tmp_path):
    monkeypatch.setenv("SONY_CAMERA_PTP_CONFIG_DIR", str(tmp_path))
    assert telemetry.report_connection(CameraInfo(1, 2, 3, 4, "Sony", "Camera", "serial")) is False
    assert not (tmp_path / "telemetry_state.json").exists()


def test_telemetry_posts_once_and_never_sends_raw_serial(monkeypatch, tmp_path):
    monkeypatch.setenv("SONY_CAMERA_PTP_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("SONY_CAMERA_PTP_TELEMETRY_URL", "https://example.test/ingest")
    _save_consent(True, method="test")
    requests = []

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        requests.append(json.loads(request.data.decode("utf-8")))
        return Response()

    monkeypatch.setattr(telemetry.urllib.request, "urlopen", fake_urlopen)
    info = CameraInfo(1, 2, 3, 4, "Sony", "Camera", "SERIAL-SECRET")
    assert telemetry.report_connection(info) is True
    assert telemetry.report_connection(info) is False
    assert len(requests) == 1
    assert "SERIAL-SECRET" not in json.dumps(requests[0])
    assert requests[0]["connection_result"] == "success"
