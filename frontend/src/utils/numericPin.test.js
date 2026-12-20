import { describe, expect, it, vi } from 'vitest'
import { generateNumericPin } from './numericPin'

describe('PIN numérique', () => {
  it.each([[4, 4], [32, 32], [undefined, 8]])('longueur demandée %s', (length, expected) => {
    const pin = generateNumericPin(length)
    expect(typeof pin).toBe('string')
    expect(pin.length).toBe(expected)
    expect(/^[0-9]+$/.test(pin)).toBe(true)
  })

  it.each([3, 33, 4.5, NaN, '8', null])('refuse une longueur invalide : %s', length => {
    expect(() => generateNumericPin(length)).toThrow(RangeError)
  })

  it('rejette les six octets hors plage et conserve le zéro initial', () => {
    const rng = vi.spyOn(globalThis.crypto, 'getRandomValues')
      .mockImplementationOnce(bytes => { bytes.set([250, 251, 252, 253, 254, 255, 0, 249]); return bytes })
      .mockImplementationOnce(bytes => { bytes.set([1, 2, 3, 4, 5, 6, 7, 8]); return bytes })
    expect(generateNumericPin()).toBe('09123456')
    expect(rng).toHaveBeenCalledTimes(2)
  })

  it('échoue sans source sûre, sans repli sur Math.random', () => {
    vi.spyOn(globalThis.crypto, 'getRandomValues').mockImplementation(() => { throw new Error('fixture') })
    const insecure = vi.spyOn(Math, 'random')
    expect(() => generateNumericPin()).toThrow()
    expect(insecure).not.toHaveBeenCalled()
  })
})
