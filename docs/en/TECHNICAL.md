# Technical architecture

## Decision pipeline

```mermaid
flowchart TD
 A[Capacity & investment] --> B[Exclusive inventory & commitments]
 P[Verified work and power profiles] --> B
 S[Independent electrical and thermal limits] --> B
 B --> C[Eligible order alternatives]
 R[Contracts, rights and recovery] --> C
 C --> D[Conservative discrete solver]
 F[Contracted flexibility] --> D
 D --> E[Exact feasibility and comparator]
 E --> G[Conditional recommendation only]
 G -. independent field trial .-> H[Accepted work and metered reconciliation]
 H --> I[Independent commercial decision]
```

The operator owns physical resources, legal permission, meter boundaries, customer terms and independent safety limits. No arrow commits a reservation or drives an actuator.

## Capacity planning
`investment_plan.py` enumerates compatible rack patterns p; minimize Σ x_p with integer x_p≥0, satisfying Σ a_ip x_p=n_i for every server class i. Each pattern obeys rack power and space. Strict solver optimality and exact integer conservation are required; time or enumeration limits produce an inconclusive result. Separate necessary dual-plane leaf port bounds and site IT budget checks cannot prove a complete network, redundancy or thermodynamic design.
`service_capacity.py` uses conservative integer capacity grids, explicit idle power, one service class per active node and lower-bound accepted output, rather than adding unlike output units. `capacity_planner.py` filters Pareto candidates with equal offered workload and completed output, matched scoring window and passing SLA.

## Exclusive capacity and orders
`capacity_evidence.py` uses whole exclusive devices on a single compatible host; overlapping commitments including protective standby are subtracted. Requires common inventory epoch, full horizon, CPU/RAM/GPU memory, compatible topology and independent electrical/thermal capacity and readiness. Hourly utilization alone is insufficient. `standby_lease_review.py` requires a fixed no-recall grant, retained primary capacity, full setup/execution/cleanup/restore/readiness duration and finite upper cost. Unknown recall time cannot be treated as instant.

`multiclass_offer.py` selects binary option x_o for concrete order placements. Maximize Σ (revenue_lower_o − cost_upper_o)x_o subject to at most one option per order (exactly one for mandatory obligations), non-overlapping physical GPUs, host resources, and joint power and heat envelopes. Prune dominated identical resource sets; decompose independent components only when global budgets are certified redundant. Monetary quantities are bounded integer minor units with conservative whole-watt rounding and independent Decimal recheck. Optimality is over supplied alternatives, not all schedules. Compare mandatory-first greedy value and value-per-watt baselines on identical eligibility.

## Compute vs grid flexibility
`joint_compute_flex.py` uses a joint discrete model for compute and one contracted demand-response window; accounts for overlapping physical resources, interval-wise conservative meter reduction, recovery headroom and opportunity loss. Compare compute-only and binding-event alternatives when the event is optional. Not a market order, dispatch, or general real-time optimizer.

## Economics and evidence
`commercial_fit.py` computes a necessary-only ceiling U = removable cost_upper + incremental receipts_upper − unavoidable incremental cost_lower. Mutually exclusive entitlements use a maximum, each group capped by independent joint evidence. U below target conditionally rules it out; U≥target does not guarantee achievable profit.
`commercial_ledger_review.py` reconciles same-entity, same-meter, same-currency statements using exact minor units and separately records failed, rejected and unresolved work. `switchback_review.py` analyzes fixed equal-duration paired blocks and sharp-null randomization inference. `lease_disclosure.py` separates contractual value, equipment delivery, commencement and reported collections/refunds; public disclosure does not establish available assets or recognized revenue. `evidence_attestation.py` verifies pinned signatures and hashes, not the truth or legal authority of evidence.

## Offline interface
Run `python dashboard.py` and open `http://127.0.0.1:8765/en`. The English and Chinese dashboards display the same fixed fixture results. Re-run invokes the same Python core; the static HTML snapshot can also be opened locally without Python. No live site ingestion, upload, production connector or command route is included. Each `eaco/*.py` is an importable library; examples illustrate input schemas. The core solver sources are unchanged from the cleaned v0.20.

## v0.20 legal entitlement intersection
See [Asset entitlement and sellable capacity](ASSET_ENTITLEMENT.md). The new adapter adds full-window unknown ownership vetoes rather than removing or inventing existing bookings. It is synthetic-only and not a production verification channel.
