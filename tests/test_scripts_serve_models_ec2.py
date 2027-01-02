"""The temporary GPU server is closed, stops by itself, and leaves nothing (#197).

A fake AWS keeps the resources and refuses a removal in the wrong order, so the
tests reach no account.
"""

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest
from botocore.exceptions import ClientError

from scripts import serve_models_ec2 as server

REGION = "eu-central-1"
RUN_ID = "run-1"
# What must be gone before the resource of the key can be removed.
NEEDS = {
    "security-group": {"instance"},
    "subnet": {"instance"},
    "route-table": {"subnet"},
    "internet-gateway": {"instance"},
    "vpc": {"security-group", "subnet", "route-table", "internet-gateway"},
}
LISTS = {
    "describe_vpcs": ("vpc", "Vpcs", "VpcId"),
    "describe_subnets": ("subnet", "Subnets", "SubnetId"),
    "describe_route_tables": ("route-table", "RouteTables", "RouteTableId"),
    "describe_security_groups": ("security-group", "SecurityGroups", "GroupId"),
    "describe_internet_gateways": (
        "internet-gateway",
        "InternetGateways",
        "InternetGatewayId",
    ),
}


def _error(code, message="refused"):
    return ClientError({"Error": {"Code": code, "Message": message}}, "call")


class _Waiter:
    def wait(self, **kwargs):
        return None


class FakeAws:
    """A session whose resources exist from their creation to their removal."""

    def __init__(self, fail=None):
        self.fail = fail
        self.calls = []
        self.ec2 = {}  # id: (kind, run id)
        self.roles = {}
        self.profiles = {}

    def client(self, service, region_name=None):
        return _Client(self, service)

    def kwargs(self, method):
        return [k for m, k in self.calls if m == method]

    def left(self):
        return [*self.ec2, *self.roles, *self.profiles]


class _Client:
    def __init__(self, aws, service):
        self.aws = aws
        self.service = service

    def get_waiter(self, name):
        return _Waiter()

    def __getattr__(self, method):
        def call(**kwargs):
            self.aws.calls.append((method, kwargs))
            if method == self.aws.fail:
                raise RuntimeError(f"{method} failed")
            return self._answer(method, kwargs)

        return call

    def _create(self, kind, kwargs):
        [spec] = [s for s in kwargs["TagSpecifications"] if s["ResourceType"] == kind]
        run = {t["Key"]: t["Value"] for t in spec["Tags"]}[server.TAG_KEY]
        made = f"{kind}-{len(self.aws.calls)}"
        self.aws.ec2[made] = (kind, run)
        return made

    def _remove(self, made):
        kind, run = self.aws.ec2[made]
        held = {k for k, r in self.aws.ec2.values() if r == run}
        if held & NEEDS.get(kind, set()):
            raise _error("DependencyViolation")
        del self.aws.ec2[made]

    def _answer(self, method, kwargs):
        aws = self.aws
        if method in LISTS:
            kind, plural, key = LISTS[method]
            [tag] = kwargs["Filters"]
            return {
                plural: [
                    {key: i, "Tags": [{"Key": server.TAG_KEY, "Value": run}]}
                    for i, (k, run) in aws.ec2.items()
                    if k == kind and (tag["Name"] == "tag-key" or run in tag["Values"])
                ]
            }
        if method == "describe_instances":
            run = kwargs["Filters"][0]["Values"][0]
            found = [
                {"InstanceId": i}
                for i, value in aws.ec2.items()
                if value == ("instance", run)
            ]
            return {"Reservations": [{"Instances": found}]}
        if method == "run_instances":
            return {"Instances": [{"InstanceId": self._create("instance", kwargs)}]}
        if method == "terminate_instances":
            for made in kwargs["InstanceIds"]:
                self._remove(made)
            return {}
        created = {
            "create_vpc": ("vpc", "Vpc", "VpcId"),
            "create_subnet": ("subnet", "Subnet", "SubnetId"),
            "create_route_table": ("route-table", "RouteTable", "RouteTableId"),
            "create_internet_gateway": (
                "internet-gateway",
                "InternetGateway",
                "InternetGatewayId",
            ),
        }
        if method in created:
            kind, outer, key = created[method]
            return {outer: {key: self._create(kind, kwargs)}}
        if method == "create_security_group":
            return {"GroupId": self._create("security-group", kwargs)}
        if method.startswith("delete_") and self.service == "ec2":
            [made] = kwargs.values()
            self._remove(made)
            return {}
        if method == "create_role":
            aws.roles[kwargs["RoleName"]] = set()
        elif method == "attach_role_policy":
            aws.roles[kwargs["RoleName"]].add(kwargs["PolicyArn"])
        elif method == "detach_role_policy":
            aws.roles[kwargs["RoleName"]].discard(kwargs["PolicyArn"])
        elif method == "create_instance_profile":
            aws.profiles[kwargs["InstanceProfileName"]] = set()
        elif method == "add_role_to_instance_profile":
            aws.profiles[kwargs["InstanceProfileName"]].add(kwargs["RoleName"])
        elif method == "remove_role_from_instance_profile":
            aws.profiles[kwargs["InstanceProfileName"]].discard(kwargs["RoleName"])
        elif method in ("delete_role", "delete_instance_profile"):
            store = aws.roles if method == "delete_role" else aws.profiles
            [name] = kwargs.values()
            if name not in store:
                raise _error("NoSuchEntity")
            if store[name]:
                raise _error("DeleteConflict")
            del store[name]
        elif method == "list_attached_role_policies":
            if kwargs["RoleName"] not in aws.roles:
                raise _error("NoSuchEntity")
            return {
                "AttachedPolicies": [
                    {"PolicyArn": arn} for arn in aws.roles[kwargs["RoleName"]]
                ]
            }
        elif method == "get_instance_profile":
            name = kwargs["InstanceProfileName"]
            if name not in aws.profiles:
                raise _error("NoSuchEntity")
            roles = [{"RoleName": role} for role in aws.profiles[name]]
            return {"InstanceProfile": {"Roles": roles}}
        elif method == "list_roles":
            return {"Roles": [{"RoleName": name} for name in aws.roles]}
        elif method == "get_parameter":
            return {"Parameter": {"Value": "ami-1"}}
        elif method == "describe_images":
            return {"Images": [{"RootDeviceName": "/dev/sda1"}]}
        return {}


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(server, "PAUSE", 0)


def _args(*more):
    return server.parse_args(["--models", "small:1b,big:30b", *more])


def _started(*more):
    aws = FakeAws()
    server.provision(aws, _args(*more), RUN_ID)
    return aws


def test_nothing_can_connect_to_the_server():
    aws = _started()
    assert not aws.kwargs("authorize_security_group_ingress")
    [request] = aws.kwargs("run_instances")
    assert "KeyName" not in request
    assert request["MetadataOptions"]["HttpTokens"] == "required"


def test_the_server_goes_out_for_the_web_only():
    aws = _started()
    [revoked] = aws.kwargs("revoke_security_group_egress")
    assert revoked["IpPermissions"][0]["IpProtocol"] == "-1"
    [allowed] = aws.kwargs("authorize_security_group_egress")
    assert [p["FromPort"] for p in allowed["IpPermissions"]] == [80, 443]


def test_a_shutdown_removes_the_server_and_its_disk():
    [request] = _started().kwargs("run_instances")
    assert request["InstanceInitiatedShutdownBehavior"] == "terminate"
    [disk] = request["BlockDeviceMappings"]
    assert disk["DeviceName"] == "/dev/sda1"
    assert disk["Ebs"]["DeleteOnTermination"] is True
    assert disk["Ebs"]["Encrypted"] is True


def test_the_shutdown_is_planned_before_anything_else():
    script = server.start_script(_args("--hours", "2.5"))
    commands = [
        line for line in script.splitlines() if line and not line.startswith("#")
    ]
    assert commands[0] == "shutdown -h +150"


def test_the_role_only_lets_systems_manager_in():
    aws = _started()
    [policy] = aws.kwargs("attach_role_policy")
    assert policy["PolicyArn"].endswith("/AmazonSSMManagedInstanceCore")
    assert not aws.kwargs("put_role_policy")


def test_ollama_is_checked_and_listens_on_the_server_only():
    script = server.start_script(_args("--cache", "q8_0", "--context", "32000"))
    assert f"/{server.OLLAMA_VERSION}/" in script
    assert re.search(r"[0-9a-f]{64}  .*\| sha256sum --check", script)
    assert "OLLAMA_HOST=127.0.0.1:11434" in script
    assert "OLLAMA_CONTEXT_LENGTH=32000" in script
    assert "OLLAMA_KV_CACHE_TYPE=q8_0" in script


def test_teardown_leaves_nothing():
    aws = _started()
    assert aws.left()
    assert server.teardown(aws, REGION, RUN_ID) == []
    assert aws.left() == []


def test_teardown_keeps_the_other_runs():
    aws = _started()
    server.provision(aws, _args(), "run-2")
    server.teardown(aws, REGION, RUN_ID)
    assert {run for _, run in aws.ec2.values()} == {"run-2"}
    assert list(aws.roles) == list(aws.profiles) == [server.name_of("run-2")]


@pytest.mark.parametrize(
    "step",
    [
        "create_subnet",
        "attach_internet_gateway",
        "create_security_group",
        "create_instance_profile",
        "run_instances",
    ],
)
def test_a_creation_that_fails_leaves_nothing(step, monkeypatch):
    aws = FakeAws(fail=step)
    monkeypatch.setattr(server, "require_programs", lambda: None)
    with pytest.raises(RuntimeError, match=step):
        server.run(aws, _args(), RUN_ID)
    assert aws.left() == []


def test_teardown_names_what_it_could_not_remove():
    aws = _started()
    aws.fail = "delete_subnet"
    left = server.teardown(aws, REGION, RUN_ID)
    assert any(item.startswith("subnet") for item in left)
    # What does not depend on it is removed all the same.
    assert not aws.roles and not aws.profiles


def test_cleanup_all_finds_each_run():
    aws = _started()
    server.provision(aws, _args(), "run-2")
    assert server.runs_of(aws, REGION) == ["run-1", "run-2"]
    assert server.main(["--cleanup", "all"], session=aws) == 0
    assert aws.left() == []


def test_cleanup_says_with_its_status_that_something_is_left():
    aws = _started()
    aws.fail = "delete_vpc"
    assert server.main(["--cleanup", RUN_ID], session=aws) == 1


@pytest.fixture
def ollama():
    """A local server that answers as Ollama does, in place of the tunnel."""
    pulled = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self._send(b'{"version": "0"}')

        def do_POST(self):
            size = int(self.headers["Content-Length"])
            model = json.loads(self.rfile.read(size))["model"]
            pulled.append(model)
            if model == "absent":
                self._send(b'{"status": "pulling"}\n{"error": "no such model"}\n')
            else:
                self._send(b'{"status": "pulling"}\n{"status": "success"}\n')

        def _send(self, body):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            return

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd.server_port, pulled
    httpd.shutdown()
    httpd.server_close()


class _Tunnel:
    def __init__(self, *args):
        self.closed = False

    def keep_open(self):
        return

    def close(self):
        self.closed = True


@pytest.fixture
def connected(monkeypatch, ollama):
    monkeypatch.setattr(server, "require_programs", lambda: None)
    monkeypatch.setattr(server, "wait_online", lambda *args: None)
    monkeypatch.setattr(server, "Tunnel", _Tunnel)
    return ollama


def test_the_command_reaches_the_models_then_all_is_removed(connected, tmp_path):
    port, pulled = connected
    seen = tmp_path / "seen"
    code = (
        "import os, pathlib, sys;"
        f"pathlib.Path({str(seen)!r}).write_text(os.environ['OLLAMA_HOST']);"
        "sys.exit(3)"
    )
    aws = FakeAws()
    args = _args("--port", str(port), "--", sys.executable, "-c", code)
    assert server.run(aws, args, RUN_ID) == 3
    assert seen.read_text() == f"http://127.0.0.1:{port}"
    assert pulled == ["small:1b", "big:30b"]
    assert aws.left() == []


def test_a_model_that_does_not_exist_stops_the_run(connected):
    port, _ = connected
    aws = FakeAws()
    args = server.parse_args(["--models", "absent", "--port", str(port)])
    with pytest.raises(server.ServerError, match="no such model"):
        server.run(aws, args, RUN_ID)
    assert aws.left() == []


def test_a_missing_program_is_told_before_anything_is_created(monkeypatch):
    monkeypatch.setattr(server.shutil, "which", lambda name: None)
    aws = FakeAws()
    with pytest.raises(server.ServerError, match="session-manager-plugin"):
        server.run(aws, _args(), RUN_ID)
    assert aws.calls == []


def test_a_closed_terminal_does_not_interrupt_the_removal(monkeypatch):
    class Closed:
        def write(self, text):
            raise OSError("Input/output error")

        def flush(self):
            raise OSError("Input/output error")

    aws = _started()
    monkeypatch.setattr(server.sys, "stderr", Closed())
    assert server.teardown(aws, REGION, RUN_ID) == []


@pytest.mark.skipif(sys.platform == "win32", reason="process groups of POSIX")
def test_a_tunnel_that_was_cut_opens_again_and_closes(monkeypatch):
    tunnel = server.Tunnel(REGION, "i-1", 11435)
    assert "AWS-StartPortForwardingSession" in tunnel._command
    tunnel._command = [sys.executable, "-c", "import time; time.sleep(60)"]
    tunnel.keep_open()
    first = tunnel._process
    tunnel.keep_open()
    assert tunnel._process is first
    first.kill()
    first.wait()
    tunnel.keep_open()
    assert tunnel._process is not first
    tunnel.close()
    assert tunnel._process.poll() is not None


@pytest.mark.parametrize(
    "line",
    [
        [],
        ["--models", " , "],
        ["--models", "a", "--hours", "0"],
        ["--models", "a", "--hours", "13"],
    ],
)
def test_bad_arguments_are_refused(line, capsys):
    with pytest.raises(SystemExit):
        server.parse_args(line)
    assert "--" in capsys.readouterr().err
