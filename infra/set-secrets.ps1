# Stores the API keys in SSM Parameter Store (SecureString) under /content-loop/, tagged
# Project=content-loop. Each value is typed at a hidden prompt; press Enter to skip one.
# Usage: .\infra\set-secrets.ps1 [-Profile console] [-Region us-east-1]
param([string]$Profile = $env:AWS_PROFILE, [string]$Region = "us-east-1")
$ErrorActionPreference = "Stop"
$aws = @("--region", $Region)
if ($Profile) { $aws += @("--profile", $Profile) }

$secrets = [ordered]@{
    "gsc-client-id"     = "Google OAuth client id (Desktop app)"
    "gsc-client-secret" = "Google OAuth client secret"
    "gsc-refresh-token" = "Search Console refresh token (from infra/gsc_auth.py)"
    "serper-api-key"    = "Serper API key (serper.dev)"
    "openai-api-key"    = "OpenAI API key (embeddings)"
    "anthropic-api-key" = "Anthropic API key (drafting and anchors)"
}
foreach ($name in $secrets.Keys) {
    $secure = Read-Host -AsSecureString $secrets[$name]
    $plain = [System.Net.NetworkCredential]::new("", $secure).Password
    if (-not $plain) { Write-Host "  skipped $name"; continue }
    aws ssm put-parameter --name "/content-loop/$name" --type SecureString --value $plain --overwrite @aws | Out-Null
    aws ssm add-tags-to-resource --resource-type Parameter --resource-id "/content-loop/$name" --tags Key=Project,Value=content-loop @aws
    Write-Host "  stored /content-loop/$name"
}
