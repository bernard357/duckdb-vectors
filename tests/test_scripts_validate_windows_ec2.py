"""The EC2 check of the Windows MSI provisions an offline instance safely (#118).

A fake boto3 session records every call, so the tests reach no AWS account.
"""

import json
import re
import tomllib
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
    (pi_bundle / "pi-windows-x64.zip").write_bytes(b"zip")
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


FOLDER = r"C:\Users\dvuser\AppData\Local\Programs\duckdb-vectors"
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
    assert "-UserId 'dvuser'" in script
    assert "-LogonType Interactive" in script
    assert "-RunLevel Limited" in script
    assert "pw-Aa1!" not in script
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
    assert r"@('C:\validation', '/grant', 'dvuser:(OI)(CI)RX', '/T'" in script
    assert r"@('C:\validation\out', '/grant', 'dvuser:(OI)(CI)M'" in script


def test_staging_retries_icacls_then_says_what_it_printed():
    calls = []
    validate_windows_ec2.stage_files(
        lambda script: calls.append(script) or "", REGION, "bucket-1", USER
    )
    [script] = calls
    assert "foreach ($try in 1..5)" in script
    grant = script.index("function Grant-Access")
    assert script.index("'Continue'", grant) < script.index("& icacls", grant)
    assert "$LASTEXITCODE -eq 0" in script
    assert "failed: $printed" in script
    assert "| Out-Null',\n" not in script and "icacls C:" not in script


SCANNED = r"C:\validation\documents\synthetic-scanned.pdf"
OTHER = r"C:\validation\documents\20121128-(kim)-Top11ThingsToKnowAboutDevOps.pdf"
CLEAN_OFFLINE = {
    "ok": True,
    "config_exit": 0,
    "offline": True,
    "offline_origin": "default",
    "models_folder": FOLDER + r"\app\duckdb_vectors_app\models",
    "folder": FOLDER,
    "huggingface": "Unable to connect to the remote server",
}
CLEAN_SEARCH = {
    "ok": True,
    "models": {
        name: {"index_exit": 0, "index_seconds": 12.5, "search_exit": 0, "top": SCANNED}
        for name in ("potion", "gemma")
    },
}
CLEAN_MCP = {
    "ok": True,
    "tools": ["describe_database", "index", "search"],
    "indexing": "idle",
    "sources": [SCANNED, OTHER],
}
CLEAN_UNINSTALL = {
    "ok": True,
    "exit_code": 0,
    "folder": FOLDER,
    "folder_exists": False,
    "user_path": r"C:\Other",
}
CLEAN_PI = {
    "ok": True,
    "version": "1.10.0",
    "prompt": {"exit": 0, "answer": "ready", "tools": []},
}
CLEAN_AGENT = {
    "ok": True,
    "servers": "documents: connected, 5 tools (direct, global)",
    "attempts": 1,
    "prompt": {
        "exit": 0,
        "answer": "**charliedeltaecho**, from synthetic-scanned.pdf",
        "tools": ["mcp__documents__search"],
    },
}
CLEAN = {
    "install": CLEAN_INSTALL,
    "path": CLEAN_PATH,
    "offline": CLEAN_OFFLINE,
    "search": CLEAN_SEARCH,
    "mcp": CLEAN_MCP,
    "pi": CLEAN_PI,
    "agent": CLEAN_AGENT,
    "uninstall": CLEAN_UNINSTALL,
}
ORDER = [
    "install",
    "path",
    "offline",
    "search",
    "mcp",
    "pi",
    "agent",
    "uninstall",
]


def _patched_checks(monkeypatch, **replies):
    ran = []
    monkeypatch.setattr(validate_windows_ec2, "_wait_for_ssm", lambda *a, **k: None)
    monkeypatch.setattr(
        validate_windows_ec2, "create_standard_user", lambda *a, **k: USER
    )
    monkeypatch.setattr(validate_windows_ec2, "stage_files", lambda *a, **k: None)
    monkeypatch.setattr(validate_windows_ec2, "log_on_user", lambda *a, **k: None)

    def as_user(ssm, instance, user, name, body, timeout=1800):
        ran.append(name)
        reply = {**CLEAN, **replies}[name]
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(validate_windows_ec2, "run_as_user", as_user)
    return ran


def _run_checks(files):
    resources = Resources(instance="i-1", bucket="bucket-1")
    return validate_windows_ec2.run_checks(
        _FakeSession(), REGION, resources, _args(files)
    )


def test_run_checks_runs_every_check_in_order(files, monkeypatch):
    ran = _patched_checks(monkeypatch)
    results = _run_checks(files)
    assert ran == ORDER
    assert results["install"]["exit_code"] == 0
    assert results["install"]["command"] == CLEAN_PATH["command"]
    assert results["search"]["gemma"]["top"] == SCANNED
    assert results["offline"]["huggingface"] == CLEAN_OFFLINE["huggingface"]
    assert results["mcp"]["indexing"] == "idle"
    assert results["uninstall"]["exit_code"] == 0


def test_run_checks_fails_on_an_install_problem(files, monkeypatch):
    ran = _patched_checks(monkeypatch, path={**CLEAN_PATH, "help_ok": False})
    with pytest.raises(RuntimeError, match="--help"):
        _run_checks(files)
    assert ran == ["install", "path"]


def test_uninstall_runs_after_a_failed_search(files, monkeypatch):
    wrong = {**CLEAN_SEARCH["models"]["potion"], "top": OTHER}
    ran = _patched_checks(monkeypatch, search={"ok": True, "models": {"potion": wrong}})
    with pytest.raises(RuntimeError) as failure:
        _run_checks(files)
    assert ran == ORDER
    assert "potion" in str(failure.value)
    assert "gemma" in str(failure.value)


def test_uninstall_runs_after_a_check_that_times_out(files, monkeypatch):
    ran = _patched_checks(monkeypatch, mcp=RuntimeError("task mcp did not end"))
    with pytest.raises(RuntimeError, match="task mcp did not end"):
        _run_checks(files)
    assert ran == [name for name in ORDER if name not in ("pi", "agent")]


def test_a_failed_uninstall_is_reported_with_the_other_problems(files, monkeypatch):
    _patched_checks(
        monkeypatch,
        offline={**CLEAN_OFFLINE, "huggingface": "reachable"},
        uninstall={**CLEAN_UNINSTALL, "folder_exists": True},
    )
    with pytest.raises(RuntimeError) as failure:
        _run_checks(files)
    assert "huggingface.co" in str(failure.value)
    assert "still exists" in str(failure.value)


def test_clean_results_have_no_problem():
    v = validate_windows_ec2
    assert v.offline_problems(CLEAN_OFFLINE) == []
    assert v.search_problems(CLEAN_SEARCH) == []
    assert v.mcp_problems(CLEAN_MCP) == []
    assert v.uninstall_problems(CLEAN_UNINSTALL) == []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"ok": False, "error": "boom"}, "boom"),
        ({"config_exit": 2}, "config"),
        ({"offline": False}, "offline"),
        ({"offline_origin": "environment"}, "environment"),
        ({"models_folder": r"C:\models"}, r"C:\models"),
        ({"huggingface": "reachable"}, "huggingface.co"),
    ],
)
def test_each_offline_failure_is_reported(change, expected):
    problems = validate_windows_ec2.offline_problems({**CLEAN_OFFLINE, **change})
    assert len(problems) == 1
    assert expected in problems[0]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"index_exit": 1}, "index"),
        ({"search_exit": 1}, "search"),
        ({"top": OTHER}, "Top11"),
        ({"top": ""}, "no hit"),
    ],
)
def test_each_search_failure_is_reported_per_model(change, expected):
    models = {**CLEAN_SEARCH["models"]}
    models["gemma"] = {**models["gemma"], **change}
    problems = validate_windows_ec2.search_problems({"ok": True, "models": models})
    assert len(problems) == 1
    assert problems[0].startswith("gemma")
    assert expected in problems[0]


@pytest.mark.parametrize(
    ("top", "problems"),
    [
        ([SCANNED, OTHER], []),
        ([OTHER, SCANNED], ["Top11"]),
        ([], ["no hit"]),
    ],
)
def test_a_list_of_sources_is_judged_by_its_first(top, problems):
    # Windows PowerShell once turned the top hit into the list of all hits.
    models = {**CLEAN_SEARCH["models"]}
    models["potion"] = {**models["potion"], "top": top}
    found = validate_windows_ec2.search_problems({"ok": True, "models": models})
    assert len(found) == len(problems)
    for problem, expected in zip(found, problems, strict=True):
        assert expected in problem


def test_the_search_task_unrolls_the_hits():
    assert "ConvertFrom-Json | ForEach-Object { $_ }" in validate_windows_ec2.SEARCH


def test_the_scanned_pdf_may_rank_second():
    # potion ranks a summary of Crossing the Chasm first over the four PDFs of
    # fixtures/pdf, on macOS as on Windows; the scanned PDF comes second.
    models = {**CLEAN_SEARCH["models"]}
    models["potion"] = {**models["potion"], "top": OTHER, "sources": [OTHER, SCANNED]}
    assert validate_windows_ec2.search_problems({"ok": True, "models": models}) == []


def test_a_scanned_pdf_out_of_the_top_3_is_reported():
    models = {**CLEAN_SEARCH["models"]}
    models["gemma"] = {**models["gemma"], "top": OTHER, "sources": [OTHER] * 3}
    [problem] = validate_windows_ec2.search_problems({"ok": True, "models": models})
    assert problem.startswith("gemma: synthetic-scanned.pdf is not in the top 3")


def test_a_crash_of_index_shows_what_it_printed():
    # The Briefcase launcher exits with -6 on an uncaught exception, and
    # prints its traceback on stdout.
    models = {**CLEAN_SEARCH["models"]}
    trace = "Traceback (most recent call last):\nPermissionError: [WinError 5]"
    models["potion"] = {**models["potion"], "index_exit": -6, "output_tail": trace}
    [problem] = validate_windows_ec2.search_problems({"ok": True, "models": models})
    assert "index exited with -6" in problem
    assert problem.endswith("PermissionError: [WinError 5]")


def test_the_search_task_keeps_the_output_of_each_command():
    script = validate_windows_ec2.SEARCH
    assert "| Out-Null" not in script
    assert "*> $log" in script
    assert "output_tail" in script
    relaxed = script.index("$ErrorActionPreference = 'Continue'")
    assert relaxed < script.index("*> $log") < script.index("= 'Stop'", relaxed)


def test_mcp_sources_nested_in_a_list_still_count():
    result = {**CLEAN_MCP, "sources": [[OTHER, SCANNED]]}
    assert validate_windows_ec2.mcp_problems(result) == []


def test_an_mcp_failure_shows_what_the_server_printed():
    result = {"ok": False, "error": "no answer to tools/call", "stderr_tail": "oops"}
    [problem] = validate_windows_ec2.mcp_problems(result)
    assert problem.endswith("it printed:\noops")


def test_a_search_task_error_is_reported():
    problems = validate_windows_ec2.search_problems({"ok": False, "error": "boom"})
    assert problems == ["search failed: boom"]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"ok": False, "error": "the server closed its output"}, "closed"),
        ({"tools": ["describe_database"]}, "search tool"),
        ({"indexing": "failed"}, "failed"),
        ({"sources": [OTHER]}, "synthetic-scanned.pdf"),
    ],
)
def test_each_mcp_failure_is_reported(change, expected):
    problems = validate_windows_ec2.mcp_problems({**CLEAN_MCP, **change})
    assert len(problems) == 1
    assert expected in problems[0]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"ok": False, "error": "boom"}, "boom"),
        ({"exit_code": 1605}, "1605"),
        ({"folder_exists": True}, "still exists"),
        ({"user_path": rf"C:\Other;{FOLDER}"}, "PATH"),
    ],
)
def test_each_uninstall_failure_is_reported(change, expected):
    problems = validate_windows_ec2.uninstall_problems({**CLEAN_UNINSTALL, **change})
    assert len(problems) == 1
    assert expected in problems[0]


def test_the_search_task_indexes_and_searches_with_both_models():
    script = validate_windows_ec2.SEARCH
    assert "local:minishlab/potion-multilingual-128M" in script
    assert "huggingface:onnx-community/embeddinggemma-2-ONNX" in script
    assert "'ESRS alpha bravo'" in script
    assert r"C:\validation\documents" in script
    assert "__" not in script


def test_the_mcp_client_speaks_json_rpc_over_stdio():
    script = validate_windows_ec2.MCP_CLIENT
    for text in (
        "'initialize'",
        "notifications/initialized",
        "'tools/list'",
        "name = 'describe_database'",
        "$hits | ForEach-Object { $_.locator }",
        "name = 'search'",
        "RedirectStandardInput",
        "mcp --index",
    ):
        assert text in script, text
    assert "__" not in script


def test_the_offline_task_tries_huggingface_with_a_timeout():
    script = validate_windows_ec2.OFFLINE
    assert "https://huggingface.co" in script
    assert "-TimeoutSec" in script
    assert " config" in script


def test_the_uninstall_task_removes_the_msi_quietly():
    script = validate_windows_ec2.UNINSTALL
    assert "/x " in script
    assert "/qn" in script
    assert "__" not in script


@pytest.mark.parametrize(
    ("option", "value", "expected"),
    [
        ("--msi", "", "not a file"),
        ("--msi", "missing.msi", "not a file"),
        ("--pi-bundle", "missing", "not a folder"),
        ("--documents", ".", "no PDF"),
    ],
)
def test_bad_files_are_refused_before_anything_is_created(
    files, option, value, expected, capsys
):
    msi, documents, pi_bundle = files
    values = {"--msi": str(msi), "--pi-bundle": str(pi_bundle)}
    values["--documents"] = str(documents)
    values[option] = value
    argv = ["--region", REGION, "--bedrock-model", "model-1"]
    for name, given in values.items():
        argv += [name, given]
    with pytest.raises(SystemExit):
        parse_args(argv)
    assert expected in capsys.readouterr().err


def test_a_task_that_never_starts_fails_fast_and_is_removed():
    script = validate_windows_ec2.as_user_script(USER, "install", "Write-Output 1")
    tail = script.split("'@")[-1]
    assert "LastTaskResult" in tail
    assert "267011" in tail
    assert tail.index("try {") < tail.index("Start-ScheduledTask")
    assert tail.index("} finally {") < tail.index("Unregister-ScheduledTask")


def test_a_failed_msiexec_reports_the_end_of_its_log():
    install = {**CLEAN_INSTALL, "exit_code": 1601, "log_tail": "MSI (s) error 1601"}
    [problem, *_] = validate_windows_ec2.install_problems(install, CLEAN_PATH)
    assert "1601" in problem
    assert "MSI (s) error 1601" in problem
    assert "install.log" in validate_windows_ec2.INSTALL


def test_autologon_puts_the_standard_user_at_the_console():
    script = validate_windows_ec2.autologon_script(USER)
    assert "AutoAdminLogon -Value '1'" in script
    assert "DefaultUserName -Value 'dvuser'" in script
    assert "DefaultPassword -Value 'pw-Aa1!'" in script


class _Clock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def _console(monkeypatch, states):
    """Answer each console probe with the next state, then keep the last."""
    clock = _Clock()
    replies = list(states)
    monkeypatch.setattr(validate_windows_ec2.time, "monotonic", clock.monotonic)
    monkeypatch.setattr(validate_windows_ec2.time, "sleep", clock.sleep)

    def run(ssm, instance, script, timeout=1800):
        state = replies.pop(0) if len(replies) > 1 else replies[0]
        return json.dumps(state)

    monkeypatch.setattr(validate_windows_ec2, "run_powershell", run)
    session = _FakeSession()
    return session, session.client("ssm")


def test_log_on_user_restarts_then_waits_for_the_console(monkeypatch, capsys):
    session, ssm = _console(
        monkeypatch,
        [
            {"boot": "b1", "user": None},
            {"boot": "b1", "user": None},
            {"boot": "b2", "user": r"EC2AMAZ-1\dvuser"},
        ],
    )
    validate_windows_ec2.log_on_user(ssm, "i-1", USER)
    [restart] = session.kwargs("ssm", "send_command")
    command = restart["Parameters"]["commands"][0]
    assert command.endswith("exit 3010")
    assert "DisableMSI -Value 0" in command
    assert command.index("DisableMSI") < command.index("AutoAdminLogon")
    assert "dvuser" in capsys.readouterr().err


def test_log_on_user_asks_again_when_no_restart_is_seen(monkeypatch, capsys):
    session, ssm = _console(
        monkeypatch,
        [{"boot": "b1", "user": None}] * 60 + [{"boot": "b2", "user": r"H\dvuser"}],
    )
    validate_windows_ec2.log_on_user(ssm, "i-1", USER, retry_after=300)
    assert len(session.kwargs("ssm", "send_command")) == 2
    assert "no restart seen" in capsys.readouterr().err


def test_log_on_user_does_not_restart_again_while_probes_time_out(monkeypatch):
    session, ssm = _console(
        monkeypatch,
        [{"boot": "b1", "user": None}]
        + [{"error": "command did not end in 120 s"}] * 60
        + [{"boot": "b2", "user": r"H\dvuser"}],
    )
    validate_windows_ec2.log_on_user(ssm, "i-1", USER, retry_after=300)
    assert len(session.kwargs("ssm", "send_command")) == 1


def test_log_on_user_does_not_restart_again_after_a_restart(monkeypatch):
    session, ssm = _console(
        monkeypatch,
        [{"boot": "b1", "user": None}]
        + [{"boot": "b2", "user": None}] * 60
        + [{"boot": "b2", "user": r"H\dvuser"}],
    )
    validate_windows_ec2.log_on_user(ssm, "i-1", USER, retry_after=300)
    assert len(session.kwargs("ssm", "send_command")) == 1


def test_log_on_user_reports_what_it_saw_last(monkeypatch):
    stuck = {"boot": "b2", "user": None, "failures": ["Unknown user name"]}
    session, ssm = _console(monkeypatch, [{"boot": "b1", "user": None}, stuck])
    with pytest.raises(RuntimeError, match="Unknown user name"):
        validate_windows_ec2.log_on_user(ssm, "i-1", USER, timeout=900)
    assert len(session.kwargs("ssm", "send_command")) == 1


def test_a_failed_msiexec_keeps_the_step_that_failed():
    for script in (validate_windows_ec2.INSTALL, validate_windows_ec2.UNINSTALL):
        assert "Return value 3" in script
        assert r"(Error|Info) \d{4}\." in script


class _Unreachable:
    """An SSM client that never sees the instance, and an EC2 client."""

    def describe_instance_information(self, **kwargs):
        return {"InstanceInformationList": []}

    def describe_instance_status(self, **kwargs):
        return {
            "InstanceStatuses": [
                {
                    "InstanceState": {"Name": "running"},
                    "SystemStatus": {"Status": "ok"},
                    "InstanceStatus": {"Status": "impaired"},
                }
            ]
        }

    def get_console_output(self, **kwargs):
        return {"Output": "2026/12/11 Windows is Ready to use\n\nSSM agent stopped\n"}


def test_an_instance_that_never_reaches_ssm_shows_its_health(monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(validate_windows_ec2.time, "monotonic", clock.monotonic)
    monkeypatch.setattr(validate_windows_ec2.time, "sleep", clock.sleep)
    client = _Unreachable()
    with pytest.raises(RuntimeError) as raised:
        validate_windows_ec2._wait_for_ssm(client, "i-1", timeout=60, ec2=client)
    message = str(raised.value)
    assert "did not reach Systems Manager in 60 s" in message
    assert "instance impaired" in message
    assert message.endswith("SSM agent stopped")


def test_every_check_looks_in_the_folder_that_briefcase_installs_to():
    # Briefcase puts a folder named after the author above the app by default.
    root = Path(__file__).parents[1]
    config = tomllib.loads(
        (root / "src/windows_installer/pyproject.toml").read_text(encoding="utf-8")
    )
    app = config["tool"]["briefcase"]["app"]["duckdb-vectors-app"]
    assert app["windows"]["use_full_install_path"] is False
    folder = "Programs\\" + app["formal_name"]
    assert folder == validate_windows_ec2.INSTALL_FOLDER
    workflow = root / ".github/workflows/release-windows.yml"
    assert f"'{folder}'" in workflow.read_text(encoding="utf-8")


def test_a_clean_pi_and_agent_have_no_problem():
    assert validate_windows_ec2.pi_problems(CLEAN_PI) == []
    assert validate_windows_ec2.agent_problems(CLEAN_AGENT) == []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"ok": False, "error": "no zip"}, "no zip"),
        ({"version": ""}, "version"),
        ({"prompt": {"exit": 1, "answer": "", "stderr_tail": "denied"}}, "denied"),
        ({"prompt": {"exit": 0, "answer": "", "error": "throttled"}}, "throttled"),
    ],
)
def test_each_pi_failure_is_reported(change, expected):
    [problem] = validate_windows_ec2.pi_problems({**CLEAN_PI, **change})
    assert problem.startswith("Pi")
    assert expected in problem


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"exit": 1, "stderr_tail": "boom"}, "boom"),
        # Pi exits with 0 when the model answers without the tool.
        ({"tools": []}, "did not call"),
        ({"answer": "I found nothing"}, "I found nothing"),
        ({"answer": "charlie delta echo"}, "synthetic-scanned.pdf"),
    ],
)
def test_each_agent_failure_is_reported(change, expected):
    prompt = {**CLEAN_AGENT["prompt"], **change}
    [problem] = validate_windows_ec2.agent_problems({**CLEAN_AGENT, "prompt": prompt})
    assert problem.startswith("agent")
    assert expected in problem


def test_the_agent_question_does_not_give_the_answer_away():
    question = validate_windows_ec2.QUESTION.lower()
    for word in validate_windows_ec2.ANSWER:
        assert word not in question


def test_the_agent_is_skipped_when_pi_does_not_work(files, monkeypatch):
    broken = {"ok": False, "error": "no zip"}
    ran = _patched_checks(monkeypatch, pi=broken)
    with pytest.raises(RuntimeError, match="no zip"):
        _run_checks(files)
    assert ran == [name for name in ORDER if name != "agent"]


def test_pi_scripts_reach_bedrock_with_the_role_of_the_instance():
    for script in (
        validate_windows_ec2.pi_script(REGION, "model-1"),
        validate_windows_ec2.agent_script(REGION, "model-1"),
    ):
        assert "'http://169.254.169.254/latest'" in script
        assert '"$service/api/token"' in script
        assert f"$env:AWS_REGION = '{REGION}'" in script
        assert "amazon-bedrock/model-1" in script
        assert "__" not in script.replace("mcp__documents__search", "")


def test_pi_only_needs_no_msi_and_checks_pi_alone(files, monkeypatch):
    _, documents, pi_bundle = files
    args = parse_args(
        [
            "--pi-only",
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
    assert args.msi is None
    ran = _patched_checks(monkeypatch)
    resources = Resources(instance="i-1", bucket="bucket-1")
    results = validate_windows_ec2.run_checks(_FakeSession(), REGION, resources, args)
    assert ran == ["pi"]
    assert results["pi"]["version"] == "1.10.0"


def test_pi_only_uploads_no_msi(files):
    _, documents, pi_bundle = files
    session = _FakeSession()
    provision(session, REGION, RUN_ID, None, documents, pi_bundle)
    keys = [call["Key"] for call in session.kwargs("s3", "upload_file")]
    assert "pi/pi-windows-x64.zip" in keys
    assert not [key for key in keys if key.startswith("msi/")]


def test_a_pi_folder_without_the_windows_zip_is_refused(files, capsys):
    (files[2] / "pi-windows-x64.zip").unlink()
    with pytest.raises(SystemExit):
        _args(files)
    assert "pi-windows-x64.zip" in capsys.readouterr().err


def test_the_restart_happens_once_per_ask():
    # After exit code 3010, the SSM agent restarts the instance and runs the
    # same script again: without a marker, it restarts for ever.
    session = _FakeSession()
    ssm = session.client("ssm")
    for _ in range(2):
        validate_windows_ec2._restart(ssm, "i-1", USER)
    markers = []
    for call in session.kwargs("ssm", "send_command"):
        command = call["Parameters"]["commands"][0]
        marker = re.search(r"\$marker = '([^']+)'", command).group(1)
        markers.append(marker)
        done = command.index("if (Test-Path $marker) { exit 0 }")
        written = command.index("New-Item -ItemType File -Path $marker")
        assert done < command.index("DisableMSI") < written
        assert written < command.index("exit 3010")
    assert len(set(markers)) == 2


# An endpoint agent injects an old msvcp140.dll into duckdb-vectors.exe: the
# check does the same through AppInit_DLLs, then runs the other checks (#148).
OLD_RUNTIME = r"C:\validation\old\msvcp140.dll"
CLEAN_INJECT = {
    "ok": True,
    "warning": (
        r"warning: msvcp140.dll is loaded from C:\validation\old, not from the "
        "program folder; a module built for a newer runtime may crash."
    ),
    "secure_boot": "False",
}


@pytest.fixture
def old_runtime(tmp_path):
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "msvcp140.dll").write_bytes(b"MZ old")
    return folder


def _injected_args(files, old_runtime):
    args = _args(files)
    args.old_runtime = old_runtime
    return args


def test_the_old_runtime_is_injected_after_install_and_removed_last(
    files, old_runtime, monkeypatch
):
    ran = _patched_checks(monkeypatch, inject=CLEAN_INJECT)
    system: list[str] = []

    def as_system(ssm, instance, script, timeout=1800):
        ran.append("system")
        system.append(script)
        return "secure boot: False\n"

    monkeypatch.setattr(validate_windows_ec2, "run_powershell", as_system)
    resources = Resources(instance="i-1", bucket="bucket-1")
    results = validate_windows_ec2.run_checks(
        _FakeSession(), REGION, resources, _injected_args(files, old_runtime)
    )
    assert ran == ["install", "path", "system", "inject", *ORDER[2:-1], "system"] + [
        "uninstall"
    ]
    inject, remove = system
    assert f"AppInit_DLLs -Value '{OLD_RUNTIME}'" in inject
    assert "LoadAppInit_DLLs -Value 1" in inject
    assert "RequireSignedAppInit_DLLs -Value 0" in inject
    assert "LoadAppInit_DLLs -Value 0" in remove
    assert results["inject"]["warning"] == CLEAN_INJECT["warning"]
    assert results["inject"]["secure_boot"] == "secure boot: False"


def test_the_injection_is_removed_after_a_failed_check(files, old_runtime, monkeypatch):
    ran = _patched_checks(
        monkeypatch, inject=CLEAN_INJECT, search=RuntimeError("task search did not end")
    )
    monkeypatch.setattr(
        validate_windows_ec2,
        "run_powershell",
        lambda ssm, instance, script, timeout=1800: ran.append("system") or "",
    )
    resources = Resources(instance="i-1", bucket="bucket-1")
    with pytest.raises(RuntimeError, match="search did not end"):
        validate_windows_ec2.run_checks(
            _FakeSession(), REGION, resources, _injected_args(files, old_runtime)
        )
    assert ran[-2:] == ["system", "uninstall"]


def test_a_clean_injection_has_no_problem():
    assert validate_windows_ec2.inject_problems(CLEAN_INJECT) == []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"ok": False, "error": "boom"}, "injection failed: boom"),
        ({"warning": ""}, "was not injected"),
        ({"warning": r"warning: msvcp140.dll is loaded from C:\Other"}, "C:\\Other"),
    ],
)
def test_each_injection_failure_is_reported(change, expected):
    problems = validate_windows_ec2.inject_problems({**CLEAN_INJECT, **change})
    assert len(problems) == 1
    assert expected in problems[0]


def test_the_old_runtime_is_uploaded_and_staged(files, old_runtime):
    msi, documents, pi_bundle = files
    session = _FakeSession()
    provision(session, REGION, RUN_ID, msi, documents, pi_bundle, old_runtime)
    keys = [call["Key"] for call in session.kwargs("s3", "upload_file")]
    assert "old/msvcp140.dll" in keys
    calls: list[str] = []
    validate_windows_ec2.stage_files(
        lambda script: calls.append(script) or "",
        REGION,
        "bucket-1",
        USER,
        prefixes=("msi", "documents", "pi", "old"),
    )
    assert "-KeyPrefix 'old/'" in calls[0]


def test_an_old_runtime_folder_without_the_dll_is_refused(files, tmp_path, capsys):
    msi, documents, pi_bundle = files
    with pytest.raises(SystemExit):
        parse_args(
            [
                "--msi",
                str(msi),
                "--region",
                REGION,
                "--bedrock-model",
                "model-1",
                "--pi-bundle",
                str(pi_bundle),
                "--old-runtime",
                str(tmp_path),
            ]
        )
    assert "msvcp140.dll" in capsys.readouterr().err


def test_the_probe_reads_the_warning_of_the_installed_command():
    probe = validate_windows_ec2.INJECT_PROBE
    assert "config" in probe
    assert "2>&1" in probe
    assert "Confirm-SecureBootUEFI" in validate_windows_ec2.INJECT
