// Usage: node test.mjs ABSOLUTE_OXLINT_BIN [max-props.mjs|max-props.ts|PLUGIN_PATH].
// Run from the project root supplying parsers and any custom relative plugin path.
import { execFileSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { frameworkProps } from './template-ternaries.mjs'
import * as base from './fixtures.mjs'
import * as frameworks from './fixtures-frameworks.mjs'
import * as react from './fixtures-react.mjs'
import * as unknownProps from './fixtures-unknown.mjs'
import * as nearwork from './fixtures-nearwork.mjs'
import * as slopsubsReactNamespace from './fixtures-slopsubs-react-namespace.mjs'
import * as slopsubs from './fixtures-slopsubs.mjs'

const LIMIT = 8
const TABLES = [base, react, frameworks, unknownProps, slopsubsReactNamespace, slopsubs, nearwork]

// One table per kind across the fixture files; a file name may appear only once.
function merged(kind) {
  const entries = TABLES.flatMap((table) => Object.entries(table[kind] ?? {}))
  const table = Object.fromEntries(entries)
  if (Object.keys(table).length !== entries.length) throw new Error(`duplicate ${kind} fixture`)
  return table
}

const boundaryForms = merged('boundaryForms')
const neverReported = merged('neverReported')
const exactReports = merged('exactReports')
const boundaryLines = merged('boundaryLines')
const here = fileURLToPath(new URL('.', import.meta.url))
const [oxlint, plugin = 'max-props.mjs'] = process.argv.slice(2)
const pluginRoot = ['max-props.mjs', 'max-props.ts'].includes(plugin) ? here : process.cwd()
const pluginPath = resolve(pluginRoot, plugin)
if (oxlint === undefined) throw new Error('usage: node test.mjs ABSOLUTE_OXLINT_BIN [max-props.mjs|max-props.ts|PLUGIN_PATH] (PLUGIN_PATH resolves from the current directory)')

// Fixtures and config go to a temporary directory, removed after the run.
const scratch = mkdtempSync(join(tmpdir(), 'max-props-'))

function writeFixtures() {
  const root = join(scratch, 'fixtures')
  for (const dir of ['ok', 'bad', 'exact']) mkdirSync(join(root, dir), { recursive: true })
  for (const [file, render] of Object.entries(boundaryForms)) {
    writeFileSync(join(root, 'ok', file), render(LIMIT))
    writeFileSync(join(root, 'bad', file), render(LIMIT + 1))
  }
  for (const [file, source] of Object.entries(neverReported))
    writeFileSync(join(root, 'ok', file), source)
  for (const [file, [source]] of Object.entries(exactReports))
    writeFileSync(join(root, 'exact', file), source)
  return root
}

function writeConfig() {
  const config = join(scratch, '.oxlintrc.json')
  const body = {
    categories: { correctness: 'off' },
    jsPlugins: [pluginPath],
    rules: { 'props/max-props': ['error', { max: LIMIT }] },
  }
  writeFileSync(config, JSON.stringify(body, null, 2))
  return config
}

function lint(config, root) {
  const args = ['-c', config, '-f', 'json', root]
  try {
    return execFileSync(oxlint, args, { cwd: process.cwd(), encoding: 'utf8' })
  } catch (error) {
    if (typeof error.stdout === 'string' && error.stdout.length > 0) return error.stdout
    throw error
  }
}

function reportsByFile(output) {
  const byFile = new Map()
  for (const diagnostic of JSON.parse(output).diagnostics) {
    const key = diagnostic.filename.split('fixtures/').pop()
    byFile.set(key, [
      ...(byFile.get(key) ?? []),
      { message: diagnostic.message, line: diagnostic.labels?.[0]?.span?.line },
    ])
  }
  return byFile
}

// Each file's expected reports, one message substring each.
function expectations() {
  const over = [` ${LIMIT + 1} application-defined`]
  return [
    ...Object.keys(boundaryForms).map((file) => [`bad/${file}`, over, boundaryLines[file]]),
    ...Object.keys(boundaryForms).map((file) => [`ok/${file}`, []]),
    ...Object.keys(neverReported).map((file) => [`ok/${file}`, []]),
    ...Object.entries(exactReports).map(([file, [, ...reports]]) => [`exact/${file}`, reports]),
  ]
}

function failures(byFile) {
  const expected = expectations()
  const problems = expected.flatMap(([file, reports, line]) => {
    const messages = byFile.get(file) ?? []
    const matches =
      messages.length === reports.length &&
      reports.every((report) =>
        messages.some(
          (diagnostic) =>
            diagnostic.message.includes(report) && (line === undefined || diagnostic.line === line),
        ),
      )
    return matches
      ? []
      : [
          `${file}: expected ${JSON.stringify(reports)} at line ${line ?? 'any'}, got ${JSON.stringify(messages)}`,
        ]
  })
  return { total: expected.length, problems }
}

const root = writeFixtures()
let byFile
try {
  byFile = reportsByFile(lint(writeConfig(), root))
  const files = ['ok', 'bad', 'exact'].flatMap((dir) =>
    readdirSync(join(root, dir)).map((file) => join(root, dir, file)),
  )
  for (const { file, line, message } of frameworkProps(files, {
    oxlint,
    plugin: pluginPath,
    cwd: process.cwd(),
  })) {
    const key = file.split('fixtures/').pop()
    byFile.set(key, [...(byFile.get(key) ?? []), { line, message }])
  }
} finally {
  rmSync(scratch, { recursive: true, force: true })
}
const { total, problems } = failures(byFile)
console.log(
  `oxlint ${execFileSync(oxlint, ['--version'], { encoding: 'utf8' }).trim()}, plugin ${plugin}`,
)
for (const problem of problems) console.log(`FAIL ${problem}`)
console.log(`${total - problems.length}/${total} fixture expectations hold`)
process.exitCode = problems.length === 0 ? 0 : 1
