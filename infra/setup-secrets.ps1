# One-time setup: generate the API token for POST /check and /track and store it in SSM
# Parameter Store (SecureString, standard tier: free).
# With Claude Platform on AWS no Anthropic key is needed. Pass -WithAnthropicKey only if you
# use a regular Anthropic API key instead; it is read from a hidden prompt.
# Usage: .\infra\setup-secrets.ps1 [-Profile admin] [-Region us-east-1] [-WithAnthropicKey]
param(
    [string]$Profile = $env:AWS_PROFILE,
    [string]$Region = "us-east-1",
    [switch]$WithAnthropicKey
)
$ErrorActionPreference = "Stop"
$aws = @("--region", $Region)
if ($Profile) { $aws += @("--profile", $Profile) }

if ($WithAnthropicKey) {
    $secure = Read-Host "Anthropic API key (input hidden)" -AsSecureString
    $key = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
    if (-not $key) { throw "No key entered." }
    aws ssm put-parameter --name /geo-gate/anthropic-api-key --type SecureString --overwrite --value $key @aws | Out-Null
    Write-Host "Saved /geo-gate/anthropic-api-key."
}

$bytes = New-Object byte[] 32
[Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
$token = [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
aws ssm put-parameter --name /geo-gate/api-token --type SecureString --overwrite --value $token @aws | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Could not save the token to SSM." }

Write-Host "Saved /geo-gate/api-token. Your API token (for POST /check and /track):"
Write-Host $token
