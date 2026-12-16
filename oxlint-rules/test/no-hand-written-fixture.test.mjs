import assert from 'node:assert/strict'
import { test } from 'node:test'

import { fixtureTestTimeoutMs, lintConfig, lintFixture, runFixture } from './fixture-runner.mjs'

const timeout = fixtureTestTimeoutMs
const fixture = 'no-hand-written-fixture.ts.fixture'
// nearwork's ListingInReach fields, which the fixture writes out.
const LISTING = {
  name: 'Listing',
  factory: 'listingInReach(overrides) from src/test/listing-in-reach.ts',
  fields: [
    'id',
    'listingKey',
    'at',
    'address',
    'price',
    'beds',
    'baths',
    'yearBuilt',
    'squareFeet',
    'office',
    'pickedBy',
    'homeType',
    'daysOnMarket',
    'yearlyTax',
    'hoaFee',
    'rentEstimate',
    'commutes',
  ],
}

function config(options) {
  const rule = options === undefined ? 'error' : ['error', options]
  return lintConfig({ guards: 'guards/index.mjs' }, { 'guards/no-hand-written-fixture': rule })
}

function lint(options) {
  return lintFixture(fixture, config(options)).diagnostics
}

test('an object literal writing out 8 or more fields is rejected, unless it is an expected value', { timeout }, () => {
  const diagnostics = lint(LISTING)
  assert.deepEqual(
    diagnostics.map(({ line }) => line),
    [1, 12, 56, 61, 62, 65, 70, 74, 75, 78, 83, 88, 93, 98, 103],
  )
  for (const { code, message } of diagnostics) {
    assert.equal(code, 'guards(no-hand-written-fixture)')
    assert.equal(
      message,
      'Hand-written Listing fixture. Build it with listingInReach(overrides) from src/test/listing-in-reach.ts, ' +
        'passing only the fields the test needs.',
    )
  }
})

test('minFields sets the threshold, and the name is optional', { timeout }, () => {
  const { name, ...unnamed } = LISTING
  assert.deepEqual(lint({ ...LISTING, minFields: 9 }), [])
  const diagnostics = lint({ ...unnamed, minFields: 3 })
  assert.ok(diagnostics.length > 15, JSON.stringify(diagnostics))
  assert.match(diagnostics[0].message, /^Hand-written fixture\. Build it with listingInReach/)
})

test('without options the rule fails loudly instead of passing', { timeout }, () => {
  const [diagnostic] = lint()
  assert.match(diagnostic.message, /needs options \{ fields: \[\.\.\.\], factory: "\.\.\." \}/)
})

test('incomplete options fail the configuration', { timeout }, () => {
  for (const [options, error] of [
    [{ fields: LISTING.fields }, /required property 'factory'/],
    [{ factory: LISTING.factory }, /required property 'fields'/],
    [{ factory: LISTING.factory, fields: [] }, /fewer than 1 items/],
  ]) {
    const result = runFixture(fixture, config(options))
    assert.equal(result.status, 1)
    assert.match(result.stdout + result.stderr, error)
  }
})

test('counts distinct fields using JavaScript property names', { timeout }, () => {
  const options = { fields: ['a', 'b', '0'], minFields: 2, factory: 'make' }
  const { diagnostics } = lintFixture('fixture-keys.js.fixture', config(options))
  assert.deepEqual(diagnostics.map(({ line }) => line), [3])
})
