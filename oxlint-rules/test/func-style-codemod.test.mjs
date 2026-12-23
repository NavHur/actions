import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

const here = fileURLToPath(new URL('..', import.meta.url))
const oxlint = join(here, 'max-props/node_modules/.bin/oxlint')

// Runs `oxlint --fix` with only the codemod, and returns the rewritten source and what is left.
function convert(source, file = 'sample.ts') {
  const directory = mkdtempSync(join(tmpdir(), 'func-style-codemod-'))
  try {
    const config = {
      categories: { correctness: 'off' },
      jsPlugins: [{ name: 'codemod', specifier: join(here, 'func-style-codemod.mjs') }],
      rules: { 'codemod/func-style': 'error' },
    }
    writeFileSync(join(directory, '.oxlintrc.json'), JSON.stringify(config))
    writeFileSync(join(directory, file), source)
    const run = spawnSync(oxlint, ['--fix', '-f', 'json', file], { cwd: directory, encoding: 'utf8' })
    if (run.error) throw run.error
    assert.ok([0, 1].includes(run.status), `status ${run.status}, signal ${run.signal}: ${run.stderr}`)
    const { diagnostics } = JSON.parse(run.stdout)
    return {
      output: readFileSync(join(directory, file), 'utf8'),
      left: diagnostics.map(({ message }) => message),
    }
  } finally {
    rmSync(directory, { recursive: true, force: true })
  }
}

const CONVERTED = [
  ['const f = () => 1', 'function f() {\n  return 1\n}'],
  ['export const f = async (a: string): Promise<string> => { return a };', 'export async function f(a: string): Promise<string> { return a }'],
  ['const f = x => ({ x })', 'function f(x) {\n  return { x }\n}'],
  ['const f = <T,>(value: T): T => value', 'function f<T,>(value: T): T {\n  return value\n}'],
  ['const f = (a: unknown): a is string => typeof a === "string"', 'function f(a: unknown): a is string {\n  return typeof a === "string"\n}'],
  ['const f = () => (g(), 2)', 'function f() {\n  return (g(), 2)\n}'],
  ['const f = function () { return this }', 'function f() { return this }'],
  ['const f = async function* f<T>(a: T) { yield a }', 'async function* f<T>(a: T) { yield a }'],
  ['const f = () => {\n  // kept\n}', 'function f() {\n  // kept\n}'],
  ['const f = () => import.meta.url', 'function f() {\n  return import.meta.url\n}'],
  ['const f = x => x.arguments', 'function f(x) {\n  return x.arguments\n}'],
  ['const f = () => class { x = this }', 'function f() {\n  return class { x = this }\n}'],
  ['const f = () => function () { return this }', 'function f() {\n  return function () { return this }\n}'],
]

for (const [source, expected] of CONVERTED)
  test(`converts ${JSON.stringify(source)}`, () => {
    assert.deepEqual(convert(source), { output: expected, left: [] })
  })

test('converts an arrow with a JSX attribute named this', () => {
  const { output, left } = convert('const f = () => <X this={y} />', 'sample.tsx')
  assert.deepEqual(left, [])
  assert.match(output, /^function f\(\)/)
})

// Fixes of nested arrows overlap, so one `--fix` run takes only the outer one.
test('converts nested arrows in a second run', () => {
  const source = 'const outer = () => {\n  const inner = () => 1\n  return inner\n}'
  const { output, left } = convert(convert(source).output)
  assert.deepEqual(left, [])
  assert.match(output, /function outer\(\) \{\n {2}function inner\(\) \{/)
})

for (const source of ['const { name } = () => 1', 'const [f] = () => []'])
  test(`ignores ${source}`, () => assert.deepEqual(convert(source), { output: source, left: [] }))

test('reports both grouped functions', () => {
  const source = 'const a = () => 1, b = () => 2'
  const { output, left } = convert(source)
  assert.equal(output, source)
  assert.equal(left.length, 2)
  assert.match(left[0], /a.*shares a statement/)
  assert.match(left[1], /b.*shares a statement/)
})

test('preserves writes to a JavaScript constant', () => {
  const source = 'const f = () => 1; try { f = () => 2 } catch {}'
  const { output, left } = convert(source, 'sample.js')
  assert.equal(output, source)
  assert.match(left[0], /reassigned/)
})

const BY_HAND = [
  ['const f = async function* named<T>(a: T) { yield a }', 'another name'],
  ['function g() { const f = () => class { [this.key] = 1 } }', '`this`'],
  ['function g() { const f = () => new.target }', 'new.target'],
  ['const f = () => new (class { static { throw new Error() } })()', 'inferred'],
  ['const f = async () => { throw Error() }', 'inferred'],
  ['const f = () => { if (true) return 1; throw Error() }', 'inferred'],
  ['const f = () => { while (true) { throw Error() } }', 'inferred'],
  ['const f = () => { { throw Error() } }', 'inferred'],
  ['const f = () => { try { throw Error() } finally { cleanup() } }', 'inferred'],
  ['const f: () => number = () => 1', 'type annotation'],
  ['let f = () => 1\nf = () => 2', 'reassigned'],
  ['const f = () => 1, g = 2', 'shares a statement'],
  ['switch (1) { case 1: const f = () => 1; f() }', 'not directly in'],
  ['if (x) { const g = () => 1 }', 'not directly in'],
  ['{ const g = () => 1 }', 'not directly in'],
  ['for (;;) { const g = () => 1 }', 'not directly in'],
  ['function g() { const f = () => <this.Comp /> }', '`this`', 'sample.tsx'],
  ['function g() { const f = () => <this.a.Comp></this.a.Comp> }', '`this`', 'sample.tsx'],
  ['const f = function other() { return other }', 'another name'],
  ['function g() { const f = () => this\n return f }', '`this`'],
  ['function g() { const f = () => arguments\n return f }', '`arguments`'],
  ['class A extends B { m() { const f = () => super.m()\n return f } }', '`super`'],
  ['const f = () => /* why */ 1', 'comment'],
  ['const f = () => { throw new Error() }', 'never'],
]

for (const [source, reason, file] of BY_HAND)
  test(`leaves ${JSON.stringify(source)} and says why`, () => {
    const { output, left } = convert(source, file)
    assert.equal(output, source)
    assert.equal(left.length, 1, String(left))
    assert.ok(left[0].includes(reason), left[0])
  })
