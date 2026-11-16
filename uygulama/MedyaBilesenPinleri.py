"""Read-only per-file SHA-256 catalogue from the already reviewed build-dependency.json.\n\nThese pins authenticate individual files in an explicitly chosen local ZIP.\nThey are NOT download URLs and never authorize network fetching.\n"""\n\nPINNED_FILES = {
    "ffmpeg": {
        "ffmpeg.exe": "589e50b766d251afdf181dd664d40bd94407e200b019989fd7468c7d118a28d0",
        "ffprobe.exe": "02264dfa4f56baaa31e443ece8aa16d397f6b008200e7fd184d22b9009e75fd3",
        "LICENSE": "8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903",
        "README.txt": "e7db34704804ed8844e837714eebbf843ca0a499555541df9e47fa2cc033dcb1"
    },
    "mkvtoolnix": {
        "COPYING.txt": "8177f97513213526df2cf6184d8ff986c675afb514d4e68a404010521b880643",
        "mkvextract.exe": "a7e8b7358c743cbd4d5261ff0d09b1ae0538a5825266a31110c00d978ae36403",
        "mkvmerge.exe": "e66056a12f5b99a43c37f11374a0b08648a1cef7a0c99e0c15786e95abfc5ddd",
        "mkvpropedit.exe": "ab06c9f72e58970a584f20231d6676886f95732c8c0f251a22d9f9ccf1542fd2",
        "README.txt": "ba76771241836f2962fc4d6d6d0f758471822cf3a4c1fbaf9cf2c7cf1b2b27ef",
        "licenses--Boost-1.0.txt": "c9bff75738922193e67fa726fa225535870d2aa1059f91452c411736284ad566",
        "licenses--CC-BY-3.0.txt": "e6bc9e9c474700b708f568bac9e5a8a9bcb2b1dad53442f5ba449fcb848b8e76",
        "licenses--LGPL-2.1.txt": "dc626520dcd53a22f727af3ee42c770e56c97a64fe3adb063799d8ab032fe551",
        "licenses--LGPL-3.0.txt": "da7eabb7bafdf7d3ae5e9f223aa5bdc1eece45ac569dc21b3b037520b4464768",
        "licenses--nlohmann-json-MIT.txt": "50be9457e5c9faaba5e60d9c73f8eabe9e0737a2d9c3e58357d856661862c18e",
        "licenses--pugixml-MIT.txt": "ee495f34aeff0c578a99f3350a2050d4e5860d27b2004c03c384a594fa2b0a7a",
        "licenses--QtWaitingSpinner-MIT.txt": "8068e9fe38aed477c935df18d6b0d234b8e938e530ea182fb262e970e8824f6c"
    },
    "7zip": {
        "7z.dll": "899cd73d7fc60e1c1c35c7de0f5bed3dc69bfe2cecbd48014d868a347970a0b1",
        "7z.exe": "95fff19b73eff77c87c0d7bd32822e43fb90dd2932459f962eb532d8dfb6ba53",
        "License.txt": "519ac0a4bded9c18ea02e0afb71f663d8c47373bd9facd3ac96a79f51d77765d",
        "readme.txt": "6929cb624c82d5d1c55a146b5dcb4542445628e4ad8bcfe6272a0814e1383618"
    }
}\nMINIMUM_VERSION = {"ffmpeg": "9.0", "mkvtoolnix": "103.0", "7zip": "26.04"}\n