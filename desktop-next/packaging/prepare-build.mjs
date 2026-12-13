// Create a private source snapshot with one release version, without modifying the input.
import { cpSync, existsSync, lstatSync, mkdirSync, readFileSync, readdirSync, realpathSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve, relative, isAbsolute } from 'node:path';
import { fileURLToPath } from 'node:url';

export function validateVersion(version) {
  // Cargo and Tauri require SemVer; Windows PE version components are u16.
  if (typeof version !== 'string' || !/^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/.test(version) ||
      version.split('.').some(part => !/^[0-9]+$/.test(part) || /\s/.test(part) || Number(part) > 65535)) {
    throw new Error('Version must be X.Y.Z (three integers, each 0–65535, without leading zeros).');
  }
  return version;
}

function replaceVersionBlock(text, blockPattern, version, label) {
  let count = 0;
  const result = text.replace(blockPattern, block => {
    count++;
    let fields = 0;
    const changed = block.replace(/^(version\s*=\s*")[^"\r\n]+(")(?=\s*$)/gm, (_, start, end) => {
      fields++;
      return `${start}${version}${end}`;
    });
    if (fields !== 1) throw new Error(`${label}: expected exactly one version field`);
    return changed;
  });
  if (count !== 1) throw new Error(`${label}: expected exactly one package block`);
  return result;
}

const cargoPackage = /^\[package\]\r?\n(?:(?!^\[)[\s\S])*/gm;
const lockPackage = /^\[\[package\]\]\r?\nname = "desktop-next"\r?\n(?:(?!^\[\[package\]\])[\s\S])*/gm;
const readJson = path => JSON.parse(readFileSync(path, 'utf8'));
const saveJson = (path, value) => writeFileSync(path, JSON.stringify(value, null, 2) + '\n', 'utf8');

export function validateRepository(repository) {
  if (typeof repository !== 'string' || repository !== repository.trim() || !/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repository) ||
      repository.split('/').some(part => part === '.' || part === '..')) {
    throw new Error('UpdateRepository must be a resolved GitHub owner/name, not a URL or ID.');
  }
  return repository;
}

export function prepareBuild(sourceRoot, stageRoot, requestedVersion, requestedRepository) {
  sourceRoot = realpathSync(sourceRoot);
  stageRoot = resolve(stageRoot);
  if (!existsSync(stageRoot)) mkdirSync(stageRoot, { recursive: true });
  stageRoot = realpathSync(stageRoot);
  const rel = relative(sourceRoot, stageRoot);
  if (!rel || (!isAbsolute(rel) && rel !== '..' && !rel.startsWith(`..${process.platform === 'win32' ? '\\' : '/'}`))) {
    throw new Error('Build workspace must be outside source tree');
  }
  if (readdirSync(stageRoot).length !== 0) throw new Error('Build workspace must be empty');
  const sourceDesktop = join(sourceRoot, 'desktop-next');
  const cargo = readFileSync(join(sourceDesktop, 'src-tauri', 'Cargo.toml'), 'utf8');
  const sourceVersion = cargo.match(/^version\s*=\s*"([^"\r\n]+)"/m)?.[1];
  const version = validateVersion(requestedVersion ?? sourceVersion);
  const repository = validateRepository(requestedRepository ?? readFileSync(join(sourceDesktop, 'src-tauri', 'update-repository.txt'), 'utf8').trim());

  // Only build inputs, not user data, output artifacts, dependencies or VCS state.
  const excluded = new Set(['node_modules', 'target', 'dist', 'release', '.git', '.env', '.venv']);
  const filter = path => {
    const name = path.split(/[\\/]/).at(-1).toLowerCase();
    if (excluded.has(name) || name.startsWith('.env.')) return false;
    if (/\.(py|pyw|pyc|pyo)$/.test(name)) throw new Error(`Legacy Python build input is not supported: ${path}`);
    const stat = lstatSync(path);
    if (stat.isSymbolicLink() || (!stat.isFile() && !stat.isDirectory())) throw new Error(`Unsupported build input: ${path}`);
    return true;
  };
  const desktop = join(stageRoot, 'desktop-next');
  mkdirSync(desktop);
  for (const name of ['src', 'src-tauri', 'contracts', 'packaging', 'index.html', 'package.json', 'package-lock.json', 'tsconfig.json', 'tsconfig.node.json', 'vite.config.ts']) {
    cpSync(join(sourceDesktop, name), join(desktop, name), { recursive: true, filter, errorOnExist: true, force: false });
  }
  mkdirSync(join(stageRoot, 'uygulama'));
  cpSync(join(sourceRoot, 'uygulama', 'Sozluk'), join(stageRoot, 'uygulama', 'Sozluk'), { recursive: true, filter, errorOnExist: true, force: false });
  cpSync(join(sourceRoot, 'tasarim'), join(stageRoot, 'tasarim'), { recursive: true, filter, errorOnExist: true, force: false });

  const cargoPath = join(desktop, 'src-tauri', 'Cargo.toml');
  writeFileSync(cargoPath, replaceVersionBlock(cargo, cargoPackage, version, 'Cargo.toml'), 'utf8');
  const lockPath = join(desktop, 'src-tauri', 'Cargo.lock');
  writeFileSync(lockPath, replaceVersionBlock(readFileSync(lockPath, 'utf8'), lockPackage, version, 'Cargo.lock'), 'utf8');
  for (const name of ['package.json', 'package-lock.json', 'src-tauri/tauri.conf.json']) {
    const path = join(desktop, name);
    const data = readJson(path);
    data.version = version;
    if (name === 'package-lock.json') {
      if (data.packages?.['']?.name !== 'desktop-next') throw new Error('Unexpected npm root package');
      data.packages[''].version = version;
    }
    saveJson(path, data);
  }
  writeFileSync(join(desktop, 'src-tauri', 'update-repository.txt'), repository + '\n', 'utf8');
  return version;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    if (process.argv.length < 3 || process.argv.length > 5) throw new Error('Usage: node prepare-build.mjs <empty-stage-dir> [version] [owner/name]');
    console.log(prepareBuild(resolve(dirname(fileURLToPath(import.meta.url)), '../..'), process.argv[2], process.argv[3], process.argv[4]));
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}
