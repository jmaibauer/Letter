# Launches the Letter Writing Agent app and keeps it running, restarting it
# if it ever crashes. Intended to be run by the "Letter Writing Agent"
# scheduled task (triggered at logon), not run directly.

Set-Location "C:\Users\john\Desktop\Letter Writing Agent"

while ($true) {
    & ".\.venv\Scripts\streamlit.exe" run app.py --server.port 8501 --server.address 0.0.0.0 --server.headless true 2>&1 |
        Out-File -FilePath "logs\server.log" -Append -Encoding utf8
    Add-Content -Path "logs\server.log" -Value "$(Get-Date -Format o) -- streamlit exited, restarting in 5s" -Encoding utf8
    Start-Sleep -Seconds 5
}
