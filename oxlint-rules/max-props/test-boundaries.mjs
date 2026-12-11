// Regression checks for the build CLI and parser boundaries, independent of oxlint extraction.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import {
  chmodSync,
  cpSync,
  mkdirSync,
  mkdtempSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { frameworkProps } from './template-ternaries.mjs'
import { astroScript, svelteScript } from './framework-components.ts'

const here = fileURLToPath(new URL('.', import.meta.url))
const scratch = mkdtempSync(join(tmpdir(), 'max-props-boundaries-'))

function copyPlugin(destination) {
  cpSync(here, destination, {
    recursive: true,
    filter: (source) => source !== join(here, 'node_modules'),
  })
}

function checkBuildPath() {
  const checkout = join(scratch, 'checkout % café')
  copyPlugin(checkout)
  const formatter = join(scratch, 'formatter')
  writeFileSync(
    formatter,
    `#!/usr/bin/env node
const { readFileSync } = require('node:fs')
JSON.parse(readFileSync(process.argv[2].slice('--config='.length), 'utf8'))
process.stdout.write(readFileSync(0))
`,
    { mode: 0o755 },
  )
  const args = [join(checkout, 'build.mjs'), formatter]
  execFileSync(process.execPath, args)
  execFileSync(process.execPath, [...args, '--check'])
}

function checkParserLoadFailure() {
  const parser = join(scratch, 'node_modules/svelte')
  mkdirSync(parser, { recursive: true })
  writeFileSync(join(parser, 'package.json'), '{}')
  writeFileSync(join(parser, 'compiler.js'), "require('missing-max-props-parser-dependency')")
  assert.throws(() => svelteScript('<script>let a</script>', { cwd: scratch }), {
    code: 'MODULE_NOT_FOUND',
    message: /missing-max-props-parser-dependency/,
  })
}

function checkUnmatchedSvelteRange() {
  const cwd = join(scratch, 'wrong-range')
  const parser = join(cwd, 'node_modules/svelte')
  mkdirSync(parser, { recursive: true })
  writeFileSync(join(parser, 'package.json'), '{}')
  writeFileSync(
    join(parser, 'compiler.js'),
    'exports.parse = () => ({ instance: { content: { start: 100, end: 105 } } })',
  )
  assert.throws(
    () => svelteScript('<script>let a</script>', { cwd }),
    /invalid parsed Svelte instance script range/,
  )
}

function checkAstroRange() {
  const text = '// leading comment 😀\ninterface Props { a: string }\n'
  const source = `\uFEFF---\n${text}---\n<p/>`
  const stripped = source.slice(1)
  const script = astroScript(stripped, { cwd: here })
  assert.equal(script.text, `\n${text}`)
  assert.equal(script.start, 3)
}

function checkAstroParseError() {
  const source = '<p>{a ? }</p>\n<script>let x=1</script>'
  assert.throws(() => astroScript(source, { cwd: here }), /Unexpected token.*\(1:/)
}

function checkClientScriptTernaries() {
  const file = join(scratch, 'client.astro')
  const command = [
    join(here, 'template-ternaries.mjs'),
    '--oxlint',
    join(here, 'node_modules/.bin/oxlint'),
    file,
  ]
  const options = { cwd: here, encoding: 'utf8', stdio: 'pipe' }
  writeFileSync(file, '<script>const x = a ? fn(b ? 1 : 2) : 3</script>\n')
  assert.equal(execFileSync(process.execPath, command, options), '')
  writeFileSync(file, '<script define:vars={{ x: a ? b ? 1 : 2 : 3 }}>const y = 1</script>\n')
  assert.throws(
    () => execFileSync(process.execPath, command, options),
    (error) => error.status === 1 && error.stderr.includes(`${file}:1:`),
  )
}

function checkTemplateTernaries(extension) {
  const bad = join(scratch, `nested.${extension}`)
  const ok = join(scratch, `independent.${extension}`)
  writeFileSync(
    bad,
    [
      '<p>{a ? b ? 1 : 2 : 3}</p>',
      '<p>{(a ? 1 : 2) ? 3 : 4}</p>',
      '<p>{a ? fn(b ? 1 : 2) : 3}</p>',
      '<p>{a ? () => b ? c ? 1 : 2 : 3 : 4}</p>',
    ].join('\n'),
  )
  const script =
    extension === 'svelte'
      ? '<script>let x = a ? b ? 1 : 2 : 3</script>\n'
      : '---\nlet x = a ? b ? 1 : 2 : 3\n---\n'
  writeFileSync(
    ok,
    script +
      [
        '<p>{a ? () => b ? 1 : 2 : 3}</p>',
        '<p>{fn(a ? 1 : 2, b ? 3 : 4)}</p>',
        '<p>literal a ? b ? c : d : e</p>',
      ].join('\n'),
  )
  const command = [
    join(here, 'template-ternaries.mjs'),
    '--oxlint',
    join(here, 'node_modules/.bin/oxlint'),
  ]
  const options = { cwd: here, encoding: 'utf8', stdio: 'pipe' }
  assert.equal(execFileSync(process.execPath, [...command, ok], options), '')
  assert.throws(
    () => execFileSync(process.execPath, [...command, bad], options),
    (error) => {
      assert.equal(error.status, 1)
      const locations = error.stderr
        .trim()
        .split('\n')
        .map((line) => line.split(':').slice(0, 2).join(':'))
      assert.deepEqual(
        locations,
        [1, 2, 3, 4].map((line) => `${bad}:${line}`),
      )
      return true
    },
  )
}

function checkComponentCli() {
  const file = join(scratch, 'instance.svelte')
  const command = [
    join(here, 'template-ternaries.mjs'),
    '--oxlint',
    join(here, 'node_modules/.bin/oxlint'),
    file,
  ]
  const options = { cwd: here, encoding: 'utf8', stdio: 'pipe' }
  writeFileSync(
    file,
    '<div><script type="application/json">{"foo":"bar"}</script></div>\n<script>export let a,b,c,d,e,f,g,h,i;</script>',
  )
  assert.throws(
    () => execFileSync(process.execPath, command, options),
    (error) =>
      error.status === 1 &&
      error.stderr.includes(`${file}:2:`) &&
      error.stderr.includes('9 application-defined'),
  )
  assert.equal(execFileSync(process.execPath, [...command, '--max', '9'], options), '')
}

function nativePlugin(namespace) {
  const props = new URL('max-props.mjs', import.meta.url).href
  if (namespace === 'props') return fileURLToPath(props)
  const merged = join(scratch, 'merged.mjs')
  const pbp = new URL('../pbp.mjs', import.meta.url).href
  writeFileSync(
    merged,
    `import pbp from ${JSON.stringify(pbp)}
import props from ${JSON.stringify(props)}
export default { ...pbp, rules: { ...pbp.rules, ...props.rules } }`,
  )
  return merged
}

function checkRuleDirectives(namespace) {
  const file = join(scratch, 'Alias.svelte')
  const oxlint = join(here, 'node_modules/.bin/oxlint')
  const command = [join(here, 'template-ternaries.mjs'), '--oxlint', oxlint]
  if (namespace !== 'props') command.push('--plugin-namespace', namespace)
  const options = { cwd: here, encoding: 'utf8', stdio: 'pipe' }
  const rule = `${namespace}/max-props`
  const declaration = 'export let a,b,c,d,e,f,g,h,i;'
  writeFileSync(file, `<script>\n// oxlint-disable-next-line ${rule}\n${declaration}\n</script>`)
  assert.equal(execFileSync(process.execPath, [...command, '--', file], options), '')
  const config = join(scratch, 'native.json')
  const plugin = nativePlugin(namespace)
  writeFileSync(
    config,
    JSON.stringify({
      categories: { correctness: 'off' },
      jsPlugins: [{ name: namespace, specifier: plugin }],
      rules: { [rule]: 'error', 'eslint/no-debugger': 'error' },
      options: { reportUnusedDisableDirectives: 'deny' },
    }),
  )
  const native = ['-c', config, '-f', 'json', file]
  assert.throws(
    () => execFileSync(oxlint, native, options),
    (error) => error.status === 1 && error.stdout.includes('Unused oxlint-disable directive'),
  )
  const integrated = [...command, '--native-lint', '--native-config', config, '--', file]
  assert.equal(execFileSync(process.execPath, integrated, options), '')
  writeFileSync(
    file,
    `<script>
// oxlint-disable-next-line ${rule}
${declaration}
// oxlint-disable-next-line ${rule}
let x;
// oxlint-disable-next-line eslint/no-debugger
let y;
</script>`,
  )
  assert.throws(
    () => execFileSync(process.execPath, integrated, options),
    (error) => {
      assert.equal(error.status, 1)
      assert.doesNotMatch(error.stderr, /Alias.svelte:2:/)
      assert.match(error.stderr, /Alias.svelte:4: error: Unused oxlint-disable directive/)
      assert.match(error.stderr, /Alias.svelte:6: error: Unused oxlint-disable directive/)
      return true
    },
  )
  checkMultiRuleDirectives(file, integrated, options, rule, declaration)
  checkUnicodeDirectives(file, integrated, options, rule, declaration)
  const other = namespace === 'props' ? 'pbp' : 'props'
  writeFileSync(
    file,
    `<script>\n// oxlint-disable-next-line ${other}/max-props\n${declaration}\n</script>`,
  )
  assert.throws(
    () => execFileSync(process.execPath, [...command, '--', file], options),
    (error) => error.status === 1 && error.stderr.includes('9 application-defined'),
  )
}

function checkMultiRuleDirectives(file, integrated, options, rule, declaration) {
  for (const rules of [`${rule}, eslint/no-debugger`, `eslint/no-debugger, ${rule}`]) {
    for (const [code, unused] of [
      [declaration + ' debugger;', null],
      [declaration, 'eslint/no-debugger'],
      ['debugger;', rule],
    ]) {
      writeFileSync(file, `<script>\n// oxlint-disable-next-line ${rules}\n${code}\n</script>`)
      assertUnusedRule(integrated, options, unused)
    }
  }
}

function assertUnusedRule(command, options, unused) {
  if (unused) {
    assert.throws(
      () => execFileSync(process.execPath, command, options),
      (error) => error.status === 1 && error.stderr.includes(`from ${unused}).`),
    )
  } else {
    assert.equal(execFileSync(process.execPath, command, options), '')
  }
}

function checkUnicodeDirectives(file, integrated, options, rule, declaration) {
  for (const prefix of ['', '\uFEFF']) {
    checkUnicodePrefix(file, integrated, options, rule, declaration, prefix)
  }
}

function checkUnicodePrefix(file, integrated, options, rule, declaration, prefix) {
  for (const code of [declaration, 'let x;']) {
    writeFileSync(
      file,
      `${prefix}<script lang="ts" data-x="😀">/* oxlint-disable ${rule} */ ${code}</script>`,
    )
    if (code === declaration) {
      assert.equal(execFileSync(process.execPath, integrated, options), '')
    } else {
      assert.throws(
        () => execFileSync(process.execPath, integrated, options),
        (error) => error.status === 1 && error.stderr.includes('Unused oxlint-disable directive'),
      )
    }
  }
}

function checkNativePolicy() {
  const cwd = join(scratch, 'vite-project')
  mkdirSync(cwd)
  symlinkSync(join(here, 'node_modules'), join(cwd, 'node_modules'))
  const file = join(cwd, 'Card.svelte')
  const config = join(cwd, 'lint.json')
  writeFileSync(
    join(cwd, 'vite.config.ts'),
    'import lintConfig from "./lint.json"; export default { lint: lintConfig }',
  )
  const command = [
    join(here, 'template-ternaries.mjs'),
    '--native-lint',
    '--native-config',
    config,
    file,
  ]
  const options = { cwd, encoding: 'utf8', stdio: 'pipe' }
  for (const [severity, gate, fails] of [
    ['error', {}, true],
    ['warn', { denyWarnings: true }, true],
    ['warn', { maxWarnings: 0 }, true],
    ['warn', { maxWarnings: 1 }, false],
    ['warn', {}, false],
  ]) {
    writeFileSync(
      config,
      JSON.stringify({
        categories: { correctness: 'off' },
        jsPlugins: [{ name: 'props', specifier: nativePlugin('props') }],
        rules: { 'eslint/no-debugger': severity, 'props/max-props': 'error' },
        options: { reportUnusedDisableDirectives: 'warn', ...gate },
      }),
    )
    checkNativeWarning(file, command, options, fails, '<script>debugger;</script>')
    checkNativeWarning(
      file,
      command,
      options,
      fails,
      '<script>/* oxlint-disable props/max-props */ export let a,b,c,d,e,f,g,h,i; debugger;</script>',
    )

    writeFileSync(
      file,
      '<script>/* oxlint-disable props/max-props */ export let a,b,c,d,e,f,g,h,i;</script>',
    )
    assert.equal(execFileSync(process.execPath, command, options), '')
  }
  writeFileSync(
    config,
    JSON.stringify({
      categories: { correctness: 'off' },
      jsPlugins: [{ name: 'props', specifier: nativePlugin('props') }],
      rules: { 'props/max-props': 'error' },
      options: { reportUnusedDisableDirectives: 'deny' },
    }),
  )
  writeFileSync(file, '<script>/* oxlint-disable props/max-props */ let a;</script>')
  assert.throws(
    () => execFileSync(process.execPath, command, options),
    (error) => error.status === 1 && /error: Unused oxlint-disable directive/.test(error.stderr),
  )
}

function checkConfigReadFailure() {
  const file = join(scratch, 'ConfigRead.svelte')
  const config = join(scratch, 'config-read.json')
  const oxlint = join(here, 'node_modules/.bin/oxlint')
  const launcher = join(scratch, 'disappearing-oxlint')
  writeFileSync(
    config,
    JSON.stringify({
      categories: { correctness: 'off' },
      jsPlugins: [{ name: 'props', specifier: nativePlugin('props') }],
      rules: { 'props/max-props': 'error' },
      options: { reportUnusedDisableDirectives: 'deny' },
    }),
  )
  writeFileSync(
    file,
    '<script>/* oxlint-disable props/max-props */ export let a,b,c,d,e,f,g,h,i;</script>',
  )
  writeFileSync(
    launcher,
    `#!/bin/sh
"${oxlint}" "$@"
status=$?
for arg in "$@"; do
  if [ "$arg" = "${file}" ]; then rm "$0"; fi
done
exit "$status"
`,
    { mode: 0o755 },
  )
  const command = [
    join(here, 'template-ternaries.mjs'),
    '--oxlint',
    launcher,
    '--native-lint',
    '--native-config',
    config,
    file,
  ]
  assert.throws(
    () => execFileSync(process.execPath, command, { cwd: here, encoding: 'utf8', stdio: 'pipe' }),
    (error) =>
      error.status === 1 && error.stderr.includes('ENOENT') && error.stderr.includes(launcher),
  )
}

function checkNativeWarning(file, command, options, fails, source) {
  writeFileSync(file, source)
  if (fails) {
    assert.throws(
      () => execFileSync(process.execPath, command, options),
      (error) => error.status === 1 && /debugger/.test(error.stderr),
    )
  } else {
    assert.equal(execFileSync(process.execPath, command, options), '')
  }
}

function checkLocalLint() {
  const cwd = join(scratch, 'local')
  mkdirSync(join(cwd, 'tools'), { recursive: true })
  copyPlugin(join(cwd, 'tools/oxlint'))
  symlinkSync(join(here, 'node_modules'), join(cwd, 'node_modules'))
  execFileSync('git', ['init', '-q'], { cwd })
  writeFileSync(join(cwd, '.gitignore'), 'node_modules/\nIgnored.svelte\n')
  const source = '<script>export let a,b,c,d,e,f,g,h,i;</script>'
  writeFileSync(join(cwd, '-New.svelte'), source)
  writeFileSync(join(cwd, 'Ignored.svelte'), source)
  writeFileSync(join(cwd, 'Gone.svelte'), source)
  writeFileSync(join(cwd, 'Tracked.svelte'), source)
  execFileSync('git', ['add', 'Gone.svelte', 'Tracked.svelte'], { cwd })
  rmSync(join(cwd, 'Gone.svelte'))
  mkdirSync(join(cwd, 'old'))
  writeFileSync(join(cwd, 'old/Replaced.svelte'), source)
  execFileSync('git', ['add', 'old/Replaced.svelte'], { cwd })
  rmSync(join(cwd, 'old'), { recursive: true })
  writeFileSync(join(cwd, 'old'), '')
  const command = 'node tools/oxlint/template-ternaries.mjs --native-lint --git-files'

  assert.throws(
    () => execFileSync('sh', ['-c', command], { cwd, encoding: 'utf8', stdio: 'pipe' }),
    (error) => {
      assert.equal(error.status, 1)
      assert.match(
        error.stderr,
        /-New\.svelte:1: Component `-New\.svelte` has 9 application-defined props/,
      )
      assert.match(
        error.stderr,
        /Tracked\.svelte:1: Component `Tracked\.svelte` has 9 application-defined props/,
      )
      assert.doesNotMatch(error.stderr, /Ignored\.svelte|Gone\.svelte|Replaced\.svelte/)
      return true
    },
  )
  mkdirSync(join(cwd, 'hidden'))
  writeFileSync(join(cwd, 'hidden/Card.svelte'), source)
  checkInaccessibleInventory(cwd, command)
  execFileSync('git', ['add', 'hidden/Card.svelte'], { cwd })
  checkInaccessibleInventory(cwd, command)
  rmSync(join(cwd, 'hidden'), { recursive: true })
}

function checkInaccessibleInventory(cwd, command) {
  chmodSync(join(cwd, 'hidden'), 0)
  try {
    if (process.getuid() !== 0) {
      assert.throws(
        () => execFileSync('sh', ['-c', command], { cwd, encoding: 'utf8', stdio: 'pipe' }),
        (error) =>
          error.status === 1 &&
          /could not open directory 'hidden\/': Permission denied/.test(error.stderr),
      )
    }
  } finally {
    chmodSync(join(cwd, 'hidden'), 0o700)
  }
}

function checkComponentNames() {
  const first = join(scratch, 'Card.svelte')
  mkdirSync(join(scratch, 'other'))
  const second = join(scratch, 'other/Card.svelte')
  const unknown = join(scratch, 'Unknown.astro')
  const source = '<script>export let a,b,c,d,e,f,g,h,i;</script>'
  writeFileSync(first, source)
  writeFileSync(second, source)
  writeFileSync(unknown, "---\nimport type { Props } from './types'\n---")
  const command = [
    join(here, 'template-ternaries.mjs'),
    '--oxlint',
    join(here, 'node_modules/.bin/oxlint'),
    first,
    second,
    unknown,
  ]
  assert.throws(
    () => execFileSync(process.execPath, command, { cwd: here, encoding: 'utf8', stdio: 'pipe' }),
    (error) => {
      assert.equal(error.status, 1)
      assert.ok(
        error.stderr.includes(
          first + ':1: Component `Card.svelte` has 9 application-defined props',
        ),
      )
      assert.ok(
        error.stderr.includes(
          second + ':1: Component `Card.svelte` has 9 application-defined props',
        ),
      )
      assert.ok(
        error.stderr.includes(
          unknown + ':2: Component `Unknown.astro` has props this rule cannot count',
        ),
      )
      return true
    },
  )
}

function checkPluginLoadFailure() {
  const plugin = join(scratch, 'broken-plugin.mjs')
  writeFileSync(plugin, "throw new Error('original plugin loader cause')")
  const file = join(scratch, 'Card.svelte')
  assert.throws(
    () =>
      frameworkProps([file], {
        oxlint: join(here, 'node_modules/.bin/oxlint'),
        plugin,
        cwd: here,
      }),
    (error) => {
      assert.match(error.message, /oxlint failed:[\s\S]*original plugin loader cause/)
      assert.ok(error.cause instanceof SyntaxError)
      return true
    },
  )
}

try {
  checkBuildPath()
  checkComponentCli()
  checkRuleDirectives('props')
  checkRuleDirectives('pbp')
  checkConfigReadFailure()
  checkNativePolicy()
  checkLocalLint()
  checkComponentNames()
  checkPluginLoadFailure()
  checkParserLoadFailure()
  checkUnmatchedSvelteRange()
  checkAstroRange()
  checkAstroParseError()
  checkClientScriptTernaries()
  checkTemplateTernaries('svelte')
  checkTemplateTernaries('astro')
  console.log('max-props build and parser boundary checks passed')
} finally {
  rmSync(scratch, { recursive: true, force: true })
}
