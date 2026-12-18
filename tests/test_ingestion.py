import hashlib
import time
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from fastapi.testclient import TestClient

from scripts import ingestion_api, preingest, run_ingestion

AUTH = {"Authorization": "Bearer test-value"}


@pytest.fixture
def container(monkeypatch):
    monkeypatch.setenv("AZURE_CLIENT_ID", "client")
    monkeypatch.setenv("AZURE_STORAGE_ACCOUNT_NAME", "store")
    monkeypatch.setenv("INGESTION_TOKEN_DIGEST", hashlib.sha256(b"test-value").hexdigest())
    monkeypatch.setenv("INGESTION_EXPIRES_AT", str(int(time.time()) + 300))
    monkeypatch.setenv("INGESTION_CORPUS_DIGEST", "different")
    monkeypatch.setenv("INGESTION_CHECK_ONLY", "True")
    monkeypatch.setattr(ingestion_api, "ManagedIdentityCredential", MagicMock())
    client = MagicMock()
    monkeypatch.setattr(ingestion_api, "ContainerClient", client)
    return client.return_value.__enter__.return_value


def test_check_only_rejects_unauthorized_requests_and_never_syncs(container, monkeypatch):
    with TestClient(ingestion_api.create_app()) as api:
        assert api.get("/health").status_code == 200
        assert api.post("/check").status_code == 401
        assert api.post("/check", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert api.post("/sync", headers=AUTH).status_code == 404
        assert not container.mock_calls
        container.download_blob.return_value.readall.return_value = b"check"
        assert api.post("/check", headers=AUTH).json() == {"checked": True, "projectionLastModified": None}
        name = container.upload_blob.call_args.args[0]
        assert name.endswith(".txt")
        container.delete_blob.assert_called_once_with(name)
    monkeypatch.setenv("INGESTION_EXPIRES_AT", "1")
    with TestClient(ingestion_api.create_app()) as api:
        assert api.post("/check", headers=AUTH).status_code == 401
    container.upload_blob.assert_called_once()


def test_sync_requires_matching_contents_before_touching_storage(container, monkeypatch):
    monkeypatch.setenv("INGESTION_CHECK_ONLY", "false")
    with TestClient(ingestion_api.create_app()) as api:
        assert api.post("/sync", headers=AUTH).status_code == 409
        assert not container.mock_calls
    pdfs, digest = preingest.corpus_manifest(run_ingestion.CORPUS.directory)
    monkeypatch.setenv("INGESTION_CORPUS_DIGEST", digest)
    with TestClient(ingestion_api.create_app()) as api:
        assert api.post("/sync").status_code == 401
        result = api.post("/sync", headers=AUTH).json()
    assert sorted(result["uploaded"]) == sorted(path.name for path in pdfs)
    container.acquire_lease.return_value.release.assert_called_once()


def test_check_reads_the_newest_projection(container):
    updated = datetime.now(UTC)
    container.list_blobs.return_value = [SimpleNamespace(name="image.jpg", last_modified=updated)]
    container.download_blob.return_value.readall.return_value = b"check"
    with TestClient(ingestion_api.create_app()) as api:
        assert api.post("/check", headers=AUTH).json()["projectionLastModified"] == updated.isoformat()
    container.download_blob.assert_called_with("image.jpg", offset=0, length=1)


def test_staging_preserves_only_required_files_and_rejects_partial_or_duplicate_corpus(tmp_path):
    files, digest = preingest.corpus_manifest(run_ingestion.CORPUS.directory)
    run_ingestion.stage_context(tmp_path, files)
    staged = tmp_path / "data" / "cocoarynth" / "documents"
    assert preingest.corpus_manifest(staged)[1] == digest
    assert {path.name for path in tmp_path.iterdir()} == {"app", "scripts", "Dockerfile", "data"}
    first, second = (tmp_path / path.relative_to(run_ingestion.ROOT) for path in files[:2])
    first.unlink()
    with pytest.raises(ValueError):
        preingest.corpus_manifest(staged)
    (staged / second.name).write_bytes(b"duplicate")
    with pytest.raises(ValueError):
        preingest.corpus_manifest(staged)


@pytest.mark.parametrize("mode", ["check", "timeout", "partial", "cleanup-error", "full"])
def test_hook_only_indexes_after_verified_sync_and_cleanup(monkeypatch, mode):
    monkeypatch.setenv("INGESTION_CHECK_ONLY", str(mode == "check"))
    monkeypatch.setenv("DEPLOY_WEB_APP", "true")
    monkeypatch.setenv("AZURE_RESOURCE_GROUP", "rg")
    monkeypatch.setenv("AZURE_CONTAINER_REGISTRY_NAME", "registry")
    monkeypatch.setenv("AZURE_STORAGE_ACCOUNT_ID", "id")
    monkeypatch.setenv("AZURE_AI_FOUNDRY_ENDPOINT", "https://foundry.example")
    service = MagicMock()
    monkeypatch.setattr(preingest, "ingestion_service", MagicMock(return_value=service))
    index = Mock(return_value={"indexedItems": 55})
    monkeypatch.setattr(preingest, "index_corpus", index)
    monkeypatch.setattr(run_ingestion, "deployment_parameters", lambda: {"storageAccount": "store"})
    monkeypatch.setattr(run_ingestion, "apps", lambda group: {})
    monkeypatch.setattr(run_ingestion, "az", Mock(return_value='"host"'))
    names = [pdf.name for pdf in run_ingestion.CORPUS.directory.rglob("*.pdf")]
    if mode == "partial":
        names[-1] = names[0]
    invoke = Mock(return_value={"uploaded": [], "skipped": names, "deleted": []})
    if mode == "timeout":
        invoke.side_effect = TimeoutError
    monkeypatch.setattr(run_ingestion, "invoke", invoke)
    cleanup = Mock(side_effect=RuntimeError if mode == "cleanup-error" else None)
    monkeypatch.setattr(run_ingestion, "cleanup", cleanup)
    if mode in {"check", "full"}:
        run_ingestion.main()
    else:
        with pytest.raises((TimeoutError, RuntimeError)):
            run_ingestion.main()
    invoke.assert_called_once()
    cleanup.assert_called_once()
    assert index.call_count == (mode == "full")
    client = service.__enter__.return_value
    client.blob_service.get_container_client.assert_not_called()
    assert client.create_knowledge_base.call_count == (mode == "full")


def test_cleanup_never_deletes_another_run_or_web(monkeypatch):
    az = Mock()
    monkeypatch.setattr(run_ingestion, "az", az)
    tags = {"ca-ingest-abc": {"ingestion-run": "different"}, "web": {"ingestion-run": "abc"}}
    monkeypatch.setattr(run_ingestion, "apps", lambda group: tags)
    with pytest.raises(RuntimeError, match="owner"):
        run_ingestion.cleanup("rg", "abc", False)
    az.assert_not_called()
    tags["ca-ingest-abc"]["ingestion-run"] = "abc"
    run_ingestion.cleanup("rg", "abc", False)
    az.assert_called_once_with("containerapp", "delete", "-g", "rg", "-n", "ca-ingest-abc", "--yes", stream=True)


def test_local_hook_uses_and_closes_the_provisioner_clients(monkeypatch):
    monkeypatch.setenv("DEPLOY_WEB_APP", "false")
    monkeypatch.setenv("INGESTION_CHECK_ONLY", "false")
    monkeypatch.setenv("AZURE_STORAGE_ACCOUNT_NAME", "store")
    monkeypatch.setenv("AZURE_STORAGE_ACCOUNT_ID", "id")
    monkeypatch.setenv("AZURE_AI_FOUNDRY_ENDPOINT", "https://foundry.example")
    monkeypatch.setenv("FOUNDRY_IQ_SEARCH_ENDPOINT", "https://search.example")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://openai.example")
    service = Mock()
    monkeypatch.setattr(preingest, "FoundryIqService", Mock(return_value=service))
    ingest = Mock(return_value={"uploaded": [], "skipped": [], "deleted": [], "indexedItems": 0})
    monkeypatch.setattr(preingest, "ingest_corpora", ingest)
    run_ingestion.main()
    ingest.assert_called_once_with(service, service.blob_service, "id", "https://foundry.example")
    service.blob_service.close.assert_called_once()
    service.index_client.close.assert_called_once()


def test_running_indexer_blocks_purge(monkeypatch):
    service = Mock()
    indexers = Mock()
    indexers.get_indexer_status.return_value.last_result.status = "inProgress"
    monkeypatch.setattr(preingest, "SearchIndexerClient", Mock(return_value=indexers))
    clear = Mock()
    monkeypatch.setattr(preingest, "clear_index_documents", clear)
    with pytest.raises(RuntimeError, match="already running"):
        preingest.index_corpus(service, "id", "https://foundry.example")
    clear.assert_not_called()
