import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { chmodSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { after, test } from 'node:test'

import { CheckError, checkSvelteTemplates, DEFAULT_LIMITS } from '../svelte-template-complexity.mjs'
import { defaultOxlint, fixtureTestTimeoutMs, packageDirectory } from './fixture-runner.mjs'

const cli = fileURLToPath(new URL('../svelte-template-complexity.mjs', import.meta.url))
// The max-props package installs svelte, so it stands in for a consumer's project root.
const projectRoot = join(packageDirectory, 'max-props')
const LIMITS = { cognitive: 6, cyclomatic: 18 }
const scratch = mkdtempSync(join(tmpdir(), 'svelte-template-complexity-test-'))
after(() => rmSync(scratch, { recursive: true, force: true }))

const ifs = (count) => 'if (e) {} '.repeat(count)
// A switch scores 1 cognitively, so its cases isolate the cyclomatic limit.
const cases = (count) =>
  `switch (e) { ${Array.from({ length: count }, (_, i) => `case ${i}: break;`).join(' ')} }`

let runs = 0
// Each markup as its own .svelte file, checked in one run; the findings per markup, in order.
function findings(markups, options = LIMITS) {
  const directory = join(scratch, String(runs++))
  const files = markups.map((markup, index) => {
    const file = `${directory}-page-${index}.svelte`
    writeFileSync(file, markup)
    return file
  })
  const report = checkSvelteTemplates(files, {
    cwd: projectRoot,
    oxlint: defaultOxlint,
    ...options,
  })
  return files.map((file) => report.findings.filter((finding) => finding.file === file))
}

const messages = (markups, options) =>
  findings(markups, options).map((found) => found.map((finding) => finding.message))

// Each placement holds a handler of cognitive 6, then the same handler one point over.
const PLACEMENTS = {
  'a runes onclick': (body) => `<button onclick={(e) => { ${body} }}>x</button>`,
  'a legacy on:click': (body) => `<button on:click={(e) => { ${body} }}>x</button>`,
  'handlers inside each and if blocks': (body) =>
    `{#if ok}{#each rows as row}<i onclick={(e) => { ${body} }}>{row}</i>{/each}{/if}`,
  'template functions in attributes': (body) => `<p title={((e) => { ${body} })(1)}>x</p>`,
  'type annotations in lang="ts" templates': (body) =>
    `<script lang="ts">let n = 0;</script>\n<button onclick={(e: MouseEvent): void => { ${body} }}>x</button>`,
  'object method shorthand': (body) => `<p>{({ run(e) { ${body} } }).run(1)}</p>`,
  'class method shorthand': (body) => `<p>{new (class { run(e) { ${body} } })().run(1)}</p>`,
  'a function declaration in a class static block': (body) =>
    `<button onclick={class { static handler; static { function f(e) { ${body} } this.handler = f; } }.handler}>x</button>`,
  'a private class member': (body) =>
    `<p>{new (class { #n = 1; run(e) { ${body} return this.#n; } })().run(1)}</p>`,
  'a private static member': (body) =>
    `<button onclick={class { static #n; static { function f(e) { ${body} return this.#n; } this.h = f; } }.h}>x</button>`,
  'a {@const} declaration': (body) => `{#if ok}{@const f = (e) => { ${body} }}{/if}`,
  'each destructuring': (body) => `{#each rows as { f = (e) => { ${body} } }}<i></i>{/each}`,
  'each array': (body) => `{#each rows as [f = (e) => { ${body} }]}<i></i>{/each}`,
  'snippet destructuring': (body) => `{#snippet row({ f = (e) => { ${body} } })}<i></i>{/snippet}`,
  'snippet parameter': (body) => `{#snippet row(f = (e) => { ${body} })}<i></i>{/snippet}`,
  'await then': (body) => `{#await p then { f = (e) => { ${body} } }}<i></i>{/await}`,
  'async methods': (body) => `<p>{new (class { async run(e) { ${body} } })()}</p>`,
  'generator methods': (body) => `<p>{new (class { *run(e) { ${body} } })()}</p>`,
  getters: (body) => `<p>{new (class { get run() { const e = 1; ${body} } })()}</p>`,
}

// Each recursion form is one point under the limit before its own call adds one.
const RECURSION = {
  'this.<key> for a function in an object property': (body) =>
    `<p>{({ run: function (e) { ${body} return this.run(e); } }).run(1)}</p>`,
  'the binding of an assigned callback': (body) =>
    `<script>let handler;</script>\n<button onclick={handler = (e) => { ${body} handler(e); }}>x</button>`,
  'the name of a {@const} declaration': (body) =>
    `{#if ok}{@const f = (e) => { ${body} f(e); }}{/if}`,
  'the name of a named function expression': (body) =>
    `<p>{({ f: function recur(e) { ${body} recur(e); } }).f(1)}</p>`,
}

test(
  'scores every placement at cognitive 6 and reports 7',
  { timeout: fixtureTestTimeoutMs },
  () => {
    const forms = [
      ...Object.entries(PLACEMENTS).map(([name, wrap]) => [name, wrap(ifs(6)), wrap(ifs(7))]),
      ...Object.entries(RECURSION).map(([name, wrap]) => [
        `recursion: ${name}`,
        wrap(ifs(5)),
        wrap(ifs(6)),
      ]),
    ]
    const found = messages(forms.flatMap(([, within, over]) => [within, over]))
    forms.forEach(([name], index) => {
      assert.deepEqual(found[2 * index], [], `${name} within the limit`)
      assert.equal(found[2 * index + 1].length, 1, `${name} over the limit`)
      assert.match(found[2 * index + 1][0], /cognitive complexity 7,/, name)
    })
  },
)

test('accepts cyclomatic 18 and reports 19', { timeout: fixtureTestTimeoutMs }, () => {
  const wrap = PLACEMENTS['a runes onclick']
  const [within, over] = messages([wrap(cases(17)), wrap(cases(18))])
  assert.deepEqual(within, [])
  assert.equal(over.length, 1)
  assert.match(over[0], /complexity of 19/)
})

test('defaults to the rules own limits', { timeout: fixtureTestTimeoutMs }, () => {
  const wrap = PLACEMENTS['a runes onclick']
  const { cognitive } = DEFAULT_LIMITS
  const [within, over] = messages([wrap(ifs(cognitive)), wrap(ifs(cognitive + 1))], {})
  assert.deepEqual(within, [])
  assert.match(over[0], new RegExp(`cognitive complexity ${cognitive + 1},`))
})

test(
  'scores a nested function with its handler and leaves scripts to Oxlint',
  { timeout: fixtureTestTimeoutMs },
  () => {
    const [nested, script, recursive, derived] = messages([
      `<button onclick={(e) => { ${ifs(3)} [1].forEach(() => { if (e) { if (e) {} } }); }}>x</button>`,
      `<script>function heavy(e) { ${ifs(20)} }</script>\n<button onclick={() => {}}>x</button>`,
      `<script>function handler(e) {}</script>\n<button onclick={(e) => { ${ifs(6)} handler(e); }}>x</button>`,
      '<p>{new (class extends Object { constructor() { super(); } })()}</p>',
    ])
    assert.equal(nested.length, 1)
    assert.match(nested[0], /cognitive complexity 8,/)
    assert.deepEqual(script, [], 'script functions are left to Oxlint')
    assert.deepEqual(recursive, [], 'a call to a script function of the same name is not recursion')
    assert.deepEqual(derived, [], 'super() is not recursion')
  },
)

test(
  'reports each finding at its function in the .svelte file',
  { timeout: fixtureTestTimeoutMs },
  () => {
    const pattern = `<p>one</p>\n{#each rows as { f = (e) => { ${ifs(6)} }, g = (e) => { ${ifs(7)} } }}<i></i>{/each}`
    const [[handler], [method], patternDefaults, [constant], [marked], [doubleMarked], [destructured]] = findings([
      `<p>one</p>\n<p>two</p>\n  <button onclick={(e) => { ${ifs(7)} }}>x</button>`,
      `<p>one</p>\n<p>{new (class { run(e) { ${ifs(7)} } })().run(1)}</p>`,
      pattern,
      `{#if ok}{@const f = (e) => { ${ifs(6)} f(e); }}{/if}`,
      `\uFEFF<button onclick={(e) => { ${ifs(7)} }}>x</button>`,
      `\uFEFF\uFEFF<button onclick={(e) => { ${ifs(7)} }}>x</button>`,
      `<script>let { café, ...rest } = {}; let [, handler] = [];</script>\n<button onclick={handler = (e) => { ${ifs(6)} handler(e); }}>x</button>`,
    ])
    assert.deepEqual([handler.line, handler.column], [3, 20])
    assert.match(handler.message, /^Function `<anonymous>` has cognitive/)
    assert.deepEqual([method.line, method.column], [2, 21])
    assert.match(method.message, /^Function `run` has cognitive/)
    // A pattern default is reported at its own position, and its compliant sibling is left alone.
    assert.equal(patternDefaults.length, 1)
    const column = pattern.split('\n')[1].lastIndexOf('(e) =>') + 1
    assert.deepEqual([patternDefaults[0].line, patternDefaults[0].column], [2, column])
    assert.match(constant.message, /Function `f` has cognitive/)
    assert.deepEqual([marked.line, marked.column], [1, 18], 'a byte-order mark takes no column')
    assert.deepEqual([doubleMarked.line, doubleMarked.column], [1, 19])
    // Script bindings from any pattern are declared, and a non-ASCII name shifts no column.
    assert.deepEqual([destructured.line, destructured.column], [2, 28])
  },
)

function checkError(run) {
  let caught
  assert.throws(run, (error) => {
    caught = error
    return error instanceof CheckError
  })
  return caught.message
}

test('rejects a missing target, a target that is not markup, and unparsable markup', () => {
  const options = { cwd: projectRoot, oxlint: defaultOxlint }
  const broken = join(scratch, 'broken.svelte')
  writeFileSync(broken, '<button onclick={(e) => {}>x</button>')
  assert.equal(
    checkError(() => checkSvelteTemplates(['no-such.svelte'], options)),
    'no-such.svelte: no such file or directory',
  )
  assert.equal(
    checkError(() => checkSvelteTemplates([cli], options)),
    `${cli}: not a .svelte file or directory`,
  )
  assert.match(
    checkError(() => checkSvelteTemplates([broken], options)),
    /broken\.svelte: cannot parse/,
  )
})

// An oxlint that prints `stdout` and `stderr` and exits with `status`.
function oxlintStub(name, { status, stdout, stderr = '' }) {
  const path = join(scratch, name)
  const script = `process.stdout.write(${JSON.stringify(stdout)}); process.stderr.write(${JSON.stringify(stderr)}); process.exitCode = ${status}`
  writeFileSync(path, `#!${process.execPath}\n${script}\n`)
  chmodSync(path, 0o755)
  return path
}

test('reports an oxlint that did not lint as an expected failure', () => {
  const markup = join(scratch, 'handler.svelte')
  writeFileSync(markup, '<button onclick={(e) => e}>x</button>')
  const check = (oxlint) => () => checkSvelteTemplates([markup], { cwd: projectRoot, oxlint })
  const clean = '{"number_of_files":1,"diagnostics":[]}'
  const diagnostic =
    '{"filename":"f0.ts","code":"eslint(complexity)","message":"m","labels":[{"span":{"offset":0}}]}'
  const plain = oxlintStub('plain', { status: 1, stdout: 'Failed to load plugin\n' })
  assert.equal(checkError(check(plain)), 'oxlint failed (status 1): Failed to load plugin\n')
  const runs = [
    ['a failing exit with a clean report', 3, clean],
    ['a lint exit with a clean report', 1, clean],
    ['a clean exit with diagnostics', 0, `{"number_of_files":1,"diagnostics":[${diagnostic}]}`],
    ['a report for another file count', 0, '{"number_of_files":2,"diagnostics":[]}'],
  ]
  runs.forEach(([name, status, stdout], index) => {
    const stub = oxlintStub(`stub-${index}`, { status, stdout, stderr: 'oxlint crashed\n' })
    assert.equal(
      checkError(check(stub)),
      `oxlint failed (status ${status}): oxlint crashed\n`,
      name,
    )
  })
  assert.match(checkError(check(join(scratch, 'no-oxlint'))), /^cannot run oxlint: /)
  const foreign = oxlintStub('foreign', {
    status: 1,
    stdout: `{"number_of_files":1,"diagnostics":[${diagnostic.replace('eslint(complexity)', 'other(rule)')}]}`,
  })
  assert.match(checkError(check(foreign)), /cannot check a template expression: m$/)
})

// The command line, end to end: exit codes, findings, the summary and a stackless error.
test('prints findings and a summary and exits 0, 1 or 2', { timeout: fixtureTestTimeoutMs }, () => {
  const ok = join(scratch, 'ok.svelte')
  const heavy = join(scratch, 'heavy.svelte')
  writeFileSync(ok, '<button onclick={() => {}}>x</button>')
  writeFileSync(heavy, `<p>x</p>\n<i onclick={(e) => { ${ifs(7)} }}></i>`)
  const run = (...args) =>
    spawnSync(process.execPath, [cli, '--oxlint', defaultOxlint, '--cognitive', '6', ...args], {
      cwd: projectRoot,
      encoding: 'utf8',
    })
  const clean = run(ok)
  assert.equal(clean.status, 0, clean.stderr)
  assert.match(
    clean.stdout,
    /files scanned: 1; template expressions with functions checked: 1; no complexity findings/,
  )
  const over = run(heavy)
  assert.equal(over.status, 1, over.stderr)
  assert.match(over.stdout, /heavy\.svelte:2:13 Function `<anonymous>` has cognitive/)
  assert.match(
    over.stderr,
    /^1 template expressions exceed the complexity limits \(files scanned: 1;/,
  )
  const typo = run(join(scratch, 'no.svelte'))
  assert.equal(typo.status, 2)
  assert.match(typo.stderr, /no\.svelte: no such file or directory\n$/)
  const badLimit = run('--cyclomatic', 'many', ok)
  assert.equal(badLimit.status, 2)
  assert.equal(badLimit.stderr, '--cyclomatic must be a nonnegative integer\n')
})

test('checks the custom element extension once at its source position', { timeout: fixtureTestTimeoutMs }, () => {
  const markup = '<svelte:options customElement={{tag:"my-el",extend:(base)=>{if(base)return base}}}/>'
  const [reports] = findings([markup], { cognitive: 0 })
  assert.deepEqual(reports.map(({ line, column }) => [line, column]), [[1, markup.indexOf('(base)') + 1]])
})

test('only script-scoped declarations bind assigned handlers', { timeout: fixtureTestTimeoutMs }, () => {
  const declarations = [
    'if (true) { var handler; }',
    'if (true) { let handler; }',
    'function local() { var handler; }',
    'class Local { static { var handler; } }',
  ]
  const markup = declarations.map((code) =>
    `<script lang="ts">${code}</script><button onclick={handler = ((e) => handler(e)) as Handler}>x</button>`,
  )
  assert.deepEqual(messages(markup, { cognitive: 0 }).map((found) => found.length), [1, 0, 0, 0])
})

test('a missing compiler preserves its cause', () => {
  const file = join(scratch, 'example.svelte')
  writeFileSync(file, '<p/>')
  assert.throws(() => checkSvelteTemplates([file], { cwd: scratch }), (error) =>
    error instanceof CheckError && error.cause instanceof Error &&
    /svelte-template-complexity needs svelte\/compiler/.test(error.message),
  )
})

for (const [name, code] of [['missing', 'ENOENT'], ['dir', 'EISDIR']]) {
  test(`a Svelte symlink read failure preserves ${code} and the filename`, () => {
    const directory = mkdtempSync(join(scratch, 'link-'))
    const file = join(directory, `${name}.svelte`)
    symlinkSync(name === 'dir' ? directory : join(directory, name), file)
    assert.throws(() => checkSvelteTemplates([directory], { cwd: projectRoot }), (error) =>
      error instanceof CheckError && error.cause?.code === code && error.message.includes(file),
    )
  })
}
