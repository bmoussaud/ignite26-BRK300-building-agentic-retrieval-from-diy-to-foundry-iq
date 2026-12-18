"""One short-lived, explicitly triggered Blob synchronization for the Express hook."""

import hashlib
import os
import secrets
import time
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

from azure.core.exceptions import HttpResponseError
from azure.identity import ManagedIdentityCredential
from azure.storage.blob import ContainerClient
from fastapi import FastAPI, Header, HTTPException

from scripts.preingest import COCOARYNTH_CORPUS, corpus_manifest, sync_blob_corpus


def create_app() -> FastAPI:
    client_id = os.environ["AZURE_CLIENT_ID"]
    account = os.environ["AZURE_STORAGE_ACCOUNT_NAME"]
    token_digest = os.environ["INGESTION_TOKEN_DIGEST"]
    expires_at = int(os.environ["INGESTION_EXPIRES_AT"])
    expected = os.environ["INGESTION_CORPUS_DIGEST"]
    mode = os.environ["INGESTION_CHECK_ONLY"].lower()
    if not all((client_id, account, token_digest, expected)) or mode not in {"true", "false"}:
        raise ValueError("Incomplete ingestion configuration.")

    api = FastAPI(openapi_url=None)

    @contextmanager
    def authorized_container(authorization: str | None) -> Iterator[ContainerClient]:
        scheme, _, token = (authorization or "").partition(" ")
        if (
            scheme.lower() != "bearer"
            or not token
            or time.time() >= expires_at
            or not secrets.compare_digest(hashlib.sha256(token.encode()).hexdigest(), token_digest)
        ):
            raise HTTPException(401, "Invalid or expired ingestion token.")
        with ManagedIdentityCredential(client_id=client_id) as credential, ContainerClient(
            f"https://{account}.blob.core.windows.net",
            COCOARYNTH_CORPUS.container_name,
            credential=credential,
            connection_timeout=5,
            read_timeout=10,
            retry_total=1,
            initial_backoff=1,
        ) as container:
            yield container

    @api.get("/health")
    def health() -> dict[str, bool]:
        return {"ready": True}

    @api.post("/check")
    def check(authorization: str | None = Header(None)) -> dict[str, bool | str | None]:
        with authorized_container(authorization) as container:
            next(iter(container.list_blobs()), None)
            name = f"ingestion-check-{uuid4().hex}.txt"
            container.upload_blob(name, b"check", overwrite=False)
            try:
                if container.download_blob(name).readall() != b"check":
                    raise HTTPException(502, "Blob read-back failed.")
            finally:
                container.delete_blob(name)
            with ContainerClient(
                f"https://{account}.blob.core.windows.net",
                COCOARYNTH_CORPUS.extracted_images_container_name,
                credential=container.credential,
                connection_timeout=5,
                read_timeout=10,
                retry_total=1,
            ) as images:
                latest = max(images.list_blobs(), key=lambda blob: blob.last_modified, default=None)
                if latest and not images.download_blob(latest.name, offset=0, length=1).readall():
                    raise HTTPException(502, "Empty image projection.")
        return {"checked": True, "projectionLastModified": latest.last_modified.isoformat() if latest else None}

    if mode == "true":
        return api

    @api.post("/sync")
    def sync(authorization: str | None = Header(None)) -> dict[str, list[str]]:
        with authorized_container(authorization) as container:
            directory = COCOARYNTH_CORPUS.directory
            _, actual = corpus_manifest(directory)
            if actual != expected:
                raise HTTPException(409, "Unexpected PDF corpus.")
            # Coordinate even across two hooks racing to deploy separate apps.
            try:
                lease = container.acquire_lease(lease_duration=60)
            except HttpResponseError as error:
                if error.status_code == 409:
                    raise HTTPException(409, "Another synchronization is running.") from error
                raise
            started = renewed = time.monotonic()

            def before_write() -> None:
                nonlocal renewed
                now = time.monotonic()
                if now - started >= 160 or time.time() >= expires_at:
                    raise HTTPException(504, "Synchronization time budget exhausted.")
                if now - renewed >= 25:
                    lease.renew()
                    renewed = now

            try:
                return sync_blob_corpus(container, directory, before_write=before_write)
            finally:
                lease.release()

    return api
