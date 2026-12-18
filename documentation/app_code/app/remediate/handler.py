"""Remediation reelle mais LIMITEE : reinitialise le mode de l'API de demo."""
import json
import os

import boto3
from botocore.exceptions import ClientError


def lambda_handler(event, context):
    table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    try:
        table.update_item(
            Key={"pk": "SERVICE#demo-api"},
            UpdateExpression="SET #m = :healthy",
            ConditionExpression="#m = :degraded",
            ExpressionAttributeNames={"#m": "mode"},
            ExpressionAttributeValues={":healthy": "healthy", ":degraded": "degraded"},
        )
        outcome = {"changed": True, "newMode": "healthy"}
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise
        # La panne a pu etre corrigee par un operateur pendant le diagnostic.
        current = table.get_item(
            Key={"pk": "SERVICE#demo-api"}, ConsistentRead=True
        ).get("Item", {}).get("mode", "unknown")
        if current != "healthy":
            # Ne jamais modifier automatiquement le mode 'critical'.
            raise RuntimeError(f"Mode {current!r} : remediation automatique refusee")
        outcome = {"changed": False, "newMode": "healthy"}
    print(json.dumps({"event": "remediation", **outcome}))
    return outcome
