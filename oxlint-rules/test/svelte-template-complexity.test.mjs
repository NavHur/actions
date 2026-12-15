import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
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
    const [[handler], [method], patternDefaults, [constant], [marked], [destructured]] = findings([
      `<p>one</p>\n<p>two</p>\n  <button onclick={(e) => { ${ifs(7)} }}>x</button>`,
      `<p>one</p>\n<p>{new (class { run(e) { ${ifs(7)} } })().run(1)}</p>`,
      pattern,
      `{#if ok}{@const f = (e) => { ${ifs(6)} f(e); }}{/if}`,
      `\uFEFF<button onclick={(e) => { ${ifs(7)} }}>x</button>`,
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
