import assert from 'node:assert/strict'
import { test } from 'node:test'

import { fixtureTestTimeoutMs, lintConfig, lintFixture } from './fixture-runner.mjs'

const timeout = fixtureTestTimeoutMs

function lint(fixture, options) {
  const rule = options === undefined ? 'error' : ['error', options]
  const config = lintConfig(
    { comments: 'no-long-comment.mjs' },
    { 'comments/no-long-comment': rule },
  )
  return lintFixture(fixture, config).diagnostics
}

test(
  'comment groups preserve boundaries and exempt references, directives and JSDoc',
  { timeout },
  () => {
    const diagnostics = lint('no-long-comment.js.fixture')
    assert.deepEqual(
      diagnostics.map(({ line }) => line),
      [1, 18, 50],
    )
    for (const { code, message } of diagnostics) {
      assert.equal(code, 'comments(no-long-comment)')
      assert.equal(
        message,
        'Comment carries more than 2 lines of rationale. Source comments should say what the code does; ' +
          'why it is this way belongs in documentation. Move it to documentation and leave a one-line pointer.',
      )
    }
  },
)

test('maxLines sets the cap', { timeout }, () => {
  const diagnostics = lint('no-long-comment.js.fixture', { maxLines: 3 })
  assert.deepEqual(
    diagnostics.map(({ line }) => line),
    [50],
  )
  assert.match(diagnostics[0].message, /^Comment carries more than 3 lines of rationale\./)
  const single = lint('no-long-comment.js.fixture', { maxLines: 1 })
  assert.match(single[0].message, /^Comment carries more than 1 line of rationale\./)
})

test('a line naming docsPath is a pointer, and the report names it', { timeout }, () => {
  assert.deepEqual(
    lint('no-long-comment-docs-path.js.fixture').map(({ line }) => line),
    [1, 6],
  )
  const diagnostics = lint('no-long-comment-docs-path.js.fixture', { docsPath: 'docs/adr/' })
  assert.deepEqual(
    diagnostics.map(({ line }) => line),
    [6],
  )
  assert.match(diagnostics[0].message, /Extract it to docs\/adr\/ and leave a one-line pointer\.$/)
})

test('bare carriage returns separate line and block comment prose', { timeout }, () => {
  assert.equal(lint('comments-cr.js.fixture').length, 2)
})
