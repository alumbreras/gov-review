#!/usr/bin/env bash
# [help]
# Deploy the gov-review web app (web/) to Google Cloud Run, with its own Cloud SQL PostgreSQL instance,
# behind Identity-Aware Proxy (only the accounts in IAP_MEMBERS can open it).
#
# DRY RUN BY DEFAULT: prints every command it would run and runs NONE of them, not even reads.
# Only --apply touches the cloud. Secret values are never printed nor passed as command-line arguments.
#
# Usage:
#   scripts/deploy_cloud.sh [--apply] STEP [STEP...]
#
# Steps, in the order they are run the first time:
#   infra     APIs, Artifact Registry repository, runtime service account and its roles. Idempotent.
#   sql       Cloud SQL instance (PostgreSQL 16, ~10 EUR/month on db-f1-micro), database and user. The password
#             is generated here, never shown, and stored only inside the DATABASE_URL secret.
#   migrate   one-off copy of the local PostgreSQL database (Docker container) into Cloud SQL, through a
#             private bucket and `gcloud sql import`. Run it before the first `service`, on an empty database.
#   secrets   LLM keys from web/.env to Secret Manager (a new version only when the value changed).
#   build     container image with Cloud Build from web/, tagged with the git commit.
#   service   the Cloud Run service: IAP on, no public access, max 1 instance, settings from web/.env.
#   iap       IAP service agent as invoker, and access for IAP_MEMBERS.
#   verify    without a Google session the URL must redirect to the Google sign-in page.
#   deploy    = secrets build service verify (the usual update).
#
# Configuration: scripts/deploy.local.env (not committed; see scripts/deploy.env.example):
#   GCP_PROJECT, GCP_PROJECT_NUMBER, IAP_MEMBERS (comma-separated, e.g. user:someone@example.com),
#   optional GCP_REGION (default europe-west1), SQL_TIER (default db-f1-micro), IMAGE_TAG.
#
# Manual, once, in the console (projects without an organization): OAuth consent screen (External, with
# the IAP users as test users) and a custom OAuth client for IAP; see web/README.md, «Deploy».
# [/help]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONF="$ROOT/scripts/deploy.local.env"
ENV_FILE="$ROOT/web/.env"

help() { sed -n '/^# \[help\]/,/^# \[\/help\]/p' "$0" | sed '1d;$d;s/^# \{0,1\}//'; }
die() { echo "ERROR: $*" >&2; exit 1; }
title() { printf '\n── %s ──\n' "$*"; }

APPLY=false
STEPS=()
for a in "$@"; do
  case "$a" in
    --apply) APPLY=true ;;
    -h|--help) help; exit 0 ;;
    -*) die "unknown option $a" ;;
    *) STEPS+=("$a") ;;
  esac
done
[ "${#STEPS[@]}" -gt 0 ] || { help; exit 1; }

# shellcheck source=/dev/null
[ -f "$CONF" ] && source "$CONF"
PROJECT="${GCP_PROJECT:-}"
PROJECT_NUMBER="${GCP_PROJECT_NUMBER:-}"
[ -n "$PROJECT" ] || die "GCP_PROJECT is not set (scripts/deploy.local.env)"
[ -n "$PROJECT_NUMBER" ] || die "GCP_PROJECT_NUMBER is not set (scripts/deploy.local.env)"
REGION="${GCP_REGION:-europe-west1}"

SERVICE="gov-review"
REPOSITORY="gov-review"
RUN_SA="gov-review-run@${PROJECT}.iam.gserviceaccount.com"
BUILD_SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"     # default Cloud Build account
IAP_AGENT="service-${PROJECT_NUMBER}@gcp-sa-iap.iam.gserviceaccount.com"
SQL_INSTANCE="gov-review-pg"
SQL_TIER="${SQL_TIER:-db-f1-micro}"
SQL_CONN="${PROJECT}:${REGION}:${SQL_INSTANCE}"
DB_NAME="gov"
DB_USER="gov"
SECRET_DB_URL="gov-review-database-url"
IMPORT_BUCKET="gs://${PROJECT}-gov-review-import"
LOCAL_PG_CONTAINER="gov-review-pg"
SERVICE_URL="https://${SERVICE}-${PROJECT_NUMBER}.${REGION}.run.app"

# Connection budget: db-f1-micro allows 25 connections, 3 reserved for the superuser. The app keeps a pool
# of DB_POOL_MAX per instance; leave room for a manual session or two.
MAX_INSTANCES=1      # also required by the app: sync status and the monthly spending check live in memory
DB_POOL_MAX=3
[ $((MAX_INSTANCES * DB_POOL_MAX + 2)) -le 22 ] || die "connection budget exceeded"

# Settings copied from web/.env to the service (never the keys: those go through Secret Manager).
PLAIN_VARS="PROVIDER MODEL PROVIDER_AUDIT MODEL_AUDIT PRICE_INPUT_USD_MTOK PRICE_OUTPUT_USD_MTOK
PRICE_INPUT_USD_MTOK_AUDIT PRICE_OUTPUT_USD_MTOK_AUDIT MONTHLY_LIMIT_USD PRESS_ENABLED PRICE_WEB_SEARCH_USD_KCALL EMBED_MODEL PRICE_EMBED_USD_MTOK OUTPUT_LANG OUTPUT_LANGUAGE REASONING_EFFORT
MAX_TEXT_CHARS MAX_ANALYSIS_CHARS"
SECRET_VARS="OPENAI_API_KEY DEEPSEEK_API_KEY OPENROUTER_API_KEY"

# ─── Helpers ────────────────────────────────────────────────────────────────
run() {
  printf '  $'
  printf ' %q' "$@"
  printf '\n'
  if [ "$APPLY" = true ]; then "$@"; fi
}

# Runs a read to see whether a resource exists. In a dry run nothing is read: it says so and assumes
# it does not exist, so the creation commands are shown.
exists() {
  local what="$1"; shift
  if [ "$APPLY" != true ]; then
    echo "  (dry run: would check whether $what exists)"
    return 1
  fi
  "$@" >/dev/null 2>&1
}

# Value of a variable in web/.env, without sourcing it, parsed exactly like web/llm.py does: the first
# occurrence wins, spaces around '=' are allowed, surrounding quotes are stripped, no inline comments.
# Never printed by the callers.
env_value() {
  [ -f "$ENV_FILE" ] || return 0
  awk -v want="$1" '
    { line = $0; gsub(/^[ \t\r]+|[ \t\r]+$/, "", line) }
    line == "" || substr(line, 1, 1) == "#" || index(line, "=") == 0 { next }
    {
      k = substr(line, 1, index(line, "=") - 1); gsub(/^[ \t]+|[ \t]+$/, "", k)
      if (k != want) next
      v = substr(line, index(line, "=") + 1); gsub(/^[ \t]+|[ \t]+$/, "", v)
      gsub(/^["\047]+|["\047]+$/, "", v)
      printf "%s", v; exit
    }' "$ENV_FILE"
}

secret_name() { echo "gov-review-$(echo "$1" | tr '[:upper:]_' '[:lower:]-')"; }

# Reads a value from stdin and stores it as a new secret version only if it changed.
put_secret() {
  local name="$1" value current
  value="$(cat)"
  if ! gcloud secrets describe "$name" --project "$PROJECT" >/dev/null 2>&1; then
    gcloud secrets create "$name" --replication-policy=automatic --labels=app=gov-review --project "$PROJECT" >/dev/null
  fi
  current="$(gcloud secrets versions access latest --secret "$name" --project "$PROJECT" 2>/dev/null || true)"
  if [ "$current" = "$value" ]; then
    echo "  $name: unchanged"
  else
    printf '%s' "$value" | gcloud secrets versions add "$name" --data-file=- --project "$PROJECT" >/dev/null
    echo "  $name: new version stored"
  fi
}

grant_secret() {
  run gcloud secrets add-iam-policy-binding "$1" --member="serviceAccount:$RUN_SA" \
    --role=roles/secretmanager.secretAccessor --condition=None --project "$PROJECT" --quiet
}

image() {
  local tag="${IMAGE_TAG:-}"
  if [ -z "$tag" ]; then
    tag="$(git -C "$ROOT" rev-parse --short=12 HEAD)" || die "cannot read the HEAD commit"
    if [ -n "$(git -C "$ROOT" status --porcelain -- web)" ]; then tag="${tag}-dirty"; fi
  fi
  echo "${REGION}-docker.pkg.dev/${PROJECT}/${REPOSITORY}/web:${tag}"
}

# ─── Steps ──────────────────────────────────────────────────────────────────
step_infra() {
  title "infra"
  run gcloud services enable run.googleapis.com sqladmin.googleapis.com secretmanager.googleapis.com \
    artifactregistry.googleapis.com cloudbuild.googleapis.com iap.googleapis.com storage.googleapis.com cloudresourcemanager.googleapis.com \
    --project "$PROJECT"
  exists "the Artifact Registry repository" gcloud artifacts repositories describe "$REPOSITORY" \
      --location "$REGION" --project "$PROJECT" ||
    run gcloud artifacts repositories create "$REPOSITORY" --repository-format=docker --location "$REGION" \
      --labels=app=gov-review --project "$PROJECT"
  exists "the runtime service account" gcloud iam service-accounts describe "$RUN_SA" --project "$PROJECT" ||
    run gcloud iam service-accounts create gov-review-run --display-name="gov-review Cloud Run" --project "$PROJECT"
  run gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$RUN_SA" \
    --role=roles/cloudsql.client --condition=None --quiet
  local role
  for role in roles/artifactregistry.writer roles/logging.logWriter roles/storage.objectViewer; do
    run gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$BUILD_SA" \
      --role="$role" --condition=None --quiet
  done
}

step_sql() {
  title "sql"
  exists "the Cloud SQL instance" gcloud sql instances describe "$SQL_INSTANCE" --project "$PROJECT" ||
    run gcloud sql instances create "$SQL_INSTANCE" --database-version=POSTGRES_16 --edition=ENTERPRISE \
      --tier="$SQL_TIER" --region="$REGION" --storage-type=SSD --storage-size=10 --storage-auto-increase \
      --backup-start-time=03:00 --retained-backups-count=7 --deletion-protection \
      --project "$PROJECT"
  exists "the database" gcloud sql databases describe "$DB_NAME" --instance "$SQL_INSTANCE" --project "$PROJECT" ||
    run gcloud sql databases create "$DB_NAME" --instance "$SQL_INSTANCE" --project "$PROJECT"

  local user_ok=false secret_ok=false
  if [ "$APPLY" = true ]; then
    if gcloud sql users list --instance "$SQL_INSTANCE" --project "$PROJECT" --format='value(name)' |
        grep -qx "$DB_USER"; then user_ok=true; fi
    if gcloud secrets versions access latest --secret "$SECRET_DB_URL" --project "$PROJECT" >/dev/null 2>&1; then
      secret_ok=true
    fi
  else
    echo "  (dry run: would check whether user $DB_USER and secret $SECRET_DB_URL exist)"
  fi
  if [ "$user_ok" = true ] && [ "$secret_ok" = true ]; then
    echo "  user $DB_USER and secret $SECRET_DB_URL already exist"
  else
    # Secret first, user second: if anything fails in between, a re-run sets a fresh password on both.
    echo "  # generate a random password (never shown), store DATABASE_URL in secret $SECRET_DB_URL, then create"
    echo "  # user $DB_USER (or reset its password if it exists) through the Cloud SQL API, password on stdin"
    if [ "$APPLY" = true ]; then
      local pass method=POST url="https://sqladmin.googleapis.com/v1/projects/${PROJECT}/instances/${SQL_INSTANCE}/users"
      pass="$(openssl rand -hex 24)"
      printf 'postgresql://%s:%s@/%s?host=/cloudsql/%s' "$DB_USER" "$pass" "$DB_NAME" "$SQL_CONN" |
        put_secret "$SECRET_DB_URL"
      if [ "$user_ok" = true ]; then method=PUT; url="${url}?name=${DB_USER}"; fi
      printf '{"name":"%s","password":"%s"}' "$DB_USER" "$pass" |
        curl -sS --fail -X "$method" --data-binary @- \
          -H @<(printf 'Authorization: Bearer %s\nContent-Type: application/json\n' "$(gcloud auth print-access-token)") \
          "$url" >/dev/null
    fi
  fi
  grant_secret "$SECRET_DB_URL"
}

step_migrate() {
  title "migrate (local PostgreSQL -> Cloud SQL)"
  local dump="gov-review-$(date +%Y%m%d-%H%M%S).sql" sa local_file
  # pg_dump >= 16.10 writes psql-only \restrict / \unrestrict lines, which `gcloud sql import` may not accept:
  # they are dropped (the dump is our own, so there is nothing to guard against).
  echo "  # dump the local database (container $LOCAL_PG_CONTAINER) without owners, grants or restrict lines"
  if [ "$APPLY" = true ]; then
    local_file="$(mktemp "${TMPDIR:-/tmp}/gov-review-dump.XXXXXX")"
    MIGRATE_LOCAL="$local_file"
    docker exec "$LOCAL_PG_CONTAINER" pg_dump -U gov -d gov --no-owner --no-privileges |
      grep -v -E '^\\(restrict|unrestrict)( |$)' > "$local_file"
  else
    local_file="\$TMPDIR/$dump"
    echo "  \$ docker exec $LOCAL_PG_CONTAINER pg_dump -U gov -d gov --no-owner --no-privileges | grep -v restrict-lines > $local_file"
  fi
  exists "the import bucket" gcloud storage buckets describe "$IMPORT_BUCKET" --project "$PROJECT" ||
    run gcloud storage buckets create "$IMPORT_BUCKET" --location="$REGION" --uniform-bucket-level-access \
      --public-access-prevention --project "$PROJECT"
  if [ "$APPLY" = true ]; then MIGRATE_REMOTE="$IMPORT_BUCKET/$dump"; fi   # deleted on exit, even on failure
  run gcloud storage cp "$local_file" "$IMPORT_BUCKET/$dump" --project "$PROJECT"
  if [ "$APPLY" = true ]; then
    sa="$(gcloud sql instances describe "$SQL_INSTANCE" --project "$PROJECT" --format='value(serviceAccountEmailAddress)')"
  else
    sa="<instance service account>"
  fi
  run gcloud storage buckets add-iam-policy-binding "$IMPORT_BUCKET" --member="serviceAccount:$sa" \
    --role=roles/storage.objectViewer --project "$PROJECT"
  run gcloud sql import sql "$SQL_INSTANCE" "$IMPORT_BUCKET/$dump" --database="$DB_NAME" --user="$DB_USER" \
    --project "$PROJECT" --quiet
  echo "  (the dump is deleted locally and from the bucket on exit)"
}

# Clean-up on any exit (normal, error or Ctrl-C): the migration dump holds the whole database.
MIGRATE_LOCAL=""
MIGRATE_REMOTE=""
cleanup() {
  if [ -n "$MIGRATE_LOCAL" ] && [ -f "$MIGRATE_LOCAL" ]; then rm -f -- "$MIGRATE_LOCAL"; fi
  if [ -n "$MIGRATE_REMOTE" ]; then
    gcloud storage rm "$MIGRATE_REMOTE" --project "$PROJECT" >/dev/null 2>&1 ||
      echo "WARNING: could not delete $MIGRATE_REMOTE: delete it by hand" >&2
  fi
}
trap cleanup EXIT

step_secrets() {
  title "secrets (from web/.env, values never shown)"
  local v name found=false
  for v in $SECRET_VARS; do
    [ -n "$(env_value "$v")" ] || continue
    found=true
    name="$(secret_name "$v")"
    echo "  # $v -> secret $name (value on stdin, new version only if it changed)"
    if [ "$APPLY" = true ]; then env_value "$v" | put_secret "$name"; fi
    grant_secret "$name"
  done
  [ "$found" = true ] || echo "  no LLM key in web/.env: the service will run in mock mode"
}

step_build() {
  title "build"
  run gcloud builds submit "$ROOT/web" --tag "$(image)" --project "$PROJECT" --region "$REGION"
}

step_service() {
  title "service"
  local v val envs="DB_POOL_MAX=$DB_POOL_MAX|CACHE_MAX_MB=200" secrets="DATABASE_URL=${SECRET_DB_URL}:latest"
  for v in $PLAIN_VARS; do
    val="$(env_value "$v")"
    case "$val" in *'|'*) die "$v contains '|'" ;; esac
    [ -z "$val" ] || envs="$envs|$v=$val"
  done
  for v in $SECRET_VARS; do
    [ -z "$(env_value "$v")" ] || secrets="$secrets,$v=$(secret_name "$v"):latest"
  done
  if [ "$APPLY" = true ]; then
    gcloud artifacts docker images describe "$(image)" --project "$PROJECT" >/dev/null 2>&1 ||
      die "image $(image) does not exist: run the build step first (web/ changed since the last build?)"
  fi
  # --no-cpu-throttling: analyses and syncs run after the HTTP response (BackgroundTasks, a thread). With
  # throttled CPU they would stall. Cost: the instance is billed while alive (min 0, so only after use).
  run gcloud run deploy "$SERVICE" --image "$(image)" --region "$REGION" --project "$PROJECT" \
    --service-account "$RUN_SA" --add-cloudsql-instances "$SQL_CONN" \
    --set-env-vars "^|^$envs" --set-secrets "$secrets" \
    --no-allow-unauthenticated --iap \
    --min-instances=0 --max-instances="$MAX_INSTANCES" --concurrency=20 --cpu=1 --memory=1Gi \
    --no-cpu-throttling --timeout=900 --labels=app=gov-review
}

step_iap() {
  title "iap"
  [ -n "${IAP_MEMBERS:-}" ] || die "IAP_MEMBERS is not set (scripts/deploy.local.env)"
  # The IAP service agent is created on demand (same as `gcloud beta services identity create`, without
  # needing the beta component).
  echo "  # create the IAP service agent $IAP_AGENT (Service Usage API, generateServiceIdentity)"
  if [ "$APPLY" = true ]; then
    curl -sS --fail -X POST -d '' \
      -H @<(printf 'Authorization: Bearer %s\n' "$(gcloud auth print-access-token)") \
      "https://serviceusage.googleapis.com/v1beta1/projects/${PROJECT_NUMBER}/services/iap.googleapis.com:generateServiceIdentity" >/dev/null
  fi
  run gcloud run services add-iam-policy-binding "$SERVICE" --region "$REGION" --project "$PROJECT" \
    --member="serviceAccount:$IAP_AGENT" --role=roles/run.invoker
  local m
  for m in $(echo "$IAP_MEMBERS" | tr ',' ' '); do
    run gcloud iap web add-iam-policy-binding --member="$m" --role=roles/iap.httpsResourceAccessor \
      --region "$REGION" --resource-type=cloud-run --service="$SERVICE" --project "$PROJECT" --condition=None
  done
}

step_verify() {
  title "verify"
  echo "  URL: $SERVICE_URL"
  echo "  \$ curl -s -o /dev/null -w '%{http_code} %{redirect_url}' $SERVICE_URL/api/status"
  if [ "$APPLY" = true ]; then
    local out
    out="$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' "$SERVICE_URL/api/status")"
    echo "  -> $out"
    case "$out" in
      302*accounts.google.com*) echo "  OK: IAP asks for a Google sign-in" ;;
      *) die "expected a 302 redirect to accounts.google.com" ;;
    esac
  fi
}

# ─── Main ───────────────────────────────────────────────────────────────────
if [ "$APPLY" = true ]; then
  echo "APPLY: project $PROJECT, region $REGION"
else
  echo "DRY RUN (nothing is executed): project $PROJECT, region $REGION. Add --apply to run."
fi
for s in "${STEPS[@]}"; do
  case "$s" in
    infra|sql|migrate|secrets|build|service|iap|verify) "step_$s" ;;
    deploy) step_secrets; step_build; step_service; step_verify ;;
    *) die "unknown step: $s" ;;
  esac
done
