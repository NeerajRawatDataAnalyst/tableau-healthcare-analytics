# CI/CD

## Pipeline (example GitHub Actions workflow, not included as a file)

| Stage | Steps | Gate |
|---|---|---|
| Pull request | `pip install -r python/requirements.txt` → `python python/generate_data.py --out tmp/data` (determinism check vs committed sample) → `pytest python -q` → SQL lint (sqlfluff, DuckDB dialect) | All tests pass; no diff in generated data |
| Merge to main | `python python/run_local.py` → publish `metrics.json` as a build artefact; render mockups | All BLOCK DQ checks pass |
| Deploy SQL (Dev → Prod) | Apply `sql/00`–`04` to the Dev warehouse schema, run the DQ gate, then Prod with approval | Owner approval for KPI changes |
| Deploy Tableau content | Publish `.tdsx` / `.twbx` from the repo with Tableau Server Client (`tableauserverclient`) to `HC / Dev`, run checks, then promote to `HC / Prod` | Certification checklist; reviewer approval |

## Environments

| Env | Warehouse | Tableau project | Data |
|---|---|---|---|
| Local | DuckDB in-process | — | Synthetic sample-data |
| Dev | Dev schema | `HC / Dev` | Synthetic or de-identified extract |
| Prod | Prod schema | `HC / Prod` (locked) | Production (PHI-minimised) |

## Tableau content practices

- Workbooks connect only to published data sources (no embedded extracts), so data-source changes deploy once.
- Connection details and credentials come from the deployment environment (secrets store), never the repo.
- Content is promoted, never edited in Prod; Tableau revision history is a backup, Git is the source of truth.
- Extract refresh is triggered by the pipeline after the DQ gate (REST API), not by a free-running schedule.

## Run locally (Windows / PowerShell)

```powershell
.\.venv\Scripts\python.exe -m pytest python -q
.\.venv\Scripts\python.exe python\run_local.py
```
