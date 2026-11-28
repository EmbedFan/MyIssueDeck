# Custom Fields

Projects can define lightweight custom fields for extra item metadata such as
priority, estimate, customer impact, or source URL. Values are stored with each
item, returned by the REST API, shown in the dashboard, and included in Markdown
exports and audit bundles.

## Configure

Add `[custom_fields.<key>]` blocks to a project TOML:

```toml
[custom_fields.priority]
label = "Priority"
type = "select"
required = true
options = ["low", "medium", "high"]

[custom_fields.estimate]
label = "Estimate"
type = "number"

[custom_fields.customer_impact]
label = "Customer impact"
type = "checkbox"

[custom_fields.source_url]
label = "Source URL"
type = "url"
```

Field keys must start with a lowercase letter and may contain lowercase letters,
numbers, `-`, or `_`.

Supported field types:

- `text`: a single line of text
- `textarea`: several lines of text (Markdown); the dashboard shows a text area and renders
  the text on the item page, and the item cards leave it out
- `number`
- `checkbox`
- `select`
- `url`

`select` fields must define `options`. Required fields must be present when an
item is created or updated through the API.

## Fields for some kinds only

A field normally belongs to every item of the project. Add `kinds` to make it belong to
the listed kinds only, for example the fields of a `test` kind:

```toml
[kinds.test]
label = "Test"
prefix = "TEST"

[custom_fields.description]
label = "Description"
type = "textarea"
kinds = ["test"]

[custom_fields.result]
label = "Result"
type = "select"
options = ["Not tested", "Successful", "Partly successful", "Failed"]
default = "Not tested"
required = true
kinds = ["test"]
```

The editor of a Test item (the kind key `test`) has a fixed layout: **Description**,
**Required behaviour** and **Result** (the fields with these keys, when the project defines
them for the Test kind only) come directly below the title, there is no Content field, and
Result has no empty choice. A Test item that already has a body keeps its Content field and
does not show the Description (unless it has a Description value), so nothing is lost; saving
never deletes an existing body. Other kinds are unchanged. `required = true` on Result also
makes the API refuse an empty Result.

For a field with `kinds`:

- every kind in the list must be a kind of the project;
- the default and the `required` rule apply only to items of those kinds;
- a value for it on an item of another kind is refused with `invalid_custom_field`
  (an empty value is ignored);
- the dashboard shows it only for those kinds (on the create form it follows the selected
  kind) and the item page hides it for other kinds;
- a value that is already stored is never deleted, for example when the kind of an item is
  changed, it is only not shown;
- `GET /api/v1/projects/<key>` (and the MCP tool `get_project_config`) list the fields with
  their `kinds`.

A field without `kinds` behaves exactly as before. An older version of IssueDeck ignores
the `kinds` setting (the field then belongs to every kind) and refuses the type `textarea`.

## API

Create or update items with `custom_fields`:

```json
{
  "kind": "feature",
  "title": "Add onboarding report",
  "custom_fields": {
    "priority": "high",
    "estimate": 3,
    "customer_impact": true
  }
}
```

Unknown fields, invalid select options, and non-numeric number values are
rejected with `invalid_custom_field`.

Bulk updates can set custom field values across selected items:

```json
{
  "local_ids": ["FEAT-0001", "FEAT-0002"],
  "custom_fields": {
    "priority": "high",
    "customer_impact": true
  }
}
```

Filter REST list responses with repeated `custom_field` query parameters:

```bash
curl \
  -H "Authorization: Bearer $ISSUEDECK_API_TOKEN" \
  "http://127.0.0.1:8775/api/v1/projects/example/items?custom_field=priority=high"
```

Exact filters use `FIELD=VALUE`. Number fields also support ranges such as
`estimate>=3` and `estimate<=8`. Text, URL, and number fields support presence
checks with `FIELD:*`, `FIELD:present`, or `FIELD:missing`.

## Dashboard

The item create/edit form renders configured custom fields automatically.
Submitted values appear in list summaries and on the item detail page. The list
filter panel also renders configured custom fields, so saved dashboard filters
can include exact values such as `priority=high` or `customer_impact=true`,
numeric min/max ranges such as `estimate >= 3`, and presence checks such as
`source_url` has a value. The list bulk-action panel can set configured custom
fields on all selected items; blank controls leave existing values unchanged.

## Imports

CSV and JSON imports can map source columns or object keys into project custom
fields with `custom.<field_key>=alias` field aliases:

```bash
uv run issuedeck import-csv backlog.csv \
  --config server.toml \
  --project-key example \
  --field-alias custom.priority=Priority \
  --field-alias custom.estimate=Points
```

The same alias syntax is available in the dashboard file-import form. Markdown
task-list imports do not map custom fields because task lines do not carry
structured per-field metadata.
