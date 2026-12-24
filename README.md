# EACO Core — Energy-Aware Compute Operations
[中文说明](README.zh-CN.md) · [Technical design](docs/en/TECHNICAL.md) · [Commercial validation](docs/en/COMMERCIAL.md) · [Research evidence](docs/en/EVIDENCE.md)

**Research software; offline decision support, not a production controller.**
EACO Core is a curated, runnable extraction of the v0.20 engineering system. It answers a data-centre operator's economic question: under a fixed electrical and thermal envelope and existing customer obligations, which capacity configurations and additional compute orders are feasible and potentially profitable?

## Core capabilities
| Module | Decision |
|---|---|
| Capacity and investment | Exact minimum-rack reference packing; discrete service capacity under power constraints; Pareto screening on equal workload |
| Sellable capacity | Exclusive physical GPU intervals; subtract existing and standby commitments; enforce host, topology, readiness, power and thermal bounds |
| Order optimization | Select indivisible customer orders jointly using conservative MILP and exact post-validation; compare qualified greedy baselines |
| Compute–grid arbitration | Jointly compare additional compute and one contracted flexibility window, accounting for shared resources and recovery |
| Commercial screening | Optimistic incremental contribution ceiling; reject economically impossible targets without pretending the ceiling is attainable |
| Evidence and ledger | Contract/receipt state, reconciled actual metering and accepted-work accounting, preregistered paired comparison; signature integrity is not evidence truth |

The strongest historical finding is a **conditional capacity-planning result**, not a universal energy-saving algorithm: in a 21-day workload replay under a hypothetical 175 kW cap, 896 GPUs met the queue gates while both 768 and 1,064 failed. The complete evidence boundaries are in [Research evidence](docs/en/EVIDENCE.md). No field commercial gain has been established.

## Quick start
Python 3.12 (tested); CPU only. No external data or customer records required.

```bash
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell instead: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m unittest discover -s tests -v
python demo.py --summary
python demo.py
```

All demos use synthetic fixtures except two explicitly labelled public corporate disclosures. They are **not** actual customer data or verified site economics. The demo never issues commands, submits orders, makes reservations, or trades electricity. Use `docs/en/TECHNICAL.md` for decision semantics and `docs/en/COMMERCIAL.md` for independent pilot gates. Test and demo outputs are in `evidence/`.

## Scope of this repository
This is a compact research-code snapshot, not the full historical system. Legacy UI, live ingestion, safety-controller references, large raw datasets, obsolete prototypes, and unrelated experiments are excluded. The code review and arithmetic checks do not certify legal rights, power or thermal limits, or field safety. Keep customer information outside this repository. See [data & security](SECURITY.md). No open-source license is granted by this package; publication and license selection remain with the rights holder.

## English and Chinese interfaces
`python dashboard.py` starts the offline CPU demonstration console, with [English](http://127.0.0.1:8765/en) and [Chinese](http://127.0.0.1:8765/zh) pages. Double-click `ui/dashboard.en.html` or `ui/dashboard.zh-CN.html` for the static snapshot without Python. Use [the user guide](docs/en/USER_GUIDE.md) for instructions.

## v0.20 update
[Asset entitlement and sellable capacity](docs/en/ASSET_ENTITLEMENT.md) adds a synthetic-only, per-device legal-rights window veto before the existing capacity and multi-class order solver. A technically idle GPU may be unavailable to sell because commencement is pending, resale is prohibited, or entitlement is unclear. Public disclosures remain non-field preflight and cannot establish available inventory.
