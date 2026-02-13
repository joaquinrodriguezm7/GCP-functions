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
  --set-env-vars=DB_USER=$DB_USER,DB_NAME=$DB_NAME,DB_HOST=$DB_HOST,GCP_PROJECT=$GCP_PROJECT,BUCKET_NAME=general-gpo-d,BUCKET_LOGOS=general-gpo-d,QUEUE_DIFUSIONES=difusion-a-talana,URL_FUNCION_SUBIDOR=https://us-central1-test-innovacion-gpo.cloudfunctions.net/fn_subidorDifusiones,GCP_SERVICE_ACCOUNT=$GCP_SERVICE_ACCOUNT,BASE_PATH_BUCKET=api_difusiones/difusiones,BASE_PATH_LOGOS=api_difusiones/logos

echo "✅ Despliegue DEV completado"