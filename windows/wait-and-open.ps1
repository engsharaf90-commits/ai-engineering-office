# Waits until the dashboard answers, then opens it in the browser.
Write-Host "  Waiting for the office to be ready..."
for ($i = 0; $i -lt 90; $i++) {
    try {
        $r = Invoke-WebRequest -Uri "http://localhost:3000/login" -UseBasicParsing -TimeoutSec 5
        if ($r.StatusCode -eq 200) { Start-Process "http://localhost:3000"; exit 0 }
    } catch { }
    Start-Sleep -Seconds 5
}
Write-Host "  The dashboard is taking longer than usual. Try opening http://localhost:3000 in a minute."
