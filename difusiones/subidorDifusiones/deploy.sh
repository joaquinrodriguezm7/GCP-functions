#!/bin/bash
###

gcloud functions deploy fn_subidorDifusiones \
  --project=$GCP_PROJECT \
  --region=us-central1 \
  --runtime=python312 \
  --no-allow-unauthenticated \
  --trigger-http \
  --timeout=600s \
  --memory=1GB \
  --vpc-connector=$VPC_CONNECTOR \
  --entry-point=subidor_difusiones \
  --source=functions/difusiones/subidorDifusiones \
  --set-secrets=DB_PASS=$DB_SECRET:latest,TALANA_SECRET=$TALANA_SECRET:latest \
  --set-env-vars=GCP_PROJECT=$GCP_PROJECT,GCP_REGION=us-central1,DB_USER=$DB_USER,DB_NAME=$DB_NAME,DB_HOST=$DB_HOST,TALANA_URL=https://talana.com/es/api/documentos/,GCP_SERVICE_ACCOUNT=etl-general-gpo@innovacion-y-desarrollo-gpo.iam.gserviceaccount.com,BUCKET_NAME=general-gpo,QUEUE_FIRMA=difusion-a-firma,URL_FUNCION_FIRMA=https://us-central1-innovacion-y-desarrollo-gpo.cloudfunctions.net/fn_firmadorDifusiones

echo "✅ Despliegue PROD completado"
