# Creates .env with a random secret key and a random CEO password (first run only).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$example = Join-Path $root ".env.example"
$envFile = Join-Path $root ".env"
function New-Secret([int]$bytes) {
    $b = New-Object byte[] $bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    return ([Convert]::ToBase64String($b) -replace '[+/=]', '')
}
$secret = New-Secret 48
$password = "Office-" + (New-Secret 9)
$text = [IO.File]::ReadAllText($example)
$text = $text -replace '(?m)^SECRET_KEY=.*$', "SECRET_KEY=$secret"
$text = $text -replace '(?m)^BOOTSTRAP_CEO_PASSWORD=.*$', "BOOTSTRAP_CEO_PASSWORD=$password"
[IO.File]::WriteAllText($envFile, $text, (New-Object System.Text.UTF8Encoding($false)))
$note = "AI Engineering Office - first login`r`nEmail: ceo@office.local`r`nPassword: $password`r`n`r`nChange the password after the first login (Settings > My account), then delete this file.`r`n"
[IO.File]::WriteAllText((Join-Path $root "CEO-LOGIN.txt"), $note, (New-Object System.Text.UTF8Encoding($false)))
Write-Host ""
Write-Host "  Your first login (also saved in CEO-LOGIN.txt):" -ForegroundColor Green
Write-Host "    Email:    ceo@office.local"
Write-Host "    Password: $password"
Write-Host ""
