# Deployment

How the Email Dispute Management app runs on Google Cloud, why it is built that way, and the steps
to put it there.

## 1. What we are doing

We put the app on **Cloud Run** so it can be opened from a browser, with these goals:

| Goal | How it is met |
|---|---|
| Cost nothing while nobody uses it | Both services scale to zero instances |
| Only the screen is reachable by the public | A public gateway in front of a private backend |
| The database and files are never public | Only the backend's service account can use them |
| Every request can be traced | One log line per request, with a request ID |
| A bad release or a mistake can be undone | Old revisions are kept; Firestore recovery is on |

## 2. Architecture

```mermaid
flowchart LR
    B[Browser] -->|HTTPS| G[edm-gateway<br/>public]
    G -->|proves it is the gateway| A[edm-backend<br/>private]
    A --> F[(Firestore<br/>cases and history)]
    A --> S[(Cloud Storage<br/>files and search index)]
    A --> V[Vertex AI<br/>Gemini]
    M[Secret Manager<br/>4 secrets] -.-> A
    G -.-> L[Cloud Logging]
    A -.-> L
    R[Artifact Registry<br/>one image] -.-> G
    R -.-> A
```

Everything is in `asia-south1` (Mumbai), except Gemini (global) and embeddings (`us-central1`).

**One image, two services.** `infra/Dockerfile` builds the screen (Next.js, as plain files) and the
backend (FastAPI) into one image. The backend runs it as it is. The gateway runs the same image
with a different start command.

| Part | What it does | What it may touch |
|---|---|---|
| **edm-gateway** | Serves the screen. Passes on only the requests listed in `backend/app/gateway.py` | Only the backend. No database, files, AI or secrets |
| **edm-backend** | Sign-in, cases, the workflow and the AI calls | Firestore, the bucket, Vertex AI, its four secrets |

### What happens to one request

1. The browser sends it to the gateway.
2. The gateway refuses it if it is not on its list, or is larger than 11 MB.
3. It gets a request ID, and the gateway asks Google for a token that says "I am the gateway".
4. Cloud Run checks that token before the backend's code runs. Anyone else is refused.
5. The backend checks the person's sign-in and role, then does the work.
6. Both services write one log line with the same request ID.

### Why this design

| Choice | Instead of | Reason |
|---|---|---|
| Cloud Run | A virtual machine or Kubernetes | No server to manage, and no cost when idle |
| Gateway and private backend | One public service | The part with data access is not reachable from the internet |
| No VPC or load balancer | Private networking | Google's identity check already protects the backend, and they cost money when idle |
| Secret Manager | Passwords in environment files | Nothing secret is in the code or the image |
| Two service accounts | One shared account | Each service gets only what it needs |

## 3. Cost

| | Estimate |
|---|---|
| Nobody using it | About zero. Image storage above 0.5 GB and Firestore recovery copies cost a few cents |
| Demo use | Likely under $1 a month, mostly Gemini |
| 100 emails a day | About $3 a month |

The trade-off for paying nothing when idle: the first request after a quiet time is slow. Open the
app a minute before a demo. See [FINOPS.md](FINOPS.md) for the cost of each call.

## 4. Before you start

- `gcloud` installed and signed in with an account that owns the project.
- Billing on, and these APIs enabled: Cloud Run, Cloud Build, Artifact Registry, Secret Manager,
  Firestore, Cloud Storage, Vertex AI, IAM.
- Firestore with its two indexes, the bucket, and the search index already built (see
  [DATA_FLOW.md](DATA_FLOW.md)).
- The code you want to release merged into `main`.

Run every command from the repository folder. Set these once in each new terminal:

```bash
export PROJECT=edm-genai-poc REGION=asia-south1 BUCKET=edm-team-files-356911646027
export IMAGE=$REGION-docker.pkg.dev/$PROJECT/edm/app:v1
export BACKEND_SA=edm-backend@$PROJECT.iam.gserviceaccount.com
export GATEWAY_SA=edm-gateway@$PROJECT.iam.gserviceaccount.com
gcloud config set project $PROJECT
git fetch origin && git switch --detach origin/main
```

## 5. Steps

### Stage 1: setup (once)

```bash
gcloud artifacts repositories create edm --repository-format=docker --location=$REGION
gcloud iam service-accounts create edm-backend
gcloud iam service-accounts create edm-gateway

for role in roles/datastore.user roles/aiplatform.user; do
  gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$BACKEND_SA --role=$role --condition=None
done
gcloud storage buckets add-iam-policy-binding gs://$BUCKET --member=serviceAccount:$BACKEND_SA --role=roles/storage.objectUser

gcloud firestore databases update --database='(default)' --delete-protection
gcloud firestore databases update --database='(default)' --enable-pitr
```

The gateway's account gets no roles here, on purpose.

### Stage 2: secrets (once)

```bash
for s in JWT_SECRET AGENT_PASSWORD OFFICER_PASSWORD ADMIN_PASSWORD; do
  openssl rand -base64 32 | tr -d '\n' | gcloud secrets create $s --data-file=-
  gcloud secrets add-iam-policy-binding $s --member=serviceAccount:$BACKEND_SA --role=roles/secretmanager.secretAccessor
done
```

`JWT_SECRET` must be at least 32 characters, and no secret may end with a new line. To read a
password when signing in: `gcloud secrets versions access latest --secret=AGENT_PASSWORD`.
Never put it in chat, a document or the repository.

### Stage 3: build the image

Build on Google's servers. Only the source code is uploaded.

```bash
cat > /tmp/build.yaml <<EOF
steps:
  - name: gcr.io/cloud-builders/docker
    args: [build, -f, infra/Dockerfile, -t, $IMAGE, .]
images: [$IMAGE]
timeout: 1800s
EOF
gcloud builds submit . --config /tmp/build.yaml
```

It ends with `SUCCESS`. Building on a laptop with `docker buildx build --platform linux/amd64` also
works, but the image is large and uploading it on a home connection can take an hour.

### Stage 4: deploy

The backend first, because the gateway needs its address.

```bash
gcloud run deploy edm-backend --image $IMAGE --region $REGION \
  --service-account $BACKEND_SA --no-allow-unauthenticated \
  --min-instances 0 --max-instances 2 --cpu 1 --memory 2Gi --timeout 120 \
  --set-env-vars APP_ENV=prod,GCP_PROJECT_ID=$PROJECT,BUCKET=$BUCKET,BEHIND_GATEWAY=true \
  --set-secrets JWT_SECRET=JWT_SECRET:latest,AGENT_PASSWORD=AGENT_PASSWORD:latest,OFFICER_PASSWORD=OFFICER_PASSWORD:latest,ADMIN_PASSWORD=ADMIN_PASSWORD:latest

gcloud run services add-iam-policy-binding edm-backend --region $REGION \
  --member=serviceAccount:$GATEWAY_SA --role=roles/run.invoker

export BACKEND_URL=$(gcloud run services describe edm-backend --region $REGION --format='value(status.url)')

gcloud run deploy edm-gateway --image $IMAGE --region $REGION \
  --service-account $GATEWAY_SA --allow-unauthenticated \
  --min-instances 0 --max-instances 2 --cpu 1 --memory 512Mi --timeout 140 \
  --command uvicorn --args=app.gateway:app,--host,0.0.0.0,--port,8080,--no-access-log \
  --set-env-vars BACKEND_URL=$BACKEND_URL
```

The last command prints the address of the app. `BEHIND_GATEWAY=true` belongs only on the backend,
and only while it is private.

### Stage 5: test

| Check | Command or action | Expected |
|---|---|---|
| The backend is private | `curl -s -o /dev/null -w '%{http_code}\n' $BACKEND_URL/api/health` | `403` |
| The screen loads | Open the gateway address | The sign-in page |
| API pages are hidden | Open `/docs` on the gateway address | Not found |
| Sign-in and data | Sign in as the agent | The inbox with the cases |
| The AI works | Add one test email and process it | A category, priority and draft |
| Requests are traced | The logs command below | Lines with `request_id` and `user` |

```bash
gcloud logging read 'resource.type="cloud_run_revision" AND jsonPayload.request_id:*' --limit 10 \
  --format='value(resource.labels.service_name, jsonPayload.message, jsonPayload.user, jsonPayload.request_id)'
```

### Stage 6: after the first deployment (once)

Set a budget alert of about 500 rupees in **Billing → Budgets & alerts**. It warns; it does not stop
spending. Then clean up old images, keeping the last two releases:

```bash
cat > /tmp/cleanup.json <<'EOF'
[{"name": "delete-old", "action": {"type": "Delete"}, "condition": {"tagState": "any", "olderThan": "7d"}},
 {"name": "keep-two-releases", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 6}}]
EOF
gcloud artifacts repositories set-cleanup-policies edm --location=$REGION --policy=/tmp/cleanup.json --no-dry-run
```

A release shows up as three entries (the image and two small records Google adds), so "keep 6" means
two releases. Do not lower it: the newest entries are the small records, not the image.

## 6. Releasing a new version

**A push to `main` releases it.** Merge into `dev`, then `dev` into `main`. The `deploy` job in
`.github/workflows/ci.yml` runs after the tests, builds the image, updates both services and checks
that the app answers. Watch it in the repository's **Actions** tab.

Set it up once, as a project owner: `./infra/setup-auto-deploy.sh`. GitHub signs in with Workload
Identity Federation, so there is no key to store or leak. Only this repository's `main` branch can
use it, and the account it uses can update these two services and nothing else.

To release by hand instead: build with a new tag (stage 3), then run
`gcloud run deploy NAME --image $IMAGE --region $REGION` for each service.

**Roll back:** list the revisions, then send all traffic to the earlier one.

```bash
gcloud run revisions list --service edm-backend --region $REGION
gcloud run services update-traffic edm-backend --region $REGION --to-revisions=REVISION_NAME=100
```

After a rollback, send traffic to the newest again with `--to-latest`.

## 7. When something fails

| What you see | Likely cause and fix |
|---|---|
| `PERMISSION_DENIED` from Cloud Build | A new project: give the account named in the message `roles/cloudbuild.builds.builder` |
| The service does not start | Read its logs: `gcloud run services logs read edm-backend --region $REGION --limit 50` |
| "Permission denied on secret" | The secret binding in stage 2 is missing for that secret |
| Every sign-in fails | A secret ends with a new line, or `JWT_SECRET` is under 32 characters |
| A Google `403 Forbidden` page on sign-in, just after the first deployment | The `run.invoker` permission takes a minute or two to apply: wait and reload |
| The app says the service is not available | The gateway cannot call the backend: check the `run.invoker` binding and `BACKEND_URL` |
| `403` on the public address | An organisation rule may forbid public services; ask the project's administrator |
| No SOP references on a case | The search index is missing: sign in as admin and press **Rebuild search index** |

## 8. Limits to know about

- Each role shares one password, so history and logs name the role's account, not a person.
- The wrong-password limit is counted by each instance on its own.
- The deployed app and development laptops use the same database. Use a separate project before
  real customer data.
- A release goes straight to all users: there is no separate test environment.
