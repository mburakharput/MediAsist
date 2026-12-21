[CmdletBinding()]
param(
    [string]$Version,
    [switch]$SkipInstaller,
    [string]$UpdateRepository
)

$ErrorActionPreference = "Stop"
$DesktopRoot = Split-Path -Parent $PSScriptRoot
$ReleaseDir = Join-Path $DesktopRoot "release"
$DistDir = Join-Path $ReleaseDir "dist"
$StageRoot = Join-Path ([IO.Path]::GetTempPath()) ("medi-build-" + [guid]::NewGuid().ToString('N'))

try {
    Write-Host "[1/5] Preparing isolated versioned build inputs..."
    New-Item -ItemType Directory -Path $StageRoot | Out-Null
    $PrepareArgs = @((Join-Path $PSScriptRoot "prepare-build.mjs"), $StageRoot)
    if ($PSBoundParameters.ContainsKey('Version')) {
        if ([string]::IsNullOrWhiteSpace($Version)) { throw 'Version must not be empty' }
        $PrepareArgs += $Version
    }
    if ($PSBoundParameters.ContainsKey('UpdateRepository')) {
        if ([string]::IsNullOrWhiteSpace($UpdateRepository)) { throw 'UpdateRepository must not be empty' }
        if (-not $PSBoundParameters.ContainsKey('Version')) {
            # PowerShell native argument passing can drop empty strings. Read the source version explicitly.
            $Manifest = Get-Content -LiteralPath (Join-Path $DesktopRoot 'src-tauri\Cargo.toml') -Raw
            $VersionMatch = [regex]::Match($Manifest, '(?m)^version\s*=\s*"([^"\r\n]+)"')
            if (-not $VersionMatch.Success) { throw 'Source version is missing' }
            $PrepareArgs += $VersionMatch.Groups[1].Value
        }
        $PrepareArgs += $UpdateRepository
    }
    $ResolvedVersion = & node.exe @PrepareArgs
    if ($LASTEXITCODE -ne 0 -or -not $ResolvedVersion) { throw "Versioned source preparation failed" }
    $Version = [string]$ResolvedVersion
    $ExpectedRepository = (Get-Content -LiteralPath (Join-Path $StageRoot 'desktop-next\src-tauri\update-repository.txt') -Raw).Trim()
    Write-Host "Update repository: $ExpectedRepository"
    Write-Host "MediAsist version: $Version"
    $BuildRoot = Join-Path $StageRoot "desktop-next"
    $StageRelease = Join-Path $StageRoot "output"
    $StageDist = Join-Path $StageRelease "dist"
    $TargetDir = if ($SkipInstaller) { Join-Path $DesktopRoot "src-tauri\target" } else { Join-Path $StageRoot "target" }
    New-Item -ItemType Directory -Path $StageDist -Force | Out-Null

    Write-Host "[2/5] Installing locked frontend dependencies and building Vite..."
    & npm.cmd --prefix $BuildRoot ci
    if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
    & npm.cmd --prefix $BuildRoot run build -- --configLoader native
    if ($LASTEXITCODE -ne 0) { throw "Frontend build failed" }

    Write-Host "[3/5] Building Rust/Tauri x64 release executable..."
    $CargoArgs = @("build", "--manifest-path", (Join-Path $BuildRoot "src-tauri\Cargo.toml"), "--release", "--locked", "--features", "custom-protocol", "--target", "x86_64-pc-windows-msvc", "--target-dir", $TargetDir)
    if ($SkipInstaller) {
        $CargoArgs += @("--config", "profile.release.lto=false", "--config", "profile.release.codegen-units=16")
    }
    & cargo @CargoArgs
    if ($LASTEXITCODE -ne 0) { throw "Cargo release build failed" }
    $BuiltExe = Join-Path $TargetDir "x86_64-pc-windows-msvc\release\desktop-next.exe"
    $StagedExe = Join-Path $StageDist "MediAsist.exe"
    Copy-Item -LiteralPath $BuiltExe -Destination $StagedExe
    Copy-Item -LiteralPath (Join-Path $StageRoot 'tasarim\lisanslar\ffsubsync\LICENSE') -Destination (Join-Path $StageDist 'ffsubsync-LICENSE.txt')

    Write-Host "[4/5] Verifying Windows executable version and isolated offline self-check..."
    $Parts = $Version.Split('.')
    $FileInfo = [Diagnostics.FileVersionInfo]::GetVersionInfo($StagedExe)
    if ($FileInfo.FileMajorPart -ne [int]$Parts[0] -or $FileInfo.FileMinorPart -ne [int]$Parts[1] -or $FileInfo.FileBuildPart -ne [int]$Parts[2] -or $FileInfo.FilePrivatePart -ne 0) {
        throw "EXE file version mismatch: expected $Version.0, found $($FileInfo.FileVersion)"
    }
    $SmokeReport = Join-Path $StageRelease "smoke-self-check.json"
    $PreviousLocalAppData = $env:LOCALAPPDATA
    try {
        $env:LOCALAPPDATA = Join-Path $StageRoot "isolated-localappdata"
        New-Item -ItemType Directory -Path $env:LOCALAPPDATA -Force | Out-Null
        $SmokeProc = Start-Process -FilePath $StagedExe -ArgumentList @("--dogrula-hafif", ('"{0}"' -f $SmokeReport)) -Wait -PassThru -WindowStyle Hidden
        if ($SmokeProc.ExitCode -ne 0 -or !(Test-Path -LiteralPath $SmokeReport)) {
            throw "MediAsist offline self-check failed (exit=$($SmokeProc.ExitCode))"
        }
        $Report = Get-Content -LiteralPath $SmokeReport -Raw -Encoding UTF8 | ConvertFrom-Json
        if (-not $Report.ok -or $Report.build_version -cne $Version -or $Report.update_version -cne $Version -or $Report.update_repository -cne $ExpectedRepository) {
            throw "Runtime or updater version mismatch (expected $Version)"
        }
    } finally {
        $env:LOCALAPPDATA = $PreviousLocalAppData
    }

    $SetupName = "MediAsist-$Version-Setup-x64.exe"
    if (-not $SkipInstaller) {
        $IsccCommand = Get-Command ISCC.exe -ErrorAction SilentlyContinue
        $Iscc = if ($IsccCommand) { $IsccCommand.Source } else {
            @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
                Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
        }
        if (-not $Iscc) { throw "Inno Setup 6 (ISCC.exe) not found" }
        Write-Host "[5/5] Compiling versioned Windows x64 Setup..."
        $IssFile = Join-Path $BuildRoot "packaging\MediAsist-Rust-Setup.iss"
        & $Iscc "/DAppVersion=$Version" "/DDistDir=$StageDist" "/DOutDir=$StageRelease" $IssFile
        if ($LASTEXITCODE -ne 0) { throw "ISCC compilation failed" }
        $SetupPath = Join-Path $StageRelease $SetupName
        if (!(Test-Path -LiteralPath $SetupPath -PathType Leaf)) { throw "Expected Setup output missing" }
        $SetupInfo = [Diagnostics.FileVersionInfo]::GetVersionInfo($SetupPath)
        if ($SetupInfo.FileMajorPart -ne [int]$Parts[0] -or $SetupInfo.FileMinorPart -ne [int]$Parts[1] -or $SetupInfo.FileBuildPart -ne [int]$Parts[2] -or $SetupInfo.FilePrivatePart -ne 0) {
            throw "Setup file version mismatch: $($SetupInfo.FileVersion)"
        }
    } else {
        Write-Host "[5/5] Installer skipped (SkipInstaller)."
    }

    # Publish only after all selected outputs have passed verification.
    New-Item -ItemType Directory -Path $ReleaseDir -Force | Out-Null
    if (Test-Path -LiteralPath $DistDir) {
        $ExistingDist = Get-Item -LiteralPath $DistDir -Force
        if (-not $ExistingDist.PSIsContainer -or ($ExistingDist.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw "Unsafe output directory: $DistDir" }
        Remove-Item -LiteralPath $DistDir -Recurse -Force
    }
    New-Item -ItemType Directory -Path $DistDir -Force | Out-Null
    Copy-Item -LiteralPath $StagedExe -Destination (Join-Path $DistDir "MediAsist.exe") -Force
    Copy-Item -LiteralPath (Join-Path $StageDist 'ffsubsync-LICENSE.txt') -Destination $DistDir -Force
    Copy-Item -LiteralPath $SmokeReport -Destination (Join-Path $ReleaseDir "smoke-self-check.json") -Force
    if (-not $SkipInstaller) { Copy-Item -LiteralPath $SetupPath -Destination (Join-Path $ReleaseDir $SetupName) -Force }
    Write-Host "Build & verification succeeded -> $ReleaseDir (version $Version)"
} finally {
    if (Test-Path -LiteralPath $StageRoot) { Remove-Item -LiteralPath $StageRoot -Recurse -Force }
}
