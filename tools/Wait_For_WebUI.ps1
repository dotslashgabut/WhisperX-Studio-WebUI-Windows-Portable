param(
    [int]$TimeoutSeconds = 180
)

$uiUrl = 'http://127.0.0.1:8765/'
$healthUrl = 'http://127.0.0.1:8765/api/health'
$deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
$lastMessage = Get-Date

while ([DateTime]::UtcNow -lt $deadline) {
    try {
        $response = Invoke-WebRequest -Uri $healthUrl -UseBasicParsing -TimeoutSec 3 -ErrorAction Stop
        if ($response.StatusCode -eq 200) {
            Write-Host ''
            Write-Host 'WhisperX API health check passed.' -ForegroundColor Green
            Start-Process $uiUrl
            exit 0
        }
    }
    catch {
        # Server is still importing dependencies or initializing its ASGI app.
    }

    if (((Get-Date) - $lastMessage).TotalSeconds -ge 10) {
        Write-Host 'Still waiting for WhisperX API startup...' -ForegroundColor DarkYellow
        $lastMessage = Get-Date
    }
    Start-Sleep -Seconds 1
}

Write-Host ''
Write-Host "Timed out after $TimeoutSeconds seconds waiting for $healthUrl" -ForegroundColor Red
exit 1
