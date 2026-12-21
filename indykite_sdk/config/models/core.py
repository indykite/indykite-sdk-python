"""Typed models for the core Config API resources.

Field names match the wire format (snake_case) of
https://openapi.indykite.com/api-documentation-config.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from indykite_sdk._core.credentials import Credentials
from indykite_sdk._core.models import IKResponseModel
from indykite_sdk.config.models.common import CreateResult, _ETagged
from indykite_sdk.errors import CredentialsError

__all__ = [
    "ApiPermission",
    "Application",
    "ApplicationAgent",
    "ApplicationAgentCredential",
    "ApplicationAgentCredentialCreated",
    "AuditSigning",
    "AuditSigningProvider",
    "AuthorizationPolicy",
    "ConfigStatus",
    "IkgSchemaVersion",
    "KnowledgeQuery",
    "Organization",
    "Project",
    "ProjectError",
    "ServiceAccount",
    "ServiceAccountCredential",
    "ServiceAccountCredentialCreated",
    "ServiceAccountRole",
]

#: API permission grantable to an application agent. Each guards one data-plane API:
#: ``Audit`` the Audit Log API (``/audit/v1``), ``Authorization`` AuthZEN decisions and
#: searches, ``Capture`` the Capture API, ``ContXIQ`` knowledge-query execution,
#: ``EntityMatching`` the Entity Matching API, ``ReadAuthZConfigs`` the AuthZEN policy
#: listing and ``ReadDataSchema`` the Data Schema API.
ApiPermission = Literal[
    "Audit", "Authorization", "Capture", "ContXIQ", "EntityMatching", "ReadAuthZConfigs", "ReadDataSchema"
]

#: Lifecycle status of policies and knowledge queries.
ConfigStatus = Literal["ACTIVE", "INACTIVE", "DRAFT"]

#: IKG schema version of a project; set once at creation (default ``v1``).
#: ``v2`` is available only behind a feature flag.
IkgSchemaVersion = Literal["v1", "v2"]

#: Role of a service account.
ServiceAccountRole = Literal["all_editor", "all_viewer"]

#: Who manages the key that signs a project's audit records.
AuditSigningProvider = Literal["PLATFORM_MANAGED", "CUSTOMER_GCP_KMS", "CUSTOMER_AWS_KMS", "CUSTOMER_AZURE_KEY_VAULT"]


class _AuditedResource(_ETagged):
    id: str | None = None
    name: str | None = None
    display_name: str | None = None
    description: str | None = None
    create_time: str | None = None
    created_by: str | None = None
    update_time: str | None = None
    updated_by: str | None = None


class Organization(_AuditedResource):
    """The organization the service account belongs to."""


class ProjectError(IKResponseModel):
    """Why a project failed to be set up or updated.

    ``code`` identifies the error and never changes its meaning:

    - 1: unable to finish the database setup
    - 2: unable to connect to the database
    - 3: the database is already linked to another project
    - 4: the database does not exist
    - 5: the database does not meet the minimum requirements
    - 6: unable to create the database
    - 7: the database took too long to become ready
    """

    code: int | None = None
    message: str | None = None


class Project(_AuditedResource):
    """A project with its own IKG instance.

    ``error`` is set when the project failed to be set up or updated. The
    project failed only when ``ikg_status`` is ``FAILED``; with ``ACTIVE``, the
    last update failed and the project still uses the previous database.
    """

    organization_id: str | None = None
    project_id: str | None = None
    region: str | None = None
    replica_region: str | None = None
    ikg_size: str | None = None
    ikg_status: str | None = None
    #: One of :data:`IkgSchemaVersion`; cannot change after creation.
    ikg_schema_version: str | None = None
    db_connection: dict[str, Any] | None = None
    error: ProjectError | None = None


class Application(_AuditedResource):
    """An application under a project."""

    organization_id: str | None = None
    project_id: str | None = None


class ApplicationAgent(_AuditedResource):
    """An application agent - the identity your workload authenticates as."""

    organization_id: str | None = None
    project_id: str | None = None
    application_id: str | None = None
    api_permissions: list[str] | None = None


class _CredentialCreated(CreateResult):
    """Base for credential-create responses, which include the one-time credential config."""

    display_name: str | None = None
    expire_time: str | None = None
    kid: str | None = None

    _config_field: ClassVar[str] = ""

    def _config(self) -> dict[str, Any]:
        config = (self.model_extra or {}).get(self._config_field)
        if not isinstance(config, dict):
            raise CredentialsError(
                f"The create response has no '{self._config_field}' object; "
                "the credential JSON is only returned once, at creation."
            )
        return config

    def as_credentials(self) -> Credentials:
        """The newly created credential as ready-to-use :class:`~indykite_sdk.Credentials`.

        Only available on the create response - the platform never returns the
        credential JSON again.
        """
        return Credentials.from_json(self._config())


class ApplicationAgentCredentialCreated(_CredentialCreated):
    """Create response for an application-agent credential; keep it safe, it is shown once."""

    application_agent_id: str | None = None
    _config_field = "application_agent_config"


class ServiceAccountCredentialCreated(_CredentialCreated):
    """Create response for a service-account credential; keep it safe, it is shown once."""

    service_account_id: str | None = None
    _config_field = "service_account_config"


class ApplicationAgentCredential(_ETagged):
    """Metadata of an application-agent credential (the secret itself is never re-readable)."""

    id: str | None = None
    display_name: str | None = None
    kid: str | None = None
    application_agent_id: str | None = None
    application_id: str | None = None
    organization_id: str | None = None
    project_id: str | None = None
    create_time: str | None = None
    created_by: str | None = None
    expire_time: str | None = None


class ServiceAccount(_AuditedResource):
    """A service account for managing configuration at the organization level."""

    organization_id: str | None = None


class ServiceAccountCredential(_ETagged):
    """Metadata of a service-account credential (the secret itself is never re-readable)."""

    id: str | None = None
    display_name: str | None = None
    kid: str | None = None
    service_account_id: str | None = None
    organization_id: str | None = None
    create_time: str | None = None
    created_by: str | None = None
    expire_time: str | None = None


class AuthorizationPolicy(_AuditedResource):
    """A KBAC or CIQ authorization policy; ``policy`` is the JSON policy document as a string."""

    organization_id: str | None = None
    project_id: str | None = None
    policy: str | None = None
    status: str | None = None
    tags: list[str] | None = None


class KnowledgeQuery(_AuditedResource):
    """A knowledge query executed via ContX IQ; ``query`` is the JSON query document as a string."""

    organization_id: str | None = None
    project_id: str | None = None
    query: str | None = None
    status: str | None = None
    policy_id: str | None = None


class AuditSigning(_AuditedResource):
    """An audit-signing configuration: which key signs a project's audit records.

    ``auth_params`` is returned with its **keys only** - every value is blanked
    so the secret material set at create/update time is never read back.
    """

    organization_id: str | None = None
    project_id: str | None = None
    #: One of :data:`AuditSigningProvider`.
    provider: str | None = None
    #: Customer-managed key reference (KMS key / Key Vault key URI); empty for ``PLATFORM_MANAGED``.
    key_resource: str | None = None
    #: Key ID (``kid``) placed in the signature header; empty for ``PLATFORM_MANAGED``.
    kid: str | None = None
    #: Provider credentials, with values masked (``""``) on read.
    auth_params: dict[str, str] | None = None
