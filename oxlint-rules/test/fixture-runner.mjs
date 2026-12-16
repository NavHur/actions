// Lints one fixture with the package's dev oxlint and a config naming this package's plugin files.
// `make rules` runs the tests that use it; they need `pnpm install --frozen-lockfile` in max-props/.
import { spawnSync } from 'node:child_process'
import { copyFileSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
export const packageDirectory = resolve(here, '..')
export const fixturesDirectory = join(here, 'fixtures')
export const defaultOxlint = join(packageDirectory, 'max-props/node_modules/.bin/oxlint')
export const fixtureProcessTimeoutMs = 30_000
const assertionTimeoutMs = 5_000
export const fixtureTestTimeoutMs = fixtureProcessTimeoutMs + assertionTimeoutMs
const outputTailChars = 2_000

// An oxlint config that loads the named package files (relative to this package) as JS plugins.
export function lintConfig(plugins, rules) {
  return {
    categories: { correctness: 'off' },
    jsPlugins: Object.entries(plugins).map(([name, file]) => ({
      name,
      specifier: join(packageDirectory, file),
    })),
    rules,
  }
}

function describeFailure({ error, signal }) {
  if (error?.code === 'ETIMEDOUT') return `timed out after ${fixtureProcessTimeoutMs} ms`
  if (error) return `failed to run: ${error.message}`
  return `was terminated by ${signal}`
}

// A timeout, spawn failure, or signal is not a lint result, even when the
// killed process handled the signal and exited with a numeric status.
export function requireCompletedRun(result, fixtureName = null) {
  if (!result.error && Number.isInteger(result.status)) return result
  const tail = `${result.stdout ?? ''}${result.stderr ?? ''}`.slice(-outputTailChars)
  const command = fixtureName ? `oxlint on ${fixtureName}` : 'oxlint'
  throw new Error(`${command} ${describeFailure(result)}\n${tail}`, { cause: result.error })
}

// The JSON report of a finished run. A run with no report, such as a plugin
// that failed to load, keeps what oxlint printed in the error.
export function parseLintReport(result, fixtureName) {
  const { stdout, stderr } = requireCompletedRun(result, fixtureName)
  try {
    return JSON.parse(stdout)
  } catch (cause) {
    const tail = `${stdout}${stderr}`.slice(-outputTailChars)
    throw new Error(
      `oxlint on ${fixtureName} printed no JSON report (exit ${result.status})\n${tail}`,
      { cause },
    )
  }
}

// Lints a copy of fixtures/NAME (NAME may name a subdirectory), named without its directory and
// `.fixture` suffix, and returns the finished run. With `source`, lints that text instead.
export function runFixture(fixtureName, config, { oxlint = defaultOxlint, args = [], source } = {}) {
  const directory = mkdtempSync(join(tmpdir(), 'oxlint-rules-'))
  const file = join(directory, basename(fixtureName).replace(/\.fixture$/, ''))
  const configPath = join(directory, '.oxlintrc.json')
  try {
    if (source === undefined) copyFileSync(join(fixturesDirectory, fixtureName), file)
    else writeFileSync(file, source)
    writeFileSync(configPath, JSON.stringify(config))
    const result = spawnSync(oxlint, ['-c', configPath, ...args, file], {
      cwd: directory,
      encoding: 'utf8',
      timeout: fixtureProcessTimeoutMs,
    })
    return requireCompletedRun(result, fixtureName)
  } finally {
    rmSync(directory, { recursive: true, force: true })
  }
}

// The run's exit status and its diagnostics, each with the line its first label starts on.
export function lintFixture(fixtureName, config, options = {}) {
  const args = ['-f', 'json', ...(options.args ?? [])]
  const result = runFixture(fixtureName, config, { ...options, args })
  const { diagnostics } = parseLintReport(result, fixtureName)
  return {
    status: result.status,
    diagnostics: diagnostics.map((diagnostic) => ({
      code: diagnostic.code,
      message: diagnostic.message,
      line: diagnostic.labels?.[0]?.span?.line,
    })),
  }
}
