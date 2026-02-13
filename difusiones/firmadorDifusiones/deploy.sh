#!/bin/bash

gcloud functions deploy fn_firmadorDifusiones \
  --project=$GCP_PROJECT \
  --region=us-central1 \
  --runtime=python312 \
  --entry-point=fn_firmadorDifusiones \
  --source=functions/difusiones/firmadorDifusiones \
  --vpc-connector=$VPC_CONNECTOR \
  --trigger-http \
  --no-allow-unauthenticated \
  --memory=512MB \
  --timeout=300s \
  --set-secrets=DB_PASS=$DB_SECRET:latest,TALANA_SECRET=$TALANA_SECRET:latest \
  --set-env-vars=DB_USER=$DB_USER,DB_NAME=$DB_NAME,DB_HOST=$DB_HOST,TALANA_API_BASE_URL=$TALANA_API_BASE_URL,GCP_PROJECT=$GCP_PROJECT,GCP_REGION=$GCP_REGION

echo "✅ Despliegue PROD completado"