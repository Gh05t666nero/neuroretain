import { describe, expect, it } from 'vitest'

import { ago, pct, share } from './format'

describe('pct', () => {
  it('rounds down so a value under a threshold never shows the threshold', () => {
    expect(pct(0.496)).toBe(pct(0.49))
    expect(pct(0.5)).toBe(pct(0.5))
    expect(pct(0.29999999999)).toBe(pct(0.3)) // galat floating point tidak menurunkan angka
  })
})

describe('ago', () => {
  const now = Date.parse('2026-12-11T12:00:00Z')
  it('picks the largest fitting unit', () => {
    expect(ago('2026-12-11T11:59:30Z', now)).toBe('baru saja')
    expect(ago('2026-12-11T11:00:00Z', now)).toMatch(/jam/)
    expect(ago('2026-12-01T12:00:00Z', now)).toMatch(/10 hari/)
    expect(ago(null, now)).toBe('belum pernah')
  })
})

describe('share', () => {
  it('stays within [0, 1] and is 0 for an empty whole', () => {
    expect(share(3, 10)).toBe(0.3)
    expect(share(12, 10)).toBe(1)
    expect(share(1, 0)).toBe(0)
  })
})
