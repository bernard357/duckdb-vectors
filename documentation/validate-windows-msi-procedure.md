---
sidebar_label: Validate the Windows MSI
description: "Check the offline Windows MSI on a disposable EC2 instance with no internet access: a standard user installs it, indexes PDF files, and an agent reaches the MCP server."
---

# Validate the Windows MSI on an EC2 instance with no internet access

Check a release MSI on a Windows machine that looks like a locked-down corporate laptop: no internet access, no admin rights, and an agent that reaches the local MCP server. The release workflow already installs the MSI on a `windows-latest` runner, but there the agent is an admin and the network is open. This check runs on a disposable EC2 instance, before or after a release, and removes everything it created.

```mermaid
flowchart LR
    Laptop[your machine] -->|boto3| AWS
    subgraph AWS[AWS account, one region]
        Bucket[(temporary S3 bucket: MSI, PDFs, Pi)]
        subgraph VPC[VPC, private subnet, no internet egress]
            EC2[Windows Server 2022, t3.large, standard user]
        end
        EC2 -->|S3 gateway endpoint| Bucket
        EC2 -->|ssm, ssmmessages, ec2messages endpoints| SSM[Systems Manager]
        EC2 -->|bedrock-runtime endpoint| Bedrock[Amazon Bedrock]
    end
```

## What do you need? {#what-do-you-need}

- An AWS profile allowed to create a VPC, VPC endpoints, an IAM role and instance profile, an S3 bucket and an EC2 instance. Select it with `AWS_PROFILE`.
- Access, in the chosen region, to a Bedrock model that supports tool use. Pi calls it to drive the MCP server.
- The MSI to check: `duckdb-vectors-YY.MM.DD.msi` from a [release](https://github.com/bernard357/duckdb-vectors/releases), or one built locally.
- `pi-windows-x64.zip`, the standalone Windows build of the [Pi coding agent](https://github.com/earendil-works/pi/releases), in a folder of its own. It needs no Node.js, and its MCP client is built in. The instance has no internet access, so the script uploads this folder through the bucket.
- The development environment of this repository, after `make setup`.
- About 20 minutes of a `t3.large` Windows instance and of the VPC endpoints.

## Step 1: get the MSI {#step-1}

Download the MSI of the release to check, for example `duckdb-vectors-26.12.9.msi` for `v261209`:

```shell
$ gh release download v261209 --pattern "*.msi" --dir tmp/
```

Download Pi and compare its checksum with the one of the release:

```shell
$ gh release download v1.10.0 -R earendil-works/pi \
    --pattern pi-windows-x64.zip --pattern SHA256SUMS --dir tmp/pi-bundle
$ (cd tmp/pi-bundle && grep windows-x64 SHA256SUMS | shasum -a 256 -c -)
```

## Step 2: run the check {#step-2}

Run the script with the MSI, the region, the Bedrock model and the Pi folder:

```shell
$ AWS_PROFILE=sandbox uv run python -m scripts.validate_windows_ec2 \
    --msi tmp/duckdb-vectors-26.12.9.msi \
    --region eu-west-1 \
    --bedrock-model MODEL_ID \
    --pi-bundle tmp/pi-bundle
```

`make ping-windows-ec2 MODEL=MODEL_ID` runs the same command with the first MSI found in `tmp/`, the region `eu-west-1` and the Pi folder `tmp/pi-bundle`; set `MSI`, `REGION` or `PI` to change them.

To try another version of Pi or another model without an MSI, run `make ping-windows-ec2 PI_ONLY=1 MODEL=MODEL_ID`: Pi unpacks, starts and gets one answer from Bedrock, and the other checks are left out.

To check the MSI as an endpoint agent such as McAfee would run it, fetch an `msvcp140.dll` older than 14.40, then pass its folder. The script takes it from a wheel pinned on PyPI and checks its hash and its version:

```shell
$ uv run python -m scripts.prepare_windows_bundle --fetch-old-runtime tmp/old-runtime
$ make ping-windows-ec2 MODEL=MODEL_ID OLD_RUNTIME=tmp/old-runtime
```

After the install, the script registers that DLL in `AppInit_DLLs`, so that Windows loads it into every program that starts, before the program's own copy, as these agents do. The other checks then run with it, and the setting is removed before the uninstall.

The script prints the run ID and the instance ID first, so that you can find the resources in the console while it runs. It then:

1. Creates a VPC with one private subnet, a security group with no egress to the internet, the VPC endpoints, the IAM role, the bucket and the instance.
2. Uploads the MSI, the PDF files of `fixtures/pdf/` and the Pi folder to the bucket.
3. Creates a local standard user, restarts the instance to log that user on at the console, as on a laptop, and runs every check as a scheduled task in that session, not as `SYSTEM`. A task under a stored password would log on as a batch job, which Windows Installer refuses with error 1601. Before the restart, it sets the machine policy `DisableMSI` to `0`, the default of Windows 10 and 11: Windows Server blocks installs by non-administrators with error 1625, and EC2 offers no public Windows 10 or 11 image.
4. Tears everything down, even after a failed check.

## Step 3: read the result {#step-3}

The script prints one line per check, then a JSON summary, and exits with a non-zero status when a check fails:

| Check | Passes when |
| --- | --- |
| Install | `msiexec /qn` installs without admin rights, and `duckdb-vectors` is on the user `PATH` |
| Offline | `config` shows `offline` true from origin `default` and a `models_folder` inside the install folder, and `huggingface.co` cannot be reached |
| Search, potion | `index` then `search "ESRS alpha bravo" --top-k 3` returns `synthetic-scanned.pdf`; potion ranks it second over the four PDFs of `fixtures/pdf`, on any system |
| Search, EmbeddingGemma 2 | the same with `--embeddings huggingface:onnx-community/embeddinggemma-2-ONNX` |
| MCP client | a stdio client, written in PowerShell, starts `mcp --index`, calls `describe_database` until indexing ends `idle`, and gets `synthetic-scanned.pdf` from the `search` tool |
| Injection | with `OLD_RUNTIME` only: `duckdb-vectors config` warns that `msvcp140.dll` is loaded from `C:\validation\old`; Secure Boot turns `AppInit_DLLs` off, and the result then says so |
| Pi | Pi unpacks in the user's profile, prints its version, and gets an answer from Bedrock through the VPC endpoint |
| Agent | Pi starts the installed MCP server from its `mcp.json`, calls the `search` tool, and answers with the words `charlie delta echo` and the source `synthetic-scanned.pdf`, which the question does not give |
| Uninstall | `msiexec /x /qn` removes the install folder and the `PATH` entry |

The scanned PDF is read with the bundled OCR, so a pass also proves that RapidOCR and onnxruntime load on a clean Windows Server.

A failed install stops the run. Once the MSI is installed, every check runs and the uninstall comes last, whatever happened, so one run reports all the problems at once. The logs of `msiexec` stay in `C:\validation\out\` on the instance until teardown.

## Step 4: report on the release {#step-4}

Post the JSON summary on the release issue. Add what the run showed about SmartScreen and code signing: an unsigned MSI may install from a script but be blocked when a user double-clicks it, and that decides whether the release workflow needs a signing certificate.

## What does the script create? {#what-does-it-create}

| Resource | Why |
| --- | --- |
| VPC, private subnet, route table | an isolated network with no internet gateway and no NAT |
| Security group | HTTPS to the VPC endpoints only, no egress to the internet |
| Interface endpoints `ssm`, `ssmmessages`, `ec2messages` | Run Command reaches the instance without RDP |
| Interface endpoint `bedrock-runtime` | Pi reaches Bedrock without internet access |
| Gateway endpoint `s3` | the instance reads the MSI, the PDF files and the Pi folder |
| IAM role and instance profile | `AmazonSSMManagedInstanceCore`, read access to the bucket, and `bedrock:InvokeModel` only |
| S3 bucket | holds the uploads for the run |
| EC2 instance | Windows Server 2022 from the public SSM AMI parameter, `t3.large` |

Every resource carries the tag `duckdb-vectors:validation` with the run ID as its value.

## How do I clean up? {#clean-up}

The script removes everything it created at the end of a run, after a failure too. If the run was interrupted, for example by a closed terminal, delete what is left with the run ID that the script printed:

```shell
$ AWS_PROFILE=sandbox uv run python -m scripts.validate_windows_ec2 --region eu-west-1 --cleanup RUN_ID
```

Without a run ID, `--cleanup all` removes every resource that carries the tag in the region. To check by hand, filter on the tag key `duckdb-vectors:validation` in the [Tag Editor](https://console.aws.amazon.com/resource-groups/tag-editor) of the AWS console.

## Next steps {#next-steps}

- [Try it on Windows, offline](windows-offline-tutorial): what a user does with the MSI.
- [Developer workbook](developer-workbook): the release workflow and the other checks.
