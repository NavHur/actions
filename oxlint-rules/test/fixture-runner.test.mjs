import assert from 'node:assert/strict'
import { test } from 'node:test'

import { lintConfig, lintFixture, requireCompletedRun, runFixture } from './fixture-runner.mjs'

const diagnostics = 'Function `a` has cognitive complexity 9,'
const config = lintConfig(
  { pbp: 'pbp.mjs' },
  { 'pbp/cognitive-complexity': ['error', { max: 0 }] },
)

function spawnError(code) {
  return Object.assign(new Error(`spawnSync oxlint ${code}`), { code })
}

test('a timed-out run is rejected even after it printed diagnostics', () => {
  const error = spawnError('ETIMEDOUT')
  assert.throws(
    () =>
      requireCompletedRun({ status: null, signal: 'SIGTERM', error, stdout: diagnostics, stderr: '' }),
    (thrown) =>
      thrown.cause === error && /timed out/.test(thrown.message) && thrown.message.includes(diagnostics),
  )
})

test('a timed-out run is rejected even when its signal handler exited 1', () => {
  const error = spawnError('ETIMEDOUT')
  assert.throws(
    () => requireCompletedRun({ status: 1, signal: null, error, stdout: diagnostics, stderr: '' }),
    (thrown) => thrown.cause === error && /timed out/.test(thrown.message),
  )
})

test('a spawn failure is rejected with its cause', () => {
  const error = spawnError('ENOENT')
  assert.throws(
    () => requireCompletedRun({ status: null, signal: null, error, stdout: '', stderr: '' }),
    (thrown) => thrown.cause === error && /failed to run/.test(thrown.message),
  )
})

test('a signal-terminated run is rejected', () => {
  assert.throws(
    () => requireCompletedRun({ status: null, signal: 'SIGKILL', stdout: diagnostics, stderr: '' }),
    /terminated by SIGKILL/,
  )
})

test('lint-violation and clean exits are returned unchanged', () => {
  for (const status of [0, 1]) {
    const result = { status, signal: null, stdout: diagnostics, stderr: '' }
    assert.equal(requireCompletedRun(result), result)
  }
})

test('a fixture run that cannot launch oxlint fails with the launch error', () => {
  assert.throws(
    () =>
      runFixture('cognitive-complexity-appendix-c.ts.fixture', config, {
        oxlint: '/nonexistent/oxlint',
      }),
    /cognitive-complexity-appendix-c\.ts\.fixture.*ENOENT/s,
  )
})

test('a plugin that fails to load is not an empty report', () => {
  const broken = lintConfig({ pbp: 'missing-plugin.mjs' }, {})
  assert.throws(
    () => lintFixture('cognitive-complexity-appendix-c.ts.fixture', broken),
    /printed no JSON report|failed to load|Cannot find/i,
  )
})
