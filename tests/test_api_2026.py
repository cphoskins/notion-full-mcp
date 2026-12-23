"""Behaviour required by Notion-Version 2026-12-01 (docs/2026-12-api-upgrade-spec.md)."""

import json
from unittest.mock import MagicMock, patch

import pytest

from notion_mcp import client as client_mod
from notion_mcp import server
from notion_mcp.client import NotionAPIError, NotionClient
from tests.conftest import para, response


def run(tool_name: str, /, *args, **kwargs):
    t = getattr(server, tool_name)
    out = getattr(t, "fn", t)(*args, **kwargs)
    return json.loads(out)


@pytest.fixture
def nc(client):
    server._client = client
    yield client
    server._client = None


def bodies(mock: MagicMock) -> list[dict]:
    return [c.args[1] for c in mock.call_args_list if len(c.args) > 1]


def has_key(obj, key: str) -> bool:
    if isinstance(obj, dict):
        return key in obj or any(has_key(v, key) for v in obj.values())
    if isinstance(obj, list):
        return any(has_key(v, key) for v in obj)
    return False


# ── S1 ──────────────────────────────────────────────────────────────


class TestVersionHeader:
    def test_json_client_header(self):
        with patch("notion_mcp.client.httpx.Client") as http:
            NotionClient(token="t")
        assert http.call_args.kwargs["headers"]["Notion-Version"] == "2026-12-01"

    def test_file_upload_send_header(self, client, tmp_path):
        f = tmp_path / "a.png"
        f.write_bytes(b"x")
        with patch("notion_mcp.client.httpx.post", return_value=response(200, {"id": "u"})) as post:
            client.send_file_upload("u", str(f))
        assert post.call_args.kwargs["headers"]["Notion-Version"] == "2026-12-01"


# ── S2 ──────────────────────────────────────────────────────────────


class TestInTrash:
    def test_update_and_restore_page_send_in_trash(self, client):
        client._patch = MagicMock(return_value={"id": "p", "in_trash": False})
        client.update_page("p", archived=True)
        assert client._patch.call_args.args == ("/pages/p", {"in_trash": True})
        client.restore_page("p")
        assert client._patch.call_args.args == ("/pages/p", {"in_trash": False})

    def test_copy_trashes_with_in_trash(self, client):
        client.get_page = MagicMock(return_value={"properties": {}, "icon": None})
        client.get_block_children_deep = MagicMock(return_value=[para("x")])
        client.create_page = MagicMock(return_value={"id": "new"})
        client.append_tree = MagicMock()
        client._patch = MagicMock(return_value={})
        client.copy_page_to_parent("src", "par")
        assert client._patch.call_args.args == ("/pages/src", {"in_trash": True})
        client.append_tree = MagicMock(side_effect=NotionAPIError(400, "x", "boom", "PATCH", "/blocks/new/children"))
        client._patch.reset_mock()
        with pytest.raises(NotionAPIError):
            client.copy_page_to_parent("src", "par")
        assert client._patch.call_args.args == ("/pages/new", {"in_trash": True})
        assert not any(has_key(b, "archived") for b in bodies(client._patch))

    def test_restore_from_trash_reads_and_sends_in_trash(self, client):
        client.get_block = MagicMock(return_value={"id": "b", "type": "image", "in_trash": True, "parent": {"page_id": "page"}})
        client._patch = MagicMock(return_value={})
        assert client._restore_from_trash({"id": "b"}, "page") is True
        assert client._patch.call_args.args == ("/blocks/b", {"in_trash": False})
        client.get_block = MagicMock(return_value={"id": "b", "type": "image", "in_trash": False, "parent": {"page_id": "page"}})
        assert client._restore_from_trash({"id": "b"}, "page") is False

    def test_restore_page_tool_reports_in_trash(self, nc):
        nc._patch = MagicMock(return_value={"id": "p", "in_trash": False})
        out = run("restore_page", "p")
        assert out["in_trash"] is False and out["archived"] is False


# ── S3 ──────────────────────────────────────────────────────────────


class TestPosition:
    def test_after_uses_position_after_block(self, client):
        client._patch = MagicMock(side_effect=lambda path, body: {"results": [{"id": f"n{i}"} for i in range(len(body["children"]))]})
        client.append_children("p", [para("x")] * 150, after="anchor")
        sent = bodies(client._patch)
        assert [b["position"] for b in sent] == [
            {"type": "after_block", "after_block": {"id": "anchor"}},
            {"type": "after_block", "after_block": {"id": "n99"}},
        ]
        assert not any("after" in b for b in sent)

    def test_at_start_then_after_block(self, client):
        client._patch = MagicMock(side_effect=lambda path, body: {"results": [{"id": f"n{i}"} for i in range(len(body["children"]))]})
        client.append_children("p", [para("x")] * 150, at_start=True)
        first, second = bodies(client._patch)
        assert first["position"] == {"type": "start"}
        assert second["position"] == {"type": "after_block", "after_block": {"id": "n99"}}
        assert "after" not in first and "after" not in second


# ── S10 ─────────────────────────────────────────────────────────────


def test_null_user_name_becomes_empty(nc):
    nc._get = MagicMock(return_value={"results": [{"id": "u", "name": None, "type": "person"}], "has_more": False})
    assert run("list_users")[0]["name"] == ""


# ── S4-S7, S9: data sources ─────────────────────────────────────────

DS_A = {"object": "data_source", "id": "dsA", "title": [{"plain_text": "Tasks"}],
        "parent": {"type": "database_id", "database_id": "db1"},
        "properties": {"Name": {"id": "title", "type": "title"}, "Status": {"id": "s%3D1", "type": "status"}}}
DB_ONE = {"object": "database", "id": "db1", "title": [{"plain_text": "Tasks DB"}], "url": "https://n/db1",
          "created_time": "c", "last_edited_time": "e", "data_sources": [{"id": "dsA", "name": "Tasks"}]}
DB_TWO = {**DB_ONE, "data_sources": [{"id": "dsA", "name": "Tasks"}, {"id": "dsB", "name": "Bugs"}]}


def not_found(path: str) -> NotionAPIError:
    return NotionAPIError(404, "object_not_found", "Could not find", "GET", path)


def fake_get(routes: dict):
    def _get(path, params=None):
        value = routes[path]
        if isinstance(value, Exception):
            raise value
        return value
    return MagicMock(side_effect=_get)


class TestResolver:
    def test_single_source_database(self, client):
        client._get = fake_get({"/databases/db1": DB_ONE, "/data_sources/dsA": DS_A})
        assert client.resolve_data_source("db1")["id"] == "dsA"

    def test_multi_source_database_lists_sources(self, client):
        client._get = fake_get({"/databases/db1": DB_TWO})
        with pytest.raises(ValueError) as e:
            client.resolve_data_source("db1")
        assert "dsA" in str(e.value) and "Bugs" in str(e.value) and "dsB" in str(e.value)

    def test_data_source_id_directly(self, client):
        client._get = fake_get({"/databases/dsA": not_found("/databases/dsA"), "/data_sources/dsA": DS_A})
        assert client.resolve_data_source("dsA")["id"] == "dsA"

    def test_unknown_id_raises_database_error(self, client):
        client._get = fake_get({"/databases/x": not_found("/databases/x"), "/data_sources/x": not_found("/data_sources/x")})
        with pytest.raises(NotionAPIError) as e:
            client.resolve_data_source("x")
        assert "/databases/x" in str(e.value) and "data source" in str(e.value)

    def test_other_database_errors_do_not_fall_back(self, client):
        for status, code in ((403, "restricted_resource"), (400, "validation_error")):
            client._get = fake_get({"/databases/db1": NotionAPIError(status, code, "no", "GET", "/databases/db1")})
            with pytest.raises(NotionAPIError):
                client.resolve_data_source("db1")
            assert [c.args[0] for c in client._get.call_args_list] == ["/databases/db1"]


class TestGetDatabase:
    def test_single_source(self, nc):
        nc._get = fake_get({"/databases/db1": DB_ONE, "/data_sources/dsA": DS_A})
        out = run("get_database", "db1")
        assert out["id"] == "db1" and out["title"] == "Tasks DB"
        assert out["data_sources"] == [{"id": "dsA", "name": "Tasks"}]
        assert out["data_source_id"] == "dsA" and out["properties"] == {"Name": "title", "Status": "status"}

    def test_two_sources_no_error(self, nc):
        nc._get = fake_get({"/databases/db1": DB_TWO})
        out = run("get_database", "db1")
        assert "status" not in out and len(out["data_sources"]) == 2
        assert out["properties"] is None and "data source ID" in out["note"]

    def test_data_source_id(self, nc):
        nc._get = fake_get({"/databases/dsB": not_found("/databases/dsB"), "/databases/db1": DB_TWO,
                            "/data_sources/dsB": {**DS_A, "id": "dsB", "properties": {"T": {"id": "title", "type": "title"}}}})
        out = run("get_database", "dsB")
        assert out["id"] == "db1" and len(out["data_sources"]) == 2
        assert out["data_source_id"] == "dsB" and out["properties"] == {"T": "title"}


class TestQuery:
    def test_query_path_and_filter_properties(self, client):
        client._get = fake_get({"/databases/db1": DB_ONE, "/data_sources/dsA": DS_A})
        client._http.request.return_value = response(200, {"results": [{"id": "r"}], "has_more": False})
        rows, truncated = client.query_database_page("db1", filter={"a": 1})
        assert rows == [{"id": "r"}] and truncated is False
        method, path = client._http.request.call_args.args
        kwargs = client._http.request.call_args.kwargs
        assert (method, path) == ("POST", "/data_sources/dsA/query")
        assert "filter_properties" not in kwargs["json"] and kwargs["json"]["filter"] == {"a": 1}
        url = __import__("httpx").Request("POST", "https://x/q", params=kwargs["params"]).url
        assert url.params.get_list("filter_properties") == ["title", "s%3D1"]

    def test_query_cap(self, client):
        client.resolve_data_source = MagicMock(return_value=DS_A)
        client._post = MagicMock(return_value={"results": [{}] * 100, "has_more": True, "next_cursor": "c"})
        rows, truncated = client.query_database_page("db1")
        assert len(rows) == 500 and truncated is True and client._post.call_count == 5

    def test_multi_source_is_tool_error(self, nc):
        nc._get = fake_get({"/databases/db1": DB_TWO})
        out = run("query_database", "db1")
        assert out["status"] == "error" and "dsB" in out["message"]


class TestDatabaseParents:
    @pytest.mark.parametrize("entry", ["create", "copy"])
    def test_database_id_resolves(self, client, entry):
        client._get = fake_get({"/databases/db1": DB_ONE, "/data_sources/dsA": DS_A})
        self._call(client, entry, "db1", "database_id")
        assert self._parent(client) == {"type": "data_source_id", "data_source_id": "dsA"}

    @pytest.mark.parametrize("entry", ["create", "copy"])
    def test_data_source_id_as_given(self, client, entry):
        client._get = MagicMock(side_effect=AssertionError("no lookup expected"))
        self._call(client, entry, "dsZ", "data_source_id")
        assert self._parent(client) == {"type": "data_source_id", "data_source_id": "dsZ"}

    @pytest.mark.parametrize("entry", ["create", "copy"])
    def test_multi_source_fails_before_create(self, client, entry):
        client._get = fake_get({"/databases/db1": DB_TWO})
        with pytest.raises(ValueError):
            self._call(client, entry, "db1", "database_id")
        client._post.assert_not_called()

    def test_page_parent_unchanged(self, client):
        client._post = MagicMock(return_value={"id": "p"})
        client.create_page("par", "T")
        assert client._post.call_args.args[1]["parent"] == {"page_id": "par"}

    @staticmethod
    def _call(client, entry, parent, ptype):
        client._post = MagicMock(return_value={"id": "new"})
        if entry == "create":
            client.create_page(parent, "T", parent_type=ptype)
        else:
            client.get_page = MagicMock(return_value={"properties": {}, "icon": None})
            client.get_block_children_deep = MagicMock(return_value=[])
            client._patch = MagicMock(return_value={})
            client.copy_page_to_parent("src", parent, parent_type=ptype)

    @staticmethod
    def _parent(client):
        return next(c.args[1]["parent"] for c in client._post.call_args_list if c.args[0] == "/pages")


class TestSearch:
    @pytest.mark.parametrize("ft", ["database", "data_source"])
    def test_filter_value(self, client, ft):
        client._post = MagicMock(return_value={"results": []})
        client.search("q", filter_type=ft)
        assert client._post.call_args.args[1]["filter"] == {"property": "object", "value": "data_source"}

    def test_tool_passes_data_source_and_titles(self, nc):
        nc._post = MagicMock(return_value={"results": [DS_A]})
        out = run("search", "q", filter_type="data_source")
        assert out == [{"id": "dsA", "object": "data_source", "title": "Tasks", "url": "", "last_edited": ""}]
        assert nc._post.call_args.args[1]["filter"]["value"] == "data_source"


def test_validation_error_surfaces(nc):
    nc._http.request.return_value = response(400, {"object": "error", "code": "validation_error", "message": "Files property allows one file."})
    out = run("create_page", "par", "T", properties_json='{"F": {"files": [{}, {}]}}')
    assert out["status"] == "error" and "validation_error" in out["message"] and "allows one file" in out["message"]


# ── S11a / S11b: old snapshots ──────────────────────────────────────


def test_old_snapshot_fields_not_written(client):
    from tests.test_client_api import FakeNotion

    old = {**para("legacy"), "archived": False, "in_trash": False, "id": "x1"}
    fake = FakeNotion(client, [])
    client.restore_page_from_snapshot("page", {"blocks": [old]})
    assert fake.requests, "restore wrote nothing"
    assert not any(has_key(blocks, "archived") or has_key(blocks, "in_trash") for _, blocks in fake.requests)


@pytest.mark.parametrize("btype", ["transcription", "meeting_notes"])
def test_meeting_note_blocks_reported_unsupported(btype):
    block = {"type": btype, btype: {"title": [], "status": "notes_ready"}}
    assert dict(NotionClient.unsupported_block_types([block])) == {btype: 1}


# ── S8: move into a database ────────────────────────────────────────


class TestMoveIntoDatabase:
    def test_page_parent_unchanged(self, client):
        client._post = MagicMock(return_value={"id": "p"})
        client.move_page("p", "par")
        client._post.assert_called_once_with("/pages/p/move", {"parent": {"type": "page_id", "page_id": "par"}})

    def test_database_parent_resolves(self, client):
        client._get = fake_get({"/databases/db1": DB_ONE, "/data_sources/dsA": DS_A})
        client._post = MagicMock(return_value={"id": "p"})
        client.move_page("p", "db1", parent_type="database_id")
        client._post.assert_called_once_with("/pages/p/move", {"parent": {"type": "data_source_id", "data_source_id": "dsA"}})

    def test_data_source_parent_as_given(self, client):
        client._post = MagicMock(return_value={"id": "p"})
        client.move_page("p", "dsZ", parent_type="data_source_id")
        client._post.assert_called_once_with("/pages/p/move", {"parent": {"type": "data_source_id", "data_source_id": "dsZ"}})

    def test_other_parent_type_rejected(self, client):
        client._post = MagicMock()
        with pytest.raises(ValueError):
            client.move_page("p", "x", parent_type="block_id")
        client._post.assert_not_called()


# ── S12: get_page_markdown ──────────────────────────────────────────


def test_get_page_markdown(nc):
    import inspect

    payload = {"object": "page_markdown", "markdown": "# Hi", "truncated": True, "unknown_block_ids": ["b1"]}
    nc._http.request.return_value = response(200, payload)
    out = run("get_page_markdown", page_id="pg1")
    method, path = nc._http.request.call_args.args
    assert (method, path) == ("GET", "/pages/pg1/markdown")
    assert out == {"markdown": "# Hi", "truncated": True, "unknown_block_ids": ["b1"]}
    fn = getattr(server.get_page_markdown, "fn", server.get_page_markdown)
    assert list(inspect.signature(fn).parameters) == ["page_id"]


# ── Review fixes (hf/Kimi-K3, 2026-12-23) ───────────────────────────


def test_zero_source_database_is_an_error(nc):
    nc._get = fake_get({"/databases/db1": {**DB_ONE, "data_sources": []}})
    out = run("get_database", "db1")
    assert out["status"] == "error" and "no data sources" in out["message"]


def test_unreadable_parent_database_still_returns_schema(nc):
    nc._get = fake_get({"/databases/dsA": not_found("/databases/dsA"), "/data_sources/dsA": DS_A,
                        "/databases/db1": NotionAPIError(403, "restricted_resource", "no", "GET", "/databases/db1")})
    out = run("get_database", "dsA")
    assert out["data_source_id"] == "dsA" and out["properties"] == {"Name": "title", "Status": "status"}
    assert "parent database" in out["note"]


def test_combined_error_names_the_second_failure(client):
    client._get = fake_get({"/databases/x": not_found("/databases/x"),
                            "/data_sources/x": NotionAPIError(403, "restricted_resource", "no", "GET", "/data_sources/x")})
    with pytest.raises(NotionAPIError) as e:
        client.resolve_data_source("x")
    assert "403" in str(e.value) and "restricted_resource" in str(e.value)


def test_no_filter_properties_param_when_schema_empty(client):
    client.resolve_data_source = MagicMock(return_value={"id": "ds", "properties": {}})
    client._post = MagicMock(return_value={"results": [], "has_more": False})
    client.query_database_page("ds")
    assert client._post.call_args.args[2] is None
