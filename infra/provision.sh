#!/usr/bin/env bash
# Provision the Azure resources for the Health Claim AI PoC with the Azure CLI.
#
#   Resource group
#   ├── Storage account          (Durable Functions state + private "gp-letters" container)
#   ├── Azure AI Search (Basic)  (two indexes, semantic ranker free tier)
#   ├── Azure AI Foundry resource (kind AIServices) + 2 model deployments (chat + embedding)
#   └── Function App (Flex Consumption, Python 3.11, system-assigned managed identity)
#
# Prerequisites: az login; az account set --subscription <id>
# Usage:         bash infra/provision.sh
set -euo pipefail

# ---------- change these ----------
LOCATION="uksouth"
PREFIX="hclaim$RANDOM"                 # must be globally unique-ish, lowercase
RG="rg-health-claim-ai-poc"
CHAT_MODEL="gpt-4.1"                   # any current GPT model that supports Structured Outputs
CHAT_MODEL_VERSION="2025-04-14"        # check: az cognitiveservices account list-models -n $AI -g $RG -o table
EMBED_MODEL="text-embedding-3-small"
EMBED_MODEL_VERSION="1"
# ----------------------------------

SA="${PREFIX}sa"
SEARCH="${PREFIX}-search"
AI="${PREFIX}-foundry"
FUNC="${PREFIX}-func"

echo ">> Resource group"
az group create -n "$RG" -l "$LOCATION" -o none

echo ">> Storage account"
az storage account create -n "$SA" -g "$RG" -l "$LOCATION" --sku Standard_LRS \
  --allow-blob-public-access false --min-tls-version TLS1_2 -o none

echo ">> Azure AI Search (Basic) with semantic ranker and RBAC + key auth"
az search service create -n "$SEARCH" -g "$RG" -l "$LOCATION" --sku basic \
  --semantic-search free -o none
az search service update -n "$SEARCH" -g "$RG" --auth-options aadOrApiKey \
  --aad-auth-failure-mode http401WithBearerChallenge -o none

echo ">> Azure AI Foundry resource (AIServices)"
az cognitiveservices account create -n "$AI" -g "$RG" -l "$LOCATION" --kind AIServices \
  --sku S0 --custom-domain "$AI" --yes -o none

echo ">> Model deployments"
az cognitiveservices account deployment create -n "$AI" -g "$RG" \
  --deployment-name "$CHAT_MODEL" --model-name "$CHAT_MODEL" --model-version "$CHAT_MODEL_VERSION" \
  --model-format OpenAI --sku-name GlobalStandard --sku-capacity 50 -o none
az cognitiveservices account deployment create -n "$AI" -g "$RG" \
  --deployment-name "$EMBED_MODEL" --model-name "$EMBED_MODEL" --model-version "$EMBED_MODEL_VERSION" \
  --model-format OpenAI --sku-name GlobalStandard --sku-capacity 50 -o none

echo ">> Function App (Flex Consumption, Python 3.11)"
az functionapp create -n "$FUNC" -g "$RG" --storage-account "$SA" \
  --flexconsumption-location "$LOCATION" --runtime python --runtime-version 3.11 -o none
az functionapp identity assign -n "$FUNC" -g "$RG" -o none
FUNC_MI=$(az functionapp identity show -n "$FUNC" -g "$RG" --query principalId -o tsv)

echo ">> Role assignments for the Function App managed identity (no keys in app settings)"
SEARCH_ID=$(az search service show -n "$SEARCH" -g "$RG" --query id -o tsv)
AI_ID=$(az cognitiveservices account show -n "$AI" -g "$RG" --query id -o tsv)
SA_ID=$(az storage account show -n "$SA" -g "$RG" --query id -o tsv)
az role assignment create --assignee-object-id "$FUNC_MI" --assignee-principal-type ServicePrincipal \
  --role "Search Index Data Reader" --scope "$SEARCH_ID" -o none
az role assignment create --assignee-object-id "$FUNC_MI" --assignee-principal-type ServicePrincipal \
  --role "Cognitive Services OpenAI User" --scope "$AI_ID" -o none
az role assignment create --assignee-object-id "$FUNC_MI" --assignee-principal-type ServicePrincipal \
  --role "Storage Blob Data Contributor" --scope "$SA_ID" -o none

AOAI_ENDPOINT="https://${AI}.openai.azure.com/"
SEARCH_ENDPOINT="https://${SEARCH}.search.windows.net"

echo ">> App settings (managed identity: API keys deliberately left empty)"
az functionapp config appsettings set -n "$FUNC" -g "$RG" -o none --settings \
  AZURE_OPENAI_ENDPOINT="$AOAI_ENDPOINT" \
  AZURE_OPENAI_API_VERSION="2024-10-21" \
  AZURE_OPENAI_CHAT_DEPLOYMENT="$CHAT_MODEL" \
  AZURE_OPENAI_EMBEDDING_DEPLOYMENT="$EMBED_MODEL" \
  EMBEDDING_DIMENSIONS="1536" \
  AZURE_SEARCH_ENDPOINT="$SEARCH_ENDPOINT" \
  SEARCH_INDEX_HANDBOOK="policy-handbook" \
  SEARCH_INDEX_CONDITIONS="health-condition-rules" \
  USE_SEMANTIC_RANKER="true" \
  GP_LETTER_CONTAINER="gp-letters" \
  GP_LETTER_STORAGE_ACCOUNT_URL="https://${SA}.blob.core.windows.net" \
  SYNC_WAIT_MS="60000" MIN_CONFIDENCE="0.7" \
  ALLOWED_PRODUCTS="HEALTH-ESSENTIAL,HEALTH-PLUS,HEALTH-PREMIER"

echo ">> Writing .env for the ingestion scripts (contains ADMIN keys - do not commit)"
SEARCH_ADMIN_KEY=$(az search admin-key show --service-name "$SEARCH" -g "$RG" --query primaryKey -o tsv)
AI_KEY=$(az cognitiveservices account keys list -n "$AI" -g "$RG" --query key1 -o tsv)
cat > .env <<EOF
AZURE_OPENAI_ENDPOINT=$AOAI_ENDPOINT
AZURE_OPENAI_API_KEY=$AI_KEY
AZURE_OPENAI_API_VERSION=2024-10-21
AZURE_OPENAI_EMBEDDING_DEPLOYMENT=$EMBED_MODEL
EMBEDDING_DIMENSIONS=1536
AZURE_SEARCH_ENDPOINT=$SEARCH_ENDPOINT
AZURE_SEARCH_API_KEY=$SEARCH_ADMIN_KEY
SEARCH_INDEX_HANDBOOK=policy-handbook
SEARCH_INDEX_CONDITIONS=health-condition-rules
EOF

cat <<EOF

Done.
  Resource group : $RG
  Function App   : $FUNC
  AI Search      : $SEARCH_ENDPOINT
  Foundry        : $AOAI_ENDPOINT  (deployments: $CHAT_MODEL, $EMBED_MODEL)
  Storage        : $SA

Next: README step 3 (ingest) and step 5 (deploy):
  cd function_app && func azure functionapp publish $FUNC
EOF
