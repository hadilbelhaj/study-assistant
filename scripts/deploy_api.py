"""Operator-controlled API releases. Run with --help from the project checkout."""

import argparse
import json
import os
import re
import subprocess
import sys
from contextvars import ContextVar
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = "ghcr.io/hadilbelhaj/study-assistant"
PREVIOUS = "rag-study-assistant:previous"
REHEARSAL = ContextVar("rehearsal", default="")
# The HTTP readiness route requires a user session. Call the same checks inside
# the API container, without creating a user or weakening authentication.
READINESS = """
import os
from pathlib import Path
from types import SimpleNamespace
from rag_study_assistant.api.main import readiness
from rag_study_assistant.conversation_store import ConversationStore
from rag_study_assistant.database import SCHEMA_VERSION
store = ConversationStore()
try:
    state = SimpleNamespace(database_path=Path(os.environ["APP_DATABASE_PATH"]),
                            conversation_store=store)
    if readiness(SimpleNamespace(app=SimpleNamespace(state=state))) != {"status": "ready"}:
        raise RuntimeError("Not ready")
    print(SCHEMA_VERSION)
finally:
    store.close()
"""


def docker(
    *args: str, image: str | None = None, signup: bool | None = None, stdin: bytes | None = None
) -> str:
    env = os.environ.copy()
    if args[0] == "compose" and REHEARSAL.get():
        args = ("compose", "-p", REHEARSAL.get(), "-f", "scripts/compose.rehearsal.yml", *args[1:])
    if image:
        env["STUDY_API_IMAGE"] = image
    if signup is not None:
        env["PUBLIC_SIGNUP"] = "1" if signup else "0"
    pulling = args[0] == "pull"
    proc = subprocess.run(
        ["docker", *args],
        cwd=ROOT,
        env=env,
        input=stdin,
        stdout=None if pulling else subprocess.PIPE,
        check=True,
        timeout=None if pulling else 600,
    )
    return (proc.stdout or b"").decode("utf-8").strip()


def image_id(ref: str) -> str:
    identifier = docker("image", "inspect", "--format", "{{.Id}}", ref)
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", identifier):
        raise RuntimeError("Expected exactly one local image.")
    return identifier


def current(*, stopped: bool = False) -> tuple[str, str, str]:
    container = docker("compose", "ps", "-aq" if stopped else "-q", "api")
    if not re.fullmatch("[0-9a-f]{12,64}", container):
        raise RuntimeError("Start the existing Compose application before deploying.")
    info = docker("inspect", "--format", "{{.Image}} {{.Config.Image}}", container)
    identifier, ref = info.split()
    return container, identifier, ref


def check_api() -> tuple[str, bool]:
    address = docker("compose", "port", "api", "8000")
    if not re.fullmatch(r"127\.0\.0\.1:\d+", address):
        raise RuntimeError("The API must be bound to a local IPv4 port.")
    url = f"http://{address}"
    with urlopen(url + "/health/live", timeout=10) as response:
        if json.load(response) != {"status": "alive"}:
            raise RuntimeError("Unexpected liveness response.")
    with urlopen(url + "/auth/options", timeout=10) as response:
        signup = json.load(response)["signup"]
    try:
        with urlopen(url + "/api/conversations", timeout=10):
            raise RuntimeError("Anonymous conversation access was allowed.")
    except HTTPError as exc:
        if exc.code != 401:
            raise
    schema = docker("compose", "exec", "-T", "api", "python", "-B", "-", stdin=READINESS.encode())
    if not schema.isdecimal():
        raise RuntimeError("Could not confirm database schema.")
    return schema, signup


def validate_ref(ref: str) -> None:
    if not re.fullmatch(re.escape(REGISTRY) + r"@sha256:[a-f0-9]{64}", ref):
        raise ValueError(f"Specify {REGISTRY}@sha256:<64 hex digits> from the CI summary.")


def verify_candidate(ref: str, container: str, schema: str) -> str:
    validate_ref(ref)
    try:
        identifier = image_id(ref)
    except subprocess.CalledProcessError:
        print("Pulling the exact published digest...", flush=True)
        docker("pull", ref)
        identifier = image_id(ref)
    # Reuse only the running API's network and model cache. No database, SMTP
    # credentials, Redis connection, host port or writable cache in this test.
    network = docker("inspect", "--format", "{{.HostConfig.NetworkMode}}", container)
    cache = docker(
        "inspect",
        "--format",
        '{{range .Mounts}}{{if eq .Destination "/app/model_cache"}}{{.Name}}{{end}}{{end}}',
        container,
    )
    if not cache.endswith("_hf_cache") or not network.endswith("_default"):
        raise RuntimeError("Cannot identify the existing Compose cache and network.")
    docker("volume", "inspect", "--format", "{{.Name}}", cache)
    probe = (ROOT / "scripts/check_gpu.py").read_bytes()
    guard = (
        "from rag_study_assistant.database import SCHEMA_VERSION\n"
        f"if str(SCHEMA_VERSION) != {schema!r}: raise RuntimeError('Schema changed')\n"
    )
    print("Checking GPU retrieval and a cited answer in an isolated container...", flush=True)
    report = docker(
        "run",
        "--rm",
        "-i",
        "--pull=never",
        "--gpus",
        "all",
        "--network",
        network,
        "--mount",
        f"type=volume,source={cache},target=/app/model_cache,readonly,volume-nocopy",
        "-e",
        "HF_HUB_OFFLINE=1",
        "-e",
        "HF_HUB_DISABLE_TELEMETRY=1",
        "-e",
        "QDRANT_URL=http://qdrant:6333",
        "-e",
        "OLLAMA_HOST=http://host.docker.internal:11434",
        ref,
        "python",
        "-B",
        "-",
        stdin=guard.encode() + probe,
    )
    print(json.loads(report.splitlines()[-1]), flush=True)
    return identifier


def existing_signup() -> bool:
    """Read only the non-secret signup switch, even when the API is unhealthy."""
    container = current(stopped=True)[0]
    flag = docker(
        "inspect",
        "--format",
        '{{range .Config.Env}}{{if eq . "PUBLIC_SIGNUP=1"}}1{{end}}'
        '{{if eq . "PUBLIC_SIGNUP=0"}}0{{end}}{{end}}',
        container,
    )
    if flag not in {"0", "1"}:
        raise RuntimeError("Cannot determine the existing signup setting.")
    return flag == "1"


def activate(
    ref: str,
    expected: str,
    baseline: tuple[str, bool] | None = None,
    *,
    signup: bool = False,
) -> None:
    if baseline is not None:
        signup = baseline[1]
    docker(
        "compose",
        "up",
        "-d",
        "--no-deps",
        "--no-build",
        "--pull",
        "never",
        "--wait",
        "--wait-timeout",
        "150",
        "api",
        image=ref,
        signup=signup,
    )
    if current()[1] != expected:
        raise RuntimeError("The API is running an unexpected image.")
    state = check_api()
    if state[1] != signup or (baseline is not None and state != baseline):
        raise RuntimeError("The database version or signup setting changed.")
    print(f"Healthy API: {ref} ({expected})", flush=True)


def release(action: str, ref: str, backup: str = PREVIOUS) -> None:
    if action == "rollback":
        # Rollback must work even if the new API fails its health checks.
        activate(backup, image_id(backup), signup=existing_signup())
        return
    container, active, original_ref = current()
    print(f"Current API: {original_ref} ({active})", flush=True)
    baseline = check_api()
    if action == "status":
        print(f"Ready. Database schema {baseline[0]}, signup enabled: {baseline[1]}")
        return
    target = verify_candidate(ref, container, baseline[0])
    if action == "verify" or target == active:
        print("Verified. No running containers changed.")
        return
    if current() != (container, active, original_ref) or check_api() != baseline:
        raise RuntimeError("The deployment changed during verification. Retry from status.")
    docker("image", "tag", active, backup)
    if image_id(backup) != active:
        raise RuntimeError("Could not retain the current API locally.")
    try:
        activate(ref, target, baseline)
    except (Exception, KeyboardInterrupt):
        print("Deployment failed. Restoring the previous API...", file=sys.stderr)
        if image_id(backup) != active:
            raise RuntimeError("The rollback image changed.")
        activate(backup, active, baseline)
        raise


def rehearse(ref: str) -> None:
    """Exercise both directions using only a disposable copy of the API."""
    validate_ref(ref)
    original = current(stopped=True)
    if docker("compose", "ps", "-q", "api"):
        raise RuntimeError("Rehearse with the main API stopped to avoid GPU contention.")
    if image_id(original[2]) != original[1]:
        raise RuntimeError("The original API tag has moved. Check the baseline first.")
    project = "rag-rehearsal-" + uuid4().hex[:12]
    backup = f"rag-study-assistant:{project}"
    print(f"Isolated project: {project}", flush=True)
    token = REHEARSAL.set(project)
    try:
        plan = json.loads(docker("compose", "config", "--format", "json"))
        api = plan["services"]["api"]
        mounts = {item["target"]: item for item in api["volumes"]}
        if (
            plan["name"] != project
            or set(plan["services"]) != {"api"}
            or set(mounts) != {"/app/data", "/app/model_cache"}
            or mounts["/app/data"]["type"] != "tmpfs"
            or api.get("secrets")
            or not mounts["/app/model_cache"].get("read_only")
            or docker("compose", "ps", "-aq", "api")
        ):
            raise RuntimeError("Rehearsal isolation checks failed.")
        try:
            activate(original[2], original[1])
            release("deploy", ref, backup)
            if current()[1] == original[1]:
                raise RuntimeError("Rehearsal requires a different candidate image.")
            release("rollback", "", backup)
            if current()[1] != original[1]:
                raise RuntimeError("Rehearsal failed to restore the original image.")
        finally:
            docker("compose", "rm", "--stop", "--force", "api")
            if docker("image", "ls", "--quiet", backup) and image_id(backup) == original[1]:
                docker("image", "rm", backup)
    finally:
        REHEARSAL.reset(token)
    if current(stopped=True) != original or docker("compose", "ps", "-q", "api"):
        raise RuntimeError("The main API changed during the rehearsal.")
    print("Rehearsal complete. The original API container is still stopped.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("status", "verify", "deploy", "rollback", "rehearse"):
        sub = actions.add_parser(action)
        if action in {"deploy", "verify", "rehearse"}:
            sub.add_argument("image", help="Full GHCR image reference pinned by digest")
    args = parser.parse_args()
    try:
        if args.action == "rehearse":
            rehearse(args.image)
        else:
            release(args.action, getattr(args, "image", ""))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Release check failed: {exc}\n")


if __name__ == "__main__":
    main()
