param(
    [ValidateRange(1, 65535)][int]$Port = 8765,
    [string]$Database = ''
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$taskPython = Get-Command py -ErrorAction SilentlyContinue
$taskPrefix = @('-3')
if ($null -eq $taskPython) {
    $taskPython = Get-Command python -ErrorAction Stop
    $taskPrefix = @()
}
& $taskPython.Source @taskPrefix -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11+ is required by this launcher.' }
$taskArgs = @('server.py', '--port', [string]$Port)
if ($Database) { $taskArgs += @('--database', $Database) }
Write-Host "Starting local synthetic bank: http://127.0.0.1:$Port/"
Write-Host 'No real funds. Ctrl+C stops the service.'
& $taskPython.Source @taskPrefix @taskArgs
exit $LASTEXITCODE
