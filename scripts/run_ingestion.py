"""azd postprovision: synchronize private blobs in Express, then index from here."""

import hashlib
import json
import os
import re
import secrets
import shutil
import ssl
import subprocess
import tempfile
import time
from pathlib import Path
from uuid import uuid4

import httpx2

from scripts import preingest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = preingest.COCOARYNTH_CORPUS


def az(*args: str, stream: bool = False) -> str:
    cli = shutil.which("az")
    if not cli:
        raise RuntimeError("Install Azure CLI and the containerapp extension.")
    target = [] if args[0] == "account" else ["--subscription", os.environ["AZURE_SUBSCRIPTION_ID"]]
    result = subprocess.run(
        [cli, *args, *target, "--only-show-errors", "--output", "none" if stream else "json"],
        cwd=ROOT,
        env={**os.environ, "PYTHONUTF8": "1"},
        check=True,
        stdout=None if stream else subprocess.PIPE,
        encoding="utf-8",
    )
    return result.stdout or ""


def deployment_parameters() -> dict[str, str]:
    env = os.environ
    subscription = env["AZURE_SUBSCRIPTION_ID"]
    if json.loads(az("account", "show", "--query", "id")).lower() != subscription.lower():
        raise RuntimeError(f"Select the azd subscription with az account set --subscription {subscription}.")
    scope = f"/subscriptions/{subscription}/resourceGroups/{env['AZURE_RESOURCE_GROUP']}/providers/"
    storage = env["AZURE_STORAGE_ACCOUNT_NAME"]
    if env["AZURE_STORAGE_ACCOUNT_ID"].lower() != f"{scope}Microsoft.Storage/storageAccounts/{storage}".lower():
        raise ValueError("Storage account does not match the azd environment.")
    params = {
        "location": env["AZURE_LOCATION"],
        "environmentId": env["AZURE_CONTAINER_ENVIRONMENT_ID"],
        "identityId": env["AZURE_APP_IDENTITY_ID"],
        "clientId": env["AZURE_APP_IDENTITY_CLIENT_ID"],
        "registry": env["AZURE_CONTAINER_REGISTRY_ENDPOINT"],
        "storageAccount": storage,
    }
    if not all(params.values()) or not env["AZURE_AI_FOUNDRY_ENDPOINT"]:
        raise ValueError("Missing azd outputs. Provision with DEPLOY_WEB_APP=true.")
    if not all(params[key].lower().startswith(scope.lower()) for key in ("identityId", "environmentId")):
        raise ValueError("The Express environment and identity must belong to the azd resource group.")
    if params["registry"].split(".")[0] != env["AZURE_CONTAINER_REGISTRY_NAME"]:
        raise ValueError("Registry name and endpoint do not match.")
    return params


def stage_context(context: Path, pdfs: list[Path]) -> None:
    shutil.copyfile(ROOT / "scripts" / "Dockerfile.ingestion", context / "Dockerfile")
    files = [
        ROOT / "app" / name for name in ("requirements.txt", "config.py", "foundry_iq.py", "naming.py")
    ]
    files.extend(ROOT / "scripts" / name for name in ("preingest.py", "ingestion_api.py"))
    for source in [*files, *pdfs]:
        destination = context / source.relative_to(ROOT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)


def invoke(fqdn: str, token: str, check_only: bool) -> dict[str, list[str]]:
    if not re.fullmatch(r"ca-ingest-[a-f0-9]{20}\.(?:[a-z0-9-]+\.)+azurecontainerapps\.io", fqdn):
        raise ValueError("Unexpected Express ingestion hostname.")
    with httpx2.Client(base_url=f"https://{fqdn}", verify=ssl.create_default_context()) as client:
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            try:
                response = client.get("/health", timeout=10)
            except httpx2.TransportError:
                time.sleep(3)
                continue
            if response.status_code == 200 and response.json() == {"ready": True}:
                break
            time.sleep(3)
        else:
            raise TimeoutError("The temporary Express app did not become ready.")

        if client.post("/check").status_code != 401:
            raise RuntimeError("Expected anonymous access to /check to be rejected.")
        # Never replay a POST whose result is unknown.
        response = client.post(
            "/check" if check_only else "/sync",
            headers={"Authorization": f"Bearer {token}"},
            timeout=180,
        )
        if response.status_code != 200:
            raise RuntimeError(f"Express ingestion failed (HTTP {response.status_code}): {response.text[:300]}")
        result = response.json()
        if check_only:
            if not isinstance(result, dict) or result.get("checked") is not True:
                raise RuntimeError("Blob access was not confirmed.")
            print("Blob list, write, read and delete succeeded. Anonymous access rejected.")
            print("Latest readable image projection:", result.get("projectionLastModified"))
            return {}
        return result


def validate_sync(result: dict[str, list[str]], pdfs: list[Path]) -> None:
    if (
        not isinstance(result, dict)
        or set(result) != {"uploaded", "skipped", "deleted"}
        or not all(isinstance(names, list) and all(isinstance(n, str) for n in names) for names in result.values())
        or sorted(result["uploaded"] + result["skipped"]) != sorted(pdf.name for pdf in pdfs)
        or set(result["deleted"]).intersection(result["uploaded"] + result["skipped"])
    ):
        raise RuntimeError("Express did not confirm the exact PDF corpus. Index unchanged.")
    print(f"{len(result['uploaded'])} uploaded, {len(result['skipped'])} unchanged, {len(result['deleted'])} deleted.")


def apps(group: str) -> dict[str, dict[str, str]]:
    data = json.loads(az("containerapp", "list", "-g", group, "--query", "[].{name:name,tags:tags}"))
    return {app["name"]: app["tags"] or {} for app in data}


def cleanup(group: str, run_id: str, failed: bool) -> None:
    name = f"ca-ingest-{run_id[:20]}"
    targets = apps(group)
    if name not in targets:
        return
    if targets[name].get("ingestion-run") != run_id:
        raise RuntimeError(f"Refusing to remove {name}: owner tag does not match.")
    if failed:
        try:
            az("containerapp", "logs", "show", "-g", group, "-n", name, "--tail", "30", stream=True)
        except subprocess.CalledProcessError:
            print(f"Unable to read logs for {name}.")
    print(f"Removing temporary app {name}.", flush=True)
    az("containerapp", "delete", "-g", group, "-n", name, "--yes", stream=True)


def run_express(check_only: bool) -> None:
    params = deployment_parameters()
    group = os.environ["AZURE_RESOURCE_GROUP"]
    run_id = uuid4().hex
    pdfs, digest = preingest.corpus_manifest(CORPUS.directory)
    with tempfile.TemporaryDirectory() as directory:
        context = Path(directory)
        stage_context(context, pdfs)
        print(f"Building ingestion image for {len(pdfs)} PDFs.", flush=True)
        az(
            "acr", "build", "-r", os.environ["AZURE_CONTAINER_REGISTRY_NAME"],
            "-t", f"cocoarynth-ingestion:{run_id}", "--platform", "linux/amd64", "--no-logs", str(context),
            stream=True,
        )
    if any(tags.get("ingestion-storage") == params["storageAccount"] for tags in apps(group).values()):
        raise RuntimeError("An ingestion app for this storage account already exists.")

    token = secrets.token_hex(32)
    params.update(
        runId=run_id,
        corpusDigest=digest,
        tokenDigest=hashlib.sha256(token.encode()).hexdigest(),
        expiresAt=str(int(time.time()) + 900),
        checkOnly=str(check_only).lower(),
    )
    failed = True
    try:
        print(f"Deploying ca-ingest-{run_id[:20]} in {group}.", flush=True)
        fqdn = json.loads(az(
            "deployment", "group", "create", "-g", group, "-n", f"ingestion-{run_id}",
            "--template-file", str(Path("infra") / "ingestion.bicep"),
            "--parameters", *(f"{key}={value}" for key, value in params.items()),
            "--query", "properties.outputs.fqdn.value",
        ))
        result = invoke(fqdn, token, check_only)
        if not check_only:
            validate_sync(result, pdfs)
        failed = False
    finally:
        cleanup(group, run_id, failed)


def flag(name: str, default: str) -> bool:
    value = os.getenv(name, default).lower()
    if value not in {"true", "false"}:
        raise ValueError(f"{name} must be true or false.")
    return value == "true"


def main() -> None:
    check_only = flag("INGESTION_CHECK_ONLY", "false")
    if not flag("DEPLOY_WEB_APP", "true"):
        if check_only:
            raise ValueError("Express access checks require DEPLOY_WEB_APP=true.")
        preingest.main()
        return

    with preingest.ingestion_service() as service:
        service.index_client.get_service_statistics()
        print("Foundry IQ read access confirmed.", flush=True)
        run_express(check_only)
        if check_only:
            return
        print(f"Rebuilding {CORPUS.index_name}.", flush=True)
        result = preingest.index_corpus(
            service, os.environ["AZURE_STORAGE_ACCOUNT_ID"], os.environ["AZURE_AI_FOUNDRY_ENDPOINT"].rstrip("/")
        )
        if result["indexedItems"] != preingest.EXPECTED_PDF_COUNT:
            raise RuntimeError(f"Expected {preingest.EXPECTED_PDF_COUNT} indexed PDFs, got {result['indexedItems']}.")
        service.create_knowledge_base()
        print(f"{CORPUS.index_name}: {result['indexedItems']} PDFs indexed. Knowledge base ready.")


if __name__ == "__main__":
    main()
