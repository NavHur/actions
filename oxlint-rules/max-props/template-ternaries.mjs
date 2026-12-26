// Companion to max-props: framework component scripts and template expressions.
// Usage: node template-ternaries.mjs FILE... (from the consuming project's root).
import {
  readFileSync,
  lstatSync,
  statSync,
  existsSync,
  mkdirSync,
  realpathSync,
  mkdtempSync,
  rmSync,
  writeFileSync,
} from 'node:fs'
import { spawnSync } from 'node:child_process'
import { tmpdir } from 'node:os'
import { basename, dirname, extname, isAbsolute, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import { parseAstro, projectParser, svelteScript, astroScript } from './max-props.mjs'

const CHILD_OUTPUT_LIMIT_BYTES = 16 * 1024 * 1024

const FUNCTIONS = new Set(['ArrowFunctionExpression', 'FunctionExpression', 'FunctionDeclaration'])

function templateTree(source, extension, cwd) {
  if (extension === '.svelte') {
    const { parse } = projectParser({ cwd }, 'svelte/compiler', 'svelte')
    return parse(source, { modern: true }).fragment
  }
  return parseAstro(source, { cwd }).body
}

// Client scripts are script code, which the configured script lint checks; their attributes are template.
function templateChildren(node) {
  const isScript = node.type === 'JSXElement' && node.openingElement?.name?.name === 'script'
  return isScript ? [node.openingElement] : Object.values(node)
}

// As in the nested-ternary rule, nesting resets at a function unless acrossFunctions is set.
const isFunction = (node) => FUNCTIONS.has(node.type)
const neverStop = () => false

function nestedConditionals(node, stopsAt, inside = false) {
  if (node === null || typeof node !== 'object') return []
  const conditional = node.type === 'ConditionalExpression'
  const found = conditional && inside ? [node.start] : []
  const nested = !stopsAt(node) && (inside || conditional)
  const children = templateChildren(node).flatMap((child) =>
    nestedConditionals(child, stopsAt, nested),
  )
  return [...found, ...children]
}

export function templateTernaries(source, extension, cwd, { acrossFunctions = false } = {}) {
  return nestedConditionals(templateTree(source, extension, cwd), acrossFunctions ? neverStop : isFunction)
}

const isFrameworkFile = (file) => /\.(svelte|astro)$/.test(file)

// The nested-ternary rule's acrossFunctions, from a JS plugin rule named no-nested-ternary.
function isPluginTernary(name) {
  const separator = name.lastIndexOf('/')
  if (separator < 1 || name.slice(separator + 1) !== 'no-nested-ternary') return false
  const namespace = name.slice(0, separator)
  return namespace !== 'eslint' && namespace !== 'unicorn'
}

const OXLINT_CONFIG_NAMES = ['.oxlintrc.json', '.oxlintrc.jsonc', 'oxlint.config.ts', 'oxlint.config.mts']

// Without --native-config oxlint uses the nearest config file between the file and the cwd.
function configDirectory(file, cwd) {
  const from = relative(cwd, file)
  if (from.startsWith('..') || isAbsolute(from)) return cwd
  for (let dir = dirname(file); dir !== cwd; dir = dirname(dir)) {
    if (OXLINT_CONFIG_NAMES.some((name) => existsSync(join(dir, name)))) return dir
  }
  return cwd
}

const pluginTernaries = ({ rules }) =>
  Object.fromEntries(Object.entries(rules ?? {}).filter(([name]) => isPluginTernary(name)))

// Stands in for the project's no-nested-ternary; schema: false lets it take any options.
const PROBE_PLUGIN = `export default {
  meta: { name: 'probe' },
  rules: {
    'no-nested-ternary': {
      meta: { schema: false },
      create: (context) => ({
        Program(node) {
          if (context.options[0]?.acrossFunctions === true)
            context.report({ node, message: 'acrossFunctions' })
        },
      }),
    },
  },
}
`

// --print-config drops a glob's leading `./`, without which oxlint matches a bare name in any directory.
const anchoredToConfigDir = (globs) => (globs ?? []).map((glob) => `./${glob}`)

const hasAcrossOption = (entry) => [entry].flat().some((option) => option?.acrossFunctions === true)

const mayReportAcross = ({ rules, overrides }) =>
  [{ rules }, ...(overrides ?? [])].some((scope) =>
    Object.values(pluginTernaries(scope)).some(hasAcrossOption),
  )

// Oxlint registers one plugin name per file, so each namespace gets its own copy of the probe.
function probeConfig(scratch, { rules, overrides }) {
  const scopes = (overrides ?? []).map((override) => ({
    files: anchoredToConfigDir(override.files),
    excludeFiles: anchoredToConfigDir(override.excludeFiles),
    rules: pluginTernaries(override),
  }))
  const topLevel = pluginTernaries({ rules })
  const names = [topLevel, ...scopes.map((scope) => scope.rules)].flatMap(Object.keys)
  const namespaces = new Set(names.map((name) => name.slice(0, name.lastIndexOf('/'))))
  const jsPlugins = [...namespaces].map((name, index) => {
    const specifier = join(scratch, `probe-${index}.mjs`)
    writeFileSync(specifier, PROBE_PLUGIN)
    return { name, specifier }
  })
  return { categories: { correctness: 'off' }, jsPlugins, rules: topLevel, overrides: scopes }
}

// Lints an empty stub at each file's path, so that oxlint itself matches the config's overrides.
function probeAcrossFunctions(files, root, oxlint, projectConfig) {
  if (!mayReportAcross(projectConfig)) return []
  // Oxlint reports paths relative to its real working directory, and macOS links its temporary one.
  const scratch = realpathSync(mkdtempSync(join(tmpdir(), 'template-options-')))
  try {
    const probe = probeConfig(scratch, projectConfig)
    const mirror = join(scratch, 'files')
    for (const file of files) {
      mkdirSync(dirname(join(mirror, file)), { recursive: true })
      writeFileSync(join(mirror, file), '<script></script>')
    }
    const config = join(mirror, root, '.oxlintrc.json')
    mkdirSync(dirname(config), { recursive: true })
    writeFileSync(config, JSON.stringify(probe))
    // Named one by one, because Oxlint's directory walk skips .git and .jj, which a path may contain.
    const stubs = files.map((file) => relative(mirror, join(mirror, file)))
    // Oxlint skips some names, such as *.min.svelte, and otherwise fails when it skips them all.
    const diagnostics = lintIn(oxlint, config, mirror, ['--no-error-on-unmatched-pattern', ...stubs])
    const reported = new Set(
      diagnostics
        .filter(({ message }) => message === 'acrossFunctions')
        .map(({ filename }) => resolve(mirror, filename)),
    )
    return files.filter((file) => reported.has(join(mirror, file)))
  } finally {
    rmSync(scratch, { recursive: true, force: true })
  }
}

// The absolute paths of the files for which the project's oxlint config sets acrossFunctions.
function filesAcrossFunctions(files, oxlint, config, loadConfig) {
  const rootOf = (file) =>
    config ? dirname(resolve(config)) : configDirectory(file, process.cwd())
  // A loop, because Map.groupBy needs Node 21 and Oxlint supports Node 20.
  const byRoot = new Map()
  for (const file of files.filter(isFrameworkFile).map((file) => resolve(file))) {
    const root = rootOf(file)
    if (!byRoot.has(root)) byRoot.set(root, [])
    byRoot.get(root).push(file)
  }
  return new Set(
    [...byRoot].flatMap(([root, governed]) =>
      probeAcrossFunctions(governed, root, oxlint, loadConfig(root)),
    ),
  )
}

function checkFile(file, acrossFunctions) {
  const extension = extname(file)
  if (!isFrameworkFile(file)) return []
  const source = readFileSync(file, 'utf8').replace(/^\uFEFF/, '')
  return templateTernaries(source, extension, process.cwd(), { acrossFunctions }).map((offset) => {
    const line = source.slice(0, offset).split('\n').length
    return `${file}:${line}: Nested conditional expression; use if/else or a named helper.`
  })
}

// Isolate the parser-selected script in a TypeScript input, preserving its original line numbers.
function componentInput(source, extension, cwd) {
  const script =
    extension === '.svelte' ? svelteScript(source, { cwd }) : astroScript(source, { cwd })
  if (!script) return undefined
  return (
    source
      .slice(0, script.start)
      .replace(/[^\r\n]/gu, (char) => ' '.repeat(Buffer.byteLength(char))) + script.text
  )
}

function lintDiagnostics(result) {
  if (result.error) throw result.error
  const failure = `oxlint failed: ${result.stdout}\n${result.stderr}`
  if (result.status !== 0 && result.status !== 1) throw new Error(failure)
  try {
    const report = JSON.parse(result.stdout)
    if (!Array.isArray(report.diagnostics)) throw new Error('Missing diagnostics array')
    return report.diagnostics
  } catch (cause) {
    throw new Error(failure, { cause })
  }
}

function unusedDirective(diagnostic) {
  return diagnostic.message.startsWith('Unused oxlint-disable directive')
}

function spanOf(diagnostic) {
  return diagnostic.labels[0].span
}

function containsSpan(outer, inner) {
  return inner.offset >= outer.offset && inner.offset + inner.length <= outer.offset + outer.length
}

function usedExceptions(baseline, enabled, rule) {
  const unused = enabled.filter(unusedDirective)
  return baseline.filter(unusedDirective).flatMap((diagnostic) => {
    const span = spanOf(diagnostic)
    const remaining = unused.filter((other) => containsSpan(span, spanOf(other)))
    if (
      remaining.some(
        (other) => containsSpan(spanOf(other), span) || other.message.includes(`from ${rule}).`),
      )
    )
      return []
    return [{ span, remaining }]
  })
}

function reconcileUnused(diagnostic, exceptions, rule) {
  if (!unusedDirective(diagnostic)) return [diagnostic]
  const span = spanOf(diagnostic)
  const exception = exceptions?.find((entry) => containsSpan(entry.span, span))
  if (!exception) return [diagnostic]
  if (diagnostic.message.includes(`from ${rule}).`)) return []
  if (span.offset !== exception.span.offset || span.length !== exception.span.length)
    return [diagnostic]
  return exception.remaining.map((other) => ({
    ...diagnostic,
    message: other.message,
    labels: other.labels,
  }))
}

function lintIn(oxlint, config, cwd, targets = [cwd]) {
  const args = ['-c', config, '-f', 'json', '--no-ignore', ...targets]
  const result = spawnSync(oxlint, args, {
    cwd,
    encoding: 'utf8',
    maxBuffer: CHILD_OUTPUT_LIMIT_BYTES,
  })
  return lintDiagnostics(result)
}

function lintSynthetic(scratch, { oxlint, plugin, max, pluginNamespace }, enabled) {
  const config = join(scratch, 'config.json')
  writeFileSync(
    config,
    JSON.stringify({
      categories: { correctness: 'off' },
      options: { reportUnusedDisableDirectives: 'warn' },
      jsPlugins: [{ name: pluginNamespace, specifier: plugin }],
      overrides: ['svelte', 'astro'].map((framework) => ({
        files: [`*.${framework}.ts`],
        rules: {
          [`${pluginNamespace}/max-props`]: enabled ? ['error', { max, framework }] : 'off',
        },
      })),
    }),
  )
  return lintIn(oxlint, config, scratch)
}

function lintInputs(scratch, inputs, settings) {
  const diagnostics = lintSynthetic(scratch, settings, true)
  if (settings.usedDirectives) {
    const baseline = lintSynthetic(scratch, settings, false)
    for (const [name, file] of inputs) {
      const forInput = (diagnostic) => basename(diagnostic.filename) === name
      settings.usedDirectives.set(
        resolve(file),
        usedExceptions(
          baseline.filter(forInput),
          diagnostics.filter(forInput),
          `${settings.pluginNamespace}/max-props`,
        ),
      )
    }
  }
  return diagnostics
    .filter((diagnostic) => !unusedDirective(diagnostic))
    .map((diagnostic) => {
      const name = basename(diagnostic.filename)
      const file = inputs.get(name)
      return {
        file,
        line: diagnostic.labels?.[0]?.span?.line ?? 1,
        message: diagnostic.message.replace(
          `Component \`${name}\``,
          () => `Component \`${basename(file)}\``,
        ),
      }
    })
}

export function frameworkProps(
  files,
  { oxlint, plugin, max = 8, pluginNamespace = 'props', cwd = process.cwd(), usedDirectives },
) {
  const scratch = mkdtempSync(join(tmpdir(), 'framework-props-'))
  try {
    const inputs = new Map()
    for (const file of files.filter(isFrameworkFile)) {
      const extension = extname(file)
      const source = readFileSync(file, 'utf8')
      const stripped = source.replace(/^\uFEFF/, '')
      const input = componentInput(stripped, extension, cwd)
      if (input === undefined) continue
      const name = `${inputs.size}${extension}.ts`
      inputs.set(name, file)
      const bomPadding = ' '.repeat(Buffer.byteLength(source) - Buffer.byteLength(stripped))
      writeFileSync(join(scratch, name), bomPadding + input)
    }
    return inputs.size
      ? lintInputs(scratch, inputs, { oxlint, plugin, max, pluginNamespace, usedDirectives })
      : []
  } finally {
    rmSync(scratch, { recursive: true, force: true })
  }
}

function nativeDiagnostics(files, oxlint, config, loadConfig, usedDirectives, rule) {
  if (!files.length) return { diagnostics: [], failed: false }
  const args = config ? ['-c', config] : []
  const run = (extra) =>
    spawnSync(oxlint, [...args, ...extra], {
      encoding: 'utf8',
      maxBuffer: CHILD_OUTPUT_LIMIT_BYTES,
    })
  const result = run(['-f', 'json', '--', ...files])
  const original = lintDiagnostics(result)
  const diagnostics = original.flatMap((diagnostic) =>
    reconcileUnused(diagnostic, usedDirectives.get(resolve(diagnostic.filename)), rule),
  )
  const changed =
    diagnostics.length !== original.length || diagnostics.some((d, i) => d !== original[i])
  const failed = changed ? warningGate(diagnostics, loadConfig) : result.status !== 0
  return { diagnostics, failed }
}

function printConfig(oxlint, config, cwd) {
  const args = config ? ['-c', config] : []
  const result = spawnSync(oxlint, [...args, '--print-config'], {
    encoding: 'utf8',
    cwd,
    maxBuffer: CHILD_OUTPUT_LIMIT_BYTES,
  })
  if (result.error) throw result.error
  if (result.status !== 0)
    throw new Error(`Cannot read effective oxlint config: ${result.stdout}\n${result.stderr}`)
  return JSON.parse(result.stdout)
}

// The configuration oxlint applies in a directory, or from `config` when one is named; read once each.
function configLoader(oxlint, config) {
  const cache = new Map()
  return (dir) => {
    const key = config ? '' : dir
    const cached = cache.get(key) ?? printConfig(oxlint, config, config ? undefined : dir)
    cache.set(key, cached)
    return cached
  }
}

function warningGate(diagnostics, loadConfig) {
  if (diagnostics.some(({ severity }) => severity === 'error')) return true
  const { denyWarnings, maxWarnings } = loadConfig(process.cwd()).options ?? {}
  const warnings = diagnostics.filter(({ severity }) => severity === 'warning').length
  return (denyWarnings && warnings > 0) || warnings > (maxWarnings ?? Infinity)
}

function gitFiles() {
  const result = spawnSync(
    'git',
    ['ls-files', '-z', '--cached', '--others', '--exclude-standard', '--', '*.svelte', '*.astro'],
    {
      encoding: 'utf8',
      maxBuffer: CHILD_OUTPUT_LIMIT_BYTES,
    },
  )
  if (result.error) throw result.error
  if (result.status !== 0 || result.stderr) throw new Error(result.stderr)
  return [...new Set(result.stdout.split('\0').filter(Boolean))].filter(existingPath)
}

function existingPath(file) {
  try {
    lstatSync(file)
    return true
  } catch (error) {
    if (error.code === 'ENOENT' || error.code === 'ENOTDIR') return false
    throw error
  }
}

if (
  process.argv[1] &&
  existsSync(process.argv[1]) &&
  realpathSync(fileURLToPath(import.meta.url)) === realpathSync(process.argv[1])
) {
  const { values, positionals } = parseArgs({
    options: {
      oxlint: { type: 'string', default: 'node_modules/.bin/oxlint' },
      max: { type: 'string', default: '8' },
      'plugin-namespace': { type: 'string', default: 'props' },
      'native-lint': { type: 'boolean' },
      'git-files': { type: 'boolean' },
      'native-config': { type: 'string' },
    },
    allowPositionals: true,
  })
  const max = Number(values.max)
  if (!Number.isSafeInteger(max) || max < 0) throw new Error('max must be a nonnegative integer')
  // --git-files adds the files Git lists to the arguments, so only without it must there be any.
  if (!values['git-files'] && !positionals.length)
    throw new Error('no files to check; pass files, or --git-files for every tracked one')
  const directory = positionals.find((file) => statSync(file).isDirectory())
  if (directory)
    throw new Error(`${directory} is a directory; pass files, or --git-files for every tracked one`)
  // Only the native lint can check a file without a template.
  const unchecked = values['native-lint'] ? undefined : positionals.find((file) => !isFrameworkFile(file))
  if (unchecked)
    throw new Error(`${unchecked} is not a .svelte or .astro file; lint it with oxlint, or pass --native-lint`)
  const files = values['git-files']
    ? [...new Set([...positionals, ...gitFiles()].map((file) => resolve(file)))]
    : positionals
  if (!files.length)
    throw new Error(`no .svelte or .astro files in ${process.cwd()}; run from the project's root`)
  const usedDirectives = values['native-lint'] ? new Map() : undefined
  const props = frameworkProps(files, {
    oxlint: resolve(values.oxlint),
    plugin: fileURLToPath(new URL('max-props.mjs', import.meta.url)),
    max,
    pluginNamespace: values['plugin-namespace'],
    usedDirectives,
  })
  const loadConfig = configLoader(resolve(values.oxlint), values['native-config'])
  const acrossFunctions = filesAcrossFunctions(
    files,
    resolve(values.oxlint),
    values['native-config'],
    loadConfig,
  )
  const reports = [
    ...files.flatMap((file) => checkFile(file, acrossFunctions.has(resolve(file)))),
    ...props.map(({ file, line, message }) => `${file}:${line}: ${message}`),
  ]
  for (const report of reports) console.error(report)
  const native = usedDirectives
    ? nativeDiagnostics(
        files,
        resolve(values.oxlint),
        values['native-config'],
        loadConfig,
        usedDirectives,
        `${values['plugin-namespace']}/max-props`,
      )
    : { diagnostics: [], failed: false }
  for (const diagnostic of native.diagnostics) {
    const line = diagnostic.labels?.[0]?.span?.line ?? 1
    console.error(`${diagnostic.filename}:${line}: ${diagnostic.severity}: ${diagnostic.message}`)
  }
  process.exitCode = reports.length || native.failed ? 1 : 0
}
