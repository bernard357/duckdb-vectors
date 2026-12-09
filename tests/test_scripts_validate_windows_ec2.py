"""The EC2 check of the Windows MSI provisions an offline instance safely (#118).

A fake boto3 session records every call, so the tests reach no AWS account.
"""

import json
from itertools import count
from pathlib import Path

import pytest

from scripts import validate_windows_ec2
from scripts.validate_windows_ec2 import (
    TAG_KEY,
    Resources,
    instance_policy,
    parse_args,
    provision,
    teardown,
    validate,
)

REGION = "eu-west-1"
RUN_ID = "run-1"
SSM_POLICY = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
ALLOWED_ACTIONS = {
    "s3:GetObject",
    "s3:ListBucket",
    "bedrock:InvokeModel",
    "bedrock:InvokeModelWithResponseStream",
}
OPEN_CIDRS = {"0.0.0.0/0", "::/0"}


class _Waiter:
    def wait(self, **kwargs):
        return None


class _FakeClient:
    """Record each call and answer with a canned reply."""

    def __init__(self, service, calls, fail, endpoints):
        self.service = service
        self.calls = calls
        self.fail = fail
        self.endpoints = endpoints

    def get_waiter(self, name):
        return _Waiter()

    def __getattr__(self, method):
        def call(**kwargs):
            self.calls.append((self.service, method, kwargs))
            if method == self.fail:
                raise RuntimeError(f"{method} failed")
            return self._reply(method, kwargs)

        return call

    def _reply(self, method, kwargs):
        replies = {
            "create_vpc": {"Vpc": {"VpcId": "vpc-1", "CidrBlock": "10.0.0.0/16"}},
            "create_subnet": {"Subnet": {"SubnetId": "subnet-1"}},
            "create_route_table": {"RouteTable": {"RouteTableId": "rtb-1"}},
            "create_security_group": {"GroupId": "sg-1"},
            "run_instances": {"Instances": [{"InstanceId": "i-1"}]},
            "get_parameter": {"Parameter": {"Value": "ami-1"}},
            "get_caller_identity": {"Account": "123456789012"},
            "list_objects_v2": {"Contents": []},
        }
        if method == "create_vpc_endpoint":
            return {"VpcEndpoint": {"VpcEndpointId": f"vpce-{next(self.endpoints)}"}}
        if method == "create_role":
            name = kwargs["RoleName"]
            return {"Role": {"RoleName": name, "Arn": f"arn:aws:iam::1:role/{name}"}}
        if method == "create_instance_profile":
            name = kwargs["InstanceProfileName"]
            arn = f"arn:aws:iam::1:instance-profile/{name}"
            return {"InstanceProfile": {"InstanceProfileName": name, "Arn": arn}}
        return replies.get(method, {})


class _FakeSession:
    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail
        self.endpoints = count(1)

    def client(self, service, region_name=None):
        return _FakeClient(service, self.calls, self.fail, self.endpoints)

    def methods(self, service=None):
        return [m for s, m, _ in self.calls if service in (None, s)]

    def kwargs(self, service, method):
        return [k for s, m, k in self.calls if (s, m) == (service, method)]


def _tags(kwargs):
    tags = list(kwargs.get("Tags", []))
    for spec in kwargs.get("TagSpecifications", []):
        tags.extend(spec["Tags"])
    tags.extend(kwargs.get("Tagging", {}).get("TagSet", []))
    return {tag["Key"]: tag["Value"] for tag in tags}


@pytest.fixture
def files(tmp_path):
    msi = tmp_path / "duckdb-vectors-26.12.9.msi"
    msi.write_bytes(b"msi")
    documents = tmp_path / "pdf"
    documents.mkdir()
    (documents / "synthetic-scanned.pdf").write_bytes(b"%PDF")
    pi_bundle = tmp_path / "pi-bundle"
    pi_bundle.mkdir()
    (pi_bundle / "node.zip").write_bytes(b"zip")
    return msi, documents, pi_bundle


@pytest.fixture
def provisioned(files):
    session = _FakeSession()
    msi, documents, pi_bundle = files
    resources = provision(session, REGION, RUN_ID, msi, documents, pi_bundle)
    return session, resources


def _args(files):
    msi, documents, pi_bundle = files
    return parse_args(
        [
            "--msi",
            str(msi),
            "--region",
            REGION,
            "--bedrock-model",
            "model-1",
            "--pi-bundle",
            str(pi_bundle),
            "--documents",
            str(documents),
        ]
    )


def test_every_created_resource_carries_the_run_tag(provisioned):
    session, _ = provisioned
    tagged = [
        ("ec2", "create_vpc"),
        ("ec2", "create_subnet"),
        ("ec2", "create_route_table"),
        ("ec2", "create_security_group"),
        ("ec2", "create_vpc_endpoint"),
        ("ec2", "run_instances"),
        ("iam", "create_role"),
        ("iam", "create_instance_profile"),
        ("s3", "put_bucket_tagging"),
    ]
    for service, method in tagged:
        calls = session.kwargs(service, method)
        assert calls, f"{service}.{method} was not called"
        for kwargs in calls:
            assert _tags(kwargs).get(TAG_KEY) == RUN_ID, f"{service}.{method}"


def test_every_ec2_creation_is_tagged(provisioned):
    session, _ = provisioned
    for service, method, kwargs in session.calls:
        if service == "ec2" and method.startswith("create_"):
            if method in ("create_tags", "create_route"):
                continue
            assert _tags(kwargs).get(TAG_KEY) == RUN_ID, method


def test_the_bucket_is_tagged_with_the_bucket_it_created(provisioned):
    session, resources = provisioned
    [created] = session.kwargs("s3", "create_bucket")
    [tagging] = session.kwargs("s3", "put_bucket_tagging")
    assert created["Bucket"] == tagging["Bucket"] == resources.bucket


def test_nothing_creates_a_way_out_to_the_internet(provisioned):
    session, _ = provisioned
    forbidden = {
        "create_internet_gateway",
        "attach_internet_gateway",
        "create_nat_gateway",
        "create_egress_only_internet_gateway",
        "allocate_address",
        "associate_address",
    }
    assert forbidden.isdisjoint(session.methods("ec2"))


def test_the_default_egress_rule_is_revoked(provisioned):
    session, resources = provisioned
    [revoked] = session.kwargs("ec2", "revoke_security_group_egress")
    assert revoked["GroupId"] == resources.security_group
    [permission] = revoked["IpPermissions"]
    assert permission["IpProtocol"] == "-1"
    assert {r["CidrIp"] for r in permission["IpRanges"]} == {"0.0.0.0/0"}


def test_egress_and_ingress_rules_never_open_to_the_internet(provisioned):
    session, _ = provisioned
    for method in (
        "authorize_security_group_egress",
        "authorize_security_group_ingress",
    ):
        for kwargs in session.kwargs("ec2", method):
            for permission in kwargs["IpPermissions"]:
                cidrs = {r["CidrIp"] for r in permission.get("IpRanges", [])}
                cidrs |= {r["CidrIpv6"] for r in permission.get("Ipv6Ranges", [])}
                assert cidrs.isdisjoint(OPEN_CIDRS), method
                assert permission["IpProtocol"] == "tcp", method
                assert permission["FromPort"] == permission["ToPort"] == 443, method


def test_the_endpoints_carry_ssm_bedrock_and_s3(provisioned):
    session, _ = provisioned
    endpoints = {
        kwargs["ServiceName"]: kwargs["VpcEndpointType"]
        for kwargs in session.kwargs("ec2", "create_vpc_endpoint")
    }
    prefix = f"com.amazonaws.{REGION}."
    assert endpoints == {
        prefix + "ssm": "Interface",
        prefix + "ssmmessages": "Interface",
        prefix + "ec2messages": "Interface",
        prefix + "bedrock-runtime": "Interface",
        prefix + "s3": "Gateway",
    }
    for kwargs in session.kwargs("ec2", "create_vpc_endpoint"):
        if kwargs["VpcEndpointType"] == "Interface":
            assert kwargs["PrivateDnsEnabled"] is True


def test_the_instance_has_no_public_address(provisioned):
    session, resources = provisioned
    [kwargs] = session.kwargs("ec2", "run_instances")
    [interface] = kwargs["NetworkInterfaces"]
    assert interface["AssociatePublicIpAddress"] is False
    assert interface["SubnetId"] == resources.subnet
    assert kwargs["InstanceType"] == "t3.large"
    assert kwargs["ImageId"] == "ami-1"


def test_the_role_trusts_ec2_and_attaches_only_the_ssm_policy(provisioned):
    session, _ = provisioned
    [role] = session.kwargs("iam", "create_role")
    trust = json.loads(role["AssumeRolePolicyDocument"])
    [statement] = trust["Statement"]
    assert statement["Principal"] == {"Service": "ec2.amazonaws.com"}
    attached = {k["PolicyArn"] for k in session.kwargs("iam", "attach_role_policy")}
    assert attached == {SSM_POLICY}


def test_the_inline_policy_grants_only_the_bucket_and_bedrock(provisioned):
    session, resources = provisioned
    [inline] = session.kwargs("iam", "put_role_policy")
    assert json.loads(inline["PolicyDocument"]) == instance_policy(resources.bucket)


def test_the_policy_scopes_s3_to_the_bucket():
    policy = instance_policy("bucket-1")
    actions = set()
    for statement in policy["Statement"]:
        assert statement["Effect"] == "Allow"
        granted = statement["Action"]
        granted = [granted] if isinstance(granted, str) else granted
        actions.update(granted)
        resources = statement["Resource"]
        resources = [resources] if isinstance(resources, str) else resources
        if any(action.startswith("s3:") for action in granted):
            assert set(resources) <= {
                "arn:aws:s3:::bucket-1",
                "arn:aws:s3:::bucket-1/*",
            }
    assert actions <= ALLOWED_ACTIONS
    assert "bedrock:InvokeModel" in actions
    assert "*" not in actions


def test_uploads_go_to_the_run_bucket(provisioned, files):
    session, resources = provisioned
    msi, _, _ = files
    uploads = session.kwargs("s3", "upload_file")
    assert {k["Bucket"] for k in uploads} == {resources.bucket}
    assert str(msi) in {str(k["Filename"]) for k in uploads}


def test_a_failed_check_still_tears_everything_down(files, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("search did not rank the scanned PDF first")

    monkeypatch.setattr(validate_windows_ec2, "run_checks", broken)
    session = _FakeSession()
    assert validate(session, _args(files)) != 0
    methods = session.methods()
    for method in (
        "terminate_instances",
        "delete_vpc_endpoints",
        "delete_security_group",
        "delete_subnet",
        "delete_route_table",
        "delete_vpc",
        "remove_role_from_instance_profile",
        "delete_instance_profile",
        "delete_role",
        "delete_bucket",
    ):
        assert method in methods, method
    assert methods.index("terminate_instances") < methods.index("delete_vpc")
    assert methods.index("delete_subnet") < methods.index("delete_vpc")


def test_a_passing_run_tears_down_and_returns_zero(files, monkeypatch):
    monkeypatch.setattr(validate_windows_ec2, "run_checks", lambda *a, **k: None)
    session = _FakeSession()
    assert validate(session, _args(files)) == 0
    assert "terminate_instances" in session.methods("ec2")
    assert "delete_vpc" in session.methods("ec2")
    assert "delete_bucket" in session.methods("s3")


def test_a_failed_launch_removes_what_exists_and_raises(files):
    session = _FakeSession(fail="run_instances")
    msi, documents, pi_bundle = files
    with pytest.raises(RuntimeError, match="run_instances failed"):
        provision(session, REGION, RUN_ID, msi, documents, pi_bundle)
    methods = session.methods()
    assert "terminate_instances" not in methods
    for method in (
        "delete_vpc_endpoints",
        "delete_vpc",
        "delete_role",
        "delete_bucket",
    ):
        assert method in methods, method


def test_teardown_of_nothing_calls_no_delete():
    session = _FakeSession()
    teardown(session, REGION, Resources())
    assert not [m for m in session.methods() if m.startswith(("delete_", "terminate_"))]


def test_documents_default_to_the_pdf_fixtures(files):
    msi, _, pi_bundle = files
    args = parse_args(
        [
            "--msi",
            str(msi),
            "--region",
            REGION,
            "--bedrock-model",
            "model-1",
            "--pi-bundle",
            str(pi_bundle),
        ]
    )
    assert (
        Path(args.documents).resolve()
        == (Path(__file__).parents[1] / "fixtures/pdf").resolve()
    )


def test_cleanup_of_an_unknown_run_deletes_nothing():
    session = _FakeSession()
    assert validate_windows_ec2.cleanup(session, REGION, RUN_ID) == [RUN_ID]
    assert not [m for m in session.methods() if m.startswith(("delete_", "terminate_"))]


def test_cleanup_all_finds_runs_by_tag_key():
    session = _FakeSession()
    code = validate_windows_ec2.main(
        ["--region", REGION, "--cleanup", "all"], session=session
    )
    assert code == 0
    [kwargs] = session.kwargs("ec2", "describe_vpcs")
    assert kwargs["Filters"] == [{"Name": "tag-key", "Values": [TAG_KEY]}]


def test_a_check_run_needs_the_msi_the_model_and_pi(capsys):
    with pytest.raises(SystemExit):
        parse_args(["--region", REGION])
    assert "--msi" in capsys.readouterr().err


FOLDER = r"C:\Users\dvuser\AppData\Local\Programs\Bernard Paques\duckdb-vectors"
CLEAN_INSTALL = {
    "ok": True,
    "elevated": False,
    "exit_code": 0,
    "folder": FOLDER,
    "installed": True,
    "user_path": rf"C:\Other;{FOLDER}\;",
}
CLEAN_PATH = {
    "ok": True,
    "command": FOLDER + r"\duckdb-vectors.exe",
    "help_ok": True,
}
USER = validate_windows_ec2.StandardUser(name="dvuser", password="pw-Aa1!")


def test_a_clean_install_has_no_problem():
    assert validate_windows_ec2.install_problems(CLEAN_INSTALL, CLEAN_PATH) == []


@pytest.mark.parametrize(
    ("install", "path", "expected"),
    [
        ({"ok": False, "error": "boom"}, CLEAN_PATH, "boom"),
        ({"elevated": True}, CLEAN_PATH, "elevated"),
        ({"exit_code": 1603}, CLEAN_PATH, "1603"),
        ({"installed": False}, CLEAN_PATH, "duckdb-vectors.exe"),
        ({"user_path": r"C:\Other"}, CLEAN_PATH, "PATH"),
        ({}, {"ok": False, "error": "not found"}, "not found"),
        ({}, {"command": r"C:\elsewhere\duckdb-vectors.exe"}, "elsewhere"),
        ({}, {"help_ok": False}, "--help"),
    ],
)
def test_each_install_failure_is_reported(install, path, expected):
    problems = validate_windows_ec2.install_problems(
        {**CLEAN_INSTALL, **install}, {**CLEAN_PATH, **path}
    )
    assert len(problems) == 1
    assert expected in problems[0]


def test_the_task_runs_limited_as_the_user_and_is_removed():
    script = validate_windows_ec2.as_user_script(USER, "install", "Write-Output 1")
    assert "-User 'dvuser'" in script
    assert "-Password 'pw-Aa1!'" in script
    assert "-RunLevel Limited" in script
    assert "SYSTEM" not in script
    assert "Unregister-ScheduledTask" in script
    assert r"C:\validation\out\install.json" in script


def test_the_user_task_writes_its_json_after_an_error_too():
    script = validate_windows_ec2.user_task("throw 'boom'")
    assert script.index("try {") < script.index("throw 'boom'")
    assert "catch {" in script
    assert "ConvertTo-Json" in script.split("catch {")[1]
    assert "Move-Item" in script


def test_staging_grants_the_user_read_and_out_only_write():
    calls = []
    validate_windows_ec2.stage_files(
        lambda script: calls.append(script) or "", REGION, "bucket-1", USER
    )
    [script] = calls
    for prefix in ("msi", "documents", "pi"):
        assert f"-KeyPrefix '{prefix}/'" in script
    assert "-BucketName 'bucket-1'" in script
    assert r'icacls C:\validation /grant "dvuser:(OI)(CI)RX"' in script
    assert r'icacls C:\validation\out /grant "dvuser:(OI)(CI)M"' in script


def _patched_checks(monkeypatch, path=CLEAN_PATH):
    ran = []
    monkeypatch.setattr(validate_windows_ec2, "_wait_for_ssm", lambda *a, **k: None)
    monkeypatch.setattr(
        validate_windows_ec2, "create_standard_user", lambda *a, **k: USER
    )
    monkeypatch.setattr(validate_windows_ec2, "stage_files", lambda *a, **k: None)

    def as_user(ssm, instance, user, name, body, timeout=1800):
        ran.append((user.name, name))
        return {"install": CLEAN_INSTALL, "path": path}[name]

    monkeypatch.setattr(validate_windows_ec2, "run_as_user", as_user)
    return ran


def test_run_checks_installs_then_checks_the_path(files, monkeypatch):
    ran = _patched_checks(monkeypatch)
    resources = Resources(instance="i-1", bucket="bucket-1")
    results = validate_windows_ec2.run_checks(
        _FakeSession(), REGION, resources, _args(files)
    )
    assert ran == [("dvuser", "install"), ("dvuser", "path")]
    assert results["install"]["exit_code"] == 0
    assert results["install"]["command"] == CLEAN_PATH["command"]


def test_run_checks_fails_on_an_install_problem(files, monkeypatch):
    _patched_checks(monkeypatch, path={**CLEAN_PATH, "help_ok": False})
    resources = Resources(instance="i-1", bucket="bucket-1")
    with pytest.raises(RuntimeError, match="--help"):
        validate_windows_ec2.run_checks(_FakeSession(), REGION, resources, _args(files))
