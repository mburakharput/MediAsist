import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { prepareBuild, validateVersion, validateRepository } from './prepare-build.mjs';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const paths = ['package.json', 'package-lock.json', 'src-tauri/Cargo.toml', 'src-tauri/Cargo.lock', 'src-tauri/tauri.conf.json'];
const file = (root, path) => readFileSync(join(root, 'desktop-next', path), 'utf8');
const hashes = root => paths.map(path => createHash('sha256').update(file(root, path)).digest('hex'));
const json = (root, path) => JSON.parse(file(root, path));
const cargoVersion = root => file(root, 'src-tauri/Cargo.toml').match(/^version\s*=\s*"([^"]+)"/m)[1];

function verify(root, version) {
  assert.equal(cargoVersion(root), version);
  assert.match(file(root, 'src-tauri/Cargo.lock'), new RegExp('name = "desktop-next"\\r?\\nversion = "' + version.replaceAll('.', '\\.') + '"'));
  assert.equal(json(root, 'src-tauri/tauri.conf.json').version, version);
  assert.equal(json(root, 'package.json').version, version);
  assert.equal(json(root, 'package-lock.json').version, version);
  assert.equal(json(root, 'package-lock.json').packages[''].version, version);
}

test('strict Windows-compatible release version', () => {
  for (const version of ['0.1.0', '10.30.0', '2026.12.13', '65535.65535.65535']) assert.equal(validateVersion(version), version);
  for (const invalid of ['', '1.2', '1.2.3.4', 'v1.2.3', '1.02.3', '1.2.65536', '1.2.3-beta', '1.2.3\n', '../1.2.3', undefined]) assert.throws(() => validateVersion(invalid));
});

test('custom version changes only staged package versions; preserves lock dependencies and source', () => {
  const stage = mkdtempSync(join(tmpdir(), 'medi-version-test-'));
  const before = hashes(root);
  try {
    assert.equal(prepareBuild(root, stage, '10.30.0'), '10.30.0');
    verify(stage, '10.30.0');
    const oldLock = file(root, 'src-tauri/Cargo.lock');
    const newLock = file(stage, 'src-tauri/Cargo.lock');
    assert.equal(newLock, oldLock.replace(/(name = "desktop-next"\r?\nversion = ")[^"]+"/, '$1' + '10.30.0"'));
    const originalNpm = json(root, 'package-lock.json');
    const stagedNpm = json(stage, 'package-lock.json');
    originalNpm.version = originalNpm.packages[''].version = '10.30.0';
    assert.deepEqual(stagedNpm, originalNpm);
    for (const path of ['desktop-next/node_modules', 'desktop-next/dist', 'desktop-next/release', 'desktop-next/src-tauri/target']) assert.equal(existsSync(join(stage, path)), false);
    assert.ok(existsSync(join(stage, 'uygulama/Sozluk/tdk_dogrulanmis_sapka.json')));
    assert.ok(existsSync(join(stage, 'tasarim/MediAsist.ico')));
    assert.deepEqual(hashes(root), before);
  } finally { rmSync(stage, { recursive: true, force: true }); }
});

test('omitted version uses source Cargo version; invalid version never prepares build inputs', () => {
  const stage = mkdtempSync(join(tmpdir(), 'medi-version-default-'));
  const invalid = mkdtempSync(join(tmpdir(), 'medi-version-invalid-'));
  try {
    assert.equal(prepareBuild(root, stage), cargoVersion(root));
    verify(stage, cargoVersion(root));
    assert.throws(() => prepareBuild(root, invalid, '1.2.3.4'));
    assert.equal(existsSync(join(invalid, 'desktop-next')), false);
    assert.throws(() => prepareBuild(root, stage, '2.0.0'), /empty/);
  } finally { for (const dir of [stage, invalid]) rmSync(dir, { recursive: true, force: true }); }
});

test('resolved update repository is embedded only in the isolated build tree', () => {
  const stage = mkdtempSync(join(tmpdir(), 'medi-repo-test-'));
  const config = 'src-tauri/update-repository.txt';
  const original = file(root, config);
  try {
    assert.equal(prepareBuild(root, stage, '2026.12.13', 'ExampleOrg/New-Releases'), '2026.12.13');
    assert.equal(file(stage, config).trim(), 'ExampleOrg/New-Releases');
    assert.equal(file(root, config), original);
    for (const value of ['https://github.com/a/b', '12345', '../repo', 'a/..', 'a/b/c', 'a/b\n', 'a/b?x=1']) assert.throws(() => validateRepository(value));
  } finally { rmSync(stage, { recursive: true, force: true }); }
});


test('standalone Rust build snapshot contains no Python executable source or sidecar registration', () => {
  const stage = mkdtempSync(join(tmpdir(), 'medi-native-only-'));
  try {
    prepareBuild(root, stage, '10.30.0');
    const scan = directory => {
      for (const entry of readdirSync(directory, { withFileTypes: true })) {
        const path = join(directory, entry.name);
        if (entry.isDirectory()) scan(path);
        else assert.doesNotMatch(entry.name, /\.(py|pyw|pyc|pyo)$/i, path);
      }
    };
    scan(stage);
    for (const name of ['src-tauri/src/lib.rs', 'src-tauri/src/contracts.rs', 'src-tauri/src/commands/title.rs', 'src-tauri/src/commands/providers.rs', 'src-tauri/src/commands/subtitle.rs']) {
      assert.doesNotMatch(file(stage, name), /DevelopmentPython|python_adapter|python_sidecar|MEDIASIST_DEV_PYTHON|inspect_turkish_review_with_oracle/);
    }
    assert.match(file(stage, 'src-tauri/src/subtitle.rs'), /#\[cfg\(all\(test, windows\)\)\]\s*pub mod oracle;/);
  } finally { rmSync(stage, { recursive: true, force: true }); }
});
