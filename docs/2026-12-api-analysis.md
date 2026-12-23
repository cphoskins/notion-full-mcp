# Notion API drift analysis (2026-12-23)

Question: is notion-full-mcp v0.5.1 out of date because Notion changed its API?

**Answer: yes, but it is not broken across the board.** The server pins
`Notion-Version: 2022-06-28` (`notion_mcp/client.py:15`). Notion has shipped three
versions since: `2025-09-03`, `2026-03-11` and `2026-12-01` (latest). Notion says it
has no plans to stop serving old versions, so most tools still work today. What breaks
is anything that touches a database with more than one data source, and the server
cannot reach any feature added after 2022 (data sources, markdown content, views,
comment edits, meeting notes).

## 1. What the server sends today

- Base URL `https://api.notion.com/v1`, header `Notion-Version: 2022-06-28`
  (`notion_mcp/client.py:14-15`, sent at `:93` and on file-upload sends at `:729`).
- No Notion SDK: plain `httpx`.
- Endpoints: `GET/POST/PATCH /pages`, `POST /pages/{id}/move`, `POST /search`,
  `GET/POST /comments`, `GET /databases/{id}`, `POST /databases/{id}/query`,
  `GET /users`, `GET /users/me`, `GET/PATCH/DELETE /blocks/{id}`,
  `GET/PATCH /blocks/{id}/children`, `POST /file_uploads`, `POST /file_uploads/{id}/send`,
  `GET /file_uploads/{id}`.
- Uses the `archived` field for trash in six places (`client.py:205,240,321,328,1525,1530`)
  and the `after` parameter on append-children (`client.py:596,598`).

## 2. Notion changes since 2022-06-28

| Version | Breaking change | Source |
|---|---|---|
| 2025-09-03 | `/v1/databases` split into database containers and `/v1/data_sources`. Schema (`properties`) moves to the data source. Query moves to `POST /v1/data_sources/{id}/query`. Page parent `database_id` becomes `data_source_id`. Search filter value `database` becomes `data_source`. | https://developers.notion.com/reference/changes-by-version, https://developers.notion.com/guides/get-started/upgrade-guide-2025-09-03 |
| 2026-03-11 | `archived` removed in favour of `in_trash` in all requests and responses. Append-children `after` replaced by `position: {type: "after_block", after_block: {id}}`. Block type `transcription` renamed `meeting_notes`. | https://developers.notion.com/reference/changes-by-version, https://developers.notion.com/reference/trash-page, https://developers.notion.com/reference/patch-block-children |
| 2026-12-01 | Search and data-source query return only the title property unless `filter_properties` is passed. Status `equals`/`does_not_equal` match option names only (`group_equals` for groups). Markdown v2 is default; v1 is a 400. A person's `name` can be `null`. Writing more than one entry to a single-value files/people property is a 400. | https://developers.notion.com/reference/changes-by-version, https://developers.notion.com/guides/get-started/upgrade-guide-2026-12-01 |

Old versions: "We don't currently have any plans to stop supporting older API versions"
(https://developers.notion.com/reference/versioning). The reference pages' OpenAPI enum
now lists only `2026-03-11` and `2026-12-01`, which is documentation, not an announced
cutoff. Not verified live (no token available to this session, see section 5).

Multi-source databases: Notion warns that a connection using a `database_id` where a
data source is expected "will start encountering HTTP 400 errors if a second data source
is added to the database" (https://developers.notion.com/reference/move-page).

## 3. Tool-by-tool impact (33 tools)

### Breaks or misbehaves now, on 2022-06-28

| Tool | Problem |
|---|---|
| `get_database` | Fails (400) on a database with 2+ data sources. Reports no data source IDs, so callers cannot use any newer endpoint. |
| `query_database` | Fails (400) on a multi-source database; no way to pick a data source. |
| `create_page` (`parent_type=database_id`) | Fails (400) on a multi-source database. |
| `copy_page_to_parent` (`parent_type=database_id`) | Same, through `create_page`. |
| `search` (`filter_type=database`) | Works on single-source; returns database objects, not data sources, so IDs cannot be fed to data-source endpoints. |

### Break the moment the version header is bumped (must change together)

| Tool / code | Change needed |
|---|---|
| `update_page`, `restore_page`, `delete_block` restore paths, `copy_page_to_parent`, `restore_page_from_snapshot` (`_restore_from_trash`) | `archived` → `in_trash` in bodies and when reading responses (`client.py:205,240,321,328,1525,1530`; `server.py:871`). |
| `insert_blocks_after`, `insert_text_after`, `upload_image_as_block`, `upload_file_as_block`, `replace_image_block`, `insert_table_row`, restore | `after` → `position.after_block` (`client.py:596,598`). |
| `get_database` | Must read `data_sources` from the database and `properties` from the data source. |
| `query_database` | Must call `/data_sources/{id}/query`, and on 2026-12-01 pass `filter_properties` or rows lose every property but the title. |
| `create_page`, `copy_page_to_parent`, `move_page` | Database parent becomes `data_source_id`. |
| `search` | Filter value `data_source`; result `object` is `data_source`. |
| `list_users` | `name` may be `null`. |
| Snapshots | Old snapshot files carry `archived` and possibly `transcription`; restore must still read them. |

### Fine (no change expected)

`search_pages`, `get_page_info`, `read_page_deep`, `list_block_children`, `get_block`,
`update_block_text`, `find_replace_in_block`, `update_block_rich_text`,
`append_blocks_to_page` (end-append, no `after`), `upload_file`, `download_image_block`,
`update_table_cell`, `snapshot_page`, `create_comment`, `list_comments`, `get_self`.
Retrieve-page still returns all properties on 2026-12-01; only search and query trim.

## 4. New and worth adding

| Feature | Endpoint | Why |
|---|---|---|
| Page as markdown (read) | `GET /v1/pages/{id}/markdown` | One call instead of a deep block walk; cheap for agents. https://developers.notion.com/reference/retrieve-page-markdown |
| Page markdown edit | `PATCH /v1/pages/{id}/markdown` | Powerful but overlaps the block tools and can delete child pages; backlog. https://developers.notion.com/reference/update-page-markdown |
| Data sources | `GET /v1/data_sources/{id}` and query | Required for databases at all (covered by the fix). |
| Move page into a database | `POST /pages/{id}/move` with `data_source_id` | Removes the current `move_page` limitation. https://developers.notion.com/reference/move-page |
| Edit comment | `PATCH /v1/comments/{id}` | Small. Backlog. https://developers.notion.com/reference/update-a-comment |
| Views, templates, meeting notes | `/v1/views`, data-source templates, `/v1/meeting_notes` | Niche for this server; backlog. https://developers.notion.com/reference/list-views |

## 5. Verification done

- Test suite: 166 passed (all mocked HTTP), `uv run pytest -q`, 2026-12-23.
- Live read-only smoke: **not run.** No Notion token is available to this session
  (none in the environment, none in `pass`). `scripts/live_check.py` writes (it creates
  and trashes a scratch page), so it is not a read-only check either.
- Paul's config: there is no `notion-personal-full` server in `~/.claude.json`,
  `claude mcp list` or any project `.mcp.json`. The only Notion server configured for
  Claude Code is the hosted `plugin:small-business:notion` (`https://mcp.notion.com/mcp`,
  needs authentication), which is Notion's own server, not this repo. Codex has
  `notion-liv` pointing at the same hosted URL. So this repo's code is not what Paul's
  sessions currently use.

## 6. Independent research comparison

A separate `gpt-6.3-astra` pass (given only the topic and questions, not these findings)
reached the same conclusions.

**Agree:** the version list and dates (2025-09-03, 2026-03-11, 2026-12-01 latest); every
breaking change in section 2; 2022-06-28 still accepted, with no sunset announced; and
the target (2026-12-01, resolving database IDs to data sources and requiring an explicit
choice when there are several).

**Only astra found (checked against the docs, accepted):**
- On 2022-06-28, search leaves multi-source databases out of its results, so they are
  invisible to `search`, not only failing in `get_database`
  (https://developers.notion.com/guides/get-started/upgrade-faqs-2025-09-03).
- The 400 for a multi-source database carries `additional_data.child_data_source_ids`.
  That is useful for error messages; the spec resolves through `GET /databases` anyway.
- `is_archived` / `archive_status` is a *separate* archive state, newer than and distinct
  from trash. The old `archived` field meant trash and maps to `in_trash`; the server must
  not map it to `is_archived` (https://developers.notion.com/reference/patch-page).
- Data-source queries stop at 10,000 results (`request_status.type: incomplete`). This
  doesn't matter here: the server caps at 500.
- Data-source queries reject unknown `filter_properties`; S6 passes only IDs from the schema.
- Comment update and delete went GA on 2026-04-17; templates and views are available.

**Only this pass found:** the code-level map (which lines and tools break when the header
changes) and that `notion-personal-full` is no longer configured.

**Disagreements:** none of substance. Astra rates templates and comment edits as high
priority; this analysis leaves them in the backlog to keep the fix small. That is a
scope call for Paul, not a factual dispute.

**Bottom line:** the API moved three versions. On the old header the server works except
for multi-source databases, and it can't reach any new feature. The fix is one move to
2026-12-01 (spec in `docs/2026-12-api-upgrade-spec.md`).
