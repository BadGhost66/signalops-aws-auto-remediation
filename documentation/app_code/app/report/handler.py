"""Archive un rapport S3 et une entree DynamoDB, puis fournit le texte SNS."""
from datetime import datetime, timezone
import json
import os

import boto3


def lambda_handler(event, context):
    incident_id = event["incidentId"]
    decision = event.get("decision", {})
    status = decision.get("status", "UNKNOWN")
    diagnosis = event.get("diagnosis", {}).get("Payload", {})
    remediation = event.get("remediation", {}).get("Payload", {})
    occurred_at = datetime.now(timezone.utc).isoformat()
    report_key = f"incidents/{incident_id}.json"

    document = {
        "incidentId": incident_id,
        "service": event.get("service", "demo-api"),
        "alarmName": event.get("alarmName"),
        "alarmAt": event.get("alarmAt"),
        "recordedAt": occurred_at,
        "status": status,
        "diagnosis": diagnosis,
        "remediation": remediation,
        "workflowError": event.get("error"),
        "note": "Simulation de laboratoire, pas une correction universelle de panne.",
    }
    boto3.client("s3").put_object(
        Bucket=os.environ["REPORT_BUCKET"],
        Key=report_key,
        Body=json.dumps(document, indent=2, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json",
    )
    boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"]).put_item(
        Item={
            "pk": f"INCIDENT#{incident_id}",
            "status": status,
            "service": "demo-api",
            "recordedAt": occurred_at,
            "reportKey": report_key,
        }
    )
    summary = (
        f"SignalOps - incident {incident_id}\n"
        f"Service: demo-api\n"
        f"Statut: {status}\n"
        f"Rapport S3: s3://{os.environ['REPORT_BUCKET']}/{report_key}\n"
        "Remediation automatique uniquement pour mode=degraded."
    )
    print(json.dumps({"event": "reported", "incidentId": incident_id, "status": status}))
    return {"status": status, "summary": summary, "reportKey": report_key}
