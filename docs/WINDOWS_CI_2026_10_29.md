# Windows CI investigation — 29 October 2026

PR: https://github.com/mburakharput/MediAsist/pull/64
Application candidate: 2026.10.28.2; original application source bcd39d596253099be1a13979c8b43fa252822262.

GitLab pipeline 3001346867/job 17556473138 incorrectly passed after Qt import failures and FAILED unittest output. The multiline PowerShell script continued after throw. All commands now run inside one script block with explicit nonzero exit propagation and a catch that exits 1.

Diagnostic pipeline 3001418962/job 17557057750 on GitLab commit f5e31710c01ae39ed244ae1973b13cbedc50eec6 correctly FAILED. Its artifacts include ci-diagnostics/dll-report.json. Windows Server 2022 / Python 3.13.2 / PySide6 and Qt 6.12.0.

Evidence:
- QtMultimedia.pyd -> Qt6Multimedia.dll -> AVRT.dll: unresolved and LoadLibrary failed.
- ffmpegmediaplugin.dll/windowsmediaplugin.dll: MF.dll, MFPlat.DLL, MFReadWrite.dll and dxva2.dll unresolved; windows plugin also EVR.dll.
- msvcp140.dll, vcruntime140.dll and vcruntime140_1.dll each load successfully.
- Fresh-process QtMultimedia import still fails. No component was installed in this diagnostic run.

Next controlled experiment checks Server-Media-Foundation state and installs it only inside the official disposable GitLab runner. Failure or required reboot stops the job. No VC runtime installation is indicated by current evidence.

GitHub now tracks readable diagnostics, manual source CI, guarded GitLab Windows support and actual provider commit provenance. GitLab currently embeds a bootstrap diagnostic script in its CI YAML; this is not yet identical to the latest GitHub packaging/CI files. Do not describe this as a full test of the latest GitHub SHA.

Validation: four disposable-environment guard tests passed; six Python scripts parsed; CI wrapper and media preparation PowerShell parsed. Full Windows application, frozen EXE, installer and synthetic reinstall checks remain pending. Build helpers are pinned in build-dependency.json and need an authorized transfer of the verified bundle; no token/password requested.

No main merge, release, production signing, local installation, or personal data access.
