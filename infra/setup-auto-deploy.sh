#!/usr/bin/env bash
# Run once, by a project owner. Lets the "deploy" job in .github/workflows/ci.yml release to
# Cloud Run without a stored key. Only the main branch of this repository can use it.
set -euo pipefail

PROJECT=edm-genai-poc
NUMBER=356911646027
REGION=asia-south1
REPO=shriyashsawant/Gladiator-GCP
DEPLOYER=edm-deploy@$PROJECT.iam.gserviceaccount.com

gcloud services enable iamcredentials.googleapis.com sts.googleapis.com --project $PROJECT

gcloud iam service-accounts create edm-deploy --project $PROJECT --display-name="GitHub releases"

# What it may do: upload images, and release to the two services as their own accounts.
gcloud artifacts repositories add-iam-policy-binding edm --location=$REGION --project $PROJECT \
  --member=serviceAccount:$DEPLOYER --role=roles/artifactregistry.writer
for service in edm-backend edm-gateway; do
  gcloud run services add-iam-policy-binding $service --region=$REGION --project $PROJECT \
    --member=serviceAccount:$DEPLOYER --role=roles/run.developer
  gcloud iam service-accounts add-iam-policy-binding $service@$PROJECT.iam.gserviceaccount.com \
    --project $PROJECT --member=serviceAccount:$DEPLOYER --role=roles/iam.serviceAccountUser
done

# Who may act as it: GitHub, for this repository's main branch only.
gcloud iam workload-identity-pools create github --location=global --project $PROJECT
gcloud iam workload-identity-pools providers create-oidc gladiator \
  --location=global --workload-identity-pool=github --project $PROJECT \
  --issuer-uri=https://token.actions.githubusercontent.com \
  --attribute-mapping=google.subject=assertion.sub,attribute.repository=assertion.repository \
  --attribute-condition="assertion.repository=='$REPO' && assertion.ref=='refs/heads/main'"
gcloud iam service-accounts add-iam-policy-binding $DEPLOYER --project $PROJECT \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$NUMBER/locations/global/workloadIdentityPools/github/attribute.repository/$REPO"

echo "Done. The next push to main will deploy."
