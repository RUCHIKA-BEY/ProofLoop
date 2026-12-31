# ProofLoop

**Resolved has to be proved.**

ProofLoop is a citizen-accountable grievance resolution prototype for civic complaints in Bengaluru. A closure claim needs repair evidence, the complainant can challenge it, and lifecycle events are recorded in a tamper-evident history.

Built by Team Ctrl+Chaos for Incursion 2027, Track 04: Glass Wall, problem statement GW-3: Close the Loop. ProofLoop builds on the original Namma CivicLens project (see [Attribution and team](#attribution-and-team)).

> **Prototype.** ProofLoop is not an official BBMP system and is not connected to BBMP operational systems. Please read [Known limitations](#known-limitations).

## Contents

- [The problem](#the-problem)
- [Demo](#demo)
- [What ProofLoop does](#what-prooflop-does)
- [Known limitations](#known-limitations)
- [Architecture](#architecture)
- [Technology stack](#technology-stack)
- [Implementation highlights](#implementation-highlights)
- [Local setup](#local-setup)
- [Testing](#testing)
- [Attribution and team](#attribution-and-team)

## The problem

A grievance marked "Closed" in an administrative system is not the same as a problem confirmed fixed.

A historical BBMP grievance extract illustrates how differently the two labels were used:

| Measure | Value |
| --- | --- |
| Grievances | 25,065 |
| Period | February to May 2020 |
| Marked "Closed" | 88.5% |
| Marked "Resolved" | 2.3% |

These figures come from **one of eight historical data files**. They do not describe the complete BBMP grievance history or current BBMP performance. The extract does not define its status labels or contain closure evidence, so it does not show that the "Closed" complaints were left unfixed. See [Historical data provenance](docs/HISTORICAL_DATA_PROVENANCE.md).

ProofLoop separates a staff claim of closure from confirmation by the person who reported the problem.

## Demo

- **Live demo:** https://proofloop-orcin.vercel.app
- **Demo video:** `https://drive.google.com/file/d/1zuTnh6Oox704RnaVWwNOBSx4uixFtXj3/view?usp=sharing`


Judge demo guide (5 minutes)

Live app: https://proofloop-orcin.vercel.app — first load may take ~40 seconds while the free backend wakes. Refresh once if a page looks empty.

1.Report (citizen, no login): Report issue → upload a geo-tagged JPEG (photos without GPS metadata are rejected by design) → choose category → describe → confirm location → Submit. Save the private claim code shown on the receipt — it is shown once and is needed to confirm/dispute closure. The public complaint ID is for tracking.


2.Track: Track → enter complaint ID → see status, department, timeline and Resolution Receipt link.


3.Staff login: Sign in → Staff demo login credentials are provided in the submission form(Project description). Dashboard shows totals, flagged evidence and SLA overview.


4.Close with evidence: Incident management → open a case → try closing without repair photo (rejected) → upload repaired photo → Marked Resolved / Pending Verification.


5.Integrity flag: Upload the same repair photo to another case → exact-match flag → supervisor acknowledgement required before verification.


6.Citizen decision: Track the case → enter claim code → confirm or dispute with a reason. Disputes go to the supervisor contested queue.


7.Receipt: Open Resolution Receipt → hash chain verification + QR. It verifies recorded history, not physical repair.


8.Ward promises: Ward works → Ward 61 Radhakrishna Temple → ₹250 lakh tender works + labelled historical baseline.


## What ProofLoop does

### 1. Evidence Gate

Staff cannot mark a complaint resolved while work orders are open or when it has no repair photo. This applies to administrators too. Each closure claim opens a numbered **resolution round** that records the repair evidence IDs and their SHA-256 values.


### 2. Resolution State Model

| State | Meaning |
| --- | --- |
| Submitted | Reported; no closure claimed |
| Marked Resolved | Staff claim the work is done; awaiting verification |
| Verified Resolved | The complainant confirmed a closure claim that had repair evidence |
| Provisionally Closed-Unverified | A supervisor recorded that there was no citizen response |
| Disputed | The complainant says the problem is still present |
| Reopened | A supervisor upheld the dispute |

Before closure, a complaint can also pass through working stages: Under Review, Assigned, In Progress, Under Construction, Work Completed, Verification In Progress and On Hold.

```mermaid
stateDiagram-v2
    [*] --> Submitted
    Submitted --> InProgress: working stages
    InProgress --> MarkedResolved: repair photo
    MarkedResolved --> VerifiedResolved: complainant confirms
    MarkedResolved --> Provisional: supervisor action
    Provisional --> VerifiedResolved: complainant confirms
    MarkedResolved --> Disputed: still present
    VerifiedResolved --> Disputed: still present
    Provisional --> Disputed: still present
    Disputed --> Reopened: upheld
    Disputed --> MarkedResolved: rejected
    Reopened --> InProgress: rework
    state "In Progress" as InProgress
    state "Marked Resolved" as MarkedResolved
    state "Verified Resolved" as VerifiedResolved
    state "Provisionally Closed-Unverified" as Provisional
```

The diagram shows the main paths. Supervisors and administrators also have reopening and stage-correction actions.

"Verified Resolved" records the complainant's confirmation. It does not independently prove a physical repair.



### 3. Hash-chained Resolution Receipt

Lifecycle events are stored as canonical JSON and linked with SHA-256, each hash covering the event and the previous hash. A public verification page asks the server to recompute the chain and report the first broken link. Complaints with history from before this feature are labelled as partly unverified.

This is tamper-evident history, not a blockchain, and it has [specific gaps](#hash-chain).

### 4. Evidence Integrity Score

Repair photos receive preliminary, deterministic checks:

| Check | Weight |
| --- | --- |
| Location proximity | 25 |
| Before/after scene similarity | 25 |
| Image reuse | 20 |
| Chronology consistency | 15 |
| Quality and completeness | 15 |

Unavailable checks are left out and the remaining weights are rescaled to 100. An inspection flag, or two or more warnings or failures, marks the evidence for human inspection whatever the score. Video is not assessed. A supervisor must acknowledge flags before provisionally closing a complaint or rejecting a dispute.

The score is a prototype aid. It is not a forensic result, a probability or a finding of fraud.

**Current limitation:** flags do not block citizen confirmation. A flagged closure can still become Verified Resolved without supervisor review.

### 5. Right to Challenge

The complainant can report "Still Present" on a resolved, verified or provisionally closed complaint, using the private claim code or the resident account that owns the report. They choose a reason and may add a note.

A supervisor or administrator upholds or rejects the dispute and must give a reason. The officer who claimed the closure cannot decide that dispute.

Members of the public who did not file the complaint cannot challenge it. Uploading a photo with a dispute is not implemented.

### 6. Ward-Works Promise Layer

A read-only view places sanctioned works beside complaint counts for wards in the BBMP Hebbal Division.

- Source: tender `EE/HBL/TEND/04/2025-26`, dated 18 August 2025, [as recorded in the dataset](https://archive.org/download/kppp-tender-works-218390/G-RFP-TEND-4.pdf).
- 29 works with a total **estimated sanctioned amount** of Rs 2,000 lakh. This is not money released or spent.
- The data is a static transcription, not a live BBMP feed. Contractor and completion details are not included.
- Complaint counts may include synthetic demo complaints. A complaint counts towards a ward only after it is assigned one, either from imported boundaries or by a supervisor.

### 7. SLA Priority Engine

A deterministic score, shown with its factor breakdown, orders the staff queue.

| Factor | Weight |
| --- | --- |
| Category severity | 30 |
| Complaint age | 25 |
| Public-safety risk | 20 |
| Dispute history | 15 |
| Recurrence | 10 |

| Priority | Breach threshold |
| --- | --- |
| Critical | 4 hours |
| High | 48 hours |
| Medium | 72 hours |
| Low | 168 hours |

The queue lists breached complaints first, and supervisors get a department summary. The clock starts when the complaint is created and does not restart on reopening.

These are **illustrative prototype targets, not official BBMP deadlines**. Escalation notices are generated as text and are never sent automatically.

## Known limitations

### Lifecycle and verification

- Three-witness and neighbourhood verification are **not implemented**. Verification relies on staff evidence and the complainant.

### Hash chain

The chain detects edits to recorded events when later hashes have not been recalculated. It does not make the database immutable.

- Hashes use no secret key and are not anchored outside the database, so someone with privileged access can rewrite the chain.
- Verification does not compare the complaint's current status with the recorded events.
- Removal of the latest events is not detected.
- Stored evidence files are not re-hashed during verification.
- The public response omits some hashed fields, so an outsider cannot recompute the hashes independently.

### Data and integration

- Grievance figures are historical, not live.
- Ward-works data is a static transcription and has not been independently compared with the source document for this README.
- SLA targets and scoring weights are illustrative.
- Integrity checks are not forensic verification.
- There is no connection to BBMP case-management systems.

### Testing

- The PostgreSQL tests were skipped in the verification run, so PostgreSQL behaviour was not verified.
- Browser end-to-end tests and real-device camera and GPS behaviour were not verified.

## Architecture

```mermaid
flowchart LR
    B["Browser: native ES modules"] -->|HTTPS JSON and uploads| A["FastAPI backend"]
    B -->|public receipt verification| A
    B --> M["Map tiles and reverse geocoding"]
    A --> D[("SQLite or PostgreSQL")]
    A --> E[("Local files or private Supabase bucket")]
    A -.->|optional| R["Roboflow analysis"]
    A -.->|optional| P["Web Push services"]
```

| Part | Supported by the code | Deployment |
| --- | --- | --- |
| Frontend | Static files; server mode or browser-only local mode | Vercel |
| Backend | FastAPI | Indicated as Render by the committed API configuration |
| Database | SQLite (default) or PostgreSQL | Not independently verified |
| Evidence | Local disk or private Supabase bucket | Not independently verified |

**Security boundaries.** Staff and resident sessions use bearer tokens held in page memory. Passwords and claim codes are stored as scrypt hashes. Staff actions are limited by role and, for officials, by department. Evidence is served through the API, not from public storage links.

## Technology stack

| Area | Technologies |
| --- | --- |
| Frontend | HTML, CSS, native JavaScript ES modules (no framework or build step), Leaflet, MapLibre GL, service worker |
| Backend | Python, FastAPI, Uvicorn, Pillow, NumPy |
| Database | SQLite; PostgreSQL through psycopg |
| Evidence storage | Local file system; Supabase Storage |
| External services | OpenStreetMap and OpenFreeMap map data, Photon reverse geocoding; optional Roboflow and Web Push |
| Testing | Node's built-in test runner, pytest |

## Implementation highlights

- **Pinned rounds.** Each closure claim keeps its own record of evidence IDs and file hashes, so a later claim does not overwrite an earlier one.
- **Transactional history.** Status changes and their chained events are written together while the complaint is locked, which keeps event order consistent.
- **Explainable checks.** Integrity and priority scores are rule-based and show their factors. Missing data is not scored as zero in the integrity score.
- **Separation of duties.** The officer who claimed a closure cannot decide its dispute. This restriction does not extend to acknowledging flags or provisional closure.
- **Read-only transparency.** Tender works are kept separate from complaints and are never turned into invented cases.

## Local setup

### Prerequisites

- Git
- Python 3.14 (verified with 3.14.6). `requirements.txt` mentions 3.11+, but the code does not import on 3.12 and only 3.14 was successfully tested.
- Node.js (verified with 22.24.0)

> The commands below are written for Windows PowerShell and **have not been tested on Windows**. Backend startup, the frontend server and both test suites were run on Linux. The staff account commands were checked against the code but not run.

### 1. Clone and install

```powershell
git clone https://github.com/RUCHIKA-BEY/ProofLoop.git
cd ProofLoop
py -3.14 -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -r backend\requirements-dev.txt
```

The frontend needs no installation to run or to run its unit tests.

### 2. Configure the backend

By default the backend uses SQLite and local evidence storage, so no configuration is needed. It **does not load `.env` files**; set variables in the shell. See [`backend/.env.example`](backend/.env.example).

For your own PostgreSQL database and Supabase bucket (optional):

```powershell
$env:DATABASE_BACKEND = "postgres"
$env:DATABASE_URL = "<your PostgreSQL connection string>"
$env:EVIDENCE_STORAGE_BACKEND = "supabase"
$env:SUPABASE_URL = "<your project URL>"
$env:SUPABASE_SERVICE_ROLE_KEY = "<your service role key>"
$env:SUPABASE_STORAGE_BUCKET = "<your private bucket>"
```

The bucket must be private. If its file size limit is below 200 MB, set `CIVICLENS_MAX_VIDEO_BYTES` to match. No credentials are included in this repository. The `CIVICLENS_` prefix is retained from the original project.

The database schema is created and updated automatically at startup. Point `DATABASE_URL` only at a database you intend to change.

### 3. Start the backend

```powershell
cd backend
.venv\Scripts\python -m uvicorn app.main:app --port 8000 --no-proxy-headers
```

Health check: http://localhost:8000/api/v1/health

### 4. Create staff accounts

In a second terminal, from `backend`, with the same database variables:

```powershell
.venv\Scripts\python -m app.staff wards seed
.venv\Scripts\python -m app.staff department add --code roads --name "Road maintenance"
.venv\Scripts\python -m app.staff create --username officer1 --display-name "Officer One" --role official
.venv\Scripts\python -m app.staff join --username officer1 --department roads
.venv\Scripts\python -m app.staff create --username supervisor1 --display-name "Supervisor One" --role supervisor
.venv\Scripts\python -m app.staff scope grant --username supervisor1 --city
```

Each `create` command prompts for a password. Two accounts are useful because a claimant cannot decide the dispute on their own closure.

### 5. Point your local frontend at your local backend

The committed `dist/api-config.json` points to the hosted backend. **Before starting the frontend**, change your local copy to:

```json
{
  "mode": "backend",
  "baseUrl": "http://localhost:8000/api/v1"
}
```

This is a local development setting. Do not commit it.

### 6. Start the frontend

From the repository root:

```powershell
npm run dev
```

Open http://localhost:4173.

## Testing

```powershell
# From the repository root
npm test

# From the backend folder
cd backend
.venv\Scripts\python -m pytest
```

Results of the verification run on commit `0ca7390` (Linux, Python 3.14.6, Node 22.24.0):

| Suite | Test files | Test cases | Passed | Failed | Skipped |
| --- | --- | --- | --- | --- | --- |
| Frontend | 25 | 234 | 234 | 0 | 0 |
| Backend | 37 | 668 | 641 | 0 | 27 |

The 27 skipped backend tests require PostgreSQL. These results do not cover later code changes. Passing tests do not rule out the limitations listed above.

## Attribution and team

**Original Namma CivicLens foundation**

- Frontend: Hemantha Raj MG
- Backend: Shawn Taran Robin Rohit
- AIML: Rahul Yadav and Mohammad Arshad
- Idea integration: Ruchika Amol Patil

**Round 2 ProofLoop development**

- Team Ctrl+Chaos
- RUCHIKA AMOL PATIL
- HEMANTHA RAJ MG
- RAHUL YADAV

**Competition**

- Incursion 2027
- Track 04: Glass Wall (GovTech & Transparent Governance)
- GW-3: Close the Loop

## Third-party notices

Licence texts for bundled components are in [`INTER-LICENSE.txt`](INTER-LICENSE.txt), [`LEAFLET-LICENSE.txt`](LEAFLET-LICENSE.txt), [`MAPLIBRE-LICENSE.txt`](MAPLIBRE-LICENSE.txt) and [`MARKERCLUSTER-LICENSE.txt`](MARKERCLUSTER-LICENSE.txt).