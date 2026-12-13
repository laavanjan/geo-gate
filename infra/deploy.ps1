# Usage: .\infra\deploy.ps1 [-Profile console] [-Region us-east-1] [-Site sc-domain:example.com]
param(
    [string]$Profile = $env:AWS_PROFILE,
    [string]$Region = "us-east-1",
    [string]$Stack = "content-loop",
    [string]$Site = "",
    [string]$BaseUrl = "",
    [string]$AlertEmail = ""
)
$ErrorActionPreference = "Stop"
$aws = @("--region", $Region)
if ($Profile) { $aws += @("--profile", $Profile) }
$account = aws sts get-caller-identity --query Account --output text @aws
$artifacts = "content-loop-artifacts-$account-$Region"
aws s3api head-bucket --bucket $artifacts @aws 2>$null
if ($LASTEXITCODE -ne 0) {
    if ($Region -eq "us-east-1") { aws s3api create-bucket --bucket $artifacts @aws | Out-Null }
    else { aws s3api create-bucket --bucket $artifacts --create-bucket-configuration LocationConstraint=$Region @aws | Out-Null }
    aws s3api put-public-access-block --bucket $artifacts --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true @aws
    aws s3api put-bucket-tagging --bucket $artifacts --tagging "TagSet=[{Key=Project,Value=content-loop}]" @aws
}
python infra/build_lambda.py
aws cloudformation package --template-file infra/template.yaml --s3-bucket $artifacts --output-template-file build/packaged.yaml @aws
aws cloudformation deploy --template-file build/packaged.yaml --stack-name $Stack --capabilities CAPABILITY_IAM `
    --tags Project=content-loop --no-fail-on-empty-changeset @aws `
    --parameter-overrides Site=$Site BaseUrl=$BaseUrl AlertEmail=$AlertEmail
