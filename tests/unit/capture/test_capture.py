"""Capture client: payload shapes, batch limits, chunking, single-node upsert."""

from __future__ import annotations

import pytest

from indykite_sdk import (
    AsyncCaptureClient,
    CaptureClient,
    ChunkedCaptureError,
    NotFoundError,
    RequestValidationError,
)
from indykite_sdk.capture import LOCATION_DEFAULT, LOCATION_GLOBAL, Property, UpsertNode
from tests.unit.conftest import sent_json

NODE = {
    "external_id": "captureRest_knightrider",
    "type": "Person",
    "is_identity": True,
    "properties": [{"type": "email", "value": "michael@knightrider.com"}],
}
RELATIONSHIP = {
    "type": "OWNS",
    "source": {"external_id": "captureRest_knightrider", "type": "Person"},
    "target": {"external_id": "kitt", "type": "Car"},
}


def test_upsert_nodes_sends_expected_body_and_parses_results(make_client, mock_api) -> None:
    """Upsert nodes sends expected body and parses results."""
    mock_api.respond({"results": [{"id": "gid:node-1"}]})
    client = make_client(CaptureClient)
    results = client.upsert_nodes([NODE])
    assert mock_api.last.method == "POST"
    assert mock_api.last.url.path == "/capture/v1/nodes"
    assert sent_json(mock_api.last) == {"nodes": [NODE]}
    assert results.results[0].id == "gid:node-1"


def test_upsert_nodes_accepts_models(make_client, mock_api) -> None:
    """Upsert nodes accepts models."""
    client = make_client(CaptureClient)
    node = UpsertNode(external_id="ada", type="Person", properties=[Property(type="name", value="Ada")])
    client.upsert_nodes([node])
    body = sent_json(mock_api.last)
    assert body["nodes"][0]["properties"] == [{"type": "name", "value": "Ada"}]


def test_upsert_nodes_invalid_node_raises_validation_error(make_client) -> None:
    """Upsert nodes invalid node raises validation error."""
    client = make_client(CaptureClient)
    with pytest.raises(RequestValidationError, match="index 0"):
        client.upsert_nodes([{"external_id": "ada", "type": "P"}])  # type too short


def test_upsert_nodes_empty_batch_raises(make_client) -> None:
    """Upsert nodes empty batch raises."""
    client = make_client(CaptureClient)
    with pytest.raises(RequestValidationError, match="At least one"):
        client.upsert_nodes([])


def test_upsert_nodes_over_250_without_auto_chunk_raises(make_client) -> None:
    """Upsert nodes over 250 without auto chunk raises."""
    client = make_client(CaptureClient)
    nodes = [{"external_id": f"n{i}", "type": "Person"} for i in range(251)]
    with pytest.raises(RequestValidationError, match="auto_chunk"):
        client.upsert_nodes(nodes)


def test_upsert_nodes_auto_chunk_splits_and_concatenates(make_client, mock_api) -> None:
    """Upsert nodes auto chunk splits and concatenates."""
    nodes = [{"external_id": f"n{i}", "type": "Person"} for i in range(600)]
    for chunk_size in (250, 250, 100):
        mock_api.respond({"results": [{"id": f"gid:{i}"} for i in range(chunk_size)]})
    client = make_client(CaptureClient)
    results = client.upsert_nodes(nodes, auto_chunk=True)
    assert len(mock_api.requests) == 3
    assert [len(sent_json(r)["nodes"]) for r in mock_api.requests] == [250, 250, 100]
    assert len(results.results) == 600


def test_upsert_nodes_auto_chunk_partial_failure(make_client, mock_api) -> None:
    """Upsert nodes auto chunk partial failure."""
    nodes = [{"external_id": f"n{i}", "type": "Person"} for i in range(300)]
    mock_api.respond({"results": [{"id": f"gid:{i}"} for i in range(250)]})
    mock_api.respond((404, {"message": "Not Found"}))
    client = make_client(CaptureClient)
    with pytest.raises(ChunkedCaptureError) as exc_info:
        client.upsert_nodes(nodes, auto_chunk=True)
    error = exc_info.value
    assert len(error.completed.results) == 250
    assert error.failed_at == 250
    assert isinstance(error.__cause__, NotFoundError)


def test_deletes_delete_nodes_path(make_client, mock_api) -> None:
    """Deletes delete nodes path."""
    client = make_client(CaptureClient)
    client.delete_nodes([{"external_id": "ada", "type": "Person"}])
    assert mock_api.last.url.path == "/capture/v1/nodes/delete"
    assert sent_json(mock_api.last) == {"nodes": [{"external_id": "ada", "type": "Person"}]}


def test_upsert_nodes_schema_v2_sends_id_key_and_parses_identifiers(make_client, mock_api) -> None:
    """A v2 node is sent with id_key and no external_id; results carry type, id_key and id_value."""
    mock_api.respond({"results": [{"type": "Person", "id_key": "email", "id_value": "ada@example.com"}]})
    node = {"type": "Person", "id_key": "email", "properties": [{"type": "email", "value": "ada@example.com"}]}
    results = make_client(CaptureClient).upsert_nodes([node])
    assert sent_json(mock_api.last) == {"nodes": [node]}
    result = results.results[0]
    assert (result.id, result.type, result.id_key, result.id_value) == (None, "Person", "email", "ada@example.com")


@pytest.mark.parametrize("id_value", ["ada", 42, 4.2, True])
def test_delete_nodes_schema_v2_keeps_id_value_json_type(make_client, mock_api, id_value) -> None:
    """id_value keeps its JSON type in the request and the response."""
    mock_api.respond({"results": [{"type": "Person", "id_key": "pid", "id_value": id_value}]})
    ref = {"type": "Person", "id_key": "pid", "id_value": id_value}
    results = make_client(CaptureClient).delete_nodes([ref])
    sent = sent_json(mock_api.last)["nodes"][0]["id_value"]
    assert sent == id_value and type(sent) is type(id_value)
    assert type(results.results[0].id_value) is type(id_value)


def test_schema_v2_identifiers_on_property_deletes_and_relationships(make_client, mock_api) -> None:
    """Property deletes and relationship endpoints accept v2 node identifiers."""
    client = make_client(CaptureClient)
    v2 = {"type": "Person", "id_key": "email", "id_value": "ada@example.com"}
    client.delete_node_properties([{**v2, "property_types": ["name"]}])
    assert sent_json(mock_api.last)["nodes"][0]["id_value"] == "ada@example.com"
    client.delete_node_property_metadata([{**v2, "property_type": "name", "metadata_fields": ["source"]}])
    assert sent_json(mock_api.last)["nodes"][0]["id_key"] == "email"
    car = {"type": "Car", "id_key": "vin", "id_value": "VIN1"}
    client.upsert_relationships([{"type": "OWNS", "source": v2, "target": car}])
    assert sent_json(mock_api.last) == {"relationships": [{"type": "OWNS", "source": v2, "target": car}]}


@pytest.mark.parametrize(
    ("method", "item", "match"),
    [
        ("upsert_nodes", {"type": "Person"}, "external_id .* or id_key"),
        ("upsert_nodes", {"external_id": "", "type": "Person"}, "external_id .* or id_key"),
        ("upsert_nodes", {"type": "Person", "id_key": "email"}, "exactly one 'email' property"),
        (
            "upsert_nodes",
            {"type": "Person", "id_key": "email", "properties": [{"type": "email", "value": ["a", "b"]}]},
            "exactly one 'email' property",
        ),
        (
            "upsert_nodes",
            {"type": "Person", "id_key": "email", "properties": [{"type": "email", "external_value": "ref"}]},
            "exactly one 'email' property",
        ),
        (
            "upsert_nodes",
            {
                "type": "Person",
                "id_key": "email",
                "properties": [{"type": "email", "value": "a@x"}, {"type": "email", "value": "b@x"}],
            },
            "exactly one 'email' property",
        ),
        ("delete_nodes", {"type": "Person"}, "both id_key and id_value"),
        ("delete_nodes", {"type": "Person", "id_key": "pid"}, "both id_key and id_value"),
        ("delete_nodes", {"type": "Person", "id_value": 1}, "both id_key and id_value"),
        ("delete_node_properties", {"type": "Person", "property_types": ["name"]}, "both id_key and id_value"),
        (
            "delete_node_property_metadata",
            {"type": "Person", "id_key": "pid", "property_type": "name", "metadata_fields": ["source"]},
            "both id_key and id_value",
        ),
        (
            "upsert_relationships",
            {"type": "OWNS", "source": {"type": "Person"}, "target": {"external_id": "kitt", "type": "Car"}},
            "both id_key and id_value",
        ),
    ],
)
def test_incomplete_node_identifier_is_rejected(make_client, mock_api, method, item, match) -> None:
    """A node needs external_id, or the complete IKG schema v2 identifier, before anything is sent."""
    with pytest.raises(RequestValidationError, match=match):
        getattr(make_client(CaptureClient), method)([item])
    assert not mock_api.requests


@pytest.mark.parametrize("id_value", [0, False, ""])
def test_falsy_id_value_is_a_complete_identifier(make_client, mock_api, id_value) -> None:
    """0, False and the empty string are values, not missing identifiers."""
    make_client(CaptureClient).delete_nodes([{"type": "Person", "id_key": "pid", "id_value": id_value}])
    assert sent_json(mock_api.last)["nodes"][0]["id_value"] == id_value


@pytest.mark.parametrize(
    ("method", "item"),
    [
        (
            "upsert_nodes",
            {"type": "Person", "id_key": "pid", "location": "east", "properties": [{"type": "pid", "value": 1}]},
        ),
        ("delete_nodes", {"type": "Person", "id_key": "pid", "id_value": 1, "location": "east"}),
        (
            "delete_node_properties",
            {"type": "Person", "id_key": "pid", "id_value": 1, "location": "east", "property_types": ["name"]},
        ),
    ],
)
def test_schema_v2_node_with_location_is_rejected(make_client, mock_api, method, item) -> None:
    """A location on a v2 node would select the per-location response shape and drop the v2 results."""
    with pytest.raises(RequestValidationError, match="location is not supported"):
        getattr(make_client(CaptureClient), method)([item])
    assert not mock_api.requests


def test_v1_node_with_id_key_keeps_its_location(make_client, mock_api) -> None:
    """With external_id set the node is a v1 node: id_key is ignored by the API and location still routes it."""
    mock_api.respond({"east": ["gid:node-1"]})
    node = {"external_id": "ada", "id_key": "email", "type": "Person", "location": "east"}
    results = make_client(CaptureClient).upsert_nodes([node])
    assert results.by_location == {"east": ["gid:node-1"]}


def test_id_key_longer_than_128_is_rejected(make_client) -> None:
    """id_key is limited to 128 characters."""
    with pytest.raises(RequestValidationError, match="index 0"):
        make_client(CaptureClient).delete_nodes([{"type": "Person", "id_key": "k" * 129, "id_value": 1}])


def test_deletes_delete_node_properties(make_client, mock_api) -> None:
    """Deletes delete node properties."""
    client = make_client(CaptureClient)
    client.delete_node_properties([{"external_id": "ada", "type": "Person", "property_types": ["email"]}])
    assert mock_api.last.url.path == "/capture/v1/nodes/properties/delete"


def test_deletes_delete_node_property_metadata(make_client, mock_api) -> None:
    """Deletes delete node property metadata."""
    client = make_client(CaptureClient)
    client.delete_node_property_metadata(
        [{"external_id": "ada", "type": "Person", "property_type": "email", "metadata_fields": ["source"]}]
    )
    assert mock_api.last.url.path == "/capture/v1/nodes/properties/metadata/delete"


def test_deletes_delete_relationship_properties(make_client, mock_api) -> None:
    """Deletes delete relationship properties."""
    client = make_client(CaptureClient)
    client.delete_relationship_properties([dict(RELATIONSHIP, property_types=["since"])])
    assert mock_api.last.url.path == "/capture/v1/relationships/properties/delete"


def test_relationships_upsert_relationships_body(make_client, mock_api) -> None:
    """Relationships upsert relationships body."""
    client = make_client(CaptureClient)
    client.upsert_relationships([RELATIONSHIP])
    assert mock_api.last.url.path == "/capture/v1/relationships"
    assert sent_json(mock_api.last) == {"relationships": [RELATIONSHIP]}


def test_delete_relationships_path(make_client, mock_api) -> None:
    """Delete relationships path."""
    client = make_client(CaptureClient)
    client.delete_relationships([RELATIONSHIP])
    assert mock_api.last.url.path == "/capture/v1/relationships/delete"
    assert sent_json(mock_api.last) == {"relationships": [RELATIONSHIP]}


def test_upsert_nodes_with_locations_returns_results_by_location(make_client, mock_api) -> None:
    """A request with a location is answered per location; create_proxy is sent."""
    nodes = [
        {"external_id": "ada", "type": "Person", "location": "east", "create_proxy": True},
        {"external_id": "bob", "type": "Person", "location": "west"},
        {"external_id": "kitt", "type": "Car"},
    ]
    mock_api.respond(
        {
            "east": ["gid:ada"],
            "west": None,
            "__default": ["gid:kitt"],
            "global": ["gid:ada-proxy"],
            "request_id": "not-a-location",
        }
    )
    results = make_client(CaptureClient).upsert_nodes(nodes)
    assert sent_json(mock_api.last) == {"nodes": nodes}
    assert results.results == []
    assert results.by_location == {
        "east": ["gid:ada"],
        "west": [],
        LOCATION_DEFAULT: ["gid:kitt"],
        LOCATION_GLOBAL: ["gid:ada-proxy"],
    }


def test_relationship_locations_select_the_per_location_shape(make_client, mock_api) -> None:
    """A relationship is routed by the locations of its source and target nodes."""
    relationship = {
        "type": "OWNS",
        "source": {"external_id": "ada", "type": "Person", "location": "east"},
        "target": {"external_id": "kitt", "type": "Car", "location": "west"},
    }
    mock_api.respond({"global": ["gid:rel"]})
    results = make_client(CaptureClient).upsert_relationships([relationship])
    assert sent_json(mock_api.last) == {"relationships": [relationship]}
    assert results.by_location == {LOCATION_GLOBAL: ["gid:rel"]}


def test_request_without_locations_keeps_plain_results(make_client, mock_api) -> None:
    """Without a location the plain shape is parsed and by_location stays unset."""
    mock_api.respond({"results": [{"id": "gid:node-1"}]})
    results = make_client(CaptureClient).upsert_nodes([NODE])
    assert [result.id for result in results.results] == ["gid:node-1"]
    assert results.by_location is None


def test_auto_chunk_merges_plain_and_per_location_chunks(make_client, mock_api) -> None:
    """Chunks of one call can mix both shapes; plain results move under the default key."""
    nodes = [{"external_id": f"n{i}", "type": "Person"} for i in range(250)]
    nodes += [{"external_id": "east-1", "type": "Person", "location": "east"}, {"external_id": "p", "type": "Person"}]
    mock_api.respond({"results": [{"id": f"gid:{i}"} for i in range(250)]})
    mock_api.respond({"east": ["gid:east-1"], "__default": ["gid:p"]})
    results = make_client(CaptureClient).upsert_nodes(nodes, auto_chunk=True)
    assert results.results == []
    assert results.by_location == {
        LOCATION_DEFAULT: [f"gid:{i}" for i in range(250)] + ["gid:p"],
        "east": ["gid:east-1"],
    }


async def test_async_capture_upsert_nodes(make_async_client, mock_api) -> None:
    """Async capture upsert nodes."""
    mock_api.respond({"results": [{"id": "gid:node-1"}]})
    async with make_async_client(AsyncCaptureClient) as client:
        results = await client.upsert_nodes([NODE])
    assert results.results[0].id == "gid:node-1"
    assert mock_api.last.headers["X-IK-ClientKey"] == "app-agent-token-value"


async def test_async_capture_auto_chunk_partial_failure(make_async_client, mock_api) -> None:
    """Async capture auto chunk partial failure."""
    nodes = [{"external_id": f"n{i}", "type": "Person"} for i in range(300)]
    mock_api.respond({"results": []})
    mock_api.respond((404, {"message": "Not Found"}))
    async with make_async_client(AsyncCaptureClient) as client:
        with pytest.raises(ChunkedCaptureError):
            await client.upsert_nodes(nodes, auto_chunk=True)


async def test_async_capture_all_endpoints_round_trip(make_async_client, mock_api) -> None:
    """Async capture all endpoints round trip."""
    async with make_async_client(AsyncCaptureClient) as client:
        await client.upsert_nodes([NODE])
        await client.delete_nodes([{"external_id": "ada", "type": "Person"}])
        await client.delete_node_properties([{"external_id": "ada", "type": "Person", "property_types": ["email"]}])
        await client.delete_node_property_metadata(
            [{"external_id": "ada", "type": "Person", "property_type": "email", "metadata_fields": ["source"]}]
        )
        await client.upsert_relationships([RELATIONSHIP])
        await client.delete_relationships([RELATIONSHIP])
        await client.delete_relationship_properties([dict(RELATIONSHIP, property_types=["since"])])
    paths = [request.url.path.removeprefix("/capture/v1") for request in mock_api.requests]
    assert paths == [
        "/nodes",
        "/nodes/delete",
        "/nodes/properties/delete",
        "/nodes/properties/metadata/delete",
        "/relationships",
        "/relationships/delete",
        "/relationships/properties/delete",
    ]


def test_delete_relationship_properties_sends_properties(make_client, mock_api) -> None:
    """Delete relationship properties sends properties."""
    make_client(CaptureClient).delete_relationship_properties(
        [dict(RELATIONSHIP, property_types=["since"], properties=[{"type": "since", "value": "2026"}])]
    )
    assert sent_json(mock_api.last)["relationships"][0]["properties"] == [{"type": "since", "value": "2026"}]


def test_relationship_property_metadata_is_rejected(make_client, mock_api) -> None:
    """Relationship property metadata is rejected."""
    relationship = dict(RELATIONSHIP, properties=[{"type": "since", "value": "2026", "metadata": {"source": "x"}}])
    with pytest.raises(RequestValidationError):
        make_client(CaptureClient).upsert_relationships([relationship])
    assert mock_api.requests == []
