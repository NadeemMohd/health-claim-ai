# Health Claim AI — Proof of Concept

An API that takes a **health claim** (customer details + a **GP letter PDF**), retrieves the relevant
**policy conditions** (customer handbooks) and **general health-condition rules** from **Azure AI Search**,
and uses **GPT and an embedding model on Azure AI Foundry** to return a cited, auditable recommendation:
`APPROVE`, `DECLINE` or `REFER`. The workflow runs as an **Azure Durable Functions** orchestration
exposed as an HTTP API.

> All sample data is fictitious. The system produces a **recommendation for a human claims handler**.
> Every DECLINE or REFER is flagged `requires_human_review: true`.

---

## 1. Architecture

```mermaid
flowchart LR
    subgraph Ingestion["Ingestion (run once / on change)"]
        HB[Customer handbook PDFs] --> CH[Clause-level chunking]
        SQL[(health_condition_rules table<br/>CSV or Azure SQL)] --> RR[Row per rule]
        CH --> EMB1[Embed - Foundry<br/>text-embedding-3-small]
        RR --> EMB2[Embed - Foundry]
        EMB1 --> IDX1[(AI Search<br/>policy-handbook)]
        EMB2 --> IDX2[(AI Search<br/>health-condition-rules)]
    end

    subgraph API["Claim API (Durable Functions)"]
        C[Originating system] -->|POST /api/claims<br/>customer + claim + GP letter base64| S[HTTP starter<br/>validate, store PDF]
        S --> BLOB[(Blob: gp-letters<br/>private)]
        S --> O[Orchestrator]
        O --> A1[extract_clinical_facts<br/>PDF text -> GPT structured output]
        A1 --> A2[retrieve_policy_clauses<br/>hybrid search, product filter]
        A1 --> A3[retrieve_condition_rules<br/>hybrid search]
        A2 --> R[Deterministic rule evaluation<br/>e.g. HbA1c &lt; 44 mmol/mol]
        A3 --> R
        R --> A4[adjudicate_claim<br/>GPT grounded on clauses + rule results]
        A4 --> G[Guardrails<br/>citations, confidence, DOB check]
        G -->|200 JSON result<br/>or 202 + status URL| C
    end
    IDX1 -.-> A2
    IDX2 -.-> A3
```

**Key design decisions**

| Decision | Why |
|---|---|
| Handbooks chunked **one clause per chunk** with `clause_id` | Precise retrieval, and the LLM can cite `HE-4.2` style references that a handler can check |
| **Hybrid search** (keyword + vector), filtered by `product_code` | Keyword matches exact terms (HbA1c, ICD codes); vectors match paraphrases ("T2DM" ≈ "Type 2 Diabetes"); the filter stops one product's terms leaking into another |
| LLM **extracts** values; **Python compares** thresholds | `HbA1c < 44` must be exact, repeatable and auditable. LLMs are not reliable calculators |
| Search finds *candidate* rules; code **confirms** the match (ICD-10 prefix / name / synonym) | Retrieval noise (e.g. an obesity rule returned for hypertension) can't apply a wrong rule. Unmatched candidates are reported for transparency |
| Guardrails only move decisions **towards caution** | Invalid citations, low confidence, DOB mismatch, or a triggered REFER rule all force `REFER` |
| Only the **blob name** passes through the orchestration | Keeps the medical document out of Durable Functions history tables |
| **Data minimisation** for adjudication | Name, email and DOB are never sent to the adjudication prompt |
| Durable `wait_for_completion_or_create_check_status_response` | Caller gets a synchronous 200 for typical claims, but long runs return 202 + a status URL instead of timing out |

---

## 2. Project structure

```
health-claim-ai/
├── README.md
├── .env.example                      settings for the ingestion scripts
├── infra/
│   ├── provision.sh                  az CLI: RG, Storage, AI Search, Foundry + deployments, Function App, RBAC
│   └── sql/health_conditions.sql     Azure SQL table + sample rows (source-of-truth option)
├── sample_data/
│   ├── generate_samples.py           creates every sample file below
│   ├── handbooks/                    3 customer handbooks (Essential, Plus, Premier) - PDF
│   ├── gp_letters/                   3 GP letters - PDF
│   ├── claims/                       3 customer + claim JSON files
│   └── health_conditions.csv         general health-condition rules
├── ingestion/
│   ├── create_indexes.py             creates the 2 AI Search indexes (vector + semantic config)
│   ├── chunking.py                   PDF text + clause-aware chunking
│   ├── ingest_handbooks.py           PDFs -> chunks -> embeddings -> AI Search
│   ├── ingest_conditions.py          CSV/SQL rows -> embeddings -> AI Search
│   └── common.py / requirements.txt
├── function_app/                     the Durable Functions app (deploy this folder)
│   ├── function_app.py               HTTP starter, orchestrator, 4 activities
│   ├── shared/
│   │   ├── workflow.py               orchestration logic (unit-tested with a fake context)
│   │   ├── llm.py                    prompts + JSON schemas (Structured Outputs)
│   │   ├── retrieval.py              hybrid search queries
│   │   ├── rules.py                  deterministic threshold evaluation
│   │   ├── decision.py               guardrails + final recommendation
│   │   ├── validation.py             request validation (incl. filter-injection protection)
│   │   ├── clients.py / config.py / pdf_utils.py
│   ├── host.json / requirements.txt / local.settings.json.example
├── client/call_claim_api.py          calls the API like an originating system would
└── tests/                            20 unit tests (no Azure needed)
```

---

## 3. Step-by-step guide

### Step 0 — Prerequisites (laptop)

- Python **3.11**
- [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli), logged in: `az login`
- [Azure Functions Core Tools v4](https://learn.microsoft.com/azure/azure-functions/functions-run-local) (`func`)
- [Azurite](https://learn.microsoft.com/azure/storage/common/storage-use-azurite) for local runs: `npm install -g azurite`

```bash
cd health-claim-ai
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r ingestion/requirements.txt -r function_app/requirements.txt pytest
```

### Step 1 — Generate the sample documents and run the tests

```bash
python sample_data/generate_samples.py
pytest -q tests          # expect: 20 passed
```

This creates:

| File | Contents |
|---|---|
| `handbooks/health-essential-customer-handbook.pdf` | Entry-level cover, £500 outpatient limit, diabetes fully excluded (HE-4.2) |
| `handbooks/health-plus-customer-handbook.pdf` | £1,500 outpatient, musculoskeletal and arthroscopy covered (HP-3.2) |
| `handbooks/health-premier-customer-handbook.pdf` | Unlimited outpatient, cardiac cover for **new** symptoms (HPR-3.2), related-condition exclusion (HPR-2.3) |
| `health_conditions.csv` | 10 rules, incl. **HCR-001: diabetes with HbA1c < 44 mmol/mol is not covered** |
| `gp_letters/*.pdf` + `claims/*.json` | 3 test customers (see expected results in step 6) |

### Step 2 — Provision Azure resources

**Option A — script (recommended):**

```bash
bash infra/provision.sh
```

It creates the resource group, storage, **AI Search (Basic, semantic ranker on)**, an **AI Foundry resource
with two deployments** (chat + embedding), and a **Flex Consumption Function App** with a managed identity.
It also grants the identity *Search Index Data Reader*, *Cognitive Services OpenAI User* and
*Storage Blob Data Contributor*. Finally it writes `.env` with admin keys for the ingestion scripts.

> If the model version is rejected, list what your region offers and edit `CHAT_MODEL` / `CHAT_MODEL_VERSION`:
> `az cognitiveservices account list-models -n <foundry> -g rg-health-claim-ai-poc -o table`.
> Use a GPT model that supports **Structured Outputs**.

**Option B — portal:**
1. **AI Search**: Create → Basic tier → after creation, *Settings → Semantic ranker → Free*. Copy the URL and an admin key.
2. **AI Foundry**: [ai.azure.com](https://ai.azure.com) → create a project (this creates an AI Services resource) →
   *Models + endpoints → Deploy model* → deploy a GPT chat model (e.g. `gpt-4.1`) and `text-embedding-3-small`.
   Copy the endpoint (`https://<name>.openai.azure.com/`) and key. **The deployment names are what the code uses.**
3. **Storage account** and **Function App** (Python 3.11, Flex Consumption).
4. Copy `.env.example` to `.env` and fill it in.

### Step 3 — Document ingestion into Azure AI Search

```bash
python ingestion/create_indexes.py          # creates policy-handbook + health-condition-rules
python ingestion/ingest_handbooks.py        # 3 PDFs -> 37 clause chunks -> embeddings -> index
python ingestion/ingest_conditions.py       # 10 rules -> embeddings -> index
#   or, from Azure SQL after running infra/sql/health_conditions.sql:
#   pip install pyodbc && python ingestion/ingest_conditions.py --source sql
```

What happens for each handbook:

1. `pypdf` extracts text per page.
2. `chunking.py` splits on clause IDs (`HE-4.2 Diabetes. ...`) and records section title and page number.
3. Each chunk is embedded as `section | clause_id title \n body` with the Foundry embedding deployment.
4. Documents are upserted with key `PRODUCT-VERSION-CLAUSE`, so re-running replaces rather than duplicates.

**Check it in the portal:** *AI Search → Indexes → policy-handbook → Search explorer*, e.g.
`{"search": "diabetes", "filter": "product_code eq 'HEALTH-ESSENTIAL'", "select": "clause_id,content"}`.

### Step 4 — Run the Function App locally

```bash
azurite --silent --location .azurite &          # local storage emulator (Durable state + blobs)
cd function_app
cp local.settings.json.example local.settings.json
#   fill in AZURE_OPENAI_* and AZURE_SEARCH_* (a query key is enough for Search)
func start
```

You should see `submit_claim: [POST] http://localhost:7071/api/claims` plus the orchestrator and 4 activities.

### Step 5 — Call the API (customer details + GP letter)

In a second terminal from the project root:

```bash
python client/call_claim_api.py --claim sample_data/claims/cust-1001.json
python client/call_claim_api.py --claim sample_data/claims/cust-1002.json
python client/call_claim_api.py --claim sample_data/claims/cust-1003.json
```

**Request contract** (`POST /api/claims`):

```json
{
  "customer": {
    "customer_id": "CUST-1001", "first_name": "Aisha", "last_name": "Khan",
    "date_of_birth": "1979-04-12", "email": "aisha.khan@example.com",
    "policy_number": "POL-HE-55021", "product_code": "HEALTH-ESSENTIAL",
    "policy_start_date": "2024-03-01"
  },
  "claim": {
    "claim_reference": "CLM-2026-0001", "claim_type": "OUTPATIENT",
    "treatment_requested": "Specialist endocrinology consultation and HbA1c monitoring",
    "estimated_cost_gbp": 350.00, "date_of_service": "2026-12-10"
  },
  "gp_letter": { "filename": "gp-letter-cust-1001.pdf", "content_base64": "JVBERi0xLjQK..." }
}
```

curl equivalent:

```bash
B64=$(base64 -w0 sample_data/gp_letters/gp-letter-cust-1001.pdf)     # macOS: base64 -i <file>
jq --arg b "$B64" '{customer, claim, gp_letter: {filename: "letter.pdf", content_base64: $b}}' \
   sample_data/claims/cust-1001.json > /tmp/req.json
curl -s -X POST http://localhost:7071/api/claims -H "Content-Type: application/json" -d @/tmp/req.json | jq
```

**Responses**
- `200` + result JSON: finished within `SYNC_WAIT_MS` (60 s default).
- `202` + `statusQueryGetUri`: still running. Poll that URL until `runtimeStatus` is `Completed`; the result is in `output`. The client script does this for you.
- `400` + `errors`: validation failed (missing fields, not a PDF, unknown product, unsafe characters).

**What happens inside one call**

| # | Step | Service |
|---|---|---|
| 1 | Validate body, decode base64, check it is a PDF, save to `gp-letters/<claim>/<instance>.pdf` | Function (HTTP starter), Blob |
| 2 | Start orchestration `CLM-2026-0001-xxxxxxxx` | Durable Functions |
| 3 | Read PDF → text → GPT **Structured Outputs** returns conditions, ICD-10, dates, observations (HbA1c, BP…) | Blob, Foundry GPT |
| 4 | In parallel: hybrid search of handbook clauses (filtered to the customer's product) and condition rules | Foundry embeddings, AI Search |
| 5 | Confirm each candidate rule matches the condition; compare thresholds in Python | Function (deterministic) |
| 6 | GPT assesses moratorium, exclusions, limits and rule results, citing clause/rule IDs | Foundry GPT |
| 7 | Guardrails: citations exist? confidence ≥ 0.7? DOB matches? REFER rule triggered? | Function (deterministic) |
| 8 | Return the result to the caller | HTTP |

### Step 6 — Expected results for the sample customers

| Customer | Product | GP letter facts | Rules | Expected recommendation |
|---|---|---|---|---|
| CUST-1001 Aisha Khan | Essential | T2 diabetes, **HbA1c 41 mmol/mol** | **HCR-001 triggered (NOT_COVERED)** | **DECLINE** (also excluded by HE-4.2) → human review |
| CUST-1002 James Whitfield | Plus | Acute meniscal tear from football injury; mild asthma | HCR-009 and HCR-006 COVERED | **APPROVE** (HP-3.2) |
| CUST-1003 Daniel Okafor | Premier | Hypertension diagnosed Feb 2024 (before policy start Sept 2025), **BP 168/102**, chest tightness | **HCR-003 + HCR-004 triggered (REFER)** | **REFER**: moratorium (HPR-2.1) and related-condition clause (HPR-2.3) need underwriter review |

Example (abridged) response for CUST-1001:

```json
{
  "claim_reference": "CLM-2026-0001",
  "status": "COMPLETED",
  "recommendation": "DECLINE",
  "llm_recommendation": "DECLINE",
  "deterministic_rule_outcome": "DECLINE",
  "requires_human_review": true,
  "confidence": 0.93,
  "guardrails_applied": [],
  "summary": "The requested endocrinology consultation relates to management of type 2 diabetes, which Health Essential does not cover...",
  "reasons": [
    {"statement": "Diabetes management is excluded under the policy.", "citations": ["HE-4.2", "HE-4.1"]},
    {"statement": "HbA1c of 41 mmol/mol falls under the general rule for non-covered diabetes.", "citations": ["HCR-001"]}
  ],
  "health_rule_results": [
    {"rule_id": "HCR-001", "observed_value": 41, "operator": "<", "threshold": 44, "status": "TRIGGERED", "outcome_if_triggered": "NOT_COVERED"},
    {"rule_id": "HCR-002", "observed_value": 41, "operator": ">=", "threshold": 75, "status": "NOT_TRIGGERED"}
  ],
  "evidence": [{"clause_id": "HE-4.2", "source_file": "health-essential-customer-handbook.pdf", "page_number": 1}],
  "audit": {"extraction_model": {"deployment": "gpt-4.1", "prompt_tokens": 812}, "adjudication_model": {"...": "..."}}
}
```

LLM wording and confidence will vary between runs. The rule results and guardrails are deterministic.

### Step 7 — Deploy to Azure

```bash
cd function_app
func azure functionapp publish <your-func-app-name>          # remote build installs requirements.txt
func azure functionapp list-functions <your-func-app-name> --show-keys   # copy submit_claim's invoke URL
cd ..
python client/call_claim_api.py --claim sample_data/claims/cust-1003.json \
  --url https://<your-func-app-name>.azurewebsites.net/api/claims --key <function-key>
```

In Azure the app uses its **managed identity** (no API keys in settings). Monitor runs in
*Application Insights → Transaction search*, and orchestration state in the storage account's
`HealthClaimHubInstances` table.

---

## 4. Governance and production hardening checklist

This is a PoC. Before any real data is used:

- **Data protection:** a DPIA is required (special category health data, UK GDPR Art. 9). Use private endpoints for
  Storage, AI Search and Foundry; disable public network access; apply blob lifecycle/retention rules to `gp-letters`;
  purge Durable history with `purge_instance_history_by` on a schedule (it holds extracted clinical facts).
- **Secrets:** managed identity in Azure (done); Key Vault references for anything else; never commit `.env` or `local.settings.json`.
- **Scanned letters:** `pypdf` reads digital PDFs only. Add Azure AI Document Intelligence (`prebuilt-read`) OCR in
  `extract_clinical_facts`. Today a scanned letter short-circuits to `REFER`.
- **Human in the loop:** keep every DECLINE/REFER with a handler. That supports Consumer Duty (avoiding foreseeable harm)
  and gives a clear SM&CR accountability point.
- **Evaluation:** build a gold set of anonymised or synthetic letters with expected outcomes. Track extraction accuracy,
  citation validity, decision agreement with handlers and REFER rate. Re-run it on every prompt, model or index change.
- **Model lifecycle:** pin deployment versions and plan for model retirement dates; log `audit.*_model` with every decision.
- **Rule governance:** the conditions table is business-owned and versioned (`effective_from`). Re-run
  `ingest_conditions.py` after approved changes. Add effective-date filtering if rules change mid-year.
- **Security:** product code and claim reference are validated against a safe pattern (search filter injection);
  GP letter text is delimited and treated as data in prompts (prompt-injection mitigation). Add Azure AI Content Safety
  Prompt Shields for defence in depth.
- **API front door:** put Azure API Management in front for OAuth2, rate limiting and a stable contract.

## 5. Troubleshooting

| Symptom | Fix |
|---|---|
| `Missing required setting ...` in ingestion | `.env` not filled in, or not in the project root |
| `The vector field 'content_vector' dimensions...` | `EMBEDDING_DIMENSIONS` must match the index. Recreate: `create_indexes.py --recreate` |
| `DeploymentNotFound` | `AZURE_OPENAI_*_DEPLOYMENT` must be the **deployment** name in Foundry, not the model name |
| `Unsupported parameter: 'temperature'` | Some newer models reject it. Set `CHAT_TEMPERATURE` to empty |
| `response_format json_schema not supported` | Use a model/API version that supports Structured Outputs (API version `2024-10-21` or later) |
| Semantic ranker error | Enable it on the search service, or set `USE_SEMANTIC_RANKER=false` |
| 403 from Search/Foundry in Azure | Role assignments can take ~5 minutes to apply. Check the roles in `provision.sh` |
| Always 202 | Increase `SYNC_WAIT_MS` (HTTP requests are capped at ~230 s by the Azure load balancer) |
