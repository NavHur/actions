const fs = require("node:fs");
const { appendFileSync, readFileSync, statSync, writeSync } = fs;
const Module = require("node:module");
const { basename, dirname, join, resolve: resolvePath } = require("node:path");
const { fileURLToPath, pathToFileURL } = require("node:url");
const { isMainThread } = require("node:worker_threads");

const unavailableScopes = new Map(Object.entries(JSON.parse(process.env.PBP_UNAVAILABLE_SCOPES)));
const accessLog = process.env.PBP_SCOPE_ACCESS_LOG;
const INVALID_TARGET = Symbol("invalid imports target");
const INVALID_CONFIG = Symbol("invalid imports configuration");
const scopedPackage = /^(@[^/\\%]+)\/((?!\.{1,2}(?:\/|$))[^/\\%]+)(?:\/|$)/;

function packageName(specifier) {
  if (Module.isBuiltin(specifier) || !/^[^./#\\]/.test(specifier)) return;
  const pkg = scopedPackage.exec(specifier);
  if (specifier.startsWith("@") && !pkg) return;
  return pkg ? `${pkg[1]}/${pkg[2]}` : specifier.split("/")[0];
}

function unavailableScope(specifier, paths) {
  const name = packageName(specifier);
  if (!name) return;
  const scope = name.split("/")[0];
  for (const [index, directory] of paths.entries()) {
    const path = unavailableScopes.get(directory)
      ?? unavailableScopes.get(join(directory, scope))
      ?? unavailableScopes.get(join(directory, name));
    if (path) return { index, path, name };
  }
}

function recordAccess(path) {
  try {
    appendFileSync(accessLog, `${JSON.stringify(path)}\n`);
  } catch (error) {
    writeSync(2, `\nPBP_SCOPE_LOG_FAILURE ${JSON.stringify([path, error.message])}\n`);
  }
}

function blockScope({ path, name }) {
  recordAccess(path);
  const error = new Error(`Recorded scope is unavailable for '${join(dirname(path), name)}'`);
  error.code = "PBP_UNAVAILABLE_SCOPE";
  throw error;
}

function directoryPath(input) {
  if (typeof input === "string") return input;
  if (Buffer.isBuffer(input)) return input.toString();
  if (!(input instanceof URL)) return;
  try {
    return fileURLToPath(input);
  } catch {
    // Let the original filesystem call report invalid URLs.
  }
}

function recordDirectoryAccess(input) {
  const path = directoryPath(input);
  if (!path) return;
  for (let dir = resolvePath(path); dir !== dirname(dir); dir = dirname(dir)) {
    const scope = unavailableScopes.get(dir);
    if (scope) return recordAccess(scope);
  }
}

function recordDirectoryResult(path, error) {
  if (!error || error.code === "ENOENT") recordDirectoryAccess(path);
}

for (const name of ["opendir", "readdir"]) {
  const syncName = `${name}Sync`;
  const readSync = fs[syncName];
  const read = fs[name];
  const readPromise = fs.promises[name];
  fs[syncName] = function(path, ...args) {
    let result;
    try {
      result = Reflect.apply(readSync, this, [path, ...args]);
    } catch (error) {
      recordDirectoryResult(path, error);
      throw error;
    }
    recordDirectoryResult(path);
    return result;
  };
  fs[name] = function(path, options, callback) {
    if (typeof options === "function") {
      callback = options;
      options = undefined;
    }
    if (typeof callback !== "function") return Reflect.apply(read, this, [path, options, callback]);
    return Reflect.apply(read, this, [path, options, function(...result) {
      recordDirectoryResult(path, result[0]);
      return Reflect.apply(callback, this, result);
    }]);
  };
  fs.promises[name] = async function(path, ...args) {
    let result;
    try {
      result = await Reflect.apply(readPromise, this, [path, ...args]);
    } catch (error) {
      recordDirectoryResult(path, error);
      throw error;
    }
    recordDirectoryResult(path);
    return result;
  };
}
Module.syncBuiltinESMExports();

function packageScope(filename) {
  for (let dir = dirname(filename); dir !== dirname(dir); dir = dirname(dir)) {
    if (basename(dir) === "node_modules") break;
    const manifest = join(dir, "package.json");
    const source = readFileSyncIfPresent(manifest);
    if (source !== undefined) return { manifest, config: JSON.parse(source.replace(/^\uFEFF/, "")) };
  }
}

function readFileSyncIfPresent(path) {
  try {
    return readFileSync(path, "utf8");
  } catch (error) {
    if (error.code !== "ENOENT" && error.code !== "ENOTDIR") throw error;
  }
}

function matchingPattern(key, specifier) {
  const pattern = /^([^*]*)\*([^*]*)$/.exec(key);
  if (!pattern || specifier.length < key.length) return;
  const [, prefix, suffix] = pattern;
  if (specifier.startsWith(prefix) && specifier.endsWith(suffix)) return { key, prefix, suffix };
}

function patternMatch(imports, specifier) {
  const matches = Object.keys(imports).map((key) => matchingPattern(key, specifier)).filter(Boolean);
  const best = matches.sort((a, b) => b.prefix.length - a.prefix.length || b.key.length - a.key.length)[0];
  if (best) return [imports[best.key], specifier.slice(best.prefix.length, specifier.length - best.suffix.length)];
}

function selectConditional(versions, conditions) {
  if (Object.keys(versions).some(isArrayIndex)) return INVALID_CONFIG;
  for (const [condition, value] of Object.entries(versions)) {
    if (!conditions.has(condition)) continue;
    const selected = selectedTarget(value, conditions);
    if (selected !== undefined) return selected;
  }
}

function selectFallback(targets, conditions) {
  for (const target of targets) {
    const selected = selectedTarget(target, conditions);
    if (typeof selected === "string" || selected === INVALID_CONFIG) return selected;
  }
  return null;
}

function isArrayIndex(key) {
  return /^(?:0|[1-9]\d*)$/.test(key) && Number(key) < 2 ** 32 - 1;
}

// Arrays can skip invalid targets. Invalid condition keys stop resolution.
function selectedTarget(target, conditions) {
  if (typeof target === "string") return validTarget(target) ? target : INVALID_TARGET;
  if (Array.isArray(target)) return selectFallback(target, conditions);
  if (target === null) return null;
  if (typeof target !== "object") return INVALID_TARGET;
  return selectConditional(target, conditions);
}

function decodePathWord(part) {
  return part.replace(/%([0-9a-f]{2})/gi, (_, hex) => String.fromCharCode(parseInt(hex, 16)));
}

function validTarget(target) {
  if (target.startsWith("./")) {
    const segments = target.slice(2).split(/[\\/]/);
    return !segments.some((part) => /^(?:\.{1,2}|node_modules)$/i.test(decodePathWord(part)));
  }
  return !target.startsWith("../") && !target.startsWith("/") && !URL.canParse(target);
}

function matchImport(imports, specifier) {
  if (Object.hasOwn(imports, specifier) && !specifier.includes("*")) return [imports[specifier], null];
  return patternMatch(imports, specifier);
}

function importTarget(specifier, imports, conditions) {
  if (!imports || specifier === "#" || specifier.endsWith("/")) return;
  const match = matchImport(imports, specifier);
  if (!match) return;
  const [target, subpath] = match;
  const selected = selectedTarget(target, conditions);
  if (typeof selected === "string") return subpath === null ? selected : selected.replaceAll("*", () => subpath);
}

function checkPackage(specifier, filename, scope = packageScope) {
  if (specifier.startsWith(".") || specifier.startsWith("/") || specifier.startsWith("file:")) {
    return recordDirectoryAccess(new URL(specifier, pathToFileURL(filename)));
  }
  const paths = Module._nodeModulePaths(dirname(filename));
  const reservation = unavailableScope(specifier, paths);
  if (!reservation) return;
  const { index, name } = reservation;
  const nearerPaths = paths.slice(0, index);
  if (nearerPaths.some((path) => statSync(join(path, name), { throwIfNoEntry: false })?.isDirectory())) return;
  const config = scope(filename)?.config;
  if (config?.name === name && config.exports != null) return;
  blockScope(reservation);
}

function checkAlias(specifier, filename, conditions) {
  const scope = packageScope(filename);
  const target = importTarget(specifier, scope?.config.imports, new Set(conditions).add("default"));
  if (target) checkPackage(target, scope.manifest, () => scope);
}

exports.resolve = function resolve(specifier, context, nextResolve) {
  // CommonJS passes its effective search paths to _findPath instead.
  if (context.importAttributes !== undefined && context.parentURL?.startsWith("file:")) {
    const filename = fileURLToPath(context.parentURL);
    if (specifier.startsWith("#")) checkAlias(specifier, filename, context.conditions);
    else checkPackage(specifier, filename);
  }
  return nextResolve(specifier, context);
};

function commandConditions(args) {
  return args.flatMap((arg, index) => {
    if (arg.startsWith("--conditions=")) return [arg.slice("--conditions=".length)];
    if (arg === "-C" || arg === "--conditions") return [args[index + 1]];
    return [];
  });
}

function requireConditions() {
  const options = (process.env.NODE_OPTIONS ?? "").match(/"[^"]*"|[^\s"]+/g) ?? [];
  const args = [...options.map((option) => option.replaceAll('"', "")), ...process.execArgv];
  const conditions = ["node", "require", ...commandConditions(args)];
  if (process.features.require_module) conditions.push("module-sync");
  if (!args.includes("--no-addons")) conditions.push("node-addons");
  return conditions;
}

if (Module.registerHooks) Module.registerHooks({ resolve: exports.resolve });
else if (isMainThread) Module.register(pathToFileURL(__filename));

const resolveFilename = Module._resolveFilename;
Module._resolveFilename = function(specifier, parent, isMain, options) {
  if (parent?.filename && (specifier.startsWith(".") || specifier.startsWith("/"))) {
    recordDirectoryAccess(resolvePath(dirname(parent.filename), specifier));
  }
  if (specifier.startsWith("#") && parent?.filename) {
    checkAlias(specifier, parent.filename, options?.conditions ?? requireConditions());
  }
  return Reflect.apply(resolveFilename, this, [specifier, parent, isMain, options]);
};

const findPath = Module._findPath;
Module._findPath = function(specifier, paths, ...options) {
  const blocked = paths && unavailableScope(specifier, paths);
  if (!blocked) return Reflect.apply(findPath, this, [specifier, paths, ...options]);

  // Node supplies the effective lookup list, including explicit require.resolve paths.
  const resolved = Reflect.apply(findPath, this, [specifier, paths.slice(0, blocked.index), ...options]);
  if (resolved) return resolved;
  blockScope(blocked);
};
