# Run acceptance in Microsoft's full API container, using only reviewed source.
$ErrorActionPreference = 'Stop'
try {
    py -3.13 packaging/ci_environment.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    py -3.13 packaging/restore_ci_overlay.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    py -3.13 packaging/prepare_vendor_tools.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    py -3.13 -m pip install -r requirements-build.txt
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $pythonHome = py -3.13 -c "import sys; print(sys.base_prefix)"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $pythonHome = $pythonHome.Trim()
    if ($pythonHome -ne 'C:\Python313') { throw 'Unexpected hosted Python location' }
    $scratch = Join-Path $PWD ('.ci-scratch-' + $env:CI_JOB_ID)
    if (Test-Path -LiteralPath $scratch) { throw 'Acceptance scratch directory already exists' }
    New-Item -ItemType Directory -Path $scratch | Out-Null
    $manifest = Get-Content packaging/github-ci-input-manifest.json -Raw | ConvertFrom-Json
    $paths = @($manifest.files.PSObject.Properties.Name)
    $paths += @('packaging/verify_ci_inputs.py','packaging/github-ci-input-manifest.json','packaging/ci_environment.py')
    $tools = Get-Content build-dependency.json -Raw | ConvertFrom-Json
    foreach ($relative in $tools.files.PSObject.Properties.Name) { $paths += ('paketleme/araclar/' + $relative) }
    foreach ($relative in ($paths | Sort-Object -Unique)) {
        if ($relative -match '(^|/)\.\.?(/|$)' -or $relative.Contains('\') -or [IO.Path]::IsPathRooted($relative)) { throw 'Unsafe acceptance input path' }
        $destination = Join-Path $scratch $relative
        New-Item -ItemType Directory -Path (Split-Path $destination) -Force | Out-Null
        Copy-Item -LiteralPath $relative -Destination $destination
    }
    # No checkout metadata, profiles, tokens, or host environment are mounted.
    $image = 'mcr.microsoft.com/windows/server:ltsc2022'
    & powershell -NoProfile -File packaging/pull_windows_image.ps1 -TimeoutMinutes 60
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $digests = docker image inspect --format '{{json .RepoDigests}}' $image
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $pinnedImage = @($digests | ConvertFrom-Json)[0]
    if ($pinnedImage -notmatch '^mcr\.microsoft\.com/windows/server@sha256:[0-9a-f]{64}$') { throw 'Unexpected Microsoft image digest' }
    New-Item -ItemType Directory ci-diagnostics -Force | Out-Null
    $digests | Set-Content ci-diagnostics/acceptance-image-digests.json
    $inner = @'
$ErrorActionPreference = 'Stop'
try {
    Set-Location C:\work
    $python = 'C:\Python313\python.exe'
    & $python packaging/ci_environment.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python packaging/verify_ci_inputs.py --manifest packaging/github-ci-input-manifest.json --report ci-diagnostics/source-inputs.json
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python packaging/qt_dll_diagnostics.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python -m unittest discover -s update_tests -v
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python packaging/pr_tests.py --all
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $compilerInstaller = Join-Path $env:TEMP 'innosetup-6.7.3.exe'
    Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/jrsoftware/issrc/releases/download/is-6_7_3/innosetup-6.7.3.exe' -OutFile $compilerInstaller
    if ((Get-FileHash -LiteralPath $compilerInstaller -Algorithm SHA256).Hash.ToLowerInvariant() -ne '9c73c3bae7ed48d44112a0f48e66742c00090bdb5bef71d9d3c056c66e97b732') { throw 'Inno Setup download checksum mismatch' }
    $signature = Get-AuthenticodeSignature -LiteralPath $compilerInstaller
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Pyrsys B\.V\.') { throw 'Inno Setup publisher signature mismatch' }
    $compilerDirectory = Join-Path $env:TEMP 'MediAsist-CI-Inno'
    $install = Start-Process -FilePath $compilerInstaller -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/DIR="' + $compilerDirectory + '"')) -WindowStyle Hidden -Wait -PassThru
    if ($install.ExitCode -ne 0) { exit $install.ExitCode }
    $env:INNO_COMPILER = Join-Path $compilerDirectory 'ISCC.exe'
    foreach ($step in @('build_windows.py','smoke_windows.py','upgrade_windows.py')) {
        & $python ('packaging/' + $step)
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    # Preserve the candidate before the patch test rebuilds with a test-only key.
    Copy-Item -LiteralPath release -Destination candidate-release -Recurse
    & $python packaging/patch_acceptance_windows.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host 'Source, frozen EXE, installer, reinstall and synthetic patch lifecycle all passed; publication remains blocked.'
    exit 0
} catch { Write-Host $_; exit 1 }
'@
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($inner))
    $arguments = @('run','--rm','--isolation=process','--mount',('type=bind,source=' + $pythonHome + ',target=C:\Python313,readonly'),'--mount',('type=bind,source=' + $scratch + ',target=C:\work'),'-w','C:\work')
    foreach ($name in @('GITLAB_CI','CI_SERVER_HOST','CI_RUNNER_ID','CI_PROJECT_PATH','CI_RUNNER_DESCRIPTION','CI_RUNNER_TAGS','CI_JOB_ID','CI_COMMIT_SHA','CI_DISPOSABLE_ENVIRONMENT','CI_SHARED_ENVIRONMENT')) {
        $value = [Environment]::GetEnvironmentVariable($name)
        # Docker reads the existing host value by name. This preserves embedded
        # JSON quotes under both legacy Windows PowerShell and PowerShell 7.
        if ($null -ne $value) { $arguments += @('--env',$name) }
    }
    $arguments += @('--env','QT_QPA_PLATFORM=offscreen','--env','PYTHONUTF8=1',$pinnedImage,'powershell','-NoProfile','-EncodedCommand',$encoded)
    & docker @arguments
    $result = $LASTEXITCODE
    foreach ($folder in @('ci-diagnostics','candidate-release','acceptance-artifacts')) {
        $produced = Join-Path $scratch $folder
        if (Test-Path -LiteralPath $produced) { Copy-Item -LiteralPath $produced -Destination ('container-' + $folder) -Recurse }
    }
    exit $result
} catch { Write-Host $_; exit 1 }
