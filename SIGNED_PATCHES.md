# Signed patch runtime

This change requires a new full installer containing Baslat.py and patch_runtime.py.
Existing installations keep using signed Setup updates. Nothing in this PR publishes
or signs a release, runs an installer, or changes a live installation.

## Release contract

Publish the optional assets alongside the existing signed full installer:

- MediAsist-VERSION-patch.zip
- MediAsist-VERSION-patch-manifest.json
- MediAsist-VERSION-patch-manifest.json.sig (hex Ed25519 signature of exact manifest bytes)

The ASCII JSON manifest uses schema 1 and exactly: schema, app, base_version,
version, archive_sha256, files. files maps uygulama/Module.py to lowercase SHA-256.
The existing public verification key is used. Signing remains offline and outside
this implementation. Do not add private keys to a checkout or CI.

Each patch is a cumulative overlay against its full installer base_version, not a
chain of incremental patches. The archive must contain every module needed for
that target version. Native libraries, tools, dependencies and update/bootstrap
modules require a full installer. Relative resource paths retain their installed
module location. Each module is authenticated again at every launch and compiled
from verified bytes in memory; extracted Python files are never imported.

## Activation and recovery

Download and verification run before closing. If close is cancelled, nothing is
activated. After an accepted close, the immutable signed bundle is written below
LocalAppData/MediAsist/signed-patches/BASE, independently of existing user data and
installation files. This is new update state, not the application data directory.
The pointer is flushed and replaced with os.replace on the same filesystem.
A process lock serializes pointer changes; a separate startup lease prevents a
second process from interpreting an active trial startup as a crash.

A trial receives a unique token. The UI event loop acknowledges health after five
seconds. Without acknowledgement the next startup restores the previous signed
bundle, or the bundled application if there is no previous patch. Corrupted
bundles fail closed and recover to the previous bundle. The bootstrap and public
key always come from the full installation. Effective UI/update version changes
only after a verified overlay loads; installer base version remains separately
bound. Repair always downloads the full installer. Incompatible patch bases fall
back to full installer discovery.

Five seconds of responsive startup is a startup health check; it does not establish
correctness of every application feature. A bad patch that fails later needs a
new fixed patch or a full installer. A user who can write the cache may remove it
or cause denial of service, but cannot supply unsigned executable modules.

## Validation

Run `python -m unittest discover -s update_tests -v` and the application tests.
The new runtime tests use generated ephemeral keys and temporary synthetic stores.
They cover real signatures, activation, module loading, startup crash rollback,
first-patch recovery, tampering, protected modules, downgrade refusal, interrupted
pointer replacement and preparation without activation/process launch.

Before releasing the first installer: verify frozen Windows startup, the overlay
finder precedence in the packaged app, two concurrent launches, cancelled close,
forced termination before health acknowledgement, and synthetic data preservation.
Do not test these steps against a user's installed application or real data.
