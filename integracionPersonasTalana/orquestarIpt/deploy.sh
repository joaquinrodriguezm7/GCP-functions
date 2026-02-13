#!/bin/bash
#####

gcloud functions deploy ipt-orquestrarIpt \
  --project=$GCP_PROJECT \
  --region=us-central1 \
  --runtime=python312 \
  --trigger-topic=topic-ipt-orquestador \
  --timeout=300s \
  --memory=1GB \
  --entry-point=orquestrar_ipt \
  --source=functions/ipt/orquestarIpt \
  --set-secrets=DB_PASS=$DB_SECRET:latest \
  --set-env-vars=DB_USER=$DB_USER,DB_NAME=$DB_NAME,DB_HOST=$DB_HOST,GCP_PROJECT=$GCP_PROJECT,TOPIC_OBTENER_PERSONAS=topic-ipt-integrador

echo "✅ Despliegue PROD completado"
