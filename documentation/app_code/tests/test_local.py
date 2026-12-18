"""Tests hors AWS : logique et contrat des fonctions avec SDK AWS simule.

Ces tests ne pretendent PAS verifier les permissions IAM ni les integrations AWS.
"""
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


class FakeClientError(Exception):
    def __init__(self, code):
        self.response = {"Error": {"Code": code}}
        super().__init__(code)


class FakeTable:
    def __init__(self):
        self.items = {
            "SERVICE#demo-api": {"pk": "SERVICE#demo-api", "mode": "healthy"}
        }

    def get_item(self, Key, **kwargs):
        item = self.items.get(Key["pk"])
        return {"Item": dict(item)} if item else {}

    def update_item(self, Key, **kwargs):
        current = self.items.get(Key["pk"], {})
        if current.get("mode") != "degraded":
            raise FakeClientError("ConditionalCheckFailedException")
        current["mode"] = "healthy"

    def put_item(self, Item):
        self.items[Item["pk"]] = Item


class FakeCloudWatch:
    def __init__(self):
        self.calls = []

    def put_metric_data(self, **kwargs):
        self.calls.append(kwargs)


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, **kwargs):
        self.objects[(kwargs["Bucket"], kwargs["Key"])] = kwargs["Body"]


class FakeSFN:
    class exceptions:
        class ExecutionAlreadyExists(Exception):
            pass

    def __init__(self):
        self.started = {}

    def start_execution(self, **kwargs):
        if kwargs["name"] in self.started:
            raise self.exceptions.ExecutionAlreadyExists()
        self.started[kwargs["name"]] = kwargs
        return {"executionArn": "arn:aws:states:region:account:execution:test:" + kwargs["name"]}


class FakeSDK:
    def __init__(self):
        self.table = FakeTable()
        self.cw = FakeCloudWatch()
        self.s3 = FakeS3()
        self.sfn = FakeSFN()

    def resource(self, name):
        assert name == "dynamodb"
        return types.SimpleNamespace(Table=lambda table_name: self.table)

    def client(self, name):
        return {
            "cloudwatch": self.cw,
            "s3": self.s3,
            "stepfunctions": self.sfn,
        }[name]


def load_handler(relative_file, fake_sdk):
    """Charge un fichier Lambda avec les dependances boto3/botocore simulees."""
    boto3_stub = types.ModuleType("boto3")
    boto3_stub.client = fake_sdk.client
    boto3_stub.resource = fake_sdk.resource
    botocore_stub = types.ModuleType("botocore")
    exceptions_stub = types.ModuleType("botocore.exceptions")
    exceptions_stub.ClientError = FakeClientError

    spec = importlib.util.spec_from_file_location(
        "signalops_" + relative_file.replace("/", "_").replace(".", "_"),
        ROOT / relative_file,
    )
    module = importlib.util.module_from_spec(spec)
    with patch.dict(
        sys.modules,
        {
            "boto3": boto3_stub,
            "botocore": botocore_stub,
            "botocore.exceptions": exceptions_stub,
        },
    ):
        spec.loader.exec_module(module)
    return module


class SignalOpsLocalTests(unittest.TestCase):
    def setUp(self):
        self.sdk = FakeSDK()
        self.env = {
            "TABLE_NAME": "SignalOpsDemoState",
            "REPORT_BUCKET": "signalops-reports-test",
            "ALARM_NAME": "SignalOps-Demo-Errors",
            "STATE_MACHINE_ARN": "arn:aws:states:eu-west-3:123456789012:stateMachine:SignalOpsIncidentWorkflow",
        }

    def test_api_healthy_degraded_then_recovered(self):
        app = load_handler("app/mini_api/handler.py", self.sdk)
        remediate = load_handler("app/remediate/handler.py", self.sdk)
        with patch.dict("os.environ", self.env):
            self.assertEqual(200, app.lambda_handler({}, None)["statusCode"])
            self.sdk.table.items["SERVICE#demo-api"]["mode"] = "degraded"
            self.assertEqual(503, app.lambda_handler({}, None)["statusCode"])
            self.assertEqual("SignalOpsDemo", self.sdk.cw.calls[0]["Namespace"])
            self.assertTrue(remediate.lambda_handler({}, None)["changed"])
            self.assertEqual(200, app.lambda_handler({}, None)["statusCode"])
            self.assertFalse(remediate.lambda_handler({}, None)["changed"])

    def test_critical_is_not_auto_repaired(self):
        diag = load_handler("app/diagnostic/handler.py", self.sdk)
        remediate = load_handler("app/remediate/handler.py", self.sdk)
        self.sdk.table.items["SERVICE#demo-api"]["mode"] = "critical"
        with patch.dict("os.environ", self.env):
            self.assertEqual("CRITICAL", diag.lambda_handler({}, None)["severity"])
            with self.assertRaises(RuntimeError):
                remediate.lambda_handler({}, None)
        self.assertEqual("critical", self.sdk.table.items["SERVICE#demo-api"]["mode"])

    def test_dispatcher_filters_and_deduplicates(self):
        dispatcher = load_handler("app/dispatcher/handler.py", self.sdk)
        sample = json.loads(
            (ROOT / "tests/sample_cloudwatch_alarm.json").read_text(encoding="utf-8")
        )
        self.assertTrue(dispatcher.is_relevant_alarm(sample, self.env["ALARM_NAME"]))
        self.assertFalse(dispatcher.is_relevant_alarm(sample, "not-our-alarm"))
        sqs_event = {"Records": [{"body": json.dumps(sample)}]}
        with patch.dict("os.environ", self.env):
            dispatcher.lambda_handler(sqs_event, None)
            dispatcher.lambda_handler(sqs_event, None)
        self.assertEqual(1, len(self.sdk.sfn.started))

    def test_report_writes_s3_and_dynamodb(self):
        report = load_handler("app/report/handler.py", self.sdk)
        event = {
            "incidentId": "3306a133-1ad5-4cc7-a110-5434274ec5ac",
            "decision": {"status": "REMEDIATED"},
            "service": "demo-api",
        }
        with patch.dict("os.environ", self.env):
            result = report.lambda_handler(event, None)
        self.assertEqual("REMEDIATED", result["status"])
        self.assertEqual("REMEDIATED", self.sdk.table.items["INCIDENT#" + event["incidentId"]]["status"])
        key = (self.env["REPORT_BUCKET"], "incidents/" + event["incidentId"] + ".json")
        self.assertEqual("REMEDIATED", json.loads(self.sdk.s3.objects[key])["status"])

    def test_workflow_references_existing_states(self):
        wf = json.loads(
            (ROOT / "workflow/incident-workflow.template.json").read_text(encoding="utf-8")
        )
        self.assertIn(wf["StartAt"], wf["States"])
        names = set(wf["States"])
        for name, state in wf["States"].items():
            if "Next" in state:
                self.assertIn(state["Next"], names, name)
            for choice in state.get("Choices", []):
                self.assertIn(choice["Next"], names, name)
            if "Default" in state:
                self.assertIn(state["Default"], names, name)
            for catch in state.get("Catch", []):
                self.assertIn(catch["Next"], names, name)
        raw = (ROOT / "workflow/incident-workflow.template.json").read_text(encoding="utf-8")
        for marker in (
            "__DIAGNOSTIC_LAMBDA_ARN__",
            "__REMEDIATE_LAMBDA_ARN__",
            "__REPORT_LAMBDA_ARN__",
        ):
            self.assertEqual(1, raw.count(marker), marker)
        # SNS est utilisé par les deux branches (notification normale et secours).
        self.assertEqual(2, raw.count("__SNS_TOPIC_ARN__"))


if __name__ == "__main__":
    unittest.main()
