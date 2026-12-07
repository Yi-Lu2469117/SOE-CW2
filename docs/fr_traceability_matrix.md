# FR traceability matrix: DeepSeek page operations to library interface

This matrix is a report skeleton. The "Observed on page" column must be checked against a live session of `chat.deepseek.com` on the access date recorded in the AI disclosure. Screenshots should be retained as evidence. "Library boundary" marks operations that are UI or service concerns and are deliberately not implemented in the library.

| Area | Observed page operation | FR | Public method(s) | Implementation note | Demo evidence | Library boundary |
|---|---|---|---|---|---|---|
| Sidebar | Start a new conversation | FR01 | `create_conversation(id, title)` | Creates one XML record with timestamps; duplicate ID is rejected. | Side panel "Run end-to-end demo" | No front-end is required by the assignment. |
| Sidebar | Open an old conversation | FR01 | `get_conversation(id)`, `get_context(id)` | Read returns a detached record; context follows the selected branch. | `bridge/server.py` invoke panel | None |
| Sidebar | Rename a conversation | FR01 | `rename_conversation(id, title)` | No-op when title is unchanged; updates `updated_at`. | Captured click on page mapped to FR01 | None |
| Sidebar | Pin / unpin a conversation | FR02 | `set_pinned(id, pinned)` | Boolean-only input; no-op when unchanged. | Captured click mapped to FR02 | None |
| Sidebar | Delete a conversation | FR01 | `delete_conversation(id)` | Cascades share revocation in the same transaction. | Captured click mapped to FR01 | None |
| Sidebar | Delete all conversations (settings) | FR12 | `delete_all_conversations()` | Single transaction; revokes all active shares. | Experiment script check | None |
| Sidebar | Search conversation history | FR04 | `search(query, scope=...)` | NFC + casefold substring search; trigram index with scan fallback. | Side panel search button | None |
| Sidebar | Page through long lists | FR02, FR04 | `list_conversations(limit, cursor)`, `search(..., cursor)` | Base64 cursors bound to query/scope/source. | Demo with generated dataset | None |
| Main pane | Send a user message | FR05 | `append_user_message(...)` | Requires `expected_endpoint_id`; alternation role checked. | End-to-end demo | The model itself is explicitly out of scope. |
| Main pane | Receive a streamed assistant reply | FR07 | `start_assistant_response`, `append_response_text`, `complete_response` | `generating -> completed` state machine with revision token. | End-to-end demo | Tokens are supplied by the caller; no LLM is invoked. |
| Main pane | Stop generation | FR07 | `stop_response(...)` | Valid only from `generating` or `stopped`. | Captured click mapped to FR07 | None |
| Main pane | Resume / continue generation | FR07 | `resume_response(...)` | Valid only from `stopped`. | Captured click mapped to FR07 | None |
| Main pane | Edit a user message | FR06 | `edit_user_message(...)` | Stores a sibling version instead of overwriting history. | Captured click mapped to FR06 | None |
| Main pane | Regenerate an assistant reply | FR06 | `regenerate_response(...)` | Stores externally supplied alternative text; never calls a model. | Captured click mapped to FR06 | None |
| Main pane | Switch between retained versions | FR06 | `select_version(...)`, `list_versions(...)` | Changes branch selection without deleting versions. | Demo script assertion | None |
| Main pane | Like / dislike a reply | FR08 | `set_feedback`, `clear_feedback`, `get_feedback` | Rating limited to like/dislike, optional reason. | Captured click mapped to FR08 | None |
| Main pane | Deep-thinking mode toggle | FR11 | `update_response_metadata(mode=...)`, `append_assistant_response(metadata=...)` | Stored as `ResponseMode.deep_thinking`; the library does not execute reasoning. | Captured click mapped to FR11 | Actual inference is out of scope. |
| Main pane | Web search toggle and references | FR11 | `update_response_metadata(web_search, search_references)` | References are typed records with id/title/url/snippet. | Captured click mapped to FR11 | External web search is out of scope. |
| Main pane | Token / cost information | FR11 | `update_response_metadata(usage=...)` | `Usage` validates nonnegative decimal text and optional currency. | Panel log | None |
| Main pane | Attach a file or image | FR10 | `add_pending_attachment`, `remove_pending_attachment` | Metadata only: filename, media type, size, external reference. Binary payloads are excluded by the assignment. | Captured click mapped to FR10 | File upload and storage are out of scope. |
| Main pane | Share selected messages | FR09 | `create_share(...)` | Copies selected turns into an immutable local snapshot whitelist. | Captured click mapped to FR09 | Public link hosting and authentication are service concerns. |
| Settings | Manage / revoke share links | FR09 | `list_shares`, `get_share`, `revoke_share` | Revocation clears the stored snapshot. | Panel log | Previously exported copies cannot be recalled. |
| Settings | Export conversation data | FR12 | `export_collection(destination)` | Streaming XML export, hard-link atomic publication, no overwrite. | Side panel download button | None |
| Settings | Allow model improvement toggle | FR12 | `get_data_preferences`, `set_data_preferences` | Declaration only; nothing is transmitted. | Panel log | No external data flow exists. |

## Explicit boundaries to state in the report

1. Copy to clipboard, Markdown/LaTeX rendering, code highlighting and model selection widgets are presentation concerns; the library stores the resulting content and mode metadata but does not render it.
2. Chat generation, cloud synchronisation and public sharing links require a service and network access. The assignment removes model generation from scope and permits any interface form; the library therefore exposes local equivalents (snapshot records, detached reads) and documents the distinction.
3. Binary attachments are excluded by the assignment; only attachment metadata is modelled.
4. Concurrency is provided for cooperating local processes through a permanent `flock` file and a write-ahead transaction journal. Network filesystems, power loss and OS crashes are outside the stated guarantee.
5. Deep retained branches must fit in memory for `context()` traversal; the index and list operations stream from disk and use bounded buffers.
