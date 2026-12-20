# Spec Delta

## Purpose

Lets a user optionally fill save-dialog metadata from the selected pages' OCR
text using an OpenAI-compatible LLM endpoint configured through environment
variables rather than stored settings.

## ADDED Requirements

### Requirement: Opt-in AI suggestion action
The Document Metadata frame of the save dialog, including the email flow that
reuses it, SHALL include a labelled **Suggest with AI** button only when a
valid AI connection is present in the environment. Without a valid connection
the button SHALL be absent. Merely opening the dialog SHALL NOT send data.

#### Scenario: Button is shown with metadata when configured
- **WHEN** the save dialog is shown with a valid AI connection in the
  environment
- **THEN** the Document Metadata frame includes a **Suggest with AI** button

#### Scenario: Email dialog offers the button when configured
- **WHEN** the email dialog is shown with a valid AI connection in the
  environment
- **THEN** its Document Metadata frame includes a **Suggest with AI** button

#### Scenario: Unconfigured dialog omits the button
- **WHEN** the environment lacks a valid AI base URL or model
- **THEN** the dialog has no **Suggest with AI** button

#### Scenario: Opening sends no data
- **WHEN** the save dialog opens with AI configured
- **THEN** no AI request is made until the user activates the button

### Requirement: Connection settings come only from the environment
The AI connection SHALL be read from `SCANTPAPER_LLM_BASE_URL` and
`SCANTPAPER_LLM_MODEL`, plus optional `SCANTPAPER_LLM_API_KEY`. Values SHALL NOT
be read from or written to scantpaper's configuration or preferences, shown in
widgets, logged, or included in error messages. The connection SHALL be read
from the environment when the button is built and again when activated.

#### Scenario: Saving does not persist connection values
- **WHEN** the user saves a document after using AI suggestions
- **THEN** the configuration contains no AI URL, model, or API key

#### Scenario: Settings UI has no credential fields
- **WHEN** preferences and save-dialog widgets are built
- **THEN** none exposes an AI URL, model, or token entry

#### Scenario: Logs and error messages omit connection secrets
- **WHEN** an AI request succeeds or fails while logging is enabled
- **THEN** no API key appears in logs, dialogs, or metadata fields

### Requirement: Endpoint transport validates URLs and protects credentials
The base URL SHALL be an absolute URL with no userinfo, query, or fragment.
Remote endpoints MUST use HTTPS with certificate verification enabled. HTTP is
allowed only for loopback hosts. Redirects SHALL NOT be followed, and any API
key SHALL be sent only as a Bearer authorization header to the validated
endpoint. Invalid settings SHALL prevent the request.

#### Scenario: Remote plain HTTP is rejected
- **WHEN** the base URL is `http://example.com/v1`
- **THEN** the settings are invalid and no request is made

#### Scenario: Loopback HTTP is accepted
- **WHEN** the base URL is `http://127.0.0.1:11434/v1` and a model is set
- **THEN** the connection is valid and a request may be sent

#### Scenario: URL credentials are rejected
- **WHEN** the base URL contains a username, password, query, or fragment
- **THEN** the settings are invalid and no request is made

#### Scenario: Redirect responses are not followed
- **WHEN** the endpoint responds with a redirect
- **THEN** the request fails without contacting the redirect target

#### Scenario: Authorization is sent only with a configured key
- **WHEN** the optional API key is unset and the endpoint is loopback
- **THEN** the request has no authorization header

### Requirement: Request uses OpenAI-compatible chat completions without tools
Activating **Suggest with AI** SHALL send a `POST` request to
`<base>/chat/completions` with JSON containing the configured model,
non-streaming chat messages, and no tools or functions. The document OCR text
SHALL be marked as untrusted content and the model SHALL be asked for a JSON
metadata object only.

#### Scenario: Request body has model and messages
- **WHEN** the user activates the button
- **THEN** the endpoint receives the configured model and chat messages
  containing the bounded document excerpt

#### Scenario: Request has no tool access
- **WHEN** the user activates the button
- **THEN** the request body contains no `tools` or `functions` definition

#### Scenario: Streaming is disabled
- **WHEN** the user activates the button
- **THEN** the request body specifies non-streaming completion

### Requirement: AI activation sends bounded OCR from the current range
Activating the button SHALL use only the OCR text layers of pages in the
dialog's current page range and send a bounded excerpt with no images, file
paths, document metadata, stored suggestion history, or other application
configuration. If more text is available than the budget, the excerpt SHALL be
truncated at a line or page boundary.

#### Scenario: Current page range determines the excerpt
- **WHEN** the page range is changed from page 1 to page 2 and the user
  activates the button
- **THEN** the request contains page 2 text and not page 1 text

#### Scenario: Large page text is bounded
- **WHEN** the selected pages contain more OCR text than the prompt budget
- **THEN** the request carries only the bounded excerpt

### Requirement: Missing OCR is reported without a request
When no page in the current range has a non-empty text layer, activating
**Suggest with AI** SHALL leave all metadata fields unchanged, make no network
request, and tell the user that no OCR text was found.

#### Scenario: No OCR text in range
- **WHEN** no selected page has OCR text and the user activates the button
- **THEN** no AI request is made and no metadata field changes

### Requirement: AI response is strict validated JSON
After trimming whitespace and an optional single Markdown JSON code fence, the
assistant message content SHALL decode as one JSON object. The optional fields
`title`, `author`, `subject`, `keywords`, and `date` SHALL be validated:
`title` at most 160 characters, `author` 80, `subject` 120, `keywords` an
array of at most 6 non-empty terms, and `date` an ISO `YYYY-MM-DD` with a
plausible year. Any invalid recognised field SHALL reject the whole response.
Unknown fields SHALL be ignored.

#### Scenario: Valid JSON is accepted
- **WHEN** the assistant returns a JSON object with a title and keywords
- **THEN** the response is accepted

#### Scenario: Malformed JSON is rejected
- **WHEN** the assistant returns prose, invalid JSON, or a non-object value
- **THEN** the response is rejected and no field changes

#### Scenario: Overlong field rejects the response
- **WHEN** the assistant returns a title longer than 160 characters and a
  valid author
- **THEN** the whole response is rejected and neither field changes

#### Scenario: Invalid date rejects the response
- **WHEN** the assistant returns a date that is not an ISO date or has an
  implausible year
- **THEN** the response is rejected and the date field keeps its value

#### Scenario: Unknown keys are ignored
- **WHEN** the assistant includes an extra key not used for metadata
- **THEN** the known suggestions are still accepted

### Requirement: Valid AI suggestions replace metadata values
For an accepted AI response, each supplied field SHALL replace its current
value, including a value loaded from configuration or imported metadata. A
field without a suggestion SHALL keep its current value. A date suggestion
SHALL activate **Specify** so the date entry is visible.

#### Scenario: Found fields replace existing values
- **WHEN** the title is `Old Title` and the accepted response has a new title
- **THEN** the title field is replaced with the new title

#### Scenario: Absent fields stay unchanged
- **WHEN** the accepted response supplies no author and the author field has
  an existing value
- **THEN** the author field keeps its value

#### Scenario: Suggested date becomes visible
- **WHEN** the accepted response supplies a valid date
- **THEN** the **Specify** control is active and the date entry shows that
  date

### Requirement: User edits during a pending request are preserved
An AI request SHALL NOT overwrite metadata fields or date controls that the
user changed after activating the button. Unchanged fields SHALL still receive
accepted suggestions when the response arrives.

#### Scenario: Title edited while awaiting response
- **WHEN** the user edits the title after clicking the button and an AI
  response arrives with a title and author
- **THEN** the edited title is kept and the author is filled

#### Scenario: Date edited while awaiting response
- **WHEN** the user changes the date selection or date entry while awaiting a
  response
- **THEN** the response does not alter the date controls

### Requirement: AI suggestions do not change pages or completion history
Activating the AI action and receiving its result SHALL NOT run OCR, modify
pages, stored images, text layers, or undo history, and SHALL NOT add
suggested values to completion suggestion lists. A later save SHALL still add
the saved values through the existing path.

#### Scenario: Pages and undo history are untouched
- **WHEN** the user activates AI suggestions
- **THEN** pages, text layers, images, and undo state are unchanged

#### Scenario: Completion history is unchanged on click
- **WHEN** the stored title suggestions are `["Old"]` and the AI result has
  `New`
- **THEN** the title suggestion list remains `["Old"]`

#### Scenario: Saving records saved values as before
- **WHEN** an AI-suggested value is saved with the document
- **THEN** that value is added to the stored completion suggestions

### Requirement: Pending AI requests are exclusive and abandoned on invalidation
While a metadata suggestion request is pending, both **Suggest from OCR** and
**Suggest with AI** SHALL be disabled and further clicks ignored. If the
dialog is hidden or destroyed, or the page range changes, before the result
arrives, the pending AI request SHALL be abandoned, its result discarded, no
message shown, and the buttons restored.

#### Scenario: Second click is ignored while pending
- **WHEN** an AI request is pending and the user tries to activate another
  suggestion action
- **THEN** no second request starts

#### Scenario: Hiding the dialog discards the result
- **WHEN** the dialog is hidden before the AI response arrives
- **THEN** the response changes no fields and shows no message

#### Scenario: Changing the page range discards the result
- **WHEN** the page range changes before the AI response arrives
- **THEN** the response changes no fields and the suggestion buttons become
  available again

### Requirement: AI failures report safely without partial changes
Configuration, network, timeout, redirect, HTTP error, response-size, and
response-format failures SHALL leave every metadata field unchanged, restore
the suggestion buttons, and tell the user the request failed. An HTTP error
message MAY include the status code but SHALL NOT include the API key, request
prompt or OCR text, raw response body, or connection URL. An accepted response
with no usable suggestions SHALL leave fields unchanged and report that no
metadata was suggested.

#### Scenario: HTTP error reports status without secrets
- **WHEN** the endpoint returns HTTP 401
- **THEN** the user is told the request failed with status 401 and no fields
  change

#### Scenario: Response body is not displayed
- **WHEN** the endpoint returns an error body or malformed JSON
- **THEN** the raw body is not shown and no fields change

#### Scenario: No usable suggestions
- **WHEN** the accepted JSON object contains no non-empty metadata fields
- **THEN** no fields change and the user is told no metadata was suggested
