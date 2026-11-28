# Build and deploy geo-gate to AWS with plain CloudFormation (no SAM CLI needed).
# Usage: .\infra\deploy.ps1 [-Profile admin] [-Region us-east-1] [-AlertEmail you@example.com]
param(
    [string]$Profile = $env:AWS_PROFILE,
    [string]$Region = "us-east-1",
    [string]$Stack = "geo-gate",
    [string]$AlertEmail = "",
    [string]$Model = "claude-opus-5-5",
    # none = model features off; anthropic = API key in SSM; aws = Claude Platform on AWS
    [ValidateSet("none", "anthropic", "aws")]
    [string]$Provider = "none",
    # Claude Platform on AWS workspace (wrkspc_...) in -Region, for -Provider aws.
    [string]$WorkspaceId = $env:ANTHROPIC_AWS_WORKSPACE_ID,
    # Optional CloudFormation service role (CI passes cfn-exec-geo-gate from github-oidc.yaml).
    [string]$CfnRoleArn = "",
    # Note shown at the top of the report (e.g. "GA4 data is synthetic sample data").
    [string]$ReportNotice = ""
)
if ($Provider -eq "aws" -and -not $WorkspaceId) { throw "-Provider aws needs -WorkspaceId wrkspc_..." }
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$aws = @("--region", $Region)
if ($Profile) { $aws += @("--profile", $Profile) }

$account = aws sts get-caller-identity --query Account --output text @aws
if ($LASTEXITCODE -ne 0) { throw "AWS credentials are not working. Run 'aws login' (or 'aws sso login') first." }

$required = @("/geo-gate/api-token")
if ($Provider -eq "anthropic") { $required += "/geo-gate/anthropic-api-key" }
foreach ($name in $required) {
    aws ssm get-parameter --name $name --query Parameter.Name --output text @aws *> $null
    if ($LASTEXITCODE -ne 0) { throw "SSM parameter $name is missing. Run .\infra\setup-secrets.ps1 first." }
}

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }
& $python (Join-Path $PSScriptRoot "build_lambda.py")
if ($LASTEXITCODE -ne 0) { throw "Build failed." }

$artifacts = "geo-gate-artifacts-$account-$Region"
aws s3api head-bucket --bucket $artifacts @aws *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Creating artifact bucket $artifacts"
    if ($Region -eq "us-east-1") { aws s3api create-bucket --bucket $artifacts @aws | Out-Null }
    else { aws s3api create-bucket --bucket $artifacts --create-bucket-configuration LocationConstraint=$Region @aws | Out-Null }
    aws s3api put-public-access-block --bucket $artifacts --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true @aws
}

$packaged = Join-Path $root "build\packaged.yaml"
aws cloudformation package --template-file (Join-Path $PSScriptRoot "template.yaml") --s3-bucket $artifacts --s3-prefix $Stack --output-template-file $packaged @aws | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Package failed." }

$params = @("Model=$Model", "Provider=$Provider", "WorkspaceId=$WorkspaceId", "ReportNotice=$ReportNotice")
if ($AlertEmail) { $params += "AlertEmail=$AlertEmail" }
$overrides = @("--parameter-overrides") + $params
if ($CfnRoleArn) { $overrides += @("--role-arn", $CfnRoleArn) }
aws cloudformation deploy --template-file $packaged --stack-name $Stack --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND --no-fail-on-empty-changeset @overrides @aws
if ($LASTEXITCODE -ne 0) { throw "Deploy failed. See: aws cloudformation describe-stack-events --stack-name $Stack" }

aws cloudformation describe-stacks --stack-name $Stack --query "Stacks[0].Outputs[].[OutputKey,OutputValue]" --output table @aws
