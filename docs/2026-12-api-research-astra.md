# Notion REST API changes since `2022-06-28`

**Research date:** December 23, 2026  
**Latest API version:** `2026-12-01`  
**Scope:** Public REST API at `https://api.notion.com/v1`, independent of SDK versions and Notion’s hosted MCP server.

## 1. Released API versions

Three new `Notion-Version` values have been released since `2022-06-28`.

| Version | Version date | Principal changes |
|---|---|---|
| `2025-09-03` | September 3, 2025 | Databases and data sources separated. [Upgrade guide](https://developers.notion.com/guides/get-started/upgrade-guide-2025-09-03) |
| `2026-03-11` | March 11, 2026 | Block positioning, trash fields, meeting notes. [Upgrade guide](https://developers.notion.com/guides/get-started/upgrade-guide-2026-03-11) |
| **`2026-12-01`** | **December 1, 2026** | Seven breaking changes involving property retrieval, filters, Markdown and validation. [Upgrade guide](https://developers.notion.com/guides/get-started/upgrade-guide-2026-12-01) |

The [official version history](https://developers.notion.com/reference/changes-by-version) confirms this sequence. Notion generally introduces new versions for backwards-incompatible changes. New endpoints and optional fields can ship independently. The `/v1` URL prefix is independent of the version header. [Versioning policy](https://developers.notion.com/reference/versioning)

The September 2025 version was available in late August, and the December 2026 release was announced November 30. The table uses the official version dates. [2025 FAQ](https://developers.notion.com/guides/get-started/upgrade-faqs-2025-09-03) · [Changelog](https://developers.notion.com/page/changelog)

## 2. Breaking changes by version

### `2025-09-03` — Databases and data sources

A database became a **container** holding one or more data sources. Each data source has its own ID, schema and rows. Existing database IDs remain valid as container identifiers. [Migration FAQ](https://developers.notion.com/guides/get-started/upgrade-faqs-2025-09-03)

All paths below are relative to `/v1`.

| Operation | `2022-06-28` | `2025-09-03` onward |
|---|---|---|
| Retrieve database | `GET /databases/{id}` includes schema | Returns container and `data_sources[]` with IDs and names. [Reference](https://developers.notion.com/reference/retrieve-database) |
| Retrieve schema | Database `properties` | `GET /data_sources/{id}`. [Reference](https://developers.notion.com/reference/retrieve-a-data-source) |
| Query rows | `POST /databases/{id}/query` | `POST /data_sources/{id}/query`. [Legacy](https://developers.notion.com/reference/post-database-query) · [Current](https://developers.notion.com/reference/query-a-data-source) |
| Create database | Top-level `properties` | `initial_data_source.properties`. [Reference](https://developers.notion.com/reference/create-database) |
| Update schema | `PATCH /databases/{id}` | `PATCH /data_sources/{id}`. Container metadata remains on the database endpoint. [Data source](https://developers.notion.com/reference/update-a-data-source) · [Database](https://developers.notion.com/reference/update-database) |
| Search object filter | `page`, `database` | `page`, `data_source`. [Reference](https://developers.notion.com/reference/post-search) |
| Search results | Database objects | Data-source objects, potentially several per database. [Upgrade guide](https://developers.notion.com/guides/get-started/upgrade-guide-2025-09-03) |
| Relation schema | `database_id` | Write `data_source_id`. Responses include both identifiers. [Upgrade guide](https://developers.notion.com/guides/get-started/upgrade-guide-2025-09-03) |

**Parent shapes and page creation**

For `POST /v1/pages` creating a database row, change the parent from:

```json
{"type":"database_id","database_id":"<database-id>"}
```

to:

```json
{"type":"data_source_id","data_source_id":"<data-source-id>"}
```

Page properties must match the selected data source’s schema. The migration guide explicitly allows adopting `data_source_id` for page creation and relation definitions before upgrading the version header. [Create page](https://developers.notion.com/reference/post-page) · [Upgrade guide](https://developers.notion.com/guides/get-started/upgrade-guide-2025-09-03)

Typical returned parent relationships are:

| Object | Parent |
|---|---|
| Database inside a page | `{"type":"page_id","page_id":"…"}` |
| Data source | `{"type":"database_id","database_id":"…"}` |
| Row page | `{"type":"data_source_id","data_source_id":"…","database_id":"…"}` |
| Ordinary child page | `{"type":"page_id","page_id":"…"}` |

The row page’s `database_id` is supplied for convenience. Data sources also expose `database_parent`. [Parent object](https://developers.notion.com/reference/parent-object) · [Migration FAQ](https://developers.notion.com/guides/get-started/upgrade-faqs-2025-09-03)

**Correct search request**

```json
{
  "filter": {
    "property": "object",
    "value": "data_source"
  }
}
```

The 2025 upgrade guide contains inconsistent examples using `PATCH` for queries and `filter.type` for search. The endpoint references specify `POST` and `filter.property`. [Query reference](https://developers.notion.com/reference/query-a-data-source) · [Search reference](https://developers.notion.com/reference/post-search)

**Other effects**

- Comments, file uploads, users, authentication and block APIs had no breaking changes in this release. [FAQ](https://developers.notion.com/guides/get-started/upgrade-faqs-2025-09-03)
- Versioned webhook subscriptions changed `database.content_updated` and `database.schema_updated` to corresponding `data_source.*` events and introduced additional data-source events and parent IDs. [Upgrade guide](https://developers.notion.com/guides/get-started/upgrade-guide-2025-09-03)

### `2026-03-11` — Three breaking changes

| Previous | Replacement | Effect |
|---|---|---|
| `after: "<block-id>"` | `position: {"type":"after_block","after_block":{"id":"<block-id>"}}` | Append block children also supports `start` and `end`. |
| `archived` | `in_trash` | Removed from requests and responses for pages, blocks, databases and data sources. |
| `transcription` | `meeting_notes` | Both block type discriminator and corresponding payload key change. |

Source for all three changes: [March 2026 upgrade guide](https://developers.notion.com/guides/get-started/upgrade-guide-2026-03-11).

`in_trash` was introduced in April 2024. On earlier versions, `archived` remains a deprecated alias. Trash or restore a page using `PATCH /pages/{id}` with `{"in_trash":true}` or `false`. [Page object](https://developers.notion.com/reference/page) · [Changelog](https://developers.notion.com/page/changelog)

**Important distinction:** The newer `is_archived` field represents a separate archive state. Current page schemas expose both `is_archived` and `in_trash`. Data-source queries accept `is_archived`, while Search supports `filter.in_trash`. [Update page schema](https://developers.notion.com/reference/patch-page.md) · [Changelog](https://developers.notion.com/page/changelog)

### `2026-12-01` — Seven breaking changes

| Area | New behavior |
|---|---|
| 1. Page properties | Search and data-source queries return only the title property by default. Request additional properties explicitly using `filter_properties`. |
| 2. Status filters | `equals` and `does_not_equal` match option names only. Use `group_equals` and `group_does_not_equal` for status groups. |
| 3. Markdown format | `markdown_version: "v2"` becomes the default. Explicit `"v1"` returns HTTP 400. |
| 4. Markdown replacement | `replace_content_range` is rejected. Use `update_content` with `content_updates` containing `old_str` and `new_str`. |
| 5. Markdown insertion | `insert_content.after` must uniquely match a block’s beginning. Ellipses are literal. Prefer `position` with `after_content` and `anchor`. |
| 6. Person names | Unnamed people return `name: null`. Handle missing names explicitly. |
| 7. Property limits | Writing multiple entries to a single-entry files or people property returns HTTP 400 `validation_error`. |

Sources for all seven changes: [December 2026 upgrade guide](https://developers.notion.com/guides/get-started/upgrade-guide-2026-12-01) · [Official version history](https://developers.notion.com/reference/changes-by-version).

Two particularly important implications for MCP implementations:

- **Property retrieval:** `GET /pages/{id}` retains its previous default property behavior. Data-source search results retain their schemas. Search skips unknown requested properties, whereas data-source queries reject them. [Upgrade guide](https://developers.notion.com/guides/get-started/upgrade-guide-2026-12-01)
- **Markdown:** The format change affects page creation, page Markdown retrieval and editing, and comment creation and editing. V2 also changes nesting, block separators and markup syntax. [Markdown migration guide](https://developers.notion.com/guides/data-apis/migrate-to-notion-flavored-markdown)

## 3. Is `2022-06-28` still supported?

**Yes, according to Notion’s published support policy.** No sunset date has been announced for `2022-06-28` or older REST API versions. Notion says it currently has no plans to discontinue older versions. [Versioning FAQ](https://developers.notion.com/reference/versioning) · [2025 migration FAQ](https://developers.notion.com/guides/get-started/upgrade-faqs-2025-09-03)

| Scenario using `2022-06-28` | Documented behavior |
|---|---|
| Existing single-source database | Continues working. |
| Read, update or query a multi-source database | HTTP 400 `validation_error`. |
| Create a page using an ambiguous database parent | Fails. |
| Write a relation targeting an ambiguous database | Fails. |
| Search for a multi-source database | Database omitted from results. |

Sources: [Migration FAQ](https://developers.notion.com/guides/get-started/upgrade-faqs-2025-09-03) · [Upgrade guide](https://developers.notion.com/guides/get-started/upgrade-guide-2025-09-03).

The documented error includes useful migration metadata:

```json
{
  "status": 400,
  "code": "validation_error",
  "additional_data": {
    "error_type": "multiple_data_sources_for_database",
    "database_id": "...",
    "child_data_source_ids": ["...", "..."],
    "minimum_api_version": "2025-09-03"
  }
}
```

[Official error example](https://developers.notion.com/guides/get-started/upgrade-faqs-2025-09-03)

**Separate deprecation:** Enhanced Markdown `v1` is scheduled for eventual retirement across API versions. Notion promises at least three months’ notice. An exact retirement date is **UNVERIFIED**. [Markdown version policy](https://developers.notion.com/guides/data-apis/working-with-markdown-content)

**Verification limitation:** Acceptance of `2022-06-28` is verified from official documentation. A live authenticated API request was **UNVERIFIED**.

## 4. New endpoints worth supporting in a general-purpose MCP server

The following priorities are my recommendations. Paths are relative to `/v1`.

### High priority

| Feature | Endpoints | Documentation |
|---|---|---|
| Data sources | `POST /data_sources`, `GET/PATCH /data_sources/{id}`, `POST /data_sources/{id}/query` | [Create](https://developers.notion.com/reference/create-a-data-source) · [Retrieve](https://developers.notion.com/reference/retrieve-a-data-source) · [Update](https://developers.notion.com/reference/update-a-data-source) · [Query](https://developers.notion.com/reference/query-a-data-source) |
| Page Markdown | `GET/PATCH /pages/{id}/markdown`, plus `markdown` on `POST /pages` | [Markdown guide](https://developers.notion.com/guides/data-apis/working-with-markdown-content) |
| Move page | `POST /pages/{id}/move` with a page or data-source parent | [Move page](https://developers.notion.com/reference/move-page) |
| Templates | `GET /data_sources/{id}/templates`, plus `template` on page creation and update | [List templates](https://developers.notion.com/reference/list-data-source-templates) · [Template guide](https://developers.notion.com/guides/data-apis/creating-pages-from-templates) |
| File uploads | `POST /file_uploads`, `POST /file_uploads/{id}/send`, `POST /file_uploads/{id}/complete`, `GET /file_uploads/{id}`, `GET /file_uploads` | [File guide](https://developers.notion.com/guides/data-apis/working-with-files-and-media) · [Create](https://developers.notion.com/reference/create-file) · [Send](https://developers.notion.com/reference/upload-file) · [Complete](https://developers.notion.com/reference/complete-file-upload) · [Retrieve](https://developers.notion.com/reference/retrieve-file-upload) · [List](https://developers.notion.com/reference/list-file-uploads) |
| Comments | `GET/POST /comments`, `GET/PATCH/DELETE /comments/{id}` | [List](https://developers.notion.com/reference/list-comments) · [Create](https://developers.notion.com/reference/create-a-comment) · [Retrieve](https://developers.notion.com/reference/retrieve-comment) · [Update](https://developers.notion.com/reference/update-a-comment) · [Delete](https://developers.notion.com/reference/delete-a-comment) |

Implementation details:

- **Markdown:** Support `update_content`, `replace_content` and `insert_content`. Large writes can use `allow_async: true` and poll `GET /async_tasks/{task_id}`. [Markdown guide](https://developers.notion.com/guides/data-apis/working-with-markdown-content) · [Async tasks](https://developers.notion.com/reference/retrieve-async-task)
- **Templates:** Support default and explicit template IDs. Application is asynchronous, and page creation with a template excludes `children`. Existing pages can use `erase_content` when applying templates. [Create page](https://developers.notion.com/reference/post-page) · [Update page](https://developers.notion.com/reference/patch-page)
- **Uploads:** Support direct uploads, multipart uploads exceeding 20 MiB, and imports from public URLs. [File guide](https://developers.notion.com/guides/data-apis/working-with-files-and-media)
- **Comments:** Initial comment APIs launched July 19, 2022. Updates and deletion became generally available April 17, 2026. Ordinary integrations can edit or delete their own comments only. Creation supports page, block and discussion targets, with either `rich_text` or inline `markdown`. [Historical changelog](https://developers.notion.com/guides/resources/historical-changelog) · [Changelog](https://developers.notion.com/page/changelog) · [Create comment](https://developers.notion.com/reference/create-a-comment)

### Medium priority

| Feature | Endpoints | Documentation |
|---|---|---|
| Saved database views | `GET/POST /views`, `GET/PATCH/DELETE /views/{id}` | [List](https://developers.notion.com/reference/list-views) · [Create](https://developers.notion.com/reference/create-view) · [Retrieve](https://developers.notion.com/reference/retrieve-a-view) · [Update](https://developers.notion.com/reference/update-a-view) · [Delete](https://developers.notion.com/reference/delete-view) |
| Execute saved views | `POST /views/{id}/queries`, `GET/DELETE /views/{id}/queries/{query_id}` | [Execute](https://developers.notion.com/reference/create-view-query) · [Paginate](https://developers.notion.com/reference/get-view-query-results) · [Delete cached query](https://developers.notion.com/reference/delete-view-query) |
| Meeting notes | `POST /blocks/meeting_notes`, `POST /blocks/meeting_notes/query` | [Create](https://developers.notion.com/reference/create-meeting-note) · [Query](https://developers.notion.com/reference/query-meeting-notes) |
| Full-page meeting notes | `POST /meeting_notes`, `PATCH /meeting_notes/{id}` | [Create](https://developers.notion.com/reference/create-meeting-note-page) · [Update](https://developers.notion.com/reference/update-meeting-note-page) |
| Custom emojis | `GET /custom_emojis` | [List custom emojis](https://developers.notion.com/reference/list-custom-emojis) |

Views launched March 19, 2026. Data-source and view queries acquired a 10,000-result pagination ceiling on April 20, 2026. Servers should surface `request_status.type: "incomplete"` and preserve opaque pagination cursors. [Changelog](https://developers.notion.com/page/changelog) · [Pagination policy](https://developers.notion.com/reference/versioning)

### Recommended migration strategy

For a general-purpose MCP implementation, I recommend:

1. Target **`Notion-Version: 2026-12-01`** explicitly.
2. Resolve database IDs into data-source IDs, requiring an explicit selection when multiple sources exist.
3. Preserve existing tool names where practical while translating their inputs to current REST endpoints.
4. Explicitly request needed page properties and use Markdown `v2`.
5. Retain block-level operations for structured content editing.
6. Add file uploads, comments, templates, page moves and saved views as separate tools.

The highest-risk migration areas are **database identity, silent omission of page properties, and Markdown editing semantics**. These deserve dedicated compatibility tests before changing the default version. [2025 migration guide](https://developers.notion.com/guides/get-started/upgrade-guide-2025-09-03) · [2026 migration guide](https://developers.notion.com/guides/get-started/upgrade-guide-2026-12-01)