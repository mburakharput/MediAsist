# Bounded, observable image preparation on the disposable CI VM only.
param([int]$TimeoutMinutes = 60, [string]$Image = 'mcr.microsoft.com/windows/server@sha256:7a15615ebaa86fc085707866747b8806d457ab939a97c98c5af50e6c34b4a5d2')
$ErrorActionPreference = 'Stop'
$pull = $null
try {
    py -3.13 packaging/ci_environment.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if ($TimeoutMinutes -lt 1 -or $TimeoutMinutes -gt 90) { throw 'Invalid image preparation timeout' }
    if ($Image -ne 'mcr.microsoft.com/windows/server@sha256:7a15615ebaa86fc085707866747b8806d457ab939a97c98c5af50e6c34b4a5d2') { throw 'Only the reviewed Microsoft Windows image is allowed' }
    $directory = Join-Path $PWD 'ci-diagnostics'
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
    $stdout = Join-Path $directory 'docker-pull.stdout.log'
    $stderr = Join-Path $directory 'docker-pull.stderr.log'
    $samples = Join-Path $directory 'docker-pull-resources.jsonl'
    $started = [DateTime]::UtcNow
    $pull = Start-Process -FilePath 'docker.exe' -ArgumentList @('pull',$Image) -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
    $null = $pull.Handle
    do {
        $elapsed = [DateTime]::UtcNow - $started
        $disk = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='C:'"
        $processes = @(Get-Process -Name dockerd,vmcompute,vmwp -ErrorAction SilentlyContinue | Select-Object ProcessName,Id,CPU,WorkingSet64)
        $sample = [ordered]@{ utc=[DateTime]::UtcNow.ToString('o'); elapsed_seconds=[int]$elapsed.TotalSeconds; free_bytes=$disk.FreeSpace; processes=$processes }
        $json = $sample | ConvertTo-Json -Depth 4 -Compress
        $json | Add-Content -LiteralPath $samples -Encoding UTF8
        Write-Host ('Image preparation: ' + $json)
        foreach ($log in @($stdout,$stderr)) {
            if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log -Tail 3 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host $_ } }
        }
        if ($disk.FreeSpace -lt 2GB) { throw 'Disposable runner disk has less than 2 GiB free during image preparation' }
        if ($elapsed.TotalMinutes -ge $TimeoutMinutes) { throw 'Image preparation exceeded its bounded timeout; resource samples and pull logs were saved' }
        if (-not $pull.HasExited) { $null = $pull.WaitForExit(30000) }
    } while (-not $pull.HasExited)
    $pull.WaitForExit()
    foreach ($log in @($stdout,$stderr)) { Get-Content -LiteralPath $log -Tail 15 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host $_ } }
    $code = $pull.ExitCode
    if ($null -eq $code) { throw 'Docker pull did not provide a verifiable exit code' }
    exit $code
} catch {
    Write-Host $_
    # Terminate only the docker pull client started by this script. The disposable
    # runner owns its daemon; never stop other processes or change host services.
    if ($null -ne $pull -and -not $pull.HasExited) { $pull.Kill(); $pull.WaitForExit(10000) | Out-Null }
    exit 1
}
