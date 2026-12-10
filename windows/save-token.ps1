# Saves the Claude sign-in token into .env (CLAUDE_CODE_OAUTH_TOKEN).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root ".env"
$token = (Read-Host "  Paste the token here and press Enter").Trim()
if (-not $token.StartsWith("sk-ant-")) {
    Write-Host "  That does not look like a Claude token (it should start with sk-ant-). Nothing was saved." -ForegroundColor Red
    exit 1
}
$text = [IO.File]::ReadAllText($envFile)
if ($text -match '(?m)^CLAUDE_CODE_OAUTH_TOKEN=') {
    $text = $text -replace '(?m)^CLAUDE_CODE_OAUTH_TOKEN=.*$', "CLAUDE_CODE_OAUTH_TOKEN=$token"
} else {
    $text = $text.TrimEnd() + "`r`nCLAUDE_CODE_OAUTH_TOKEN=$token`r`n"
}
[IO.File]::WriteAllText($envFile, $text, (New-Object System.Text.UTF8Encoding($false)))
Write-Host "  Token saved." -ForegroundColor Green
