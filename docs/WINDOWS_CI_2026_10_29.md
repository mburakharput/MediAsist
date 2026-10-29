# Windows CI investigation — 29 October 2026

PR: https://github.com/mburakharput/MediAsist/pull/64
Candidate: 2026.10.28.2. No merge or release is authorized before full acceptance.

## Confirmed results

- Job 17556473138 falsely passed despite failed tests. PowerShell now propagates each command's failure and catches exceptions with exit 1; later jobs correctly fail.
- Job 17557057750 proved QtMultimedia.pyd -> Qt6Multimedia.dll -> missing AVRT.dll. Media plugins also lacked MF.dll, MFPlat.dll, MFReadWrite.dll, dxva2.dll and EVR.dll. Existing VC runtimes loaded; no VC runtime installation was justified or attempted.
- Job 17557565538: guarded Server-Media-Foundation installation in the official disposable runner succeeded, no reboot required. QtMultimedia import and 64 updater tests passed. Main-window import advanced to the missing helper test. dxva2.dll and usable media backends remained missing.
- Job 17569672013 / pipeline 3003287905 passed: official FFmpeg 9.0.2, MKVToolNix 103.0 and 7-Zip 26.04 archives were downloaded without private credentials. Every helper binary, notice and generated metadata file matched build-dependency.json.
- Job 17579280280 / pipeline 3004525973 verified all 241 source inputs against GitHub commit f4ab60948412e1c844314097d4903569ae1bd499 and tree 497f8f2750848232a445fbecec552962d99fda99, failures=[].

## Source transfer and provenance

The private GitLab transfer archive packaging/ci-source-overlay.zip has SHA256 c90db2efbd7a51d17d76e7dadbfe720c2c3c37aaf891d31a0c2eb12aaf9f58e0. It contains 240 reviewed inputs plus the input verifier, manifest and tests; the existing GitLab logo is retained and its Git blob SHA1 checked. The archive is only in the private GitLab probe repository. restore_ci_overlay.py pins its bytes, validates paths and entry limits, then verifies all 241 original inputs. CI wrappers added later are separate from that reviewed application-input baseline. Reports must distinguish the real GitLab CI_COMMIT_SHA from the GitHub input baseline; the complete latest GitHub tree has not passed acceptance.

## Full Windows experiment

Microsoft documents that the full Windows Server container has APIs omitted from Server Core: https://learn.microsoft.com/en-us/virtualization/windowscontainers/about/

Job 17569318923 / pipeline 3003239031 expired while applying the official image layers under a 30 minute limit, before DLL checks. The 90-minute repeat job 17579128609 was superseded and cancelled after full acceptance job 17579474843 / pipeline 3004551971 started on GitLab commit f3ec73621e2c63a0c4705b06d812108fbbb7b2fa. Full acceptance includes fresh-process Qt backend checks. Job 17579474843 was superseded after a local Windows PowerShell 5.1 probe proved JSON quote stripping in native arguments. The corrected wrapper forwards actual CI variables by Docker --env KEY, preserving JSON without copying credentials.

run_full_windows_ci.ps1 prepares exact vendor tools, installs pinned Python requirements in the disposable VM, copies only manifest-listed source and helper files into a new scratch directory, and mounts only that directory and the Python installation read-only into Microsoft's image. No checkout metadata, profile directory or credentials are mounted. Only nonsecret actual CI identity variables are forwarded. The image is resolved to its registry digest before execution. Qt diagnostics require a usable video decode backend before regressions or builds. Any failure stops acceptance.

The full sequence is updater security tests, every source regression file, pinned Inno Setup 6.7.3 (official release SHA256 plus valid publisher signature), candidate build, frozen startup, installer/reinstall preservation, and a synthetic signed-patch lifecycle using an ephemeral test-only key. The candidate artifacts are preserved separately before the test-only rebuild.

## Validation and limits

18 local guard/preparation/input-verification tests passed. The outer and container PowerShell programs parse successfully. Full Windows source, frozen EXE, installer, reinstall and patch lifecycle results remain pending. The committed acceptance workflow is not a claim of successful acceptance.

No main merge, publication, production signing, local application installation or personal data access.

## Slow image preparation investigated

Full acceptance job 17579955868 / pipeline 3004608926 on GitLab 388ef5b26bcaa391bca012e0d6e791a7b4c41762 completed the second Windows layer at 16:21:56 UTC after a long silent extraction. The image pull succeeded with digest sha256:7a15615ebaa86fc085707866747b8806d457ab939a97c98c5af50e6c34b4a5d2. The container's real GitLab identity check passed at 16:26:14 UTC. This is progress, not completed application acceptance.

Read-only storage probe 17581950343 / pipeline 3004856830 passed. A fresh official VM had C: size 80408981504 bytes and free 21579223040 bytes (~20.1 GiB); Docker reported windowsfilter, 2 CPUs and 8049238016 bytes memory. The official Windows image manifest reported 4381064638 compressed layer bytes. This is not a measurement of the running acceptance VM, and does not prove disk exhaustion. GitLab documents the 75 GB shared OS/tools/workload disk at https://docs.gitlab.com/ci/runners/hosted_runners/windows/.

Future runs use pull_windows_image.ps1 to record disk free space and Docker/compute process CPU/memory every 30 seconds, save pull logs, enforce a 60 minute image preparation limit and fail below 2 GiB free. Only its own docker pull client can be terminated. Syntax checked; the watchdog has not yet run remotely. The existing immutable acceptance job is continuing without it. The pipeline's ci_diag input selects acceptance or read-only storage measurement without duplicating the full acceptance job.

## Media and source progress confirmed

In job 17579955868, AVRT.dll and dxva2.dll resolved from C:\\Windows\\System32 and loaded successfully. The fresh Qt process enumerated MPEG1, MPEG2, MPEG4, H264, WMV and MotionJPEG video decoders. This proves the previous missing-DLL/no-backend gate was overcome in the full Windows environment; it is not a claim that every codec or the packaged installer has passed.

The container reverified all 241 application inputs. All 64 updater tests passed in 15.345 seconds at 16:28:43 UTC. Archive controls and main-window archive preview tests passed. The ten compact-format/workspace tests passed in 361.144 seconds at 16:36:50 UTC; dual-editor regressions then started. Full regressions, EXE, installer/reinstall and patch lifecycle acceptance remain pending.
