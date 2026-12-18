"""Diagnostic du service : cette Lambda sera deployee depuis une image ECR."""
import json
import os

import boto3


def classify_mode(mode):
    if mode == "degraded":
        return "MEDIUM"
    if mode == "healthy":
        return "NONE"
    # Un etat absent / inconnu ne doit surtout pas etre considere comme sain.
    return "CRITICAL"


def lambda_handler(event, context):
    row = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"]).get_item(
        Key={"pk": "SERVICE#demo-api"}, ConsistentRead=True
    )
    mode = row.get("Item", {}).get("mode", "unknown")
    assessment = {
        "observedMode": mode,
        "severity": classify_mode(mode),
        "cause": (
            "Etat simule de l'API dans DynamoDB ; pas un diagnostic general des logs"
        ),
    }
    print(json.dumps({"event": "diagnostic", **assessment}))
    return assessment
