# Spec: move notion-full-mcp to Notion-Version 2026-12-01

Background and sources: `docs/2026-12-api-analysis.md`.

**Decision: target `2026-12-01` (latest), in one step.** Each intermediate version
(2025-09-03, 2026-03-11) breaks something this server uses, so stopping at either still
needs most of the same work and a second migration later. The two 2026-12-01-only
changes that matter here (query returns title only; status `equals` semantics) are
handled in S6 and S13. Fallback if review or the live check shows 2026-12-01 is too
costly: pin `2026-03-11`, drop the `filter_properties` part of S6.

Rules for every piece: tests first (mocked HTTP, as today), run with
`~/.claude/hooks/trimrun 'uv run pytest -q'`. Tool names and existing argument names stay
as they are.

**Accepted behaviour changes (clients may notice):** two 2026-12-01 changes reach callers
through payloads they write themselves, and this change does not hide them:
(a) a status filter `equals`/`does_not_equal` with a *group* name now returns a
`validation_error`; use `group_equals`/`group_does_not_equal`;
(b) writing more than one entry to a single-value files or people property in
`create_page`/`update_page` returns a `validation_error`. Both surface as Notion's own
error message (S13 documents them; S13b tests they surface). An automatic status-filter
rewrite is in the backlog.

**Intentional additions:** S8 (move into a database) and S12 (`get_page_markdown`) are
new features, not required migration work. They are kept because Paul asked what is new
and worth adding, and both are small. They land as separate commits so either can be
dropped. No release, no version bump in
`pyproject.toml`, no registry or PyPI publish: those are Paul's call.

---

## S1. Send the new version header

**DO**
- Set `NOTION_VERSION = "2026-12-01"` in `notion_mcp/client.py`; both the JSON client and
  the file-upload send use the constant.

**DON'T**
- Don't make the version configurable by env var (no one asked; doubles the test matrix).
- Don't land S1 alone: it ships in the same commit series as S2, S3, S4-S7, because the
  bump by itself breaks those paths.

**DONE WHEN**
- A test asserts the header on a normal request and on `/file_uploads/{id}/send` is
  `2026-12-01`.

## S2. `archived` → `in_trash`

**DO**
- Send `in_trash` wherever the code sends `archived` (`update_page`, `restore_page`,
  `copy_page_to_parent` x2, `_restore_from_trash` block PATCH).
- Read trash state from `in_trash` in responses (`_restore_from_trash`, `restore_page`
  tool output).
- Keep the tool argument `update_page(archived=...)` and the output key
  `original_archived`; they map to `in_trash` inside.

**DON'T**
- Don't rename tool arguments or output keys (breaks clients).
- Don't relax the guard that stops `update_page` from un-trashing.
- Don't map `archived` to `is_archived`/`archive_status`: that is a separate, newer archive
  state. The old `archived` meant trash.

**DONE WHEN**
- No request body built by the client contains the key `archived` (a test walks every
  `_patch`/`_post` body in the existing trash tests).
- `restore_page` tool output reports `in_trash` from the response, and `archived` equals it.

## S3. Append-children `after` → `position`

**DO**
- In `append_children`, send `{"position": {"type": "after_block", "after_block": {"id": X}}}`
  where it sends `"after": X` today, including the chained batches (>100 blocks).
- `at_start` keeps `{"type": "start"}` for the first batch.

**DON'T**
- Don't send `after` and `position` together (Notion rejects it).

**DONE WHEN**
- Updated tests: 150-block insert after an anchor sends `after_block` ids
  `["anchor", "n99"]`; at-start insert sends `start` then `after_block: n99`;
  `insert_blocks_after` body uses `position`. No request contains `after`.

## S4. Data-source resolver

**DO**
- Add `NotionClient.resolve_data_source(id) -> dict` that takes a database ID or a data
  source ID:
  1. `GET /databases/{id}`; if it returns, read `data_sources`. Exactly one: return
     `GET /data_sources/{that id}`. More than one: raise `ValueError` naming each data
     source (`id`, `name`) and asking for one of those IDs.
  2. If step 1 fails with status 404 and code `object_not_found` (only that), return
     `GET /data_sources/{id}`. If that also fails, raise the *first* (database) error,
     with a note that the data-source lookup failed too.
- UNVERIFIED: that `GET /databases/{data_source_id}` answers 404 `object_not_found`.
  Notion documents the two ID kinds as distinct; S14b checks it live.
- Add `get_data_source(id)` (`GET /data_sources/{id}`).

**DON'T**
- Don't cache across calls (schemas change; no one asked for speed).
- Don't silently pick the first of several data sources.

**DONE WHEN**
- Tests cover: database with one source, database with two (error lists both),
  data-source ID passed directly (database 404 then data source 200), unknown ID
  (both 404 → the database error surfaces), and a database 403/400 does *not* fall
  back to the data-source lookup.

## S5. `get_database`

**DO**
- Accept a database ID or a data source ID (argument name stays `database_id`).
- Return `id`, `title`, `url`, `created_time`, `last_edited_time` of the database, plus
  `data_sources: [{id, name}]`, and `properties` (name → type) of the resolved data source
  with its `data_source_id`. For a multi-source database return the list and
  `properties: null` with a note saying to call again with a data source ID.

**DON'T**
- Don't fail on a multi-source database (listing its sources is the point).

**DONE WHEN**
- Tests: single-source database returns its properties and one data source;
  two-source database returns both sources and no error; data source ID returns its
  parent database's sources and its own properties.

## S6. `query_database`

**DO**
- Resolve with S4, then `POST /data_sources/{id}/query`.
- Pass `filter_properties` with every property ID from the data source schema, so rows
  keep all properties as they do today on 2022-06-28.
- Keep pagination, the 500-row cap and `truncated`.

**DON'T**
- Don't add a new properties-selection argument now (backlog).
- Don't send `filter_properties` in the JSON body; it is a repeated query parameter.

**DONE WHEN**
- Tests: request path is `/data_sources/<ds>/query`; query string has one
  `filter_properties` per schema property; pagination still stops at 500 with
  `truncated: true`; a multi-source database returns the S4 error as `status: error`.

## S7. Page parents in a database

**DO**
- `create_page` and `copy_page_to_parent`: `parent_type` accepts `page_id`,
  `database_id` (resolved with S4 to a data source) and `data_source_id`. The request
  sends `{"type": "data_source_id", "data_source_id": ...}` for both database forms.

**DON'T**
- Don't change the `page_id` path.

**DONE WHEN**
- Tests, for each of `create_page` and `copy_page_to_parent`: `database_id` parent sends
  a `data_source_id` parent after resolving; `data_source_id` parent is sent as given;
  multi-source database errors before any page is created.

## S8. `move_page` into a database

**DO**
- Allow `parent_type` `database_id` and `data_source_id` on `move_page`; send
  `{"type": "data_source_id", "data_source_id": ...}` (resolve database IDs with S4).
- Update the tool docstring that says database moves are unsupported.

**DON'T**
- Don't fall back to copy when the move fails.

**DONE WHEN**
- Tests: page parent unchanged; database parent resolves and posts a data-source parent;
  direct `data_source_id` posts as given; `ValueError` for any other `parent_type`.

## S9. `search`

**DO**
- `filter_type` accepts `page`, `data_source`, and `database` as an alias for
  `data_source`; the request sends `data_source`.
- Results with `object: "data_source"` get their title from the top-level `title`
  rich text (same as databases today). Output `object` is passed through.

**DON'T**
- Don't pass `filter_properties`; search output only uses titles.

**DONE WHEN**
- Tests: `database` and `data_source` both send `value: data_source`; a data source
  result's title is extracted.

## S10. Null user names

**DO**
- `list_users` (and any other place that reads a person's `name`) returns `""` when
  Notion sends `null`.

**DON'T**
- Don't drop unnamed users from the list.

**DONE WHEN**
- Test: a user with `"name": null` comes back with `"name": ""`.

## S11a. Old snapshot fields are not written back

**DO**
- Snapshots written by v0.5.1 carry `archived` on blocks. `convert_block_for_write`
  already builds fresh write blocks; pin with a test that nothing restored carries
  `archived` or `in_trash`. `_restore_from_trash` reads live state only.

**DON'T**
- Don't rewrite snapshot files on disk.

**DONE WHEN**
- Test: restoring a fixture snapshot whose blocks have `archived: false` sends no body
  containing `archived` or `in_trash` to `/blocks/*/children`.

## S11b. Meeting-note blocks under both names

**DO**
- `transcription` (old snapshots) and `meeting_notes` (live reads) are both unwritable
  and are reported in `skipped` under their own type name.

**DON'T**
- Don't try to recreate meeting notes.

**DONE WHEN**
- Tests: `unsupported_block_types` on a `transcription` fixture returns
  `{"transcription": 1}`; on a `meeting_notes` fixture `{"meeting_notes": 1}`.

## S12. New read-only tool `get_page_markdown`

**DO**
- `GET /v1/pages/{id}/markdown` (v2, the 2026-12-01 default). Return `markdown`,
  `truncated`, `unknown_block_ids`. Annotate `READ_ONLY`.

**DON'T**
- Don't add the markdown write endpoint in this change (it can delete child pages;
  backlog with its own spec).

**DONE WHEN**
- Tests assert: request goes to `/pages/<page_id>/markdown` on the client (base URL
  already has `/v1`); the tool's argument is `page_id`; its annotation is `READ_ONLY`;
  output passes `markdown`, `truncated`, `unknown_block_ids` through unchanged.

## S13. Docs

**DO**
- README "Unreleased" section listing: the move to 2026-12-01; databases accept database
  or data source IDs and multi-source databases need a data source ID; the two accepted
  behaviour changes (status group filters, single-value files/people); `move_page` into
  databases; `get_page_markdown`. Tool table gains `get_page_markdown`, count becomes 34.
- Docstrings of `get_database`, `query_database`, `create_page`, `copy_page_to_parent`,
  `move_page`, `search` name the new accepted IDs/values.

**DON'T**
- Don't bump the package version or write a release entry; don't touch `server.json`.

**DONE WHEN**
- `grep -n 2022-06-28 notion_mcp` is empty; README contains `2026-12-01`,
  `group_equals`, `get_page_markdown` and `Tools (34)`; `move_page` docstring no longer
  says database moves are unsupported; a test asserts the server registers 34 tools.

## S13b. Payload validation errors surface

**DO**
- A Notion 400 `validation_error` from `create_page`/`update_page` reaches the tool
  caller with Notion's code and message (existing error path).

**DON'T**
- Don't pre-validate or truncate property arrays.

**DONE WHEN**
- Test: a mocked 400 `validation_error` on `create_page` comes back as `status: error`
  with Notion's message in the text.

## S14a. Live check script updated

**DO**
- Update `scripts/live_check.py` for the new paths: database query via data source,
  data-source page parent, markdown read, and a data-source ID passed to `get_database`.

**DON'T**
- Don't run it without Paul's word.

**DONE WHEN**
- `uv run python -m py_compile scripts/live_check.py` passes and the script has a check
  named for each new path.

## S14b. Live run (needs Paul)

**DO**
- Run `scripts/live_check.py` once Paul provides a token and a scratch parent page
  (it writes inside a scratch page and trashes it). Include the S4 wrong-ID-type case.

**DON'T**
- Don't run it against Paul's workspace without his word.

**DONE WHEN**
- Output shows no FAIL lines; output pasted into hub mail.

## Backlog (not in this change)

Markdown write (`PATCH /pages/{id}/markdown`), comment edit, views, data-source
templates, meeting notes, automatic status-filter rewrite to `group_equals` (review
finding 1), a `properties` selector on `query_database`, `filter_properties`
on `get_page_info`.

## Review dispositions (Codex, 2026-12-23)

| # | Finding | Disposition |
|---|---|---|
| 1 | Status `equals` on group names breaks silently | Accepted as a declared behaviour change (intro, S13); the automatic rewrite goes to the backlog. Rewriting user filters is extra logic that nobody asked for, and Notion's error says exactly what to use instead. |
| 2 | Single-value files/people writes not covered | Accepted: intro, S13, new S13b test. No pre-validation. |
| 3 | S4 404 fallback unverified | Accepted: fall back only on 404 `object_not_found`, raise the first error, live case in S14b. |
| 4 | S12 DONE WHEN weak | Accepted: exact path, argument, annotation and output fields tested. |
| 5 | S7/S8 tests incomplete | Accepted: both S7 entry points and direct-data-source move tested. |
| 6 | S11 bundled | Accepted: split into S11a and S11b with exact `skipped` values. |
| 7 | S13 subjective, S14 bundled | Accepted: S13 checked by searches and a tool-count test; S14 split into S14a and S14b. |
| 8 | S8/S12 are added scope | Partly accepted: both kept as declared intentional additions in separate commits, because Paul asked what's worth adding. |

## Code review dispositions (2026-12-23)

Codex ran twice and stalled both times: OpenAI requests timed out and the turn was
interrupted at its deadline, with no findings. Gemini's daily spend cap had already been
reached. The review was run on hf (`moonshotai/Kimi-K3`, class final) through
`api-review-run`.

| # | Finding | Disposition |
|---|---|---|
| 1 | Zero-source database reported as multi-source | Accepted: now an error. |
| 2 | Unreadable parent database fails the whole `get_database` | Accepted: returns the data source with a note. |
| 3 | Combined error claims a 404 that may not have happened | Accepted: names the second failure's status and code. |
| 4 | `filter_properties` on degenerate schemas | Partly accepted: no param when the schema is empty. Rejected the per-entry `id` guard: every property in Notion's schema has an `id`. |
| 5 | Legacy `restore_page` server test passes vacuously | Accepted: the mock uses `in_trash`, with both values tested. |
| 6 | Stale `after` docstring | Accepted. |
| 7 | `unknown_block_ids` can't be passed as `page_id` | Rejected: the docs say the endpoint "can also accept non-navigable block IDs from `unknown_block_ids`" (https://developers.notion.com/reference/retrieve-page-markdown). |
| 8 | `restore_page` defaults `in_trash` to False | Rejected: the 2026-12-01 page object always has `in_trash`; passing through `None` would change the output type. |
