"""Config client: CRUD shapes, ETag handling, credential bootstrap, dict resources."""

from __future__ import annotations

import httpx
import pytest

from indykite_sdk import (
    AsyncConfigClient,
    ConfigClient,
    CredentialsError,
    ETagMismatchError,
    RequestValidationError,
)
from indykite_sdk.config import ProjectError
from tests.unit.conftest import sent_json

PROJECT = {
    "id": "gid:project-1",
    "name": "my-project",
    "organization_id": "gid:org-1",
    "region": "europe-west1",
    "ikg_size": "2GB",
}


def test_organization_read_current(make_client, mock_api) -> None:
    """Organization read current."""
    mock_api.respond({"id": "gid:org-1", "name": "acme"})
    client = make_client(ConfigClient)
    org = client.read_current_organization()
    assert mock_api.last.method == "GET"
    assert mock_api.last.url.path == "/configs/v1/organizations/current"
    assert mock_api.last.headers["Authorization"] == "Bearer service-account-token-value"
    assert org.id == "gid:org-1"


def test_project_crud_list_params(make_client, mock_api) -> None:
    """Project crud list params."""
    mock_api.respond({"data": [PROJECT]})
    client = make_client(ConfigClient)
    projects = client.list_projects("gid:org-1", search="my")
    assert mock_api.last.url.path == "/configs/v1/projects"
    assert dict(mock_api.last.url.params) == {"organization_id": "gid:org-1", "search": "my"}
    assert projects[0].region == "europe-west1"


def test_project_crud_create_drops_none_and_captures_etag(make_client, mock_api) -> None:
    """Project crud create drops none and captures etag."""
    mock_api.respond(httpx.Response(201, json={"id": "gid:project-1"}, headers={"ETag": "etag-1"}))
    client = make_client(ConfigClient)
    created = client.create_project("my-project", "gid:org-1", "europe-west1", description="demo")
    assert sent_json(mock_api.last) == {
        "name": "my-project",
        "organization_id": "gid:org-1",
        "region": "europe-west1",
        "description": "demo",
    }
    assert created.id == "gid:project-1"
    assert created.etag == "etag-1"


def test_project_crud_read_captures_etag(make_client, mock_api) -> None:
    """Project crud read captures etag."""
    mock_api.respond(httpx.Response(200, json=PROJECT, headers={"ETag": "etag-2"}))
    client = make_client(ConfigClient)
    project = client.read_project("gid:project-1")
    assert mock_api.last.url.path == "/configs/v1/projects/gid:project-1"
    assert project.etag == "etag-2"


def test_project_crud_update_sends_if_match(make_client, mock_api) -> None:
    """Project crud update sends if match."""
    mock_api.respond(httpx.Response(200, json={"id": "gid:project-1"}, headers={"ETag": "etag-3"}))
    client = make_client(ConfigClient)
    updated = client.update_project("gid:project-1", etag="etag-2", display_name="My Project")
    assert mock_api.last.method == "PUT"
    assert mock_api.last.headers["If-Match"] == "etag-2"
    assert sent_json(mock_api.last) == {"display_name": "My Project"}
    assert updated.etag == "etag-3"


def test_project_crud_delete_sends_if_match(make_client, mock_api) -> None:
    """Project crud delete sends if match."""
    client = make_client(ConfigClient)
    client.delete_project("gid:project-1", etag="etag-2")
    assert mock_api.last.method == "DELETE"
    assert mock_api.last.headers["If-Match"] == "etag-2"


@pytest.mark.parametrize("etag", ["", None])
def test_update_and_delete_without_etag_are_client_side_errors(make_client, mock_api, etag: object) -> None:
    """Update and delete without etag are client side errors."""
    client = make_client(ConfigClient)
    with pytest.raises(RequestValidationError, match="etag is required"):
        client.update_project("gid:project-1", etag=etag, display_name="x")
    with pytest.raises(RequestValidationError, match="etag is required"):
        client.delete_project("gid:project-1", etag=etag)
    assert mock_api.requests == []


def test_project_crud_stale_etag_maps_to_etag_mismatch(make_client, mock_api) -> None:
    """Project crud stale etag maps to etag mismatch."""
    mock_api.respond((412, {"message": "Precondition Failed", "errors": ["update failed: precondition failed"]}))
    client = make_client(ConfigClient)
    with pytest.raises(ETagMismatchError) as exc_info:
        client.update_project("gid:project-1", etag="stale", display_name="x")
    assert exc_info.value.errors == ["update failed: precondition failed"]


def test_application_agents_create_body(make_client, mock_api) -> None:
    """Application agents create body."""
    client = make_client(ConfigClient)
    client.create_application_agent("my-agent", "gid:app-1", ["Authorization", "Capture"])
    assert mock_api.last.url.path == "/configs/v1/application-agents"
    assert sent_json(mock_api.last) == {
        "name": "my-agent",
        "application_id": "gid:app-1",
        "api_permissions": ["Authorization", "Capture"],
    }


def test_application_agents_update_permissions(make_client, mock_api) -> None:
    """Application agents update permissions."""
    client = make_client(ConfigClient)
    client.update_application_agent("gid:agent-1", etag="e", api_permissions=["ContXIQ"])
    assert sent_json(mock_api.last) == {"api_permissions": ["ContXIQ"]}


def test_credentials_create_app_agent_credential_bootstrap(make_client, mock_api) -> None:
    """Credentials create app agent credential bootstrap."""
    mock_api.respond(
        httpx.Response(
            201,
            json={
                "id": "gid:cred-1",
                "kid": "kid-1",
                "application_agent_id": "gid:agent-1",
                "application_agent_config": {
                    "appAgentId": "gid:agent-1",
                    "appSpaceId": "gid:project-1",
                    "token": "fresh-agent-token",
                },
            },
            headers={"ETag": "etag-1"},
        )
    )
    client = make_client(ConfigClient)
    created = client.create_application_agent_credential("gid:agent-1", expire_time="2027-01-01T00:00:00Z")
    assert sent_json(mock_api.last) == {
        "application_agent_id": "gid:agent-1",
        "expire_time": "2027-01-01T00:00:00Z",
    }
    credentials = created.as_credentials()
    assert credentials.token == "fresh-agent-token"
    assert credentials.app_agent_id == "gid:agent-1"


def test_credentials_as_credentials_missing_config_raises(make_client, mock_api) -> None:
    """Credentials as credentials missing config raises."""
    mock_api.respond(httpx.Response(201, json={"id": "gid:cred-1"}))
    client = make_client(ConfigClient)
    created = client.create_application_agent_credential("gid:agent-1")
    with pytest.raises(CredentialsError, match="application_agent_config"):
        created.as_credentials()


def test_credentials_create_service_account_credential(make_client, mock_api) -> None:
    """Credentials create service account credential."""
    mock_api.respond(
        httpx.Response(
            201,
            json={
                "id": "gid:cred-2",
                "service_account_id": "gid:sa-1",
                "service_account_config": {"serviceAccountId": "gid:sa-1", "token": "fresh-sa-token"},
            },
        )
    )
    client = make_client(ConfigClient)
    created = client.create_service_account_credential("gid:sa-1")
    assert created.as_credentials().token == "fresh-sa-token"


def test_credentials_have_no_update_method() -> None:
    """Credentials have no update method."""
    assert not hasattr(ConfigClient, "update_application_agent_credential")
    assert not hasattr(ConfigClient, "update_service_account_credential")


def test_authorization_policies_list_filters(make_client, mock_api) -> None:
    """Authorization policies list filters."""
    client = make_client(ConfigClient)
    client.list_authorization_policies("gid:project-1", policy_type="kbac", full_fetch=True)
    assert dict(mock_api.last.url.params) == {
        "project_id": "gid:project-1",
        "type": "kbac",
        "full_fetch": "true",
    }


def test_authorization_policies_full_fetch_false_omitted(make_client, mock_api) -> None:
    """Authorization policies full fetch false omitted."""
    client = make_client(ConfigClient)
    client.list_authorization_policies("gid:project-1")
    assert dict(mock_api.last.url.params) == {"project_id": "gid:project-1"}


def test_authorization_policies_create_body(make_client, mock_api) -> None:
    """Authorization policies create body."""
    client = make_client(ConfigClient)
    client.create_authorization_policy(
        "drivers", "gid:project-1", '{"meta": {"policyVersion": "2.0-kbac"}}', "ACTIVE", tags=["fleet"]
    )
    assert sent_json(mock_api.last) == {
        "name": "drivers",
        "project_id": "gid:project-1",
        "policy": '{"meta": {"policyVersion": "2.0-kbac"}}',
        "status": "ACTIVE",
        "tags": ["fleet"],
    }


def test_audit_signing_list_params(make_client, mock_api) -> None:
    """Audit signing list params."""
    mock_api.respond({"data": [{"id": "gid:audit-1", "name": "signing", "provider": "PLATFORM_MANAGED"}]})
    client = make_client(ConfigClient)
    configs = client.list_audit_signings("gid:project-1", full_fetch=True, search="sign")
    assert mock_api.last.url.path == "/configs/v1/audit-signings"
    assert dict(mock_api.last.url.params) == {"project_id": "gid:project-1", "full_fetch": "true", "search": "sign"}
    assert configs[0].provider == "PLATFORM_MANAGED"


def test_audit_signing_create_defaults_to_platform_managed(make_client, mock_api) -> None:
    """Audit signing create defaults to platform managed."""
    mock_api.respond(httpx.Response(201, json={"id": "gid:audit-1"}, headers={"ETag": "etag-1"}))
    client = make_client(ConfigClient)
    created = client.create_audit_signing("signing", "gid:project-1")
    assert mock_api.last.method == "POST"
    assert mock_api.last.url.path == "/configs/v1/audit-signings"
    assert sent_json(mock_api.last) == {
        "name": "signing",
        "project_id": "gid:project-1",
        "provider": "PLATFORM_MANAGED",
    }
    assert created.id == "gid:audit-1"
    assert created.etag == "etag-1"


def test_audit_signing_create_customer_managed_body(make_client, mock_api) -> None:
    """Audit signing create customer managed body."""
    client = make_client(ConfigClient)
    client.create_audit_signing(
        "signing",
        "gid:project-1",
        provider="CUSTOMER_GCP_KMS",
        key_resource="projects/p/locations/l/keyRings/r/cryptoKeys/k/cryptoKeyVersions/1",
        kid="gcp-key-1",
        auth_params={"service_account_json": "{...}"},
        display_name="GCP signing",
    )
    assert sent_json(mock_api.last) == {
        "name": "signing",
        "project_id": "gid:project-1",
        "provider": "CUSTOMER_GCP_KMS",
        "key_resource": "projects/p/locations/l/keyRings/r/cryptoKeys/k/cryptoKeyVersions/1",
        "kid": "gcp-key-1",
        "auth_params": {"service_account_json": "{...}"},
        "display_name": "GCP signing",
    }


def test_audit_signing_read_masks_auth_params(make_client, mock_api) -> None:
    """Audit signing read masks auth params."""
    mock_api.respond(
        httpx.Response(
            200,
            json={
                "id": "gid:audit-1",
                "name": "signing",
                "provider": "CUSTOMER_AWS_KMS",
                "key_resource": "arn:aws:kms:eu-west-1:123:key/abc",
                "kid": "aws-key-1",
                "auth_params": {"access_key_id": "", "secret_access_key": ""},
            },
            headers={"ETag": "etag-2"},
        )
    )
    client = make_client(ConfigClient)
    config = client.read_audit_signing("gid:audit-1")
    assert mock_api.last.url.path == "/configs/v1/audit-signings/gid:audit-1"
    assert config.provider == "CUSTOMER_AWS_KMS"
    assert config.kid == "aws-key-1"
    assert config.auth_params == {"access_key_id": "", "secret_access_key": ""}
    assert config.etag == "etag-2"


def test_audit_signing_update_and_delete_send_if_match(make_client, mock_api) -> None:
    """Audit signing update and delete send if match."""
    mock_api.respond({"id": "gid:audit-1"}, httpx.Response(204))
    client = make_client(ConfigClient)
    client.update_audit_signing("gid:audit-1", etag="etag-2", provider="PLATFORM_MANAGED", description="rotated")
    assert mock_api.last.method == "PUT"
    assert mock_api.last.headers["If-Match"] == "etag-2"
    assert sent_json(mock_api.last) == {"provider": "PLATFORM_MANAGED", "description": "rotated"}
    client.delete_audit_signing("gid:audit-1", etag="etag-2")
    assert mock_api.last.method == "DELETE"
    assert mock_api.last.url.path == "/configs/v1/audit-signings/gid:audit-1"
    assert mock_api.last.headers["If-Match"] == "etag-2"


def test_dict_resources_event_sink_body_passthrough(make_client, mock_api) -> None:
    """Dict resources event sink body passthrough."""
    body = {"name": "sink", "project_id": "gid:project-1", "provider": {"kafka": {"brokers": ["b:9092"]}}}
    client = make_client(ConfigClient)
    client.create_event_sink(body)
    assert mock_api.last.url.path == "/configs/v1/event-sinks"
    assert sent_json(mock_api.last) == body


def test_dict_resources_read_keeps_unknown_fields(make_client, mock_api) -> None:
    """Dict resources read keeps unknown fields."""
    mock_api.respond({"id": "gid:sink-1", "name": "sink", "provider": {"kafka": {}}, "routes": []})
    client = make_client(ConfigClient)
    sink = client.read_event_sink("gid:sink-1")
    assert sink.name == "sink"
    assert sink.field("provider") == {"kafka": {}}
    assert sink.field("missing", "fallback") == "fallback"


def test_dict_resources_mcp_server_list(make_client, mock_api) -> None:
    """Dict resources mcp server list."""
    mock_api.respond({"data": [{"id": "gid:mcp-1", "enabled": True}]})
    client = make_client(ConfigClient)
    servers = client.list_mcp_servers("gid:project-1")
    assert servers[0].field("enabled") is True


async def test_async_config_lifecycle(make_async_client, mock_api) -> None:
    """Async config lifecycle."""
    mock_api.respond(httpx.Response(201, json={"id": "gid:app-1"}, headers={"ETag": "e1"}))
    mock_api.respond(httpx.Response(200, json={"id": "gid:app-1", "name": "my-app"}, headers={"ETag": "e1"}))
    mock_api.respond(httpx.Response(200, json={"id": "gid:app-1"}, headers={"ETag": "e2"}))
    mock_api.respond({"id": "gid:app-1"})
    async with make_async_client(AsyncConfigClient) as client:
        created = await client.create_application("my-app", "gid:project-1")
        read = await client.read_application(created.id)
        updated = await client.update_application(created.id, etag=read.etag, display_name="My App")
        await client.delete_application(created.id, etag=updated.etag)
    assert [request.method for request in mock_api.requests] == ["POST", "GET", "PUT", "DELETE"]
    assert mock_api.requests[3].headers["If-Match"] == "e2"


PROJECT_SCOPED_READS = [
    ("read_application", "/applications"),
    ("read_application_agent", "/application-agents"),
    ("read_authorization_policy", "/authorization-policies"),
    ("read_knowledge_query", "/knowledge-queries"),
    ("read_audit_signing", "/audit-signings"),
    ("read_event_sink", "/event-sinks"),
    ("read_external_data_resolver", "/external-data-resolvers"),
    ("read_token_introspect", "/token-introspects"),
    ("read_trust_score_profile", "/trust-score-profiles"),
    ("read_entity_matching_pipeline", "/entity-matching-pipelines"),
    ("read_mcp_server", "/mcp-servers"),
]


@pytest.mark.parametrize(("method", "path"), PROJECT_SCOPED_READS)
def test_read_by_name_sends_project_id_and_version(make_client, mock_api, method: str, path: str) -> None:
    """Read by name sends project id and version."""
    client = make_client(ConfigClient)
    getattr(client, method)("my-config", project_id="gid:project-1", version=3)
    assert mock_api.last.url.path == f"/configs/v1{path}/my-config"
    assert dict(mock_api.last.url.params) == {"project_id": "gid:project-1", "version": "3"}


@pytest.mark.parametrize(("method", "path"), PROJECT_SCOPED_READS)
def test_read_by_id_sends_no_query(make_client, mock_api, method: str, path: str) -> None:
    """Read by id sends no query."""
    client = make_client(ConfigClient)
    getattr(client, method)("gid:config-1")
    assert not mock_api.last.url.params


async def test_async_read_service_account_version(make_async_client, mock_api) -> None:
    """Async read service account version."""
    async with make_async_client(AsyncConfigClient) as client:
        await client.read_service_account("my-sa", version=2)
    assert mock_api.last.url.path == "/configs/v1/service-accounts/my-sa"
    assert dict(mock_api.last.url.params) == {"version": "2"}


def test_list_mcp_servers_filters(make_client, mock_api) -> None:
    """List mcp servers filters."""
    mock_api.respond({"data": []})
    make_client(ConfigClient).list_mcp_servers("gid:project-1", full_fetch=True, search="mcp")
    assert dict(mock_api.last.url.params) == {"project_id": "gid:project-1", "full_fetch": "true", "search": "mcp"}


def test_update_project_db_connection(make_client, mock_api) -> None:
    """Update project db connection."""
    connection = {"url": "neo4j+s://db.example.com", "username": "neo4j", "password": "secret"}
    make_client(ConfigClient).update_project("gid:project-1", etag="e1", db_connection=connection)
    assert sent_json(mock_api.last) == {"db_connection": connection}


async def test_delete_returns_deleted_id(make_client, make_async_client, mock_api) -> None:
    """Delete returns deleted id."""
    mock_api.respond({"id": "gid:app-1"}, {"id": "gid:app-2"})
    assert make_client(ConfigClient).delete_application("gid:app-1", etag="e1").id == "gid:app-1"
    async with make_async_client(AsyncConfigClient) as client:
        assert (await client.delete_application("gid:app-2", etag="e1")).id == "gid:app-2"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("delete_application_agent_credential", "/application-agent-credentials"),
        ("delete_service_account_credential", "/service-account-credentials"),
    ],
)
def test_credential_deletes_send_no_if_match(make_client, mock_api, method: str, path: str) -> None:
    """Credential deletes send no if match."""
    mock_api.respond({"id": "gid:cred-1"})
    result = getattr(make_client(ConfigClient), method)("gid:cred-1")
    assert mock_api.last.method == "DELETE"
    assert mock_api.last.url.path == f"/configs/v1{path}/gid:cred-1"
    assert "If-Match" not in mock_api.last.headers
    assert result.id == "gid:cred-1"


def test_updates_require_spec_required_fields() -> None:
    """Updates require spec required fields."""
    import inspect

    policy = inspect.signature(ConfigClient.update_authorization_policy).parameters
    query = inspect.signature(ConfigClient.update_knowledge_query).parameters
    for parameters, required in ((policy, ("policy", "status")), (query, ("query", "status", "policy_id"))):
        assert all(parameters[name].default is inspect.Parameter.empty for name in required)


def test_service_account_model_has_no_role() -> None:
    """Service account model has no role."""
    from indykite_sdk.config.models import ServiceAccount

    assert "role" not in ServiceAccount.model_fields


def test_ids_are_encoded_as_one_path_segment(make_client, mock_api) -> None:
    """Ids are encoded as one path segment."""
    client = make_client(ConfigClient)
    client.read_application("a/b?c", project_id="gid:project-1")
    client.update_application("a/b?c", etag="e1", display_name="Renamed")
    client.delete_application("a/b?c", etag="e1")
    client.delete_application_agent_credential("gid:cred/1")
    assert [request.url.raw_path for request in mock_api.requests] == [
        b"/configs/v1/applications/a%2Fb%3Fc?project_id=gid%3Aproject-1",
        b"/configs/v1/applications/a%2Fb%3Fc",
        b"/configs/v1/applications/a%2Fb%3Fc",
        b"/configs/v1/application-agent-credentials/gid:cred%2F1",
    ]


def test_create_result_has_update_fields(make_client, mock_api) -> None:
    """Create result has update fields."""
    mock_api.respond(
        httpx.Response(201, json={"id": "gid:app-1", "update_time": "2026-10-09T10:00:00Z", "updated_by": "gid:sa-1"})
    )
    created = make_client(ConfigClient).create_application("my-app", "gid:project-1")
    assert (created.update_time, created.updated_by) == ("2026-10-09T10:00:00Z", "gid:sa-1")


@pytest.mark.parametrize("version", ["v1", "v2"])
async def test_create_project_sends_ikg_schema_version(make_client, make_async_client, mock_api, version) -> None:
    """ikg_schema_version is sent on create by both clients."""
    mock_api.respond(
        httpx.Response(201, json={"id": "gid:project-1"}), httpx.Response(201, json={"id": "gid:project-2"})
    )
    make_client(ConfigClient).create_project("my-project", "gid:org-1", "europe-west1", ikg_schema_version=version)
    async with make_async_client(AsyncConfigClient) as client:
        await client.create_project("my-project", "gid:org-1", "europe-west1", ikg_schema_version=version)
    for request in mock_api.requests:
        assert sent_json(request)["ikg_schema_version"] == version


def test_read_project_parses_ikg_schema_version(make_client, mock_api) -> None:
    """The project's IKG schema version is a typed field."""
    mock_api.respond({**PROJECT, "ikg_schema_version": "v1"})
    project = make_client(ConfigClient).read_project("gid:project-1")
    assert project.ikg_schema_version == "v1"


def test_read_project_parses_error(make_client, mock_api) -> None:
    """A failed project setup comes back as a typed error; no error means None."""
    mock_api.respond(
        {**PROJECT, "ikg_status": "FAILED", "error": {"code": 4, "message": "the database does not exist"}}
    )
    project = make_client(ConfigClient).read_project("gid:project-1")
    assert isinstance(project.error, ProjectError)
    assert (project.error.code, project.error.message) == (4, "the database does not exist")
    mock_api.respond(PROJECT)
    assert make_client(ConfigClient).read_project("gid:project-1").error is None
