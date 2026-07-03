# Start AI-Scrapy web UI (default port 8080 to avoid conflicts)
$Port = if ($args[0]) { $args[0] } else { 8080 }
$Root = $PSScriptRoot

Set-Location $Root
& "$Root\.venv\Scripts\python.exe" -m uvicorn webapp.main:app --reload --host 127.0.0.1 --port $Port
