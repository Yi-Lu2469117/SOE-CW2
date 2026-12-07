# Literature review outline

Use this as the skeleton for Component 1. Every bracketed item is a placeholder to be replaced with a verified citation (author, year, title, venue, DOI or stable URL). Do not submit unverified references.

## 1. Why a conversation-context store is a semi-structured data problem

- Conversations are trees with optional branches, not flat relational rows. [PLACEHOLDER: semi-structured data / XML survey]
- Compare relational normalisation with a nested XML model. [PLACEHOLDER: Date & Darwen or another relational-model reference]
- XML Schema as a contract for externally supplied data. [PLACEHOLDER: W3C XML Schema recommendation]
- Reading position: introduce the need for a deterministic current path (`context()`) and retained alternatives.

## 2. XML storage and query strategies

- Native XML databases versus XML documents on a filesystem. [PLACEHOLDER: native XML DBMS survey]
- Indexing text in XML: inverted indexes, trigram indexes, and substring search. [PLACEHOLDER: information retrieval textbook]
- Streaming parsing and memory bounds for large documents. [PLACEHOLDER: lxml documentation or streaming XML paper]
- Reading position: motivate this project's choice of XSD-validated files, a rebuildable trigram index, and external merge sorting.

## 3. Transaction management and concurrency

- ACID properties and the meaning of each guarantee. [PLACEHOLDER: transaction processing textbook, e.g. Bernstein & Newcomer]
- Write-ahead logging, commit markers and ARIES-style recovery. [PLACEHOLDER: Gray / ARIES paper]
- Advisory file locking for cooperating processes on a local filesystem. [PLACEHOLDER: POSIX flock documentation]
- Optimistic concurrency control with revision tokens. [PLACEHOLDER: optimistic concurrency control reference]
- Reading position: explain why the implementation distinguishes abort, commit-pending recovery and unknown outcome, and why durability claims are deliberately scoped.

## 4. Large-data-volume handling

- External sorting and bounded-memory merge strategies. [PLACEHOLDER: algorithms or database systems textbook]
- Derived indexes as rebuildable state, with checksum validation. [PLACEHOLDER: storage system paper on index rebuild / checksums]
- Sharding by content hash versus range partitioning. [PLACEHOLDER: distributed data systems reference]
- Reading position: connect theory to 256 trigram shards, 16 MB sort buffer, 16-way merge and `ready.xml`.

## 5. Related systems and products

- Browser-based chat applications: history, branching, sharing and attachments. [PLACEHOLDER: documentation or study of ChatGPT / DeepSeek / Claude conversation features]
- Local-first data management and offline persistence. [PLACEHOLDER: local-first software paper]
- Reading position: show what the library borrows and what it intentionally leaves to a front-end or service.

## 6. Gap statement and contribution of this project

- Existing work often assumes a database server or a cloud service; this project targets a portable XML library with explicit process-level concurrency.
- Most chat UIs hide versioning and recovery; this project exposes them through a typed API and a journal.
- Summarise how the design satisfies the non-functional requirements: concurrency, 10 GB XML ceiling, validation and recoverability.

## Reference list template

[1] Author, A. (Year). Title. Journal/Conference, volume(issue), pages. DOI.
[2] Author, B. (Year). Title. Publisher.
[3] Organisation (Year). Specification or documentation title. URL (accessed YYYY-MM-DD).

## Verification checklist before submission

- [ ] Every placeholder replaced by a real source.
- [ ] DOI or stable URL checked and access date recorded.
- [ ] Each literature theme linked back to a concrete design decision in Component 2.
- [ ] AI disclosure lists the tools used to locate and summarise these sources.
