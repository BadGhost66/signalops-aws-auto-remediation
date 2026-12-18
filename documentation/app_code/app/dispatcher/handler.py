"""Consomme l'evenement CloudWatch arrive par SQS et demarre Step Functions."""
import json
import os
import uuid

import boto3


def is_relevant_alarm(message, expected_alarm):
    return (
        message.get("source") == "aws.cloudwatch"
        and message.get("detail-type") == "CloudWatch Alarm State Change"
        and message.get("detail", {}).get("alarmName") == expected_alarm
        and message.get("detail", {}).get("state", {}).get("value") == "ALARM"
    )


def lambda_handler(event, context):
    sfn = boto3.client("stepfunctions")
    target = os.environ["STATE_MACHINE_ARN"]
    expected_alarm = os.environ["ALARM_NAME"]
    for record in event.get("Records", []):
        message = json.loads(record["body"])
        if not is_relevant_alarm(message, expected_alarm):
            print(json.dumps({"event": "ignored", "reason": "non_matching_alarm"}))
            continue

        # L'ID EventBridge est le meme lors des re-livraisons SQS :
        # Step Functions Standard refuse une seconde execution du meme nom.
        event_id = str(uuid.UUID(message["id"]))
        payload = {
            "incidentId": event_id,
            "alarmName": expected_alarm,
            "alarmAt": message.get("time", ""),
            "service": "demo-api",
        }
        try:
            result = sfn.start_execution(
                stateMachineArn=target,
                name=event_id,
                input=json.dumps(payload),
            )
            print(json.dumps({"event": "workflow_started", "executionArn": result["executionArn"]}))
        except sfn.exceptions.ExecutionAlreadyExists:
            # Acquittement du doublon ; ne pas relancer une deuxieme remediation.
            print(json.dumps({"event": "duplicate_ignored", "incidentId": event_id}))
    return {"processedRecords": len(event.get("Records", []))}
