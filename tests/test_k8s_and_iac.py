"""
Validation tests for Phase 5 (Kubernetes manifests, kind CI job, Terraform IaC)
and Final Deliverables (README badges/diagrams/screenshots, docs/, rubric mapping).
"""

import os

import yaml


def _load_all_yaml(path: str):
    with open(path, "r", encoding="utf-8") as f:
        return list(yaml.safe_load_all(f))


def test_k8s_core_manifests_exist_and_parse():
    required_files = [
        "k8s/namespace.yaml",
        "k8s/configmap.yaml",
        "k8s/secret.example.yaml",
        "k8s/postgres.yaml",
        "k8s/app-deployment.yaml",
        "k8s/api-deployment.yaml",
        "k8s/services.yaml",
        "k8s/ingress.yaml",
        "k8s/hpa.yaml",
        "k8s/kustomization.yaml",
    ]
    for path in required_files:
        assert os.path.exists(path), f"Missing manifest: {path}"
        docs = _load_all_yaml(path)
        assert len(docs) >= 1 and all(d is not None for d in docs)


def test_k8s_deployments_have_probes_limits_nonroot_and_postgres():
    for deploy_file in ("k8s/app-deployment.yaml", "k8s/api-deployment.yaml"):
        docs = _load_all_yaml(deploy_file)
        deploy = docs[0]
        assert deploy["kind"] == "Deployment"
        assert deploy["spec"]["replicas"] >= 2

        pod_spec = deploy["spec"]["template"]["spec"]
        assert pod_spec["securityContext"]["runAsNonRoot"] is True
        assert pod_spec["securityContext"]["runAsUser"] == 1001

        container = pod_spec["containers"][0]
        assert "readinessProbe" in container
        assert "livenessProbe" in container
        assert "requests" in container["resources"]
        assert "limits" in container["resources"]

    pg_docs = _load_all_yaml("k8s/postgres.yaml")
    kinds = {d["kind"] for d in pg_docs}
    assert {"PersistentVolumeClaim", "Deployment", "Service"}.issubset(kinds)


def test_k8s_ingress_sticky_sessions_and_hpa():
    ingresses = _load_all_yaml("k8s/ingress.yaml")
    ui_ing = next(i for i in ingresses if i["metadata"]["name"] == "disease-ui-ingress")
    annotations = ui_ing["metadata"]["annotations"]
    assert annotations["nginx.ingress.kubernetes.io/affinity"] == "cookie"
    assert "session-cookie-name" in str(annotations)

    hpas = _load_all_yaml("k8s/hpa.yaml")
    assert len(hpas) == 2
    for hpa in hpas:
        assert hpa["apiVersion"] == "autoscaling/v2"
        assert hpa["kind"] == "HorizontalPodAutoscaler"
        assert hpa["spec"]["minReplicas"] >= 2
        assert hpa["spec"]["maxReplicas"] >= 4


def test_k8s_secret_template_has_no_real_secrets():
    with open("k8s/secret.example.yaml", "r", encoding="utf-8") as f:
        text = f.read()
    assert "CHANGE_ME" in text
    assert "app-secrets" in text


def test_terraform_files_exist_and_have_cost_warning():
    for path in (
        "terraform/main.tf",
        "terraform/variables.tf",
        "terraform/outputs.tf",
        "terraform/terraform.tfvars.example",
        "terraform/README.md",
    ):
        assert os.path.exists(path), f"Missing Terraform file: {path}"

    with open("terraform/main.tf", "r", encoding="utf-8") as f:
        main_tf = f.read()
    assert "aws_lightsail" in main_tf
    assert "Do NOT run `terraform apply` without explicit approval" in main_tf


def test_ci_includes_kind_and_terraform_checks():
    with open(".github/workflows/ci.yml", "r", encoding="utf-8") as f:
        ci = yaml.safe_load(f)
    jobs = ci["jobs"]
    assert "k8s-kind-and-terraform" in jobs
    steps_text = str(jobs["k8s-kind-and-terraform"]["steps"])
    assert "kind" in steps_text
    assert "terraform validate" in steps_text


def test_final_deliverables_docs_and_readme():
    expected_docs = [
        "docs/runbook.md",
        "docs/rollback.md",
        "docs/security.md",
        "docs/model_card.md",
        "docs/demo_script.md",
        "docs/viva_qa.md",
        "docs/rubric_mapping.md",
    ]
    for doc in expected_docs:
        assert os.path.exists(doc), f"Missing deliverable doc: {doc}"
        assert os.path.getsize(doc) > 200

    with open("README.md", "r", encoding="utf-8") as f:
        readme = f.read()
    assert "actions/workflows/ci.yml/badge.svg" in readme
    assert "```mermaid" in readme
    assert "SCREENSHOT PLACEHOLDER" in readme
    assert "docs/rubric_mapping.md" in readme
