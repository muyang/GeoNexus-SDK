# Federated operations — review implementation

Release: `1.1.4`, opt-in; node operators explicitly enable local policies.

## Boundaries

The resource owner authenticates callers, defines local tenants and enforces limits. The
registry records declarations, leases, observations and local admission decisions. It
never assigns a remote tenant budget. Platform authenticates with RuoYi and signs its
server-side actor; GeoHarness keeps each account's source credentials in its private
workspace. A GeoCard remains a static asset contract. Tenant policies, leases, usage,
reviews and freshness are separate records.

The implementation is additive to official MCP. HTTP `/geomcp`, official MCP tools and
`NodeTaskBackend` call the same governed `GeoMCPServer.execute/invoke`. MCP identity is
resolved from each call's transport headers, including when a session is reused.
`geo.plan` does not reserve execution capacity; actual execution always passes admission.
The existing planner/contracts modules consumed by GeoHarness are now also available in
the SDK (`planning`, `agent_contracts`); this consolidates the existing contracts.

## Deploy a governed resource owner

Install the SDK with `server` and (for official MCP) `mcp` extras. Create a resource-node
Factory manifest with the existing `geonode-factory` commands. Create `node-policy.json`
from `examples/case_studies/legacy/operations/node-policy.example.json`, then set the referenced secret
variables in the node host's environment. No secret belongs in JSON, GeoCard or Git.

```sh
geonode-factory serve --help
# Append to the existing Factory serve command:
# --node-policy /absolute/path/node-policy.json
```

The config resolves `(issuer, local tenant, resource id, credential_ref)` on this node.
Different issuers using the same tenant label do not share credentials or a workspace.
Legacy `api_keys` are still accepted when explicitly configured: each key maps to its
own stable legacy identity. Ungoverned legacy deployments retain their original behavior.
Configure `NodeGovernance` explicitly for direct Python `GeoNode` construction.

On governed nodes delegation requires a host resolver for `(context, resource_id,
"delegate:" + enrolled_owner_url)`; it never falls back to a shared forward_api_key.
The legacy OgeSkillAdapter similarly requires explicit `credential_bindings` mapping
operator names to `(resource_id, credential_ref)`. It resolves an OgeCredential snapshot
per invocation and does not reuse a global token manager. Missing mappings fail closed;
Factory HTTP bindings already use their declared credential_ref.

Workspaces use a hash of `(issuer, tenant)` and a hash of `request_id`. `SkillContext`
exposes `principal`, `tenant`, `resolve_path`, `credential`, and `result_file`. A skill
must use the scoped helpers. Absolute paths outside the workspace are not made safe by
this SDK: untrusted/native plugins need an OS sandbox and mounted data allowlists.
The old arbitrary `/artifact?path=` route is disabled on governed nodes. Use:

- `GET /operations/quota`: authenticated local tenant usage, authority=`resource_owner`.
- `GET /operations/results/{request_id}`: same tenant **and** subject, read-results scope.
- `GET /operations/results/{request_id}/files/{relative}`: completed owned invocation,
  realpath containment, no public token URL. A skill's `result_file` builds this URL.

### Shared synchronous/asynchronous admission

`NodeTaskBackend(server, revalidate=...)` binds the host-verified context and immutable task
specification at submit, revalidates before run and executes through the same server.
Call `backend.authorize(task, identity)` at the authenticated submission boundary; do not
construct identity from editable `GeoTask.owner/tenant`. Existing Scheduler capacity
reservations remain; tenant-first, then owner round-robin scheduling complements the
node's durable budget. No second scheduler was added.

SQLite WAL + `BEGIN IMMEDIATE` atomically reserves concurrency, rate, daily calls and
estimated monthly CPU. Settlement records actual usage and result once; retries cannot
run or bill twice. Same key with a different subject/spec is rejected. Code `2010`
returns limit/used/window/retry_after. `2013` means executing or awaiting reconciliation,
not a permission to retry the computation with a fresh ID.

Default metering is Python **thread CPU**, explicitly not whole-process/GPU/subprocess
billing. Owners must provide `usage_meter.start/finish` for those workloads. Meter failure
retains the reservation and an uncertainty event. Do not automatically release reservations
by timeout after a crash. Output limits include JSON plus invocation files, checked after
execution; kernel/container limits are required to enforce a hard write ceiling during run.

A host operator can close an uncertain reservation against measured evidence:

```sh
geonode-quota --config node-policy.json --subject researcher --tenant institution-a \
  --issuer local --request REQUEST_ID --cpu MEASURED_SECONDS --output-bytes MEASURED_BYTES \
  --operator LOCAL_OPERATOR --reason 'verified worker counters' --evidence-digest SHA256
```

This is a local filesystem-authorized tool, with no registry/remote quota administration
API. Settlement, reason/operator/evidence digest and usage share one transaction. An
already settled request remains unchanged. Recovery without a known result marks the
execution failed/reconciled; it does not invent a successful result.

## Evidence operations service

`geonode-ops --config ops.json --host 127.0.0.1 --port 8791` runs the reference service.
An example is in `examples/case_studies/legacy/operations/operations.example.json`. Generate Ed25519 private
keys locally, keep PEM files out of Git, and enroll organizations/public keys through a
trusted host process. A self-declared organization is insufficient for independence.
`LeaseReporter(ledger, registry_url=..., node_id=..., api_key=..., manifest_digest=callback,
status=callback)` is the owner-side sender: call `tick` from the node's own scheduler.
Sequence numbers survive restarts; it does not start a thread on import, execute a skill,
or represent its self report as independent proof.
`server` extras provide cryptography/FastAPI/httpx. Initialize announcements using the
existing admission API; startup examples only enroll absent nodes and never approve them.

Routes are under `/operations` and the existing rating/admission API is mounted at
`/admission`. Every operations call needs a host-authenticated Principal with explicit
scope. `GatewayIdentity` accepts a pinned Platform server HMAC, bound to method, path,
body digest, RuoYi actor, timestamp and a persisted one-use nonce. Browser-supplied actor,
tenant or scopes never become authority. Limit gateway scopes at the operations host.

| Operation | Scope / policy |
|---|---|
| nodes, evidence | operations:read; paginated node list max 100 |
| node heartbeat | nodes:heartbeat; authenticated owner, sequence, exact manifest, short lease |
| challenge | operations:audit; budgeted independent qualified organization |
| assigned challenges / receipt | operations:report; enrolled reviewer, exact signed one-use challenge |
| endorse receipt | operations:endorse; separate endorser, current undisputed evidence |
| local quarantine | operations:moderate; reason retained, no global ban |
| appeal | nodes:appeal; authenticated node owner |
| resolve / reject receipt / reinstate | operations:resolve; separation of duties, reason, fresh proof |
| changes / peers consume | operations:sync; pinned peer key + node home registry |

A challenge binds registry, node/card, digest, method version, reviewer, nonce and validity.
Ed25519 attributes an observation; it does not prove scientific correctness. Automatic
`AuditWorker` only checks HTTP + GeoMCP health + promised capabilities. It retains exact
boolean layer evidence by digest. Execution, licenses, release provenance and scientific
checks require separately authorized methods and evidence; external reviewers retain
those evidence artifacts and submit their digests. A network failure is not called fraud.

`ProbeManager` removes network waits from `/nodes`: snapshots are unverified when cold,
background work is bounded and monotonic TTL/backoff/jitter controls refresh. Deprecated
`healthy` is a derived compatibility view; new callers consume `observation`. Worker
sampling includes cold/random nodes and risk-priority selection; daily challenge budgets
are atomic. Sampling cannot guarantee zero missed faults.

Card freshness is separate from node liveness: digest/revision changes invalidate old
proof; changed content without a revision bump is rejected. `fresh/due/stale` is retained,
not silently deleted. Self heartbeat stays `independently_verified=false`. Approvals still
require the existing human review. Current failed/conflicting evidence, local quarantine,
expired declaration/stale card and withdrawal block executable admission and reopen the
existing remediation diagnosis. Endorsement feeds current evidence into existing ratings;
it does not close a repair or approve a resource by itself.

Conflicting pass/fail receipts remain visible. An independent local resolver may reject a
receipt with a reason; the original proof remains stored. Owner appeal does not unblock
execution. Restore requires fresh current independent proof without unresolved failure,
and a resolver different from owner, appellant and case opener. There is no automatic fine,
global identity ban or forfeiture. Repeated incidents can support explicit local policy.

Signed paginated `changes` + `RegistrySubscriptions` persist origin cursors and consume
withdrawal/reinstatement events. Only the pinned home registry can revoke its namespace.
Gaps/conflicting replays fail closed. Tombstones survive synchronization; reinstatement
needs a higher revision and fresh independent proof. Approvals/quotas are never imported.
This extends existing registry discovery; it is not a complete replacement for directory
replication, multi-region sharding, hardware attestation or a Byzantine consensus protocol.

## Platform / GeoHarness wiring

RuoYi backend: `GEONEXUS_OPERATIONS_URL=http://127.0.0.1:8791` and an independently generated
`GEONEXUS_OPERATIONS_GATEWAY_KEY` (32+ chars), matching the operations host's env reference.
Apply `sql/mogan_federation_operations_menu.sql` once and deliberately assign the new
`mogan:geonode:review` permission to independent administrative roles. No member/public
role is granted it automatically. Existing query/edit permissions separate read and audit.
The GeoNode management drawer shows leases, freshness, signed receipts, local adjudication,
appeal/recovery and remediation. Host checks apply even to a superadministrator.

Shared Platform workbench and desktop GeoHarness show node-local usage via the same
account-scoped runtime. Native GeoMCP sources use the configured node credential in a
header. Old/MCP-only sources without quota introspection show **unsupported**, never
unlimited. Quota errors retain safe structured details. Signed workbench browser actions
and result-map imports still require their page CSRF and same-origin check.
Platform shared GeoCards now require approved status and the owner's verified RuoYi tenant;
tenancy is local access metadata, not embedded in the GeoCard JSON.

## Reproduce / operational limits

```sh
python examples/federated_operations_demo.py --output /absolute/private/demo-output
pytest tests/test_federated_operations.py
```

The demo uses synthetic points and actual loopback HTTP to verify tenant artifact denial,
independent budgets, retry idempotence, quota rejection, signed live layered probe, appeal
recovery and pinned-registry withdrawal replication. It makes no scientific accuracy claim.

SQLite is a single-node reference store, not a tested multi-host writer database. Keep each
store and key directory owner-only, deploy TLS off loopback, supply real reviewed identities,
meters and evidence methods, and use PostgreSQL/worker isolation for larger deployments.
Neither existing production services nor databases are switched by this change.
