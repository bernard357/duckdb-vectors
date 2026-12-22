"""Check the offline Windows MSI on a disposable EC2 instance with no internet access.

The procedure is in ``documentation/validate-windows-msi-procedure.md`` (#118):

    AWS_PROFILE=sandbox uv run python -m scripts.validate_windows_ec2 \\
        --msi tmp/duckdb-vectors-26.12.9.msi --region eu-west-1 \\
        --bedrock-model MODEL_ID --pi-bundle tmp/pi-bundle

It creates a VPC with one private subnet and no way out to the internet, VPC
endpoints for Systems Manager, Bedrock and S3, an IAM role, a bucket and a
Windows Server 2022 instance, all tagged ``duckdb-vectors:validation`` with
the run ID. It uploads the MSI, the PDF files and the Pi folder to the bucket,
creates a local standard user on the instance, runs the checks, and removes
everything it created, after a failure too.

``--pi-only`` checks the Pi folder alone, without an MSI: Pi unpacks, starts
and gets an answer from Bedrock.

``--old-runtime FOLDER`` injects the ``msvcp140.dll`` of ``FOLDER`` into every
program that starts after the install, as an endpoint agent does, through
``AppInit_DLLs``; the other checks then run with it (#148).

``--cleanup RUN_ID`` removes what an interrupted run left, and ``--cleanup
all`` removes every run of the region.
"""

import argparse
import json
import re
import secrets
import sys
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from botocore.exceptions import ClientError
from pydantic import BaseModel

TAG_KEY = "duckdb-vectors:validation"
AMI_PARAMETER = "/aws/service/ami-windows-latest/Windows_Server-2022-English-Full-Base"
SSM_POLICY = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
INSTANCE_TYPE = "t3.large"
VPC_CIDR = "10.42.0.0/16"
SUBNET_CIDR = "10.42.1.0/24"
INTERFACE_ENDPOINTS = ("ssm", "ssmmessages", "ec2messages", "bedrock-runtime")
DOCUMENTS = Path(__file__).parents[1] / "fixtures" / "pdf"
STANDARD_USER = "dvuser"


class Resources(BaseModel):
    """What one run created; an ID stays ``None`` until its resource exists."""

    vpc: str | None = None
    subnet: str | None = None
    route_table: str | None = None
    security_group: str | None = None
    endpoints: list[str] = []
    role: str | None = None
    instance_profile: str | None = None
    bucket: str | None = None
    instance: str | None = None


class StandardUser(BaseModel):
    """The local account that runs the checks, without admin rights."""

    name: str
    password: str


def _say(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def new_run_id() -> str:
    """A short, lowercase ID, valid in a bucket name and unique per run."""
    return f"{time.strftime('%y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"


def _name(run_id: str) -> str:
    return f"duckdb-vectors-{run_id}"


def _tags(run_id: str) -> list[dict[str, str]]:
    return [
        {"Key": TAG_KEY, "Value": run_id},
        {"Key": "Name", "Value": _name(run_id)},
    ]


def _spec(resource_type: str, run_id: str) -> list[dict[str, Any]]:
    return [{"ResourceType": resource_type, "Tags": _tags(run_id)}]


def instance_policy(bucket: str) -> dict[str, Any]:
    """The inline policy of the instance: read the run bucket, call Bedrock."""
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": ["s3:ListBucket"],
                "Resource": [f"arn:aws:s3:::{bucket}"],
            },
            {
                "Effect": "Allow",
                "Action": ["s3:GetObject"],
                "Resource": [f"arn:aws:s3:::{bucket}/*"],
            },
            {
                "Effect": "Allow",
                "Action": [
                    "bedrock:InvokeModel",
                    "bedrock:InvokeModelWithResponseStream",
                ],
                "Resource": ["*"],
            },
        ],
    }


def _trust_policy() -> dict[str, Any]:
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "ec2.amazonaws.com"},
                "Action": "sts:AssumeRole",
            }
        ],
    }


def _network(ec2: Any, region: str, run_id: str, resources: Resources) -> None:
    resources.vpc = ec2.create_vpc(
        CidrBlock=VPC_CIDR, TagSpecifications=_spec("vpc", run_id)
    )["Vpc"]["VpcId"]
    # Private DNS of the interface endpoints needs both attributes.
    ec2.modify_vpc_attribute(VpcId=resources.vpc, EnableDnsSupport={"Value": True})
    ec2.modify_vpc_attribute(VpcId=resources.vpc, EnableDnsHostnames={"Value": True})
    resources.subnet = ec2.create_subnet(
        VpcId=resources.vpc,
        CidrBlock=SUBNET_CIDR,
        TagSpecifications=_spec("subnet", run_id),
    )["Subnet"]["SubnetId"]
    resources.route_table = ec2.create_route_table(
        VpcId=resources.vpc, TagSpecifications=_spec("route-table", run_id)
    )["RouteTable"]["RouteTableId"]
    ec2.associate_route_table(
        RouteTableId=resources.route_table, SubnetId=resources.subnet
    )

    group = ec2.create_security_group(
        GroupName=_name(run_id),
        Description="duckdb-vectors validation: HTTPS to VPC endpoints only",
        VpcId=resources.vpc,
        TagSpecifications=_spec("security-group", run_id),
    )["GroupId"]
    resources.security_group = group
    ec2.revoke_security_group_egress(
        GroupId=group,
        IpPermissions=[{"IpProtocol": "-1", "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}],
    )
    https: dict[str, Any] = {"IpProtocol": "tcp", "FromPort": 443, "ToPort": 443}
    egress = [{**https, "IpRanges": [{"CidrIp": VPC_CIDR}]}]
    # The S3 gateway endpoint is reached through the public ranges of S3 in
    # the region, listed in a managed prefix list, not through the VPC range.
    lists = ec2.describe_prefix_lists(
        Filters=[{"Name": "prefix-list-name", "Values": [f"com.amazonaws.{region}.s3"]}]
    ).get("PrefixLists", [])
    if lists:
        egress.append(
            {**https, "PrefixListIds": [{"PrefixListId": lists[0]["PrefixListId"]}]}
        )
    ec2.authorize_security_group_egress(GroupId=group, IpPermissions=egress)
    ec2.authorize_security_group_ingress(
        GroupId=group,
        IpPermissions=[{**https, "UserIdGroupPairs": [{"GroupId": group}]}],
    )

    for service in INTERFACE_ENDPOINTS:
        resources.endpoints.append(
            ec2.create_vpc_endpoint(
                VpcEndpointType="Interface",
                VpcId=resources.vpc,
                ServiceName=f"com.amazonaws.{region}.{service}",
                SubnetIds=[resources.subnet],
                SecurityGroupIds=[group],
                PrivateDnsEnabled=True,
                TagSpecifications=_spec("vpc-endpoint", run_id),
            )["VpcEndpoint"]["VpcEndpointId"]
        )
    resources.endpoints.append(
        ec2.create_vpc_endpoint(
            VpcEndpointType="Gateway",
            VpcId=resources.vpc,
            ServiceName=f"com.amazonaws.{region}.s3",
            RouteTableIds=[resources.route_table],
            TagSpecifications=_spec("vpc-endpoint", run_id),
        )["VpcEndpoint"]["VpcEndpointId"]
    )


def _role(iam: Any, run_id: str, bucket: str, resources: Resources) -> None:
    name = _name(run_id)
    iam.create_role(
        RoleName=name,
        AssumeRolePolicyDocument=json.dumps(_trust_policy()),
        Description="duckdb-vectors validation instance",
        Tags=_tags(run_id),
    )
    resources.role = name
    iam.attach_role_policy(RoleName=name, PolicyArn=SSM_POLICY)
    iam.put_role_policy(
        RoleName=name,
        PolicyName="validation",
        PolicyDocument=json.dumps(instance_policy(bucket)),
    )
    iam.create_instance_profile(InstanceProfileName=name, Tags=_tags(run_id))
    resources.instance_profile = name
    iam.add_role_to_instance_profile(InstanceProfileName=name, RoleName=name)
    iam.get_waiter("instance_profile_exists").wait(InstanceProfileName=name)


def _bucket(s3: Any, region: str, run_id: str, resources: Resources) -> None:
    bucket = _name(run_id)
    if region == "us-east-1":
        s3.create_bucket(Bucket=bucket)
    else:
        s3.create_bucket(
            Bucket=bucket, CreateBucketConfiguration={"LocationConstraint": region}
        )
    resources.bucket = bucket
    s3.put_public_access_block(
        Bucket=bucket,
        PublicAccessBlockConfiguration={
            "BlockPublicAcls": True,
            "IgnorePublicAcls": True,
            "BlockPublicPolicy": True,
            "RestrictPublicBuckets": True,
        },
    )
    s3.put_bucket_tagging(Bucket=bucket, Tagging={"TagSet": _tags(run_id)})


def _upload(
    s3: Any,
    bucket: str,
    msi: Path | None,
    documents: Path,
    pi_bundle: Path,
    old_runtime: Path | None = None,
) -> None:
    if msi is not None:
        s3.upload_file(Filename=str(msi), Bucket=bucket, Key=f"msi/{msi.name}")
    for pdf in sorted(documents.glob("*.pdf")):
        s3.upload_file(Filename=str(pdf), Bucket=bucket, Key=f"documents/{pdf.name}")
    for prefix, folder in (("pi", pi_bundle), ("old", old_runtime)):
        for path in sorted(folder.rglob("*")) if folder else []:
            if path.is_file():
                key = f"{prefix}/{path.relative_to(folder).as_posix()}"
                s3.upload_file(Filename=str(path), Bucket=bucket, Key=key)


def _instance(ec2: Any, ssm: Any, run_id: str, resources: Resources) -> None:
    image = ssm.get_parameter(Name=AMI_PARAMETER)["Parameter"]["Value"]
    request = {
        "ImageId": image,
        "InstanceType": INSTANCE_TYPE,
        "MinCount": 1,
        "MaxCount": 1,
        "IamInstanceProfile": {"Name": resources.instance_profile},
        "NetworkInterfaces": [
            {
                "DeviceIndex": 0,
                "SubnetId": resources.subnet,
                "Groups": [resources.security_group],
                "AssociatePublicIpAddress": False,
            }
        ],
        "MetadataOptions": {"HttpTokens": "required"},
        "TagSpecifications": _spec("instance", run_id) + _spec("volume", run_id),
    }
    # A new instance profile takes a few seconds to reach EC2.
    for attempt in range(10):
        try:
            reply = ec2.run_instances(**request)
            break
        except ClientError as error:
            if "instance profile" not in str(error).lower() or attempt == 9:
                raise
            time.sleep(6)
    resources.instance = reply["Instances"][0]["InstanceId"]
    _say(f"instance {resources.instance}")
    ec2.get_waiter("instance_running").wait(InstanceIds=[resources.instance])


def provision(
    session: Any,
    region: str,
    run_id: str,
    msi: Path | None,
    documents: Path,
    pi_bundle: Path,
    old_runtime: Path | None = None,
) -> Resources:
    """Create everything for one run; on a failure, remove it and raise."""
    ec2 = session.client("ec2", region_name=region)
    iam = session.client("iam", region_name=region)
    s3 = session.client("s3", region_name=region)
    ssm = session.client("ssm", region_name=region)
    resources = Resources()
    try:
        _say("creating the network")
        _network(ec2, region, run_id, resources)
        _say("creating the bucket and uploading files")
        _bucket(s3, region, run_id, resources)
        assert resources.bucket
        _upload(s3, resources.bucket, msi, documents, pi_bundle, old_runtime)
        _say("creating the role")
        _role(iam, run_id, resources.bucket, resources)
        _say("launching the instance")
        _instance(ec2, ssm, run_id, resources)
    except BaseException:
        teardown(session, region, resources)
        raise
    return resources


def _retry(action: Callable[[], Any], attempts: int = 30, delay: float = 10) -> None:
    """Retry while AWS still sees a dependency, such as an endpoint interface."""
    for attempt in range(attempts):
        try:
            action()
            return
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code", "")
            if code != "DependencyViolation" or attempt == attempts - 1:
                raise
            time.sleep(delay)


def _empty_bucket(s3: Any, bucket: str) -> None:
    token: dict[str, str] = {}
    while True:
        page = s3.list_objects_v2(Bucket=bucket, **token)
        keys = [{"Key": item["Key"]} for item in page.get("Contents", [])]
        if keys:
            s3.delete_objects(Bucket=bucket, Delete={"Objects": keys})
        if not page.get("IsTruncated"):
            return
        token = {"ContinuationToken": page["NextContinuationToken"]}


def teardown(session: Any, region: str, resources: Resources) -> None:
    """Delete what exists, in dependency order; report and go on after an error."""
    ec2 = session.client("ec2", region_name=region)
    iam = session.client("iam", region_name=region)
    s3 = session.client("s3", region_name=region)
    errors: list[str] = []

    def step(label: str, action: Callable[[], Any]) -> None:
        try:
            action()
        except Exception as error:  # noqa: BLE001 - keep removing the rest
            errors.append(f"{label}: {error}")

    if resources.instance:
        instance = resources.instance

        def terminate() -> None:
            ec2.terminate_instances(InstanceIds=[instance])
            ec2.get_waiter("instance_terminated").wait(InstanceIds=[instance])

        step("instance", terminate)
    if resources.endpoints:
        endpoints = list(resources.endpoints)
        step("endpoints", lambda: ec2.delete_vpc_endpoints(VpcEndpointIds=endpoints))
    if resources.security_group:
        group = resources.security_group
        step(
            "security group",
            lambda: _retry(lambda: ec2.delete_security_group(GroupId=group)),
        )
    if resources.subnet:
        subnet = resources.subnet
        step("subnet", lambda: _retry(lambda: ec2.delete_subnet(SubnetId=subnet)))
    if resources.route_table:
        table = resources.route_table
        step("route table", lambda: ec2.delete_route_table(RouteTableId=table))
    if resources.vpc:
        vpc = resources.vpc
        step("vpc", lambda: _retry(lambda: ec2.delete_vpc(VpcId=vpc)))
    if resources.instance_profile:
        profile = resources.instance_profile
        if resources.role:
            role_name = resources.role
            step(
                "instance profile role",
                lambda: iam.remove_role_from_instance_profile(
                    InstanceProfileName=profile, RoleName=role_name
                ),
            )
        step(
            "instance profile",
            lambda: iam.delete_instance_profile(InstanceProfileName=profile),
        )
    if resources.role:
        role = resources.role
        step(
            "role policy",
            lambda: iam.detach_role_policy(RoleName=role, PolicyArn=SSM_POLICY),
        )
        step(
            "inline policy",
            lambda: iam.delete_role_policy(RoleName=role, PolicyName="validation"),
        )
        step("role", lambda: iam.delete_role(RoleName=role))
    if resources.bucket:
        bucket = resources.bucket

        def remove_bucket() -> None:
            _empty_bucket(s3, bucket)
            s3.delete_bucket(Bucket=bucket)

        step("bucket", remove_bucket)

    for error in errors:
        _say(f"teardown: {error}")
    if errors:
        _say("some resources are left: rerun with --cleanup and the run ID")


def find_resources(session: Any, region: str, run_id: str) -> Resources:
    """Rebuild the resources of a run from its tag, for ``--cleanup``."""
    ec2 = session.client("ec2", region_name=region)
    iam = session.client("iam", region_name=region)
    s3 = session.client("s3", region_name=region)
    tag = [{"Name": f"tag:{TAG_KEY}", "Values": [run_id]}]
    resources = Resources()

    vpcs = ec2.describe_vpcs(Filters=tag).get("Vpcs", [])
    resources.vpc = vpcs[0]["VpcId"] if vpcs else None
    subnets = ec2.describe_subnets(Filters=tag).get("Subnets", [])
    resources.subnet = subnets[0]["SubnetId"] if subnets else None
    tables = ec2.describe_route_tables(Filters=tag).get("RouteTables", [])
    resources.route_table = tables[0]["RouteTableId"] if tables else None
    groups = ec2.describe_security_groups(Filters=tag).get("SecurityGroups", [])
    resources.security_group = groups[0]["GroupId"] if groups else None
    endpoints = ec2.describe_vpc_endpoints(Filters=tag).get("VpcEndpoints", [])
    resources.endpoints = [
        e["VpcEndpointId"] for e in endpoints if e.get("State") != "deleted"
    ]
    live = [
        {"Name": "instance-state-name", "Values": ["pending", "running", "stopped"]}
    ]
    reservations = ec2.describe_instances(Filters=tag + live).get("Reservations", [])
    instances = [i["InstanceId"] for r in reservations for i in r["Instances"]]
    resources.instance = instances[0] if instances else None

    name = _name(run_id)
    try:
        if "Role" in iam.get_role(RoleName=name):
            resources.role = name
    except ClientError:
        pass
    try:
        if "InstanceProfile" in iam.get_instance_profile(InstanceProfileName=name):
            resources.instance_profile = name
    except ClientError:
        pass
    try:
        tags = s3.get_bucket_tagging(Bucket=name).get("TagSet", [])
        if {"Key": TAG_KEY, "Value": run_id} in tags:
            resources.bucket = name
    except ClientError:
        pass
    return resources


def cleanup(session: Any, region: str, run_id: str) -> list[str]:
    """Remove what a run left, or every run of the region with ``all``."""
    if run_id == "all":
        ec2 = session.client("ec2", region_name=region)
        vpcs = ec2.describe_vpcs(
            Filters=[{"Name": "tag-key", "Values": [TAG_KEY]}]
        ).get("Vpcs", [])
        runs = sorted(
            {
                tag["Value"]
                for vpc in vpcs
                for tag in vpc.get("Tags", [])
                if tag["Key"] == TAG_KEY
            }
        )
    else:
        runs = [run_id]
    for run in runs:
        _say(f"cleaning up run {run}")
        teardown(session, region, find_resources(session, region, run))
    return runs


def _wait_for_ssm(
    ssm: Any, instance: str, timeout: float = 1200, ec2: Any = None
) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = ssm.describe_instance_information(
            Filters=[{"Key": "InstanceIds", "Values": [instance]}]
        ).get("InstanceInformationList", [])
        if found and found[0].get("PingStatus") == "Online":
            return
        time.sleep(15)
    health = _instance_health(ec2, instance) if ec2 is not None else ""
    raise RuntimeError(
        f"{instance} did not reach Systems Manager in {timeout} s" + health
    )


def _instance_health(ec2: Any, instance: str) -> str:
    """The status checks and the end of the console output of ``instance``."""
    lines = []
    try:
        statuses = ec2.describe_instance_status(
            InstanceIds=[instance], IncludeAllInstances=True
        ).get("InstanceStatuses", [])
        for status in statuses:
            lines.append(
                f"state {status.get('InstanceState', {}).get('Name')}, "
                f"system {status.get('SystemStatus', {}).get('Status')}, "
                f"instance {status.get('InstanceStatus', {}).get('Status')}"
            )
        console = ec2.get_console_output(InstanceId=instance, Latest=True)
        printed = [line for line in str(console.get("Output") or "").splitlines()]
        lines += [line for line in printed if line.strip()][-15:] or ["no console"]
    except ClientError as error:
        lines.append(f"no health: {error}")
    return "; it shows:\n" + "\n".join(lines)


def run_powershell(ssm: Any, instance: str, script: str, timeout: int = 1800) -> str:
    """Run a script as SYSTEM through Run Command and return its output."""
    command = ssm.send_command(
        InstanceIds=[instance],
        DocumentName="AWS-RunPowerShellScript",
        Parameters={"commands": [script], "executionTimeout": [str(timeout)]},
        TimeoutSeconds=600,
    )["Command"]["CommandId"]
    deadline = time.monotonic() + timeout + 120
    while time.monotonic() < deadline:
        time.sleep(5)
        try:
            reply = ssm.get_command_invocation(CommandId=command, InstanceId=instance)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "InvocationDoesNotExist":
                continue
            raise
        status = reply["Status"]
        if status in ("Pending", "InProgress", "Delayed"):
            continue
        if status == "Success":
            return str(reply.get("StandardOutputContent", ""))
        raise RuntimeError(
            f"command {status}: {reply.get('StandardErrorContent', '')}".strip()
        )
    raise RuntimeError(f"command {command} did not end in {timeout} s")


def create_standard_user(ssm: Any, instance: str) -> StandardUser:
    """Create a local account in the Users group only, and prove it is no admin."""
    # A throwaway password on a disposable instance; the complexity suffix
    # meets the default policy of Windows Server.
    user = StandardUser(name=STANDARD_USER, password=secrets.token_urlsafe(18) + "Aa1!")
    run_powershell(
        ssm,
        instance,
        "\n".join(
            [
                "$ErrorActionPreference = 'Stop'",
                f"$password = ConvertTo-SecureString '{user.password}' "
                "-AsPlainText -Force",
                f"New-LocalUser -Name '{user.name}' -Password $password "
                "-PasswordNeverExpires -AccountNeverExpires | Out-Null",
                f"Add-LocalGroupMember -Group 'Users' -Member '{user.name}'",
                "$admins = (Get-LocalGroupMember -Group 'Administrators').Name",
                f"if ($admins -match '\\\\{user.name}$') "
                "{ throw 'the user is an administrator' }",
                f"Write-Output 'standard user {user.name} ready'",
            ]
        ),
    )
    return user


def autologon_script(user: StandardUser) -> str:
    """Log the user on at the console at each boot, as on a laptop.

    msiexec of a scheduled task under a batch logon cannot reach the Windows
    Installer service (0x80070005, then 1601), and a batch logon needs a right
    that only administrators have. A task of an interactive session has
    neither problem, and is what a user at a desk has. The password sits in
    the registry of a disposable instance only.
    """
    key = r"HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon"
    return "\n".join(
        [
            f"$key = '{key}'",
            "Set-ItemProperty -Path $key -Name AutoAdminLogon -Value '1'",
            f"Set-ItemProperty -Path $key -Name DefaultUserName -Value '{user.name}'",
            "Set-ItemProperty -Path $key -Name DefaultPassword "
            f"-Value '{user.password}'",
            "Set-ItemProperty -Path $key -Name DefaultDomainName "
            "-Value $env:COMPUTERNAME",
            "Remove-ItemProperty -Path $key -Name AutoLogonCount "
            "-ErrorAction SilentlyContinue",
        ]
    )


def client_policy_script() -> str:
    """Let a standard user install a per-user MSI, as Windows 10 and 11 do.

    Windows Server blocks installs by non-administrators by default, and
    msiexec answers 1625, "forbidden by system policy". EC2 offers no public
    Windows 10 or 11 image, so the check sets the client default instead.
    """
    key = r"HKLM:\SOFTWARE\Policies\Microsoft\Windows\Installer"
    return "\n".join(
        [
            f"New-Item -Path '{key}' -Force | Out-Null",
            f"New-ItemProperty -Path '{key}' -Name DisableMSI -Value 0 "
            "-PropertyType DWord -Force | Out-Null",
        ]
    )


CONSOLE_PROBE = r"""
$os = Get-CimInstance Win32_OperatingSystem
$key = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon'
$failures = @(Get-WinEvent -FilterHashtable @{ LogName = 'Security'; Id = 4625 } `
  -MaxEvents 3 -ErrorAction SilentlyContinue | ForEach-Object {
    ($_.Message -split "`n" | Select-String 'Failure Reason').Line.Trim() })
[ordered]@{
  boot = $os.LastBootUpTime.ToUniversalTime().ToString('o')
  user = (Get-CimInstance Win32_ComputerSystem).UserName
  autologon = (Get-ItemProperty -Path $key).AutoAdminLogon
  failures = $failures
} | ConvertTo-Json -Compress
"""


def _probe(ssm: Any, instance: str) -> dict[str, Any]:
    """Boot time, console user and autologon state, or the error that hid them."""
    try:
        output = run_powershell(ssm, instance, CONSOLE_PROBE, timeout=120)
        state: dict[str, Any] = json.loads(output.lstrip("\ufeff").strip())
        return state
    except (RuntimeError, ClientError, ValueError) as error:
        return {"error": str(error)[:200]}


def _restart(ssm: Any, instance: str, user: StandardUser) -> None:
    # Exit code 3010 asks the SSM agent to restart the instance, then to run
    # this script again. The marker ends that second pass: without it, the
    # instance restarts every few minutes, under the checks.
    marker = rf"C:\Windows\Temp\duckdb-vectors-restart-{secrets.token_hex(4)}"
    ssm.send_command(
        InstanceIds=[instance],
        DocumentName="AWS-RunPowerShellScript",
        Parameters={
            "commands": [
                "$ErrorActionPreference = 'Stop'\n"
                f"$marker = '{marker}'\n"
                "if (Test-Path $marker) { exit 0 }\n"
                + client_policy_script()
                + "\n"
                + autologon_script(user)
                + "\nNew-Item -ItemType File -Path $marker | Out-Null"
                + "\nexit 3010"
            ]
        },
    )


def log_on_user(
    ssm: Any,
    instance: str,
    user: StandardUser,
    timeout: float = 1800,
    retry_after: float = 600,
) -> None:
    """Restart with autologon, then wait until the user holds the console.

    Each change of state is printed. When the instance still answers with its
    old boot time ``retry_after`` seconds after the restart was asked, the
    restart is asked once more.
    """
    before = _probe(ssm, instance)
    _restart(ssm, instance, user)
    asked = time.monotonic()
    retried = False
    deadline = asked + timeout
    last: dict[str, Any] = before
    time.sleep(60)
    while time.monotonic() < deadline:
        state = _probe(ssm, instance)
        if state != last:
            _say(f"console: {json.dumps(state)}")
            last = state
        console = str(state.get("user") or "").lower()
        if console.endswith("\\" + user.name.lower()):
            return
        # Ask again only when the instance answers with the boot time it had
        # before the first ask: a probe that times out may be a restart under
        # way, and a second restart then lands after the logon.
        stale = "boot" in state and state.get("boot") == before.get("boot")
        if not retried and stale and time.monotonic() - asked > retry_after:
            _say("restarting again: no restart seen")
            _restart(ssm, instance, user)
            retried = True
        time.sleep(15)
    raise RuntimeError(
        f"{user.name} was not logged on at the console in {timeout} s; "
        f"last seen: {json.dumps(last)}"
    )


WORK = r"C:\validation"
INSTALL_FOLDER = r"Programs\duckdb-vectors"

# Each check runs in its own process as the standard user, and its script
# fills ``$result``; the wrapper writes it as JSON, after an error too.
INSTALL = rf"""
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]$identity
$admin = [Security.Principal.WindowsBuiltInRole]::Administrator
$result.elevated = $principal.IsInRole($admin)
$msi = Get-ChildItem '{WORK}\msi\*.msi' | Select-Object -First 1
$arguments = "/i `"$($msi.FullName)`" /qn /l*v `"{WORK}\out\install.log`""
$process = Start-Process msiexec.exe -Wait -PassThru -ArgumentList $arguments
$result.exit_code = $process.ExitCode
if ($process.ExitCode -ne 0 -and (Test-Path '{WORK}\out\install.log')) {{
  $log = @(Get-Content '{WORK}\out\install.log')
  $errors = @($log | Select-String -Pattern '(Error|Info) \d{{4}}\.' |
    Select-Object -First 10 | ForEach-Object {{ $_.Line }})
  $failed = $log | Select-String -Pattern 'Return value 3' |
    Select-Object -First 1
  $context = @()
  if ($failed) {{
    $from = [math]::Max(0, $failed.LineNumber - 25)
    $context = $log[$from..($failed.LineNumber - 1)]
  }}
  $result.log_tail = (@($errors) + '...' + @($context)) -join "`n"
}}
$folder = Join-Path $env:LOCALAPPDATA '{INSTALL_FOLDER}'
$result.folder = $folder
$result.installed = Test-Path (Join-Path $folder 'duckdb-vectors.exe')
$result.user_path = [Environment]::GetEnvironmentVariable('Path', 'User')
"""

# A new process reads the user PATH that the installer wrote, as a new
# terminal would.
PATH_CHECK = """
$command = Get-Command duckdb-vectors
$result.command = $command.Source
$ErrorActionPreference = 'Continue'
& $command.Source --help | Out-Null
$result.help_ok = $LASTEXITCODE -eq 0
"""

QUERY = "ESRS alpha bravo"
EXPECT = "synthetic-scanned.pdf"
MODELS = {
    "potion": "local:minishlab/potion-multilingual-128M",
    "gemma": "huggingface:onnx-community/embeddinggemma-2-ONNX",
}


# The standalone Windows build of Pi: no Node.js, and an MCP client built in.
PI_ZIP = "pi-windows-x64.zip"
PI_TOOL = "mcp__documents__search"
# The question gives the search query, so that the check does not depend on the
# wording that the model picks, but not the words to find.
QUESTION = (
    f"Call the search tool with the query {QUERY} and top_k 3. One hit is a scanned "
    f"page that lists marker words. Which words follow {QUERY} on that page? "
    "Answer with these words and the source file name."
)
ANSWER = ("charlie", "delta", "echo")


def _ps(text: str) -> str:
    """Fill the placeholders of a PowerShell check, whose braces stay as is."""
    models = "; ".join(f"{name} = '{model}'" for name, model in MODELS.items())
    for placeholder, value in (
        ("__WORK__", WORK),
        ("__FOLDER__", INSTALL_FOLDER),
        ("__QUERY__", QUERY),
        ("__MODELS__", models),
    ):
        text = text.replace(placeholder, value)
    return text


_EXE = (
    "$folder = Join-Path $env:LOCALAPPDATA '__FOLDER__'\n"
    "$exe = Join-Path $folder 'duckdb-vectors.exe'\n"
)

# The bundled models and the offline mode are on by default, and the network
# is closed: huggingface.co must not answer.
OFFLINE = _ps(
    _EXE
    + """
$result.folder = $folder
$raw = & $exe config | Out-String
$result.config_exit = $LASTEXITCODE
$config = $raw | ConvertFrom-Json
$result.offline = $config.settings.offline.value
$result.offline_origin = $config.settings.offline.origin
$result.models_folder = $config.settings.models_folder.value
try {
  Invoke-WebRequest -Uri 'https://huggingface.co' -UseBasicParsing -TimeoutSec 10 `
    | Out-Null
  $result.huggingface = 'reachable'
} catch {
  $result.huggingface = "$($_.Exception.Message)"
}
"""
)

# Index the PDF files with each model into its own database, then search.
SEARCH = _ps(
    _EXE
    + """
$models = [ordered]@{ __MODELS__ }
$result.models = [ordered]@{}
foreach ($name in @($models.Keys)) {
  $database = "__WORK__\\out\\$name.duckdb"
  $watch = [Diagnostics.Stopwatch]::StartNew()
  # The launcher prints the traceback of a crash on stdout, kept in a log.
  # Windows PowerShell stops at the first line of a redirected stderr when
  # errors stop the script, and the command logs its progress there.
  $ErrorActionPreference = 'Continue'
  $log = "__WORK__\\out\\$name.index.log"
  & $exe index '__WORK__\\documents' --database $database `
    --embeddings $models[$name] *> $log
  $indexExit = $LASTEXITCODE
  $seconds = [math]::Round($watch.Elapsed.TotalSeconds, 1)
  $raw = & $exe search '__QUERY__' --database $database `
    --embeddings $models[$name] --top-k 3 2> "__WORK__\\out\\$name.search.log" |
    Out-String
  $searchExit = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  $top = ''
  $sources = @()
  $tail = ''
  if ($searchExit -eq 0) {
    # Windows PowerShell passes a JSON array on as one object: unroll it.
    $hits = @($raw | ConvertFrom-Json | ForEach-Object { $_ })
    if ($hits.Count -gt 0) { $top = $hits[0].chunk.locator }
    $sources = @($hits | ForEach-Object { $_.chunk.locator })
  } else {
    $tail = (@($raw -split "`n") + @(Get-Content "__WORK__\\out\\$name.search.log") |
      Select-Object -Last 20) -join "`n"
  }
  if ($indexExit -ne 0) {
    $tail = (Get-Content $log | Select-Object -Last 20) -join "`n"
  }
  $result.models[$name] = [ordered]@{
    index_exit = $indexExit
    index_seconds = $seconds
    search_exit = $searchExit
    top = $top
    sources = $sources
    output_tail = $tail
  }
}
"""
)

# A minimal MCP client over stdio: the instance has no Python of its own.
MCP_CLIENT = _ps(
    _EXE
    + """
$info = New-Object Diagnostics.ProcessStartInfo
$info.FileName = $exe
$info.Arguments = 'mcp --index "__WORK__\\documents" ' + `
  '--database "__WORK__\\out\\mcp.duckdb"'
$info.UseShellExecute = $false
$info.RedirectStandardInput = $true
$info.RedirectStandardOutput = $true
$info.RedirectStandardError = $true
$info.StandardOutputEncoding = New-Object Text.UTF8Encoding $false
$server = [Diagnostics.Process]::Start($info)
$server.StandardInput.NewLine = "`n"
$stderr = $server.StandardError.ReadToEndAsync()
$script:nextId = 0

function Send-Message($message) {
  $server.StandardInput.WriteLine(($message | ConvertTo-Json -Depth 10 -Compress))
  $server.StandardInput.Flush()
}

function Invoke-Rpc($method, $params) {
  $script:nextId += 1
  $id = $script:nextId
  Send-Message ([ordered]@{
    jsonrpc = '2.0'; id = $id; method = $method; params = $params
  })
  while ($true) {
    $read = $server.StandardOutput.ReadLineAsync()
    if (-not $read.Wait(300000)) { throw "no answer to $($method)" }
    if ($null -eq $read.Result) {
      throw "the server closed its output during $($method)"
    }
    $message = $read.Result | ConvertFrom-Json
    if ($message.id -eq $id) {
      if ($message.error) { throw "$($method): $($message.error.message)" }
      return $message.result
    }
  }
}

function Get-Payload($reply) {
  if ($reply.isError) { throw "tool error: $($reply.content[0].text)" }
  if ($reply.structuredContent) {
    if ($null -ne $reply.structuredContent.result) {
      return ,@($reply.structuredContent.result)
    }
    return ,@($reply.structuredContent)
  }
  $items = @()
  foreach ($block in $reply.content) {
    try { $items += ,($block.text | ConvertFrom-Json) } catch { }
  }
  return ,$items
}

try {
  $client = [ordered]@{ name = 'duckdb-vectors-validation'; version = '1' }
  $null = Invoke-Rpc 'initialize' ([ordered]@{
    protocolVersion = '2025-06-18'; capabilities = [ordered]@{}; clientInfo = $client
  })
  Send-Message ([ordered]@{ jsonrpc = '2.0'; method = 'notifications/initialized' })
  $tools = Invoke-Rpc 'tools/list' ([ordered]@{})
  $result.tools = @($tools.tools | ForEach-Object { $_.name })
  $deadline = (Get-Date).AddSeconds(1200)
  do {
    $call = [ordered]@{ name = 'describe_database'; arguments = [ordered]@{} }
    $about = (Get-Payload (Invoke-Rpc 'tools/call' $call))[0]
    $state = $about.indexing.state
    if ($state -ne 'running') { break }
    Start-Sleep -Seconds 2
  } while ((Get-Date) -lt $deadline)
  $result.indexing = $state
  $arguments = [ordered]@{ query = '__QUERY__'; top_k = 3 }
  $call = [ordered]@{ name = 'search'; arguments = $arguments }
  $hits = Get-Payload (Invoke-Rpc 'tools/call' $call)
  $result.sources = @($hits | ForEach-Object { $_.locator })
} finally {
  $server.StandardInput.Close()
  if (-not $server.WaitForExit(10000)) { $server.Kill() }
  if ($stderr.Wait(5000)) {
    $tail = $stderr.Result -split "`n" | Select-Object -Last 20
    $result.stderr_tail = $tail -join "`n"
  }
}
"""
)

UNINSTALL = _ps(
    """
$msi = Get-ChildItem '__WORK__\\msi\\*.msi' | Select-Object -First 1
$arguments = "/x `"$($msi.FullName)`" /qn /l*v `"__WORK__\\out\\uninstall.log`""
$process = Start-Process msiexec.exe -Wait -PassThru -ArgumentList $arguments
$result.exit_code = $process.ExitCode
if ($process.ExitCode -ne 0 -and (Test-Path '__WORK__\\out\\uninstall.log')) {
  $log = @(Get-Content '__WORK__\\out\\uninstall.log')
  $errors = @($log | Select-String -Pattern '(Error|Info) \\d{4}\\.' |
    Select-Object -First 10 | ForEach-Object { $_.Line })
  $failed = $log | Select-String -Pattern 'Return value 3' |
    Select-Object -First 1
  $context = @()
  if ($failed) {
    $from = [math]::Max(0, $failed.LineNumber - 25)
    $context = $log[$from..($failed.LineNumber - 1)]
  }
  $result.log_tail = (@($errors) + '...' + @($context)) -join "`n"
}
$folder = Join-Path $env:LOCALAPPDATA '__FOLDER__'
$result.folder = $folder
$result.folder_exists = Test-Path $folder
$result.user_path = [Environment]::GetEnvironmentVariable('Path', 'User')
"""
)


def user_task(body: str) -> str:
    """Wrap a check so that it always writes its ``$result`` as JSON."""
    return "\n".join(
        [
            "param([string]$Out)",
            "$ErrorActionPreference = 'Stop'",
            "$ProgressPreference = 'SilentlyContinue'",
            "$result = [ordered]@{ ok = $true }",
            "try {",
            body.strip(),
            "} catch {",
            "  $result.ok = $false",
            '  $result.error = "$_"',
            "}",
            '$result | ConvertTo-Json -Depth 5 | Set-Content -Path "$Out.tmp" '
            "-Encoding UTF8",
            'Move-Item -Force -Path "$Out.tmp" -Destination $Out',
        ]
    )


def as_user_script(
    user: StandardUser, name: str, body: str, timeout: int = 1800
) -> str:
    """The SYSTEM script that runs ``body`` as a scheduled task of the user."""
    script = rf"{WORK}\tasks\{name}.ps1"
    out = rf"{WORK}\out\{name}.json"
    task = f"duckdb-vectors-{name}"
    return "\n".join(
        [
            "$ErrorActionPreference = 'Stop'",
            f"$script = '{script}'",
            f"$out = '{out}'",
            "Set-Content -Path $script -Encoding UTF8 -Value @'",
            user_task(body),
            "'@",
            "Remove-Item -Force -ErrorAction SilentlyContinue $out",
            "$action = New-ScheduledTaskAction -Execute 'powershell.exe' "
            '-Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass '
            '-File `"$script`" -Out `"$out`""',
            # The task runs in the console session of the logged-on user.
            f"$principal = New-ScheduledTaskPrincipal -UserId '{user.name}' "
            "-LogonType Interactive -RunLevel Limited",
            f"Register-ScheduledTask -TaskName '{task}' -Action $action "
            "-Principal $principal -Force | Out-Null",
            "try {",
            f"  Start-ScheduledTask -TaskName '{task}'",
            "  $started = Get-Date",
            f"  $deadline = $started.AddSeconds({timeout})",
            "  while (-not (Test-Path $out) -and (Get-Date) -lt $deadline) {",
            "    Start-Sleep -Seconds 5",
            # A task that is not running and wrote nothing will never write:
            # fail now with its result code rather than wait for the timeout.
            f"    $state = (Get-ScheduledTask -TaskName '{task}').State",
            "    if ($state -ne 'Running' -and -not (Test-Path $out) -and "
            "((Get-Date) - $started).TotalSeconds -gt 60) {",
            f"      $code = (Get-ScheduledTaskInfo -TaskName '{task}').LastTaskResult",
            f'      throw "task {name} is $state with result $code and wrote no '
            'result; 267011 means it never started"',
            "    }",
            "  }",
            "} finally {",
            f"  Unregister-ScheduledTask -TaskName '{task}' -Confirm:$false",
            "}",
            "if (-not (Test-Path $out)) "
            f"{{ throw 'task {name} did not end in {timeout} s' }}",
            "Get-Content -Raw -Path $out",
        ]
    )


def run_as_user(
    ssm: Any,
    instance: str,
    user: StandardUser,
    name: str,
    body: str,
    timeout: int = 1800,
) -> dict[str, Any]:
    """Run a check as the standard user and return its ``$result``."""
    script = as_user_script(user, name, body, timeout)
    output = run_powershell(ssm, instance, script, timeout=timeout + 300)
    result: dict[str, Any] = json.loads(output.lstrip("\ufeff").strip())
    return result


def stage_files(
    run: Callable[[str], str],
    region: str,
    bucket: str,
    user: StandardUser,
    prefixes: tuple[str, ...] = ("msi", "documents", "pi"),
) -> None:
    """Copy the uploads to the instance; the user reads them, writes ``out``."""
    lines = [
        "$ErrorActionPreference = 'Stop'",
        rf"New-Item -ItemType Directory -Force -Path {WORK}\tasks, {WORK}\out "
        "| Out-Null",
    ]
    for prefix in prefixes:
        lines.append(
            f"Read-S3Object -BucketName '{bucket}' -KeyPrefix '{prefix}/' "
            rf"-Folder '{WORK}\{prefix}' -Region '{region}' | Out-Null"
        )
    # A failed icacls would leave the user without the files: try again, then
    # fail with what it printed.
    lines += [
        "function Grant-Access($arguments) {",
        "  # A line on stderr would stop the script before the exit code is read.",
        "  $ErrorActionPreference = 'Continue'",
        "  foreach ($try in 1..5) {",
        "    $printed = & icacls @arguments 2>&1 | Out-String",
        "    if ($LASTEXITCODE -eq 0) { return }",
        "    Start-Sleep -Seconds 15",
        "  }",
        "  throw \"icacls $($arguments -join ' ') failed: $printed\"",
        "}",
        rf"Grant-Access @('{WORK}', '/grant', '{user.name}:(OI)(CI)RX', '/T', '/Q')",
        rf"Grant-Access @('{WORK}\out', '/grant', '{user.name}:(OI)(CI)M', '/Q')",
        rf"(Get-ChildItem -Recurse -File {WORK}).Count",
    ]
    run("\n".join(lines))


# Windows loads the DLLs of AppInit_DLLs into each program that starts and uses
# user32.dll, before the program runs: the old msvcp140.dll then comes first,
# as when an endpoint agent injects its own (#148).
OLD_RUNTIME = rf"{WORK}\old\msvcp140.dll"
_APPINIT = r"HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Windows"
INJECT = (
    "$ErrorActionPreference = 'Stop'\n"
    f"$key = '{_APPINIT}'\n"
    f"Set-ItemProperty -Path $key -Name AppInit_DLLs -Value '{OLD_RUNTIME}'\n"
    "Set-ItemProperty -Path $key -Name LoadAppInit_DLLs -Value 1 -Type DWord\n"
    "Set-ItemProperty -Path $key -Name RequireSignedAppInit_DLLs -Value 0 "
    "-Type DWord\n"
    # Secure Boot turns AppInit_DLLs off: say it, to explain a miss.
    'try { "secure boot: $(Confirm-SecureBootUEFI)" } catch {\n'
    '  "secure boot: unknown, $($_.Exception.Message)"\n'
    "}\n"
)
EJECT = (
    "$ErrorActionPreference = 'Stop'\n"
    f"$key = '{_APPINIT}'\n"
    "Set-ItemProperty -Path $key -Name LoadAppInit_DLLs -Value 0 -Type DWord\n"
    "Set-ItemProperty -Path $key -Name AppInit_DLLs -Value ''\n"
)

# The installed command says on stderr where its msvcp140.dll comes from.
INJECT_PROBE = _ps(
    _EXE
    + """
$ErrorActionPreference = 'Continue'
$printed = & $exe config 2>&1 | ForEach-Object { "$_" }
$result.warning = (@($printed) | Where-Object { $_ -match 'msvcp140.dll is loaded' }) `
  -join ' '
"""
)


def _same_folder(left: str, right: str) -> bool:
    return left.rstrip("\\").lower() == right.rstrip("\\").lower()


# Pi takes AWS credentials from the environment, not from the metadata service
# of the instance, so the task reads those of the instance role there.
_PI = r"""
$service = 'http://169.254.169.254/latest'
$token = Invoke-RestMethod -Method Put -Uri "$service/api/token" `
  -Headers @{ 'X-aws-ec2-metadata-token-ttl-seconds' = '3600' }
$headers = @{ 'X-aws-ec2-metadata-token' = $token }
$roles = "$service/meta-data/iam/security-credentials/"
$role = Invoke-RestMethod -Uri $roles -Headers $headers
$keys = Invoke-RestMethod -Uri "$roles$role" -Headers $headers
$env:AWS_ACCESS_KEY_ID = $keys.AccessKeyId
$env:AWS_SECRET_ACCESS_KEY = $keys.SecretAccessKey
$env:AWS_SESSION_TOKEN = $keys.Token
$env:AWS_REGION = '@REGION@'
$env:PI_OFFLINE = '1'
try { [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false } catch { }
$target = Join-Path $env:LOCALAPPDATA 'Programs\pi'
$pi = Join-Path $target 'pi.exe'
Set-Location '@WORK@\out'

# Run one prompt and keep the tools it called and its last answer: Pi prints
# one JSON event per line, and exits with 0 even when the answer is no use.
function Invoke-Pi($name, $prompt, $options) {
  $ErrorActionPreference = 'Continue'
  $errors = "@WORK@\out\$name.pi.log"
  $common = @('-p', '--mode', 'json', '--no-session', '--no-context-files',
    '--no-skills', '--no-approve', '--model', 'amazon-bedrock/@MODEL@')
  $lines = @($null | & $pi @common @options $prompt 2> $errors)
  $seen = [ordered]@{ exit = $LASTEXITCODE; answer = ''; error = ''; tools = @() }
  foreach ($line in $lines) {
    if ($line -notmatch '"type":"(tool_execution_end|message_end)"') { continue }
    try { $entry = $line | ConvertFrom-Json } catch { continue }
    if ($entry.type -eq 'tool_execution_end') {
      if (-not $entry.isError) { $seen.tools += $entry.toolName }
    } elseif ($entry.message.role -eq 'assistant') {
      $seen.answer = (@($entry.message.content) | ForEach-Object { $_.text }) -join ''
      $seen.error = "$($entry.message.errorMessage)"
    }
  }
  $seen.stderr_tail = (@(Get-Content $errors) | Select-Object -Last 20) -join "`n"
  return $seen
}
"""

_PI_SETUP = r"""
Expand-Archive -Path '@WORK@\pi\@ZIP@' -DestinationPath $target -Force
$result.version = (& $pi --version | Out-String).Trim()
$result.prompt = Invoke-Pi 'setup' 'Reply with the single word: ready' `
  @('--no-tools', '--no-mcp')
"""

# The database of the MCP check is indexed already. `pi mcp list` starts the
# server once, and Pi waits only 10 seconds for it before the first prompt: ask
# again when the model answered without the tool.
_AGENT = r"""
$folder = Join-Path $env:LOCALAPPDATA '@FOLDER@'
$agent = Join-Path $env:USERPROFILE '.pi\agent'
New-Item -ItemType Directory -Force -Path $agent | Out-Null
$server = [ordered]@{
  command = (Join-Path $folder 'duckdb-vectors.exe')
  args = @('mcp', '--index', '@WORK@\documents', '--database', '@WORK@\out\mcp.duckdb')
  timeout = 300
  exposure = 'direct'
  description = 'Search the local documents'
}
$config = @{ mcpServers = @{ documents = $server } } | ConvertTo-Json -Depth 6
[IO.File]::WriteAllText((Join-Path $agent 'mcp.json'), $config)
$result.servers = (& $pi mcp list | Out-String).Trim()
foreach ($attempt in 1..3) {
  $result.attempts = $attempt
  $result.prompt = Invoke-Pi 'agent' '@QUESTION@' @('--tools', '@TOOL@')
  if ($result.prompt.tools.Count -gt 0) { break }
}
"""


def _pi_ps(text: str, region: str, model: str) -> str:
    for placeholder, value in (
        ("@REGION@", region),
        ("@MODEL@", model),
        ("@WORK@", WORK),
        ("@ZIP@", PI_ZIP),
        ("@FOLDER@", INSTALL_FOLDER),
        ("@QUESTION@", QUESTION),
        ("@TOOL@", PI_TOOL),
    ):
        text = text.replace(placeholder, value)
    return text


def pi_script(region: str, model: str) -> str:
    """Unpack Pi, start it, and get one answer from Bedrock without any tool."""
    return _pi_ps(_PI + _PI_SETUP, region, model)


def agent_script(region: str, model: str) -> str:
    """Declare the installed MCP server to Pi, and ask about the documents."""
    return _pi_ps(_PI + _AGENT, region, model)


def install_problems(install: dict[str, Any], path: dict[str, Any]) -> list[str]:
    """What went wrong with the install as the standard user, if anything."""
    if not install.get("ok"):
        return [f"install failed: {install.get('error')}"]
    problems = []
    folder = str(install.get("folder", ""))
    if install.get("elevated"):
        problems.append("the install ran elevated, not as a standard user")
    if install.get("exit_code") != 0:
        problems.append(
            f"msiexec exited with {install.get('exit_code')}"
            + (
                f"; from its log:\n{install['log_tail']}"
                if install.get("log_tail")
                else ""
            )
        )
    if not install.get("installed"):
        problems.append(f"no duckdb-vectors.exe in {folder}")
    entries = str(install.get("user_path") or "").split(";")
    if not any(_same_folder(entry, folder) for entry in entries):
        problems.append(f"{folder} is not on the user PATH")
    if not path.get("ok"):
        problems.append(f"duckdb-vectors is not found: {path.get('error')}")
        return problems
    command = str(path.get("command", ""))
    if not _same_folder(command.rsplit("\\", 1)[0], folder):
        problems.append(f"duckdb-vectors resolves to {command}, outside {folder}")
    if not path.get("help_ok"):
        problems.append("duckdb-vectors --help failed")
    return problems


def _ranked(seen: dict[str, Any]) -> list[str]:
    """The file names of the top 3 hits, or of the top hit alone."""
    sources = seen.get("sources") or [_first(seen.get("top"))]
    return [_basename(str(source)) for source in sources[:3]]


def _first(value: Any) -> str:
    """The first item of a list, or the value as a string; empty for none."""
    if isinstance(value, list):
        value = value[0] if value else ""
    return "" if value is None else str(value)


def _basename(path: str) -> str:
    return re.split(r"[\\/]", path)[-1]


def _on_path(folder: str, user_path: str | None) -> bool:
    return any(_same_folder(entry, folder) for entry in (user_path or "").split(";"))


def offline_problems(result: dict[str, Any]) -> list[str]:
    """What shows that the installed command could reach the network."""
    if not result.get("ok"):
        return [f"offline check failed: {result.get('error')}"]
    problems = []
    if result.get("config_exit") != 0:
        problems.append(f"config exited with {result.get('config_exit')}")
    if result.get("offline") is not True:
        problems.append(f"offline is {result.get('offline')}, not true")
    elif result.get("offline_origin") != "default":
        problems.append(
            f"offline comes from {result.get('offline_origin')}, not the default"
        )
    models = str(result.get("models_folder") or "")
    folder = str(result.get("folder", ""))
    if not models.lower().startswith(folder.rstrip("\\").lower() + "\\"):
        problems.append(f"models_folder is {models}, outside {folder}")
    if result.get("huggingface") == "reachable":
        problems.append("huggingface.co is reachable: the network is not closed")
    return problems


def search_problems(result: dict[str, Any]) -> list[str]:
    """Which model did not rank the scanned PDF first."""
    if not result.get("ok"):
        return [f"search failed: {result.get('error')}"]
    problems = []
    models = result.get("models") or {}
    for name in MODELS:
        seen = models.get(name)
        if not seen:
            problems.append(f"{name}: not searched")
        elif seen.get("index_exit") != 0:
            problems.append(
                f"{name}: index exited with {seen.get('index_exit')}"
                + _output(seen.get("output_tail"))
            )
        elif seen.get("search_exit") != 0:
            problems.append(
                f"{name}: search exited with {seen.get('search_exit')}"
                + _output(seen.get("output_tail"))
            )
        elif not _first(seen.get("top")):
            problems.append(f"{name}: no hit for '{QUERY}'")
        elif EXPECT not in (ranked := _ranked(seen)):
            problems.append(f"{name}: {EXPECT} is not in the top 3: {ranked}")
    return problems


def _output(tail: Any) -> str:
    """The end of what a command printed, to append to a problem."""
    return f"; it printed:\n{tail}" if tail else ""


def mcp_problems(result: dict[str, Any]) -> list[str]:
    """What the MCP client could not do with the local server."""
    if not result.get("ok"):
        return [
            f"MCP client failed: {result.get('error')}"
            + _output(result.get("stderr_tail"))
        ]
    problems = []
    if "search" not in (result.get("tools") or []):
        problems.append("the server offers no search tool")
    if result.get("indexing") != "idle":
        problems.append(f"indexing ended {result.get('indexing')}, not idle")
    flat: list[Any] = []
    for source in result.get("sources") or []:
        flat += source if isinstance(source, list) else [source]
    sources = [_basename(str(source)) for source in flat]
    if EXPECT not in sources:
        problems.append(f"no MCP search hit from {EXPECT}: {sources}")
    return problems


def _prompt_problem(prompt: dict[str, Any]) -> str:
    """Why a prompt of Pi gave no answer, or an empty string."""
    if prompt.get("exit") == 0 and not prompt.get("error") and prompt.get("answer"):
        return ""
    detail = f": {prompt['error']}" if prompt.get("error") else ""
    return f"gave no answer, exit {prompt.get('exit')}{detail}" + _output(
        prompt.get("stderr_tail")
    )


def pi_problems(result: dict[str, Any]) -> list[str]:
    """Why Pi alone does not work on the instance."""
    if not result.get("ok"):
        return [f"Pi failed: {result.get('error')}"]
    if not result.get("version"):
        return ["Pi prints no version"]
    problem = _prompt_problem(result.get("prompt") or {})
    return [f"Pi {problem}"] if problem else []


def agent_problems(result: dict[str, Any]) -> list[str]:
    """Why Pi did not answer from the documents through the MCP server."""
    if not result.get("ok"):
        return [f"agent failed: {result.get('error')}"]
    prompt = result.get("prompt") or {}
    problem = _prompt_problem(prompt)
    if problem:
        return [f"agent {problem}"]
    answer = str(prompt.get("answer"))
    if PI_TOOL not in (prompt.get("tools") or []):
        servers = result.get("servers")
        return [f"agent did not call {PI_TOOL}: {answer}; servers: {servers}"]
    missing = [word for word in (*ANSWER, EXPECT) if word not in answer.lower()]
    if missing:
        return [f"agent answer lacks {', '.join(missing)}: {answer}"]
    return []


def inject_problems(result: dict[str, Any]) -> list[str]:
    """Why the old runtime did not reach the installed command."""
    if not result.get("ok"):
        return [f"injection failed: {result.get('error')}"]
    warning = str(result.get("warning") or "")
    if rf"{WORK}\old".lower() not in warning.lower():
        seen = warning or "no warning"
        return [
            f"the old msvcp140.dll was not injected: {seen}; "
            f"secure boot: {result.get('secure_boot')}"
        ]
    return []


def uninstall_problems(result: dict[str, Any]) -> list[str]:
    """What the silent uninstall left behind."""
    if not result.get("ok"):
        return [f"uninstall failed: {result.get('error')}"]
    problems = []
    folder = str(result.get("folder", ""))
    if result.get("exit_code") != 0:
        problems.append(
            f"msiexec /x exited with {result.get('exit_code')}"
            + (
                f"; from its log:\n{result['log_tail']}"
                if result.get("log_tail")
                else ""
            )
        )
    if result.get("folder_exists"):
        problems.append(f"{folder} still exists after the uninstall")
    if _on_path(folder, result.get("user_path")):
        problems.append(f"{folder} is still on the user PATH")
    return problems


def run_checks(
    session: Any, region: str, resources: Resources, args: argparse.Namespace
) -> dict[str, Any]:
    """Run the checks on the instance and return what each one saw.

    A failed install stops the run. Once installed, every check runs and the
    MSI is uninstalled last, whatever happened; all problems are raised at once.
    """
    assert resources.instance and resources.bucket
    instance = resources.instance
    ssm = session.client("ssm", region_name=region)
    _say("waiting for Systems Manager on the instance")
    _wait_for_ssm(ssm, instance, ec2=session.client("ec2", region_name=region))
    user = create_standard_user(ssm, instance)
    _say(f"standard user {user.name} ready")
    _say(f"restarting to log {user.name} on at the console")
    log_on_user(ssm, instance, user)
    _say(f"{user.name} is logged on")
    old_runtime = getattr(args, "old_runtime", None)
    stage_files(
        lambda script: run_powershell(ssm, instance, script),
        region,
        resources.bucket,
        user,
        ("msi", "documents", "pi", "old")
        if old_runtime
        else ("msi", "documents", "pi"),
    )

    def check(name: str, body: str, timeout: int = 1800) -> dict[str, Any]:
        _say(f"{name}: running as {user.name}")
        return run_as_user(ssm, instance, user, name, body, timeout)

    def check_pi() -> tuple[dict[str, Any], list[str]]:
        pi = check("pi", pi_script(region, args.bedrock_model))
        return pi, pi_problems(pi)

    if args.pi_only:
        pi, problems = check_pi()
        if problems:
            raise RuntimeError("; ".join(problems))
        return {"standard_user": user.name, "pi": pi}

    install = check("install", INSTALL)
    path = check("path", PATH_CHECK)
    problems = install_problems(install, path)
    if problems:
        raise RuntimeError("; ".join(problems))
    results: dict[str, Any] = {
        "standard_user": user.name,
        "install": {
            "exit_code": install["exit_code"],
            "folder": install["folder"],
            "command": path["command"],
        },
    }
    try:
        if old_runtime:
            _say(f"injecting {OLD_RUNTIME} into every program that starts")
            boot = run_powershell(ssm, instance, INJECT).strip()
            inject = {**check("inject", INJECT_PROBE), "secure_boot": boot}
            problems += inject_problems(inject)
            results["inject"] = {
                key: inject.get(key) for key in ("warning", "secure_boot")
            }
        offline = check("offline", OFFLINE)
        problems += offline_problems(offline)
        results["offline"] = {
            key: offline.get(key) for key in ("offline", "models_folder", "huggingface")
        }
        search = check("search", SEARCH, timeout=3600)
        problems += search_problems(search)
        results["search"] = search.get("models", {})
        mcp = check("mcp", MCP_CLIENT)
        problems += mcp_problems(mcp)
        results["mcp"] = {key: mcp.get(key) for key in ("indexing", "sources")}
        results["pi"], pi_found = check_pi()
        problems += pi_found
        if not pi_found:
            agent = check("agent", agent_script(region, args.bedrock_model))
            problems += agent_problems(agent)
            results["agent"] = agent
    finally:
        if old_runtime:
            run_powershell(ssm, instance, EJECT)
        uninstall = check("uninstall", UNINSTALL)
        problems += uninstall_problems(uninstall)
        results["uninstall"] = {
            key: uninstall.get(key) for key in ("exit_code", "folder_exists")
        }
    for name in ("inject", "offline", "search", "mcp", "pi", "agent", "uninstall"):
        if name in results:
            _say(f"{name}: seen")
    if problems:
        raise RuntimeError("; ".join(problems))
    return results


def validate(session: Any, args: argparse.Namespace) -> int:
    """Provision, check, and always tear down; return the exit status."""
    run_id = new_run_id()
    _say(f"run {run_id}")
    resources = Resources()
    try:
        resources = provision(
            session,
            args.region,
            run_id,
            args.msi,
            args.documents,
            args.pi_bundle,
            args.old_runtime,
        )
        results = run_checks(session, args.region, resources, args)
        print(json.dumps({"run": run_id, "checks": results}, indent=2))
        return 0
    except Exception as error:  # noqa: BLE001 - report, then tear down
        _say(f"FAIL: {error}")
        return 1
    finally:
        _say("tearing down")
        teardown(session, args.region, resources)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.validate_windows_ec2", description=__doc__
    )
    parser.add_argument("--msi", type=Path, help="the MSI to check")
    parser.add_argument("--region", required=True, help="the AWS region")
    parser.add_argument("--bedrock-model", help="the Bedrock model that Pi uses")
    parser.add_argument(
        "--pi-bundle",
        type=Path,
        help=f"a folder that holds {PI_ZIP}, from a release of Pi",
    )
    parser.add_argument(
        "--pi-only", action="store_true", help="check Pi alone, without an MSI"
    )
    parser.add_argument(
        "--old-runtime",
        type=Path,
        help="a folder with an old msvcp140.dll, to inject into every program",
    )
    parser.add_argument(
        "--documents",
        type=Path,
        default=DOCUMENTS,
        help="a folder of PDF files (default: fixtures/pdf)",
    )
    parser.add_argument(
        "--cleanup",
        metavar="RUN_ID",
        help="remove what a run left, or every run of the region with 'all'",
    )
    args = parser.parse_args(argv)
    if not args.cleanup:
        missing = [
            option
            for option, value in (
                ("--msi", args.msi or args.pi_only),
                ("--bedrock-model", args.bedrock_model),
                ("--pi-bundle", args.pi_bundle),
            )
            if not value
        ]
        if missing:
            parser.error(f"missing {', '.join(missing)}")
        # Check the files before anything is created on AWS: an empty MSI
        # from the Makefile becomes Path("."), which is not a file.
        if args.pi_only:
            args.msi = None
        elif not args.msi.is_file():
            parser.error(f"--msi {args.msi} is not a file")
        if not args.pi_bundle.is_dir():
            parser.error(f"--pi-bundle {args.pi_bundle} is not a folder")
        if not (args.pi_bundle / PI_ZIP).is_file():
            parser.error(f"--pi-bundle {args.pi_bundle} holds no {PI_ZIP}")
        if args.old_runtime and not (args.old_runtime / "msvcp140.dll").is_file():
            parser.error(f"--old-runtime {args.old_runtime} holds no msvcp140.dll")
        if not any(args.documents.glob("*.pdf")):
            parser.error(f"--documents {args.documents} holds no PDF file")
    return args


def main(argv: list[str] | None = None, session: Any = None) -> int:
    args = parse_args(argv)
    if session is None:
        import boto3

        session = boto3.Session(region_name=args.region)
    if args.cleanup:
        runs = cleanup(session, args.region, args.cleanup)
        _say(f"cleaned up {len(runs)} run(s)")
        return 0
    return validate(session, args)


if __name__ == "__main__":
    sys.exit(main())
