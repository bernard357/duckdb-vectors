"""Serve language models on a temporary EC2 server with a GPU, for one command.

For the tests of local language models (#197)::

    AWS_PROFILE=sandbox uv run python -m scripts.serve_models_ec2 \\
        --models mimo-v2.6:9b,flint-1.1 --hours 3 -- python run_questions.py

It creates a network, a role and one server, all tagged ``duckdb-vectors:models``
with the run ID, downloads the models there with Ollama, and opens a tunnel. The
command finds Ollama at the address in ``OLLAMA_HOST``. When it ends, or fails,
everything is removed, and its status is returned. With no command, the server
stays until Ctrl-C.

Nothing can connect to the server: the tunnel goes through Systems Manager, which
needs the ``session-manager-plugin`` of AWS on this machine. The agent and the
documents stay here. Only what the agent sends to the model goes to the server.

After ``--hours``, the server stops and deletes itself with its disk, even if this
machine is off. What is left then costs nothing: ``--cleanup RUN_ID`` removes it,
and ``--cleanup all`` removes every run of the region.
"""

import argparse
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from functools import partial
from typing import Any

from botocore.exceptions import ClientError

from scripts.validate_windows_ec2 import SSM_POLICY, _trust_policy, new_run_id

TAG_KEY = "duckdb-vectors:models"
PREFIX = "duckdb-vectors-models-"
REGION = "eu-central-1"
INSTANCE_TYPE = "g6e.xlarge"
# An Ubuntu with the driver of the GPU and the agent of Systems Manager.
AMI_PARAMETER = (
    "/aws/service/deeplearning/ami/x86_64/"
    "base-oss-nvidia-driver-gpu-ubuntu-24.04/latest/ami-id"
)
OLLAMA_VERSION = "v0.40.26"
OLLAMA_SHA256 = "af4d3fd9162092b20626fcf1c28903d45fffe4b32a58a10343121467122a802d"
OLLAMA_PORT = 11434
# The image takes 75 GB, and the five models of #197 about 107 GB.
DISK_GB = 250
MAX_HOURS = 12
CIDR = "10.43.0.0/24"
# Seconds between two looks at AWS, and how long to wait for the server.
PAUSE = 10.0
START_TIMEOUT = 1200
PASSES = 30
LIVE = ["pending", "running", "stopping", "stopped", "shutting-down"]


class ServerError(Exception):
    """The server cannot be used: the reason is the message."""


def _say(message: str) -> None:
    # A closed terminal must not interrupt the removal of the server.
    with contextlib.suppress(OSError):
        print(message, file=sys.stderr, flush=True)


def name_of(run_id: str) -> str:
    """The name of the role and of the instance profile of a run."""
    return PREFIX + run_id


def _tagged(kind: str, run_id: str) -> dict[str, Any]:
    tags = [
        {"Key": TAG_KEY, "Value": run_id},
        {"Key": "Name", "Value": name_of(run_id)},
    ]
    return {"ResourceType": kind, "Tags": tags}


def start_script(args: argparse.Namespace) -> str:
    """What the server runs at its first start. It plans its own end first."""
    url = (
        "https://github.com/ollama/ollama/releases/download/"
        f"{OLLAMA_VERSION}/ollama-linux-amd64.tar.zst"
    )
    settings = {
        "HOME": "/root",
        "OLLAMA_HOST": f"127.0.0.1:{OLLAMA_PORT}",
        "OLLAMA_CONTEXT_LENGTH": args.context,
        "OLLAMA_KV_CACHE_TYPE": args.cache,
        # A cache other than f16 needs it.
        "OLLAMA_FLASH_ATTENTION": 1,
        # One model and one request at a time, so that the measures are comparable.
        "OLLAMA_MAX_LOADED_MODELS": 1,
        "OLLAMA_NUM_PARALLEL": 1,
    }
    given = " ".join(f"--setenv={key}={value}" for key, value in settings.items())
    return f"""#!/bin/bash
shutdown -h +{round(args.hours * 60)}
set -euo pipefail
command -v zstd || (apt-get update && apt-get install -y zstd)
curl -fsSL --retry 5 -o /tmp/ollama.tar.zst {url}
echo "{OLLAMA_SHA256}  /tmp/ollama.tar.zst" | sha256sum --check
tar --zstd -C /usr -xf /tmp/ollama.tar.zst
systemd-run --unit=ollama --property=Restart=always {given} /usr/bin/ollama serve
"""


def _network(ec2: Any, zone: str | None, run_id: str) -> tuple[str, str]:
    """A subnet that reaches the web, and a group that lets nothing in."""
    vpc = ec2.create_vpc(CidrBlock=CIDR, TagSpecifications=[_tagged("vpc", run_id)])[
        "Vpc"
    ]["VpcId"]
    subnet = ec2.create_subnet(
        VpcId=vpc,
        CidrBlock=CIDR,
        TagSpecifications=[_tagged("subnet", run_id)],
        **({"AvailabilityZone": zone} if zone else {}),
    )["Subnet"]["SubnetId"]
    gateway = ec2.create_internet_gateway(
        TagSpecifications=[_tagged("internet-gateway", run_id)]
    )["InternetGateway"]["InternetGatewayId"]
    ec2.attach_internet_gateway(InternetGatewayId=gateway, VpcId=vpc)
    table = ec2.create_route_table(
        VpcId=vpc, TagSpecifications=[_tagged("route-table", run_id)]
    )["RouteTable"]["RouteTableId"]
    ec2.create_route(
        RouteTableId=table, DestinationCidrBlock="0.0.0.0/0", GatewayId=gateway
    )
    ec2.associate_route_table(RouteTableId=table, SubnetId=subnet)

    group = ec2.create_security_group(
        GroupName=name_of(run_id),
        Description="duckdb-vectors models: nothing in, the web out",
        VpcId=vpc,
        TagSpecifications=[_tagged("security-group", run_id)],
    )["GroupId"]
    anywhere = [{"CidrIp": "0.0.0.0/0"}]
    ec2.revoke_security_group_egress(
        GroupId=group, IpPermissions=[{"IpProtocol": "-1", "IpRanges": anywhere}]
    )
    # 80 is for the packages of Ubuntu, which are signed.
    ec2.authorize_security_group_egress(
        GroupId=group,
        IpPermissions=[
            {"IpProtocol": "tcp", "FromPort": p, "ToPort": p, "IpRanges": anywhere}
            for p in (80, 443)
        ],
    )
    return subnet, group


def _role(iam: Any, run_id: str) -> None:
    name = name_of(run_id)
    tags = _tagged("role", run_id)["Tags"]
    iam.create_role(
        RoleName=name,
        AssumeRolePolicyDocument=json.dumps(_trust_policy()),
        Description="duckdb-vectors temporary server of language models",
        Tags=tags,
    )
    iam.attach_role_policy(RoleName=name, PolicyArn=SSM_POLICY)
    iam.create_instance_profile(InstanceProfileName=name, Tags=tags)
    iam.add_role_to_instance_profile(InstanceProfileName=name, RoleName=name)
    iam.get_waiter("instance_profile_exists").wait(InstanceProfileName=name)


def provision(session: Any, args: argparse.Namespace, run_id: str) -> str:
    """Create everything for one run, and return the ID of the server."""
    ec2 = session.client("ec2", region_name=args.region)
    iam = session.client("iam", region_name=args.region)
    ssm = session.client("ssm", region_name=args.region)
    _say("creating the network and the role")
    subnet, group = _network(ec2, args.zone, run_id)
    _role(iam, run_id)
    image = ssm.get_parameter(Name=AMI_PARAMETER)["Parameter"]["Value"]
    root = ec2.describe_images(ImageIds=[image])["Images"][0]["RootDeviceName"]
    disk = {
        "VolumeSize": DISK_GB,
        "VolumeType": "gp3",
        "Throughput": 500,
        "Encrypted": True,
        "DeleteOnTermination": True,
    }
    request = {
        "ImageId": image,
        "InstanceType": args.instance_type,
        "MinCount": 1,
        "MaxCount": 1,
        "IamInstanceProfile": {"Name": name_of(run_id)},
        "NetworkInterfaces": [
            {
                "DeviceIndex": 0,
                "SubnetId": subnet,
                "Groups": [group],
                # To go out without a paid gateway. The group lets nothing in.
                "AssociatePublicIpAddress": True,
            }
        ],
        "BlockDeviceMappings": [{"DeviceName": root, "Ebs": disk}],
        "MetadataOptions": {"HttpTokens": "required"},
        "InstanceInitiatedShutdownBehavior": "terminate",
        "UserData": start_script(args),
        "TagSpecifications": [
            _tagged("instance", run_id),
            _tagged("volume", run_id),
        ],
    }
    # A new instance profile takes a few seconds to reach EC2.
    for attempt in range(10):
        try:
            reply = ec2.run_instances(**request)
            break
        except ClientError as error:
            if "instance profile" not in str(error).lower() or attempt == 9:
                raise
            time.sleep(PAUSE)
    return str(reply["Instances"][0]["InstanceId"])


def _removals(
    ec2: Any, iam: Any, run_id: str
) -> list[tuple[str, Callable[[], object]]]:
    """What is left of a run, found by its tag, with how to remove each item."""
    tag = {"Name": f"tag:{TAG_KEY}", "Values": [run_id]}
    found: list[tuple[str, Callable[[], object]]] = []

    def ids(method: str, plural: str, key: str) -> list[str]:
        return [item[key] for item in getattr(ec2, method)(Filters=[tag])[plural]]

    def terminate(made: str) -> None:
        ec2.terminate_instances(InstanceIds=[made])
        ec2.get_waiter("instance_terminated").wait(InstanceIds=[made])

    state = {"Name": "instance-state-name", "Values": LIVE}
    for group in ec2.describe_instances(Filters=[tag, state])["Reservations"]:
        for item in group["Instances"]:
            made = item["InstanceId"]
            found.append((f"instance {made}", partial(terminate, made)))

    vpcs = ids("describe_vpcs", "Vpcs", "VpcId")

    def remove_gateway(made: str) -> None:
        for vpc in vpcs:
            with contextlib.suppress(ClientError):  # not attached yet, or any more
                ec2.detach_internet_gateway(InternetGatewayId=made, VpcId=vpc)
        ec2.delete_internet_gateway(InternetGatewayId=made)

    for made in ids("describe_security_groups", "SecurityGroups", "GroupId"):
        found.append(
            (
                f"security group {made}",
                partial(ec2.delete_security_group, GroupId=made),
            )
        )
    for made in ids("describe_subnets", "Subnets", "SubnetId"):
        found.append((f"subnet {made}", partial(ec2.delete_subnet, SubnetId=made)))
    for made in ids("describe_route_tables", "RouteTables", "RouteTableId"):
        found.append(
            (
                f"route table {made}",
                partial(ec2.delete_route_table, RouteTableId=made),
            )
        )
    for made in ids(
        "describe_internet_gateways", "InternetGateways", "InternetGatewayId"
    ):
        found.append((f"internet gateway {made}", partial(remove_gateway, made)))
    for made in vpcs:
        found.append((f"network {made}", partial(ec2.delete_vpc, VpcId=made)))

    name = name_of(run_id)
    with contextlib.suppress(ClientError):  # no such profile
        profile = iam.get_instance_profile(InstanceProfileName=name)["InstanceProfile"]

        def remove_profile() -> None:
            for role in profile["Roles"]:
                iam.remove_role_from_instance_profile(
                    InstanceProfileName=name, RoleName=role["RoleName"]
                )
            iam.delete_instance_profile(InstanceProfileName=name)

        found.append((f"instance profile {name}", remove_profile))
    with contextlib.suppress(ClientError):  # no such role
        policies = iam.list_attached_role_policies(RoleName=name)["AttachedPolicies"]

        def remove_role() -> None:
            for policy in policies:
                iam.detach_role_policy(RoleName=name, PolicyArn=policy["PolicyArn"])
            iam.delete_role(RoleName=name)

        found.append((f"role {name}", remove_role))
    return found


def teardown(session: Any, region: str, run_id: str) -> list[str]:
    """Remove a run, look again until nothing is left, and name what remains."""
    ec2 = session.client("ec2", region_name=region)
    iam = session.client("iam", region_name=region)
    _say(f"removing the run {run_id}")
    errors: dict[str, str] = {}
    for attempt in range(PASSES):
        found = _removals(ec2, iam, run_id)
        if not found:
            return []
        errors = {}
        for label, remove in found:
            try:
                remove()
            except Exception as error:  # noqa: BLE001 - keep removing the rest
                errors[label] = str(error)
        if attempt < PASSES - 1:
            time.sleep(PAUSE if errors else 0)
    return [
        f"{label}: {errors.get(label, 'still there')}"
        for label, _ in _removals(ec2, iam, run_id)
    ]


def runs_of(session: Any, region: str) -> list[str]:
    """The runs that left something in the region."""
    ec2 = session.client("ec2", region_name=region)
    iam = session.client("iam", region_name=region)
    vpcs = ec2.describe_vpcs(Filters=[{"Name": "tag-key", "Values": [TAG_KEY]}])
    runs = {
        tag["Value"]
        for vpc in vpcs["Vpcs"]
        for tag in vpc["Tags"]
        if tag["Key"] == TAG_KEY
    }
    page: dict[str, Any] = {}
    while True:
        reply = iam.list_roles(**page)
        names = [role["RoleName"] for role in reply["Roles"]]
        runs |= {n.removeprefix(PREFIX) for n in names if n.startswith(PREFIX)}
        if not reply.get("IsTruncated"):
            return sorted(runs)
        page = {"Marker": reply["Marker"]}


def require_programs() -> None:
    """Refuse to start without the programs that open the tunnel."""
    programs = ("aws", "session-manager-plugin")
    missing = [name for name in programs if shutil.which(name) is None]
    if missing:
        raise ServerError(f"the tunnel needs {' and '.join(missing)}: install it first")


def wait_online(session: Any, region: str, instance: str) -> None:
    """Wait until Systems Manager sees the server."""
    ssm = session.client("ssm", region_name=region)
    wanted = [{"Key": "InstanceIds", "Values": [instance]}]
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        seen = ssm.describe_instance_information(Filters=wanted)
        if any(
            item["PingStatus"] == "Online" for item in seen["InstanceInformationList"]
        ):
            return
        time.sleep(PAUSE)
    raise ServerError(f"{instance} did not reach Systems Manager")


class Tunnel:
    """A port of this machine that leads to Ollama on the server."""

    def __init__(self, region: str, instance: str, port: int) -> None:
        ports = {"portNumber": [str(OLLAMA_PORT)], "localPortNumber": [str(port)]}
        self._command = [
            *("aws", "ssm", "start-session", "--region", region),
            *("--target", instance),
            *("--document-name", "AWS-StartPortForwardingSession"),
            *("--parameters", json.dumps(ports)),
        ]
        self._process: subprocess.Popen[bytes] | None = None

    def keep_open(self) -> None:
        """Open the tunnel, or open it again after it was cut."""
        if self._process is not None and self._process.poll() is None:
            return
        # In a group of its own, since the plugin is a child of the command.
        self._process = subprocess.Popen(
            self._command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            start_new_session=True,
        )

    def close(self) -> None:
        """Stop the command and the plugin that it started."""
        if self._process is not None:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(self._process.pid, signal.SIGTERM)
            self._process.wait()


def wait_ready(tunnel: Tunnel, address: str) -> None:
    """Wait until Ollama answers through the tunnel."""
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        tunnel.keep_open()
        try:
            with urllib.request.urlopen(f"{address}/api/version", timeout=10):
                return
        except OSError:
            time.sleep(PAUSE)
    raise ServerError(
        "Ollama does not answer: look at /var/log/cloud-init-output.log on the server"
    )


def pull(address: str, model: str) -> None:
    """Download a model on the server."""
    _say(f"downloading {model}")
    request = urllib.request.Request(
        f"{address}/api/pull", data=json.dumps({"model": model}).encode()
    )
    try:
        with urllib.request.urlopen(request, timeout=600) as reply:
            last = {}
            for line in reply:
                last = json.loads(line)
                if "error" in last:
                    raise ServerError(f"{model}: {last['error']}")
    except urllib.error.HTTPError as error:
        raise ServerError(f"{model}: {error.read().decode()}") from error
    if last.get("status") != "success":
        raise ServerError(f"{model}: the download was cut")


def _serve(tunnel: Tunnel, address: str, command: list[str]) -> int:
    """Run the command with the tunnel open, or wait for Ctrl-C without one."""
    if not command:
        _say(f"ready at {address}. Ctrl-C removes the server")
        with contextlib.suppress(KeyboardInterrupt):
            while True:
                tunnel.keep_open()
                time.sleep(2)
        return 0
    process = subprocess.Popen(command, env={**os.environ, "OLLAMA_HOST": address})
    try:
        while True:
            try:
                return process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                tunnel.keep_open()
    finally:
        if process.poll() is None:
            process.terminate()


def run(session: Any, args: argparse.Namespace, run_id: str) -> int:
    """Serve the models for the command, then remove everything in all cases."""
    require_programs()
    _say(f"run {run_id} in {args.region}, at most {args.hours:g} hours")
    started = time.monotonic()
    tunnel = None
    try:
        instance = provision(session, args, run_id)
        _say(f"server {instance}, {args.instance_type}")
        wait_online(session, args.region, instance)
        tunnel = Tunnel(args.region, instance, args.port)
        address = f"http://127.0.0.1:{args.port}"
        wait_ready(tunnel, address)
        for model in args.models:
            pull(address, model)
        return _serve(tunnel, address, args.command)
    finally:
        if tunnel is not None:
            tunnel.close()
        report(teardown(session, args.region, run_id), run_id)
        hours = (time.monotonic() - started) / 3600
        _say(f"{args.instance_type} for {hours:.2f} hours")


def report(left: list[str], run_id: str) -> None:
    """Say what a run left, or that it left nothing."""
    for item in left:
        _say(f"left: {item}")
    _say(f"rerun with --cleanup {run_id}" if left else "nothing is left")


def _hours(text: str) -> float:
    hours = float(text)
    if not 0 < hours <= MAX_HOURS:
        raise argparse.ArgumentTypeError(f"must be above 0, and at most {MAX_HOURS}")
    return hours


def _models(text: str) -> list[str]:
    models = [name.strip() for name in text.split(",") if name.strip()]
    if not models:
        raise argparse.ArgumentTypeError("name at least one model")
    return models


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Read the command line."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--models", type=_models, help="names, separated by commas")
    what.add_argument("--cleanup", metavar="RUN_ID", help="remove a run, or `all`")
    parser.add_argument("--hours", type=_hours, default=3.0, help="life at most")
    parser.add_argument("--context", type=int, default=64000, help="tokens")
    parser.add_argument("--cache", choices=("f16", "q8_0", "q4_0"), default="f16")
    parser.add_argument("--region", default=REGION)
    parser.add_argument("--zone", help="such as eu-central-1b, when one is full")
    parser.add_argument("--instance-type", default=INSTANCE_TYPE)
    parser.add_argument("--port", type=int, default=11435, help="on this machine")
    parser.add_argument("command", nargs="*", help="after --, what to run")
    return parser.parse_args(argv)


def _stop(signum: int, frame: object) -> None:
    sys.exit(128 + signum)


def main(argv: list[str] | None = None, session: Any = None) -> int:
    """Run the command line, and return the status of the command."""
    args = parse_args(argv)
    if session is None:
        import boto3

        session = boto3.Session()
    if args.cleanup:
        every = args.cleanup == "all"
        runs = runs_of(session, args.region) if every else [args.cleanup]
        status = 0
        for run_id in runs:
            left = teardown(session, args.region, run_id)
            report(left, run_id)
            status = 1 if left else status
        return status
    # A closed terminal or a `kill` must remove the server too.
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), _stop)
    try:
        return run(session, args, new_run_id())
    except (ServerError, ClientError) as error:
        _say(f"error: {error}")
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
