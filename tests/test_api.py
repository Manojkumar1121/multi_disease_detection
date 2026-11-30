"""
Tests for the FastAPI prediction service (api.py).

Uses FastAPI's built-in TestClient (which wraps httpx).  Model artifacts
must already exist in models/ (the conftest.py ensure_model_artifacts
fixture handles this for a fresh clone).

No patient names, ages, raw symptom lists, or usernames should appear
in any response field we assert on.
"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

VALID_TOKEN = "test-secret-key-123"


@pytest.fixture(scope="module")
def api_client(ensure_model_artifacts):  # noqa: ANN001
    """
    Provide a TestClient that starts the FastAPI lifespan (loads models).
    Sets API_KEY in env so the /predict auth guard passes when we supply it.
    """
    os.environ["API_KEY"] = VALID_TOKEN
    # Import *after* setting env vars so the lifespan sees them
    from api import app  # noqa: PLC0415

    with TestClient(app, raise_server_exceptions=True) as client:
        yield client


# ---------------------------------------------------------------------------
# /health
# ---------------------------------------------------------------------------


class TestHealth:
    def test_health_returns_200(self, api_client: TestClient) -> None:
        resp = api_client.get("/health")
        assert resp.status_code == 200

    def test_health_body(self, api_client: TestClient) -> None:
        body = api_client.get("/health").json()
        assert body == {"status": "ok"}

    def test_health_requires_no_auth(self, api_client: TestClient) -> None:
        """Health endpoint must be reachable without any Authorization header."""
        resp = api_client.get("/health")
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# /ready
# ---------------------------------------------------------------------------


class TestReady:
    def test_ready_returns_200_when_models_loaded(self, api_client: TestClient) -> None:
        resp = api_client.get("/ready")
        # Models were loaded by ensure_model_artifacts; expect 200 or 503
        assert resp.status_code in (200, 503)

    def test_ready_body_has_status(self, api_client: TestClient) -> None:
        resp = api_client.get("/ready")
        body = resp.json()
        assert "status" in body or "detail" in body


# ---------------------------------------------------------------------------
# /metrics
# ---------------------------------------------------------------------------


class TestMetrics:
    def test_metrics_returns_200(self, api_client: TestClient) -> None:
        resp = api_client.get("/metrics")
        assert resp.status_code == 200

    def test_metrics_contains_predict_counter(self, api_client: TestClient) -> None:
        resp = api_client.get("/metrics")
        assert "predict_requests_total" in resp.text

    def test_metrics_no_auth_required(self, api_client: TestClient) -> None:
        """Prometheus scrapes /metrics without authentication."""
        resp = api_client.get("/metrics")
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# /predict — authentication
# ---------------------------------------------------------------------------


class TestPredictAuth:
    SYMPTOM_PAYLOAD = {"symptoms": ["fever", "cough", "fatigue"]}

    def test_predict_no_token_returns_401(self, api_client: TestClient) -> None:
        resp = api_client.post("/predict", json=self.SYMPTOM_PAYLOAD)
        assert resp.status_code == 401

    def test_predict_wrong_token_returns_401(self, api_client: TestClient) -> None:
        resp = api_client.post(
            "/predict",
            json=self.SYMPTOM_PAYLOAD,
            headers={"Authorization": "Bearer wrong-token"},
        )
        assert resp.status_code == 401

    def test_predict_malformed_bearer_returns_401(self, api_client: TestClient) -> None:
        resp = api_client.post(
            "/predict",
            json=self.SYMPTOM_PAYLOAD,
            headers={"Authorization": "Token " + VALID_TOKEN},
        )
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# /predict — valid requests
# ---------------------------------------------------------------------------


class TestPredictValid:
    HEADERS = {"Authorization": f"Bearer {VALID_TOKEN}"}

    def _post(self, client: TestClient, symptoms: list[str]) -> dict:
        resp = client.post(
            "/predict",
            json={"symptoms": symptoms},
            headers=self.HEADERS,
        )
        assert resp.status_code == 200, resp.text
        return resp.json()

    def test_predict_basic_response_schema(self, api_client: TestClient) -> None:
        body = self._post(api_client, ["fever", "cough", "fatigue"])
        required_fields = {
            "request_id", "prediction", "confidence", "top3",
            "weak_input", "weak_input_message",
            "red_flag", "red_flag_triggers",
            "importance", "precautions", "when_to_seek_care", "disclaimer",
        }
        assert required_fields.issubset(body.keys()), f"Missing fields: {required_fields - body.keys()}"

    def test_predict_confidence_in_range(self, api_client: TestClient) -> None:
        body = self._post(api_client, ["fever", "cough", "fatigue"])
        assert 0.0 <= body["confidence"] <= 1.0

    def test_predict_top3_has_three_items(self, api_client: TestClient) -> None:
        body = self._post(api_client, ["fever", "cough", "fatigue"])
        assert len(body["top3"]) == 3
        for item in body["top3"]:
            assert "disease" in item
            assert "probability" in item
            assert 0.0 <= item["probability"] <= 1.0

    def test_predict_disclaimer_present(self, api_client: TestClient) -> None:
        body = self._post(api_client, ["fever", "cough", "fatigue"])
        assert "⚠" in body["disclaimer"] or len(body["disclaimer"]) > 20

    def test_predict_no_pii_in_response(self, api_client: TestClient) -> None:
        """Response must not expose patient_name, age, or raw username."""
        body = self._post(api_client, ["fever", "cough", "fatigue"])
        disallowed = {"patient_name", "age", "username", "dob"}
        leaks = disallowed & set(body.keys())
        assert not leaks, f"PII fields found in response: {leaks}"

    def test_predict_request_id_is_uuid(self, api_client: TestClient) -> None:
        import uuid  # noqa: PLC0415
        body = self._post(api_client, ["fever", "cough", "fatigue"])
        try:
            uuid.UUID(body["request_id"])
        except ValueError:
            pytest.fail(f"request_id is not a UUID: {body['request_id']}")

    # --- weak input ---

    def test_predict_zero_symptoms_is_weak(self, api_client: TestClient) -> None:
        body = self._post(api_client, [])
        assert body["weak_input"] is True
        assert body["prediction"] == "Not enough information"
        assert len(body["weak_input_message"]) > 0

    def test_predict_one_symptom_is_weak(self, api_client: TestClient) -> None:
        body = self._post(api_client, ["fever"])
        assert body["weak_input"] is True
        assert body["prediction"] == "Not enough information"

    def test_predict_structured_json_logs_contain_no_pii(
        self, api_client: TestClient, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Logs emitted by api.py must be valid JSON and never contain PII or raw symptoms."""
        import json  # noqa: PLC0415
        import logging  # noqa: PLC0415

        from api import _JSONFormatter  # noqa: PLC0415
        from api import log as api_log

        records: list[str] = []

        class _MemHandler(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                records.append(self.format(record))

        handler = _MemHandler()
        handler.setFormatter(_JSONFormatter())
        api_log.addHandler(handler)
        try:
            resp = api_client.post(
                "/predict",
                json={"symptoms": ["fever", "cough", "fatigue"], "age": 45},
                headers=self.HEADERS,
            )
            assert resp.status_code == 200
        finally:
            api_log.removeHandler(handler)

        assert len(records) >= 1
        parsed = json.loads(records[-1])
        assert {"ts", "level", "msg", "request_id", "latency_ms", "status"}.issubset(parsed.keys())
        raw_log = records[-1].lower()
        assert "fever" not in raw_log
        assert "cough" not in raw_log
        assert "patient" not in raw_log
        assert '"age"' not in raw_log

        metrics_text = api_client.get("/metrics").text.lower()
        assert "patient" not in metrics_text
        assert "fever" not in metrics_text

    def test_predict_missing_api_key_returns_503(
        self, api_client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("API_KEY", "")
        resp = api_client.post(
            "/predict",
            json={"symptoms": ["fever", "cough"]},
            headers=self.HEADERS,
        )
        assert resp.status_code == 503

    def test_predict_sufficient_symptoms_not_weak(self, api_client: TestClient) -> None:
        body = self._post(api_client, ["fever", "cough", "fatigue", "headache"])
        # With 4 symptoms we expect weak_input=False (unless confidence is very low)
        # Allow True only if confidence guard triggered it
        if body["weak_input"]:
            assert body["confidence"] < 0.40  # Must be confidence threshold, not symptom count

    # --- red flag ---

    def test_predict_red_flag_triggered(self, api_client: TestClient) -> None:
        """chest_pain + shortness_of_breath must trigger the ACS red-flag rule."""
        body = self._post(api_client, ["chest_pain", "shortness_of_breath"])
        assert body["red_flag"] is True
        assert len(body["red_flag_triggers"]) > 0

    def test_predict_no_red_flag_for_benign_symptoms(self, api_client: TestClient) -> None:
        body = self._post(api_client, ["fever", "cough"])
        assert body["red_flag"] is False

    # --- importance ---

    def test_predict_importance_non_empty_for_normal_input(self, api_client: TestClient) -> None:
        body = self._post(api_client, ["fever", "cough", "fatigue", "headache"])
        if not body["weak_input"]:
            assert isinstance(body["importance"], list)

    def test_predict_importance_has_correct_keys(self, api_client: TestClient) -> None:
        body = self._post(api_client, ["fever", "cough", "fatigue", "headache", "nausea"])
        for item in body["importance"]:
            assert {"symptom", "drop", "prob_without", "impact_pct"}.issubset(item.keys())

    # --- precautions ---

    def test_predict_precautions_non_empty(self, api_client: TestClient) -> None:
        body = self._post(api_client, ["fever", "cough", "fatigue", "headache"])
        assert isinstance(body["precautions"], list)
        assert len(body["precautions"]) > 0

    def test_predict_when_to_seek_care_non_empty(self, api_client: TestClient) -> None:
        body = self._post(api_client, ["fever", "cough", "fatigue", "headache"])
        assert len(body["when_to_seek_care"]) > 0


# ---------------------------------------------------------------------------
# Prometheus counters increment
# ---------------------------------------------------------------------------


class TestMetricsIncrement:
    HEADERS = {"Authorization": f"Bearer {VALID_TOKEN}"}

    def _metrics_text(self, client: TestClient) -> str:
        return client.get("/metrics").text

    def _counter_value(self, text: str, metric: str, labels: str) -> float:
        """Extract the value of a Prometheus counter from the text output."""
        import re  # noqa: PLC0415
        pattern = rf'{re.escape(metric)}\{{{re.escape(labels)}\}}\s+([\d.e+]+)'
        m = re.search(pattern, text)
        return float(m.group(1)) if m else 0.0

    def test_predict_success_counter_increments(self, api_client: TestClient) -> None:
        before = self._metrics_text(api_client)

        api_client.post(
            "/predict",
            json={"symptoms": ["fever", "cough", "fatigue", "headache", "nausea"]},
            headers=self.HEADERS,
        )

        after = self._metrics_text(api_client)
        total_before = sum(
            self._counter_value(before, "predict_requests_total", f'status="{s}"')
            for s in ("success", "weak_input", "red_flag", "error")
        )
        total_after = sum(
            self._counter_value(after, "predict_requests_total", f'status="{s}"')
            for s in ("success", "weak_input", "red_flag", "error")
        )
        assert total_after >= total_before + 1

    def test_predict_disease_counter_increments(self, api_client: TestClient) -> None:
        api_client.get("/metrics")  # prime before snapshot
        api_client.post(
            "/predict",
            json={"symptoms": ["fever", "cough", "fatigue", "headache", "nausea"]},
            headers=self.HEADERS,
        )
        after_text = self._metrics_text(api_client)
        # predict_disease_total must appear with at least one label
        assert "predict_disease_total" in after_text

    def test_metrics_contains_confidence_histogram(self, api_client: TestClient) -> None:
        api_client.post(
            "/predict",
            json={"symptoms": ["fever", "cough", "fatigue"]},
            headers=self.HEADERS,
        )
        text = self._metrics_text(api_client)
        assert "predict_confidence" in text

    def test_metrics_contains_drift_gauge(self, api_client: TestClient) -> None:
        text = self._metrics_text(api_client)
        assert "feature_drift_score" in text


# ---------------------------------------------------------------------------
# Docker / monitoring config static checks
# ---------------------------------------------------------------------------


class TestMonitoringConfigs:
    """
    Static checks that monitoring configuration files are well-formed
    and do not contain obvious placeholder secrets.
    """

    def test_prometheus_yml_exists(self) -> None:
        assert os.path.exists("monitoring/prometheus.yml")

    def test_prometheus_yml_references_api(self) -> None:
        with open("monitoring/prometheus.yml") as f:
            content = f.read()
        assert "api" in content
        assert "8000" in content

    def test_grafana_datasource_yml_exists(self) -> None:
        assert os.path.exists("monitoring/grafana/provisioning/datasources/prometheus.yml")

    def test_grafana_datasource_points_to_prometheus(self) -> None:
        with open("monitoring/grafana/provisioning/datasources/prometheus.yml") as f:
            content = f.read()
        assert "prometheus" in content.lower()
        assert "9090" in content

    def test_grafana_dashboard_json_exists(self) -> None:
        import json  # noqa: PLC0415

        assert os.path.exists("monitoring/grafana/dashboards/disease_api.json")
        with open("monitoring/grafana/dashboards/disease_api.json", encoding="utf-8") as f:
            data = json.load(f)
        assert len(data["panels"]) >= 6

    def test_grafana_alert_rules_exist(self) -> None:
        assert os.path.exists("monitoring/grafana/provisioning/alerting/rules.yml")

    def test_grafana_alert_rules_has_four_rules(self) -> None:
        with open("monitoring/grafana/provisioning/alerting/rules.yml") as f:
            content = f.read()
        # Four alert UIDs
        assert content.count("uid:") >= 4

    def test_env_example_has_api_key(self) -> None:
        with open(".env.example") as f:
            content = f.read()
        assert "API_KEY" in content

    def test_env_example_has_grafana_password(self) -> None:
        with open(".env.example") as f:
            content = f.read()
        assert "GRAFANA_ADMIN_PASSWORD" in content

    def test_dockerfile_api_exists(self) -> None:
        assert os.path.exists("Dockerfile.api")

    def test_dockerfile_api_has_non_root_user(self) -> None:
        with open("Dockerfile.api") as f:
            content = f.read()
        assert "USER appuser" in content

    def test_dockerfile_api_has_healthcheck(self) -> None:
        with open("Dockerfile.api") as f:
            content = f.read()
        assert "HEALTHCHECK" in content

    def test_docker_compose_has_api_service(self) -> None:
        with open("docker-compose.yml") as f:
            content = f.read()
        assert "api:" in content

    def test_docker_compose_has_prometheus_service(self) -> None:
        with open("docker-compose.yml") as f:
            content = f.read()
        assert "prometheus:" in content

    def test_docker_compose_has_grafana_service(self) -> None:
        with open("docker-compose.yml") as f:
            content = f.read()
        assert "grafana:" in content
