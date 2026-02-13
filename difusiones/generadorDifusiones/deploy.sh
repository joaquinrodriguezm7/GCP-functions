#!/bin/bash
###

gcloud functions deploy fn_generaDifusiones \
  --project=$GCP_PROJECT \
  --region=us-central1 \
  --runtime=python312 \
  --no-allow-unauthenticated \
  --trigger-http \
  --timeout=1800s \
  --memory=4GB \
  --vpc-connector=$VPC_CONNECTOR \
  --entry-point=generar_difusion \
  --source=functions/difusiones/generadorDifusiones \
  --set-secrets=DB_PASS=$DB_SECRET:latest \
  --set-env-vars=DB_USER=$DB_USER,DB_NAME=$DB_NAME,DB_HOST=$DB_HOST,GCP_PROJECT=$GCP_PROJECT,BUCKET_NAME=general-gpo,BUCKET_LOGOS=general-gpo,QUEUE_DIFUSIONES=difusion-a-talana,URL_FUNCION_SUBIDOR=https://us-central1-innovacion-y-desarrollo-gpo.cloudfunctions.net/fn_subidorDifusiones,GCP_SERVICE_ACCOUNT=etl-general-gpo@innovacion-y-desarrollo-gpo.iam.gserviceaccount.com,BASE_PATH_BUCKET=api_difusiones/difusiones,BASE_PATH_LOGOS=api_difusiones/logos

echo "✅ Despliegue PROD completado"