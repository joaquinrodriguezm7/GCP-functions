#!/bin/bash
#

gcloud functions deploy ipt-integradorIpt \
  --project=$GCP_PROJECT \
  --region=us-central1 \
  --runtime=python312 \
  --trigger-topic=topic-ipt-integrador \
  --timeout=500s \
  --memory=1GB \
  --vpc-connector=$VPC_CONNECTOR \
  --entry-point=ejecutar_proceso_ipt \
  --source=functions/ipt/integrarIpt \
  --set-secrets=DB_PASS=$DB_SECRET:latest,TALANA_CONFIG=$TALANA_SECRET:latest,GMAIL_SA_TOKEN_JSON=$GMAIL_SA_SECRET \
  --set-env-vars=DB_USER=$DB_USER,DB_NAME=$DB_NAME,DB_HOST=$DB_HOST,GCP_PROJECT=$GCP_PROJECT,TALANA_API_BASE_URL=$TALANA_API_BASE_URL,BQ_TABLE=innovacion-y-desarrollo-gpo.test.personas_correos \

echo "✅ Despliegue PROD completado"
