# Windows CI result — 29 October 2026

Qt import blocker was diagnosed and resolved on the disposable GitLab Windows VM. The remaining Windows acceptance is NOT complete.

Evidence:
- Initial job 17556473138 falsely reported success despite FAILED tests. Single PowerShell script block plus explicit exit propagation corrected this: diagnostic job 17557057750 correctly failed.
- PE imports and LoadLibrary identified QtMultimedia.pyd -> Qt6Multimedia.dll -> missing AVRT.dll. Media plugins also lacked MF/MFPlat/MFReadWrite/EVR/dxva2. VC runtime DLLs loaded successfully.
- Read-only job 17557364750 proved the six media DLLs absent and Server-Media-Foundation available but not installed. The official autoscaler exports CI_SHARED_ENVIRONMENT=true and omits CI_DISPOSABLE_ENVIRONMENT, despite creating a new VM per job.
- Job 17557565538 / pipeline 3001483577 installed Server-Media-Foundation successfully, RestartNeeded=No, inside the verified official runner only.
- The same job then loaded AVRT and Media Foundation DLLs, printed "QtMultimedia fresh import OK", passed 64 updater tests, and progressed beyond the previously failing main-window archive preview test.
- It ultimately failed test_bundled_tools.py::test_real_private_tools_and_rar_without_external_lookup because the pinned private helper tool bundle is absent. No test was skipped to conceal this.
- Both media plugins still fail loading dxva2.dll; Qt logs "No QtMultimedia backends found". Successful import is not evidence of working playback.

Remaining work:
1. Supply the exact helper bundle described by build-dependency.json and verify every pinned file hash before source/build tests. Current GitLab job does not prepare this bundle. No credentials were requested or extracted.
2. Resolve dxva2.dll through a supported Windows runner image/component source; do not copy arbitrary DLLs. No unverified extra Windows feature was installed.
3. Synchronize the complete current GitHub candidate/CI tree to GitLab, then run all regressions, frozen startup, installer, and synthetic reinstall preservation tests on that exact source revision.
4. No main merge, release, production signing or personal installation until acceptance passes.

Both GitHub diagnostics and the GitLab bootstrap configuration now require supported video decode codecs in a fresh process, preventing import-only false success. This final additional backend gate has syntax validation but has NOT yet been executed on the remote runner; the preceding run already demonstrated the missing backend.

Local validation: five environment guard tests pass, Python syntax checks pass, PowerShell wrapper/media preparation parse checks pass, and local media preparation rejects execution before component operations.

GitHub PR: https://github.com/mburakharput/MediAsist/pull/64
Latest executed GitLab commit: 2bada0269cb89334cdc0a093ba162a3498d1bb43
Latest executed job: https://gitlab.com/mediasist-builds/mediasist-windows-probe/-/jobs/17557565538
Original application baseline: bcd39d596253099be1a13979c8b43fa252822262, version 2026.10.28.2.
GitLab bootstrap CI and latest GitHub packaging files are not identical; do not claim the latest GitHub SHA has passed Windows acceptance.
