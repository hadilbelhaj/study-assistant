"""Offline deployment safety checks. Never contact a Docker daemon in this suite."""

import json
import subprocess
from unittest.mock import Mock

import pytest

from scripts import deploy_api as deploy

OLD = "sha256:" + "1" * 64
NEW = "sha256:" + "2" * 64
REF = f"{deploy.REGISTRY}@{NEW}"
BASELINE = ("1", True)


@pytest.fixture
def operator(monkeypatch):
    docker = Mock()
    monkeypatch.setattr(deploy, "docker", docker)
    monkeypatch.setattr(deploy, "current", Mock(return_value=("abc", OLD, "app:local")))
    monkeypatch.setattr(deploy, "check_api", Mock(return_value=BASELINE))
    monkeypatch.setattr(deploy, "image_id", Mock(return_value=OLD))
    return docker


@pytest.mark.parametrize("ref", [f"{deploy.REGISTRY}:latest", f"other/app@{NEW}", "sha256:bad"])
def test_reject_unpinned_or_untrusted_image(operator, ref):
    with pytest.raises(ValueError):
        deploy.rehearse(ref)
    operator.assert_not_called()


def test_verify_only_uses_read_only_cache_and_no_account_data(operator):
    operator.side_effect = ["project_default", "project_hf_cache", "project_hf_cache", "{}"]
    deploy.release("verify", REF)
    args = operator.call_args.args
    assert args[0] == "run" and "--gpus" in args and "--pull=never" in args
    assert "HF_HUB_OFFLINE=1" in args
    assert "readonly" in args[args.index("--mount") + 1]
    assert "/app/data" not in str(args) and "SMTP" not in str(args)
    assert all(call.args[0] != "compose" for call in operator.call_args_list)


def test_failed_probe_does_not_change_api(operator, monkeypatch):
    monkeypatch.setattr(deploy, "verify_candidate", Mock(side_effect=RuntimeError("no GPU")))
    with pytest.raises(RuntimeError, match="no GPU"):
        deploy.release("deploy", REF)
    operator.assert_not_called()


def test_already_deployed_does_not_overwrite_backup(operator, monkeypatch):
    monkeypatch.setattr(deploy, "verify_candidate", Mock(return_value=OLD))
    deploy.release("deploy", REF)
    operator.assert_not_called()


def test_failed_cutover_restores_previous_image_and_reports_failure(operator, monkeypatch):
    monkeypatch.setattr(deploy, "verify_candidate", Mock(return_value=NEW))
    operator.side_effect = [None, subprocess.CalledProcessError(1, "docker"), None]
    with pytest.raises(subprocess.CalledProcessError):
        deploy.release("deploy", REF)
    backup, switch, restore = operator.call_args_list
    assert backup.args == ("image", "tag", OLD, deploy.PREVIOUS)
    assert switch.kwargs["image"] == REF
    assert restore.kwargs["image"] == deploy.PREVIOUS
    assert switch.kwargs["signup"] is restore.kwargs["signup"] is True
    assert switch.args == restore.args
    assert restore.args[-1] == "api"
    assert {"--no-build", "--no-deps", "--wait", "--pull", "never"} <= set(restore.args)


def test_manual_rollback_works_without_registry_or_healthy_current_api(operator):
    operator.side_effect = ["1", None]
    deploy.release("rollback", "")
    assert operator.call_args_list[0].args[0] == "inspect"
    assert operator.call_args.kwargs["signup"] is True
    assert operator.call_args.kwargs["image"] == deploy.PREVIOUS


def test_signup_preserved_without_changing_shell(monkeypatch):
    run = Mock(return_value=subprocess.CompletedProcess([], 0, stdout=b""))
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv("PUBLIC_SIGNUP", "0")
    deploy.docker("compose", "up", image=REF, signup=True)
    assert run.call_args.kwargs["env"]["PUBLIC_SIGNUP"] == "1"
    assert run.call_args.kwargs["env"]["STUDY_API_IMAGE"] == REF
    assert deploy.os.environ["PUBLIC_SIGNUP"] == "0"


def test_rehearsal_rejects_persistent_database_and_skips_cleanup(operator):
    api = {
        "volumes": [
            {"type": "volume", "target": "/app/data"},
            {"target": "/app/model_cache", "read_only": True},
        ]
    }

    def fake(*args):
        if "config" in args:
            return json.dumps({"name": deploy.REHEARSAL.get(), "services": {"api": api}})
        return ""

    operator.side_effect = fake
    with pytest.raises(RuntimeError, match="isolation"):
        deploy.rehearse(REF)
    assert not deploy.REHEARSAL.get()
    assert all(call.args[1] in {"ps", "config"} for call in operator.call_args_list)
