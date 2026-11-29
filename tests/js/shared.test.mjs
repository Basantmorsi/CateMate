// Tests for frontend/shared.js. Run with: node --test tests/js
// Uses only Node's built-in test runner; shared.js is loaded into a small
// fake browser (localStorage, window), so no npm packages are needed.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'

const SHARED_JS = new URL('../../frontend/shared.js', import.meta.url)

function loadShared(savedToken) {
  const store = new Map(savedToken === undefined ? [] : [['cm_token', savedToken]])
  const localStorage = {
    getItem: key => (store.has(key) ? store.get(key) : null),
    setItem: (key, value) => store.set(key, String(value)),
    removeItem: key => store.delete(key),
  }
  const context = vm.createContext({ localStorage, window: { location: {} }, atob, console })
  vm.runInContext(readFileSync(SHARED_JS, 'utf8'), context)
  return { context, store }
}

// A token shaped like the server's (header.payload.signature). The browser
// never checks the signature, so any text will do for it.
function makeToken(payload) {
  const part = obj => Buffer.from(JSON.stringify(obj)).toString('base64url')
  return `${part({ alg: 'HS256', typ: 'JWT' })}.${part(payload)}.signature`
}

const inMinutes = minutes => Math.floor(Date.now() / 1000) + minutes * 60

test('no saved token: not logged in', () => {
  const { context } = loadShared()
  assert.equal(context.cmValidToken(), null)
})

test('expired token: not logged in, and the token is left for cmFetch to handle', () => {
  const token = makeToken({ sub: '3', exp: inMinutes(-60) })
  const { context, store } = loadShared(token)
  assert.equal(context.cmValidToken(), null)
  assert.equal(store.get('cm_token'), token)
})

test('token that is still valid is returned', () => {
  const token = makeToken({ sub: '3', exp: inMinutes(30) })
  const { context } = loadShared(token)
  assert.equal(context.cmValidToken(), token)
})

test('payload using base64url characters (- and _) is read correctly', () => {
  // "???" encodes to "Pz8_" in base64url, which plain atob() would reject.
  const token = makeToken({ sub: '3', exp: inMinutes(30), note: '???>>>' })
  assert.match(token.split('.')[1], /[-_]/)
  const { context } = loadShared(token)
  assert.equal(context.cmValidToken(), token)
})

for (const [label, token] of [
  ['garbage text', 'not-a-token'],
  ['payload that is not JSON', 'aGVhZGVy.bm90IGpzb24.sig'],
  ['token without an expiry time', makeToken({ sub: '3' })],
]) {
  test(`unreadable token (${label}): not logged in`, () => {
    const { context } = loadShared(token)
    assert.equal(context.cmValidToken(), null)
  })
}

// --- cmFieldErrors: server errors grouped by form field ---

test('422 with several fields: one message per field, keyed by field name', () => {
  const { context } = loadShared()
  const result = context.cmFieldErrors({
    detail: [
      { loc: ['body', 'name'], msg: 'String should have at least 1 character' },
      { loc: ['body', 'city_id'], msg: 'Input should be a valid integer' },
      { loc: ['body', 'name'], msg: 'a second problem with the name' },
    ],
  })
  assert.deepEqual({ ...result.fields }, {
    name: 'String should have at least 1 character',
    city_id: 'Input should be a valid integer',
  })
  assert.deepEqual([...result.general], [])
})

test('"Value error, " prefix is removed from custom messages', () => {
  const { context } = loadShared()
  const result = context.cmFieldErrors({
    detail: [{ loc: ['body', 'phone_number'], msg: 'Value error, may only contain digits' }],
  })
  assert.equal(result.fields.phone_number, 'may only contain digits')
})

test('error not tied to one field goes to general', () => {
  const { context } = loadShared()
  const result = context.cmFieldErrors({
    detail: [{ loc: ['body'], msg: 'Value error, latitude and longitude must be sent together' }],
  })
  assert.deepEqual({ ...result.fields }, {})
  assert.deepEqual([...result.general], ['latitude and longitude must be sent together'])
})

test('plain string error (e.g. 409) goes to general', () => {
  const { context } = loadShared()
  const result = context.cmFieldErrors({ detail: 'Email already exists' })
  assert.deepEqual({ ...result.fields }, {})
  assert.deepEqual([...result.general], ['Email already exists'])
})

test('empty or missing body: nothing to show', () => {
  const { context } = loadShared()
  for (const data of [{}, null, undefined, { detail: [] }]) {
    const result = context.cmFieldErrors(data)
    assert.deepEqual({ ...result.fields }, {})
    assert.deepEqual([...result.general], [])
  }
})
