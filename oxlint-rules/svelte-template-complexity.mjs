// Oxlint lints only <script> blocks, so functions in Svelte markup escape its complexity rules.
// This companion scores each template expression that holds a function with the same rules, in a
// virtual .ts file. max-props/template-ternaries.mjs checks the markup's nested ternaries.
// Usage, from the project root that has svelte installed:
//   node svelte-template-complexity.mjs [--oxlint BIN] [--cognitive N] [--cyclomatic N] [TARGET...]
// A target is a .svelte file or a directory; the default is the current directory. Exit 0 means
// no findings, 1 findings, and 2 that the check could not run.
import { spawnSync } from 'node:child_process'
import { existsSync, mkdtempSync, readdirSync, readFileSync, realpathSync } from 'node:fs'
import { rmSync, statSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import { projectParser } from './max-props/max-props.mjs'

const COMPLEXITY_PLUGIN = fileURLToPath(new URL('pbp.mjs', import.meta.url))
const RULE_CODES = new Set(['eslint(complexity)', 'pbp(cognitive-complexity)'])
const SKIPPED_DIRECTORIES = new Set(['node_modules', '.svelte-kit', 'build'])
const FUNCTIONS = new Set(['ArrowFunctionExpression', 'FunctionExpression', 'FunctionDeclaration'])
// Svelte's own nodes and binding patterns hold roots without being roots: a pattern has no scope
// to keep, and wrapping it in a function would nest the callbacks in its defaults.
const NOT_A_ROOT =
  /(Tag|Block|Directive|Element|Attribute|Fragment|Component|Boundary|Text|Comment)$|^(Root|Svelte\w*|Property|ObjectPattern|ArrayPattern|AssignmentPattern|RestElement)$/
// A whole expression keeps its bindings, `this` and class scope. A bare `export default` binds no
// name, so a call to an unrelated function cannot look recursive.
const EXPRESSION = ['export default (', ');']
const DECLARATION = ['export ', '']
const CHILD_OUTPUT_LIMIT_BYTES = 64 * 1024 * 1024

// The rules' own defaults: pbp/cognitive-complexity's 15 and Oxlint's complexity 20.
export const DEFAULT_LIMITS = { cognitive: 15, cyclomatic: 20 }

/** An expected failure: a bad target, unparsable markup, or an oxlint that did not lint. */
export class CheckError extends Error {}

function svelteFiles(directory) {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) =>
    entryFiles(directory, entry),
  )
}

function entryFiles(directory, entry) {
  const path = join(directory, entry.name)
  if (!entry.isDirectory()) return entry.name.endsWith('.svelte') ? [path] : []
  return SKIPPED_DIRECTORIES.has(entry.name) ? [] : svelteFiles(path)
}

function expandTarget(target, cwd) {
  const path = resolve(cwd, target)
  if (!existsSync(path)) throw new CheckError(`${target}: no such file or directory`)
  if (statSync(path).isDirectory()) return svelteFiles(path)
  if (!path.endsWith('.svelte')) throw new CheckError(`${target}: not a .svelte file or directory`)
  return [path]
}

const isNode = (value) => typeof value?.type === 'string' && typeof value.start === 'number'
const children = (value) => (Array.isArray(value) ? value : Object.values(value))

function hasFunction(value) {
  if (value === null || typeof value !== 'object') return false
  return (isNode(value) && FUNCTIONS.has(value.type)) || children(value).some(hasFunction)
}

const isRoot = (value) => isNode(value) && !NOT_A_ROOT.test(value.type)

// Roots are the JavaScript nodes Svelte embeds in markup; the rules score their functions.
function collectRoots(value) {
  if (value === null || typeof value !== 'object') return []
  if (isRoot(value)) return hasFunction(value) ? [value] : []
  return children(value).flatMap(collectRoots)
}

function parseMarkup(file, parse) {
  // The Svelte parser drops a leading byte-order mark from its offsets, so drop it here too.
  const source = readFileSync(file, 'utf8').replace(/^\uFEFF/, '')
  try {
    return { source, ast: parse(source, { modern: true, filename: file }) }
  } catch (cause) {
    throw new CheckError(`${file}: cannot parse: ${cause.message}`, { cause })
  }
}

function templateExpressions(file, parse) {
  const { source, ast } = parseMarkup(file, parse)
  const scripts = [ast.instance, ast.module].filter(Boolean)
  const scriptNames = new Set(
    scripts.flatMap((script) => script.content.body.flatMap(declaredNames)),
  )
  return collectRoots(ast.fragment).map((node) => ({
    file,
    source,
    start: node.start,
    text: source.slice(node.start, node.end),
    wrapper: wrapperFor(node, scriptNames),
  }))
}

// The script's bindings are in scope in the markup, so declare them before the expression.
function wrapperFor(node, scriptNames) {
  const declaration = node.type === 'VariableDeclaration'
  const own = new Set(declaration ? declaredNames(node) : [])
  const names = [...scriptNames].filter((name) => !own.has(name))
  const [prefix, suffix] = declaration ? DECLARATION : EXPRESSION
  return [names.length ? `let ${names.join(', ')}; ${prefix}` : prefix, suffix]
}

// The names a top-level script statement binds.
function declaredNames(statement) {
  switch (statement.type) {
    case 'ExportNamedDeclaration':
      return statement.declaration ? declaredNames(statement.declaration) : []
    case 'VariableDeclaration':
      return statement.declarations.flatMap((declarator) => patternNames(declarator.id))
    case 'FunctionDeclaration':
    case 'ClassDeclaration':
      return statement.id ? [statement.id.name] : []
    case 'ImportDeclaration':
      return statement.specifiers.map((specifier) => specifier.local.name)
    default:
      return []
  }
}

// A hole in an array pattern is null and binds nothing.
function patternNames(pattern) {
  switch (pattern?.type) {
    case 'Identifier':
      return [pattern.name]
    case 'Property':
      return patternNames(pattern.value)
    case 'ObjectPattern':
      return pattern.properties.flatMap(patternNames)
    case 'ArrayPattern':
      return pattern.elements.flatMap(patternNames)
    case 'AssignmentPattern':
      return patternNames(pattern.left)
    case 'RestElement':
      return patternNames(pattern.argument)
    default:
      return []
  }
}

function lintReport(result, count) {
  if (result.error)
    throw new CheckError(`cannot run oxlint: ${result.error.message}`, { cause: result.error })
  const report = completedReport(result, count)
  if (report === undefined)
    throw new CheckError(
      `oxlint failed (status ${result.status}): ${result.stderr || result.stdout}`,
    )
  return report.diagnostics
}

// oxlint exits 0 for a clean scan and 1 with diagnostics, and reports every file it linted. Any
// other run did not lint, and this returns undefined.
function completedReport({ status, stdout }, count) {
  if (status !== 0 && status !== 1) return undefined
  let report
  try {
    report = JSON.parse(stdout)
  } catch {
    return undefined
  }
  const linted = report?.number_of_files === count
  return linted && status === Number(report.diagnostics.length > 0) ? report : undefined
}

function position(source, offset) {
  const before = source.slice(0, offset).split('\n')
  return { line: before.length, column: before.at(-1).length + 1 }
}

function toFinding(entry, diagnostic, expressionIndex) {
  if (!RULE_CODES.has(diagnostic.code))
    throw new CheckError(`${entry.file}: cannot check a template expression: ${diagnostic.message}`)
  const [prefix] = entry.wrapper
  const bytes = Buffer.from(prefix + entry.text)
  const offset = diagnostic.labels[0].span.offset
  const inExpression = bytes.subarray(Buffer.byteLength(prefix), offset).toString()
  return {
    file: entry.file,
    ...position(entry.source, entry.start + inExpression.length),
    message: diagnostic.message,
    expressionIndex,
  }
}

function scan(entries, { oxlint, cognitive, cyclomatic }) {
  const directory = mkdtempSync(join(tmpdir(), 'svelte-template-complexity-'))
  try {
    entries.forEach(({ text, wrapper: [prefix, suffix] }, index) =>
      writeFileSync(join(directory, `f${index}.ts`), `${prefix}${text}${suffix}\n`),
    )
    const config = join(directory, 'config.json')
    const rules = {
      complexity: ['error', { max: cyclomatic }],
      'pbp/cognitive-complexity': ['error', { max: cognitive }],
    }
    const plugin = { name: 'pbp', specifier: COMPLEXITY_PLUGIN }
    const body = { categories: { correctness: 'off' }, jsPlugins: [plugin], rules }
    writeFileSync(config, JSON.stringify(body))
    const result = spawnSync(oxlint, ['-c', config, '-f', 'json', directory], {
      encoding: 'utf8',
      maxBuffer: CHILD_OUTPUT_LIMIT_BYTES,
    })
    return lintReport(result, entries.length).map((diagnostic) => {
      const index = Number(/f(\d+)\.ts$/.exec(diagnostic.filename)[1])
      return toFinding(entries[index], diagnostic, index)
    })
  } finally {
    rmSync(directory, { recursive: true, force: true })
  }
}

/**
 * Scores every function in the markup of the .svelte files under `targets`, relative to `cwd`,
 * with Oxlint's complexity rules. Returns the files scanned, the template expressions checked, and each
 * finding with its position in the .svelte file. Throws CheckError when the check cannot run.
 */
export function checkSvelteTemplates(targets, options = {}) {
  const { cwd = process.cwd(), cognitive, cyclomatic } = { ...DEFAULT_LIMITS, ...options }
  const oxlint = options.oxlint ?? resolve(cwd, 'node_modules/.bin/oxlint')
  const files = targets.flatMap((target) => expandTarget(target, cwd)).toSorted()
  const { parse } = projectParser({ cwd }, 'svelte/compiler', 'svelte')
  const expressions = files.flatMap((file) => templateExpressions(file, parse))
  const findings = expressions.length ? scan(expressions, { oxlint, cognitive, cyclomatic }) : []
  return { files: files.length, expressions: expressions.length, findings }
}

function limit(values, name) {
  if (values[name] === undefined) return DEFAULT_LIMITS[name]
  const value = Number(values[name])
  if (!Number.isSafeInteger(value) || value < 0)
    throw new CheckError(`--${name} must be a nonnegative integer`)
  return value
}

function printReport({ files, expressions, findings }) {
  for (const { file, line, column, message } of findings)
    console.log(`${relative(process.cwd(), file)}:${line}:${column} ${message}`)
  const summary = `files scanned: ${files}; template expressions with functions checked: ${expressions}`
  const failing = new Set(findings.map((finding) => finding.expressionIndex)).size
  if (failing === 0) {
    console.log(`${summary}; no complexity findings`)
    return 0
  }
  console.error(`${failing} template expressions exceed the complexity limits (${summary})`)
  return 1
}

function main() {
  const { values, positionals } = parseArgs({
    options: {
      oxlint: { type: 'string' },
      cognitive: { type: 'string' },
      cyclomatic: { type: 'string' },
    },
    allowPositionals: true,
  })
  const options = {
    oxlint: values.oxlint && resolve(values.oxlint),
    cognitive: limit(values, 'cognitive'),
    cyclomatic: limit(values, 'cyclomatic'),
  }
  return printReport(checkSvelteTemplates(positionals.length ? positionals : ['.'], options))
}

if (
  process.argv[1] &&
  existsSync(process.argv[1]) &&
  realpathSync(fileURLToPath(import.meta.url)) === realpathSync(process.argv[1])
) {
  try {
    process.exitCode = main()
  } catch (error) {
    const expected = error instanceof CheckError || error.code?.startsWith('ERR_PARSE_ARGS')
    console.error(expected ? error.message : (error.stack ?? String(error)))
    process.exitCode = 2
  }
}
