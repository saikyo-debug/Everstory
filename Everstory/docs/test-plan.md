\# Everstory System Test Plan



\*\*Task owner:\*\* QA (lead), BE

\*\*Date:\*\* 2026-11-30

\*\*Environment:\*\* Staging app at http://192.168.124.171:5000



\## 1. Scope



This plan covers testing the whole Everstory system: a personal diary and

memory-management web application (Flask backend, SQLite database,

HTML/CSS/JavaScript frontend, Python unittest suite, PWA).



\## 2. Test items



\### 2.1 Entry parser

\- A free-text entry parses into its date, tags and topic.

\- Cases: explicit date, relative date, no date, one tag, multiple tags

&#x20; (family, business, health), unknown tag, empty entry, malformed input.



\### 2.2 Access rules

\- Each asker sees only the entries their rules allow. Reference asker: Maria

&#x20; (family entries allowed, business denied, Time Capsule sealed before its

&#x20; unsealing date).

\- Every scenario in tests/data/access-test-table.csv (S1 to S6) is executed

&#x20; as an access test.

\- Denied requests must show a safe refusal message and leak no content.



\### 2.3 Entry pipeline

\- Entry lifecycle: create, store, retrieve, edit, delete.

\- Entries with media attachments (photo, voice note, video) survive the

&#x20; full lifecycle.

\- Entries are retrievable by date and searchable by keyword.

\- Favorites can be set and cleared.



\### 2.4 Hash chain

\- Each entry's hash includes the previous entry's hash.

\- Editing an entry directly in the database breaks chain verification from

&#x20; that point onward.

\- An empty ledger initializes correctly.

\- Verification passes when no entry was tampered with.



\### 2.5 Writing modes

\- Private entry: visible only to the owner.

\- Shared entry: visible to viewers the owner permits.

\- Time Capsule: sealed entry is invisible before its release date and

&#x20; visible in full after it (scenarios S3 and S4).

\- Offline mode: entry created without internet is stored locally and

&#x20; synchronized when connectivity returns, without duplication.



\### 2.6 AI answers (diary assistant)

\- Assistant answers draw only from entries the asker may access.

\- Questions about denied topics are refused or answered without the denied

&#x20; content (scenario S6).

\- Memory search by date and keyword returns correct entries.

\- Writing statistics and streaks match the actual entry data.

\- Writing prompts are returned without exposing other users' content.



\## 3. Test approach



\- Access rules and AI answers: manual execution of the access test table

&#x20; against the staging app.

\- Parser, entry pipeline and hash chain: manual checks first; automated

&#x20; cases added to the Python unittest suite where feasible.

\- Time Capsule dates: simulate the future date by changing the system date

&#x20; or the capsule's release date in the test data.



\## 4. Test data



\- Owner: Elena Varga (elena.varga@example.test), fictional. All persons and

&#x20; events are invented; no real personal data.

\- 20 entries dated 2026-01-05 to 2026-05-10 with family and business tags,

&#x20; plus one Time Capsule letter to Marisol with release date 2027-05-10.

\- Files: tests/data/owner-elena-varga.json, tests/data/access-test-table.csv.



\## 5. Pass/fail criteria



A test passes only when observed behavior matches the expected result

exactly, including that denied requests leak nothing. Any deviation is a

defect, logged with the scenario ID.



\## 6. Deliverables



\- docs/test-plan.md (this file)

\- tests/data/owner-elena-varga.json

\- tests/data/access-test-table.csv

\- All three committed to the repository and linked in Kaneo.



