"""Models for the Capture API (``/capture/v1``).

Spec: https://openapi.indykite.com/v1/capture.yaml
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Self

from pydantic import Field, model_validator

from indykite_sdk._core.models import IKModel, IKResponseModel

__all__ = [
    "BaseProperty",
    "LOCATION_DEFAULT",
    "LOCATION_GLOBAL",
    "BatchResult",
    "BatchResults",
    "DeleteNodeProperties",
    "DeleteNodePropertyMetadata",
    "DeleteRelationshipProperties",
    "Metadata",
    "NodeIdValue",
    "NodeRef",
    "Property",
    "PropertyValue",
    "Relationship",
    "UpsertNode",
]

#: A capture property value: string, number, boolean, or an array of those.
PropertyValue = str | int | float | bool | list[str | int | float | bool]

#: The value of the ``id_key`` property that identifies a node with IKG schema
#: ``v2``. It keeps its JSON type: a string, a number or a boolean.
NodeIdValue = str | bool | int | float

_ExternalId = Annotated[str, Field(max_length=256)]
_IdKey = Annotated[str, Field(max_length=128)]
_NodeType = Annotated[str, Field(min_length=2, max_length=64)]
_Location = Annotated[str, Field(min_length=2, max_length=32)]
_PropertyType = Annotated[str, Field(max_length=128)]

#: Every batch endpoint accepts at most this many items per request.
MAX_BATCH_SIZE = 250

#: The :attr:`BatchResults.by_location` key for entries without a location.
#: It is reserved: a node ``location`` must not use it.
LOCATION_DEFAULT = "__default"

#: The location of the global database of a composite IKG. In
#: :attr:`BatchResults.by_location` it holds the global nodes, the node proxies,
#: and the relationships between nodes of different locations.
LOCATION_GLOBAL = "global"


_V1_OR_V2 = "a node needs external_id (IKG schema v1) or {v2} (IKG schema v2)"
_NO_V2_LOCATION = "location is not supported for a node identified by id_key (IKG schema v2)"


class _NodeMatch(IKModel):
    """Validates a node identified by ``external_id``, or by ``id_key`` and ``id_value``."""

    external_id: _ExternalId | None = None
    id_key: _IdKey | None = None
    id_value: NodeIdValue | None = None
    location: _Location | None = None

    @model_validator(mode="after")
    def _check_identifier(self) -> Self:
        if self.external_id:
            return self
        if not self.id_key or self.id_value is None:
            raise ValueError(_V1_OR_V2.format(v2="both id_key and id_value"))
        if self.location is not None:
            raise ValueError(_NO_V2_LOCATION)
        return self


class Metadata(IKModel):
    """Provenance metadata attached to a single property value."""

    assurance_level: Literal[1, 2, 3] | None = None
    verified_time: str | None = None
    source: str | None = None
    custom_metadata: dict[str, Any] | None = None


class BaseProperty(IKModel):
    """A relationship property: a direct ``value`` or an ``external_value`` reference, without metadata."""

    type: _PropertyType
    value: PropertyValue | None = None
    external_value: str | None = None


class Property(IKModel):
    """A typed property with either a direct ``value`` or an ``external_value`` reference."""

    type: _PropertyType
    value: PropertyValue | None = None
    external_value: str | None = None
    metadata: Metadata | None = None


class NodeRef(_NodeMatch):
    """A reference to an existing node.

    With IKG schema ``v1`` a node is identified by ``external_id`` and
    ``type``. With IKG schema ``v2`` it is identified by ``type``, ``id_key``
    (the name of the identifying property) and ``id_value`` (its value), and
    ``external_id`` is left empty. A reference needs one of the two complete
    identifiers, and a ``v2`` reference cannot have a ``location``.

    On a composite IKG, ``location`` routes the node to the database of that
    location. A relationship has no location of its own: it lives in the
    database of its source and target nodes when both have the same location,
    and in the global database when they differ.
    """

    type: _NodeType


class UpsertNode(IKModel):
    """A node to create or update in the IndyKite Knowledge Graph.

    Example::

        UpsertNode(
            external_id="millicent",
            type="Person",
            is_identity=True,
            properties=[Property(type="email", value="millicent@example.com")],
        )

    With IKG schema ``v1``, ``external_id`` is required. With IKG schema
    ``v2``, ``id_key`` is required instead: it names the property that
    identifies the node, and ``properties`` must hold exactly one property of
    that type, with a ``value`` that is a string, a number or a boolean.
    ``external_id`` is not used, ``location`` is not supported, and properties
    with an ``external_value`` are ignored::

        UpsertNode(
            type="Person",
            id_key="email",
            properties=[Property(type="email", value="millicent@example.com")],
        )

    ``create_proxy`` asks for a proxy of the node (external ID, type and
    location only) in the global database of a composite IKG. It is ignored for
    a node in the global location and in a request where no node has a location.
    """

    external_id: _ExternalId | None = None
    id_key: _IdKey | None = None
    type: _NodeType
    is_identity: bool | None = None
    labels: list[str] | None = None
    location: _Location | None = None
    create_proxy: bool | None = None
    properties: list[Property] | None = None

    @model_validator(mode="after")
    def _check_identifier(self) -> Self:
        if self.external_id:
            return self
        if not self.id_key:
            raise ValueError(_V1_OR_V2.format(v2="id_key"))
        if self.location is not None:
            raise ValueError(_NO_V2_LOCATION)
        matches = [prop for prop in self.properties or [] if prop.type == self.id_key]
        if len(matches) != 1 or matches[0].value is None or isinstance(matches[0].value, list):
            raise ValueError(
                f"a node identified by id_key needs exactly one {self.id_key!r} property "
                "with a string, number or boolean value"
            )
        return self


class Relationship(IKModel):
    """A relationship between two existing nodes, optionally with properties."""

    type: _PropertyType
    source: NodeRef
    target: NodeRef
    properties: list[BaseProperty] | None = None


class DeleteNodeProperties(_NodeMatch):
    """Strip the named properties from a node; the node itself survives.

    The node is identified as in :class:`NodeRef`.
    """

    type: _NodeType
    property_types: list[str] = Field(min_length=1, max_length=250)


class DeleteNodePropertyMetadata(_NodeMatch):
    """Strip metadata fields from one property; the property and its value survive.

    The node is identified as in :class:`NodeRef`.
    """

    type: _NodeType
    property_type: str
    metadata_fields: list[str] = Field(min_length=1, max_length=250)


class DeleteRelationshipProperties(IKModel):
    """Strip the named properties from a relationship; the relationship survives."""

    type: _PropertyType
    source: NodeRef
    target: NodeRef
    property_types: list[str] = Field(min_length=1, max_length=250)
    properties: list[BaseProperty] | None = None


class BatchResult(IKResponseModel):
    """Per-item result of a batch capture call.

    With IKG schema ``v1``, ``id`` is the GID of the node or relationship. A
    node upsert or delete with IKG schema ``v2`` fills ``type``, ``id_key``
    and ``id_value`` instead.
    """

    id: str | None = None
    type: str | None = None
    id_key: str | None = None
    id_value: NodeIdValue | None = None


class BatchResults(IKResponseModel):
    """The outcome of a batch capture call.

    Exactly one of the two fields is filled, depending on the request:

    - ``results``, when no node of the request has a location.
    - ``by_location``, when at least one node has a location (composite IKG).

    ``by_location`` lists the affected node or relationship GIDs per location,
    in request order. Entries without a location are under
    :data:`LOCATION_DEFAULT`, and a location where nothing was found has an
    empty list. For a node upsert or delete, :data:`LOCATION_GLOBAL` holds the
    global nodes followed by the node proxies; an ``auto_chunk`` call keeps
    that order per chunk only.
    """

    results: list[BatchResult] = []
    by_location: dict[str, list[str]] | None = None

    def merge(self, other: BatchResults) -> None:
        """Append the results of ``other``, keeping the per-location grouping.

        The chunks of one call can mix both shapes. Once any chunk is
        per-location, the plain results move under :data:`LOCATION_DEFAULT`,
        so that still only one of the two fields is filled.
        """
        if self.by_location is None and other.by_location is None:
            self.results.extend(other.results)
            return
        if self.by_location is None:
            self.by_location = {}
        plain = [result.id for result in (*self.results, *other.results) if result.id is not None]
        if plain:
            self.by_location.setdefault(LOCATION_DEFAULT, []).extend(plain)
        self.results = []
        for location, gids in (other.by_location or {}).items():
            self.by_location.setdefault(location, []).extend(gids)
