#!/bin/bash

gcloud functions deploy fn_firmadoraDocumentos \
  --project=$GCP_PROJECT \
  --region=us-central1 \
  --runtime=python312 \
  --trigger-http \
  --no-allow-unauthenticated \
  --timeout=600s \
  --memory=512MB \
  --vpc-connector=$VPC_CONNECTOR \
  --entry-point=firmar_documento_talana \
  --source=functions/idt_v2/firmadorDocumentos \
  --set-secrets=DB_PASS=$DB_SECRET:latest,TALANA_SECRET=$TALANA_SECRET:latest \
  --set-env-vars=DB_USER=$DB_USER,DB_NAME=$DB_NAME,DB_HOST=$DB_HOST,TALANA_FIRMA_URL=https://sandbox.talana.dev/es/api/document/requestSignature

echo "✅ Despliegue DEV completado"
