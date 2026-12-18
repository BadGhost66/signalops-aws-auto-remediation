"""Mini-service volontairement degradable, pour le laboratoire SignalOps.

Exposee par API Gateway HTTP API sur GET /work.
Seul l'operateur peut changer le mode, depuis DynamoDB/IAM ; aucune route chaos publique.
"""
import json
import os

import boto3


SERVICE_KEY = "SERVICE#demo-api"


def lambda_handler(event, context):
    table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    response = table.get_item(Key={"pk": SERVICE_KEY}, ConsistentRead=True)
    mode = response.get("Item", {}).get("mode", "healthy")

    if mode in ("degraded", "critical"):
        # Metrique AWS reelle, emise uniquement quand l'API retourne une erreur.
        boto3.client("cloudwatch").put_metric_data(
            Namespace="SignalOpsDemo",
            MetricData=[
                {
                    "MetricName": "FailureCount",
                    "Dimensions": [{"Name": "Service", "Value": "demo-api"}],
                    "Value": 1,
                    "Unit": "Count",
                }
            ],
        )
        status = 503
        payload = {
            "service": "demo-api",
            "status": "unavailable",
            "simulation_mode": mode,
            "message": "Panne controlee du laboratoire SignalOps",
        }
    else:
        status = 200
        payload = {
            "service": "demo-api",
            "status": "healthy",
            "simulation_mode": mode,
        }

    print(json.dumps({"event": "request", "mode": mode, "statusCode": status}))
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(payload),
    }
