import React, { act } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import PasswordForm from './PasswordForm'
import PasswordGenerator from './PasswordGenerator'

const calls = vi.hoisted(() => ({ list: vi.fn(), create: vi.fn(), toast: vi.fn() }))
vi.mock('../api', () => ({ api: { categories: { list: calls.list }, passwords: { create: calls.create } } }))
vi.mock('./ToastProvider', () => ({ useToast: () => ({ success: calls.toast }) }))
vi.mock('../utils/vaultSession', () => ({ assertVaultAccess: () => {}, sessionGeneration: () => 0 }))

let root, host
const generator = () => host.querySelector('.password-generator')
const generate = () => act(async () => { generator().querySelector('button').click() })
const mode = value => act(async () => {
  const select = generator().querySelector('select')
  select.value = value
  select.dispatchEvent(new Event('change', { bubbles: true }))
})
const length = value => act(async () => {
  const input = generator().querySelector('input[type=number]')
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value)
  input.dispatchEvent(new Event('input', { bubbles: true }))
})

beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  host = document.createElement('div')
  document.body.append(host)
  root = createRoot(host)
})
afterEach(async () => {
  await act(async () => root.unmount())
  host.remove()
  vi.unstubAllGlobals()
})

it('génère, régénère et copie le PIN du vrai formulaire sans enregistrer', async () => {
  vi.useFakeTimers({ toFake: ['setTimeout'] })
  const copy = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue()
  calls.list.mockResolvedValue([])
  calls.create.mockClear()
  try {
    await act(async () => root.render(<MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><PasswordForm /></MemoryRouter>))
    const readsAtMount = calls.list.mock.calls.length
    const field = [...host.querySelectorAll('.form-row')].find(row => row.querySelector('label')?.textContent === 'Mot de passe')
    const input = field.querySelector('input')
    await mode('pin')
    expect(generator().querySelector('input').value).toBe('8')
    vi.spyOn(crypto, 'getRandomValues')
      .mockImplementationOnce(bytes => bytes.fill(0))
      .mockImplementationOnce(bytes => { bytes.fill(1); bytes[0] = 0; return bytes })
    await generate()
    expect(input.value).toBe('00000000')
    await generate()
    expect(input.value).toBe('01111111')
    await act(async () => { field.querySelector('button').click() })
    expect(copy).toHaveBeenCalledWith('01111111')
    expect(calls.create).not.toHaveBeenCalled()
    expect(calls.list).toHaveBeenCalledTimes(readsAtMount)
  } finally {
    vi.clearAllTimers()
    vi.useRealTimers()
  }
})

it('conserve le mode mot de passe, ses valeurs et ses options après un passage au mode PIN', async () => {
  const onGenerate = vi.fn()
  await act(async () => root.render(<PasswordGenerator onGenerate={onGenerate} />))
  expect(generator().querySelector('select').value).toBe('password')
  expect(generator().querySelector('input[type=number]').value).toBe('20')
  const options = () => [...generator().querySelectorAll('input[type=checkbox]')]
  expect(options().map(x => x.checked)).toEqual([true, true, true])
  await length('24')
  await act(async () => options()[1].click())
  await mode('pin')
  expect(options()).toHaveLength(0)
  for (const n of ['3', '33', '4.5', '']) {
    await length(n)
    expect(generator().querySelector('button').disabled).toBe(true)
  }
  await mode('password')
  expect(generator().querySelector('input[type=number]').value).toBe('24')
  expect(options().map(x => x.checked)).toEqual([true, false, true])
  vi.spyOn(Math, 'random').mockReturnValue(0)
  await generate()
  expect(onGenerate).toHaveBeenCalledWith('a'.repeat(24))
})

it('ne remplace pas le champ si le hasard sécurisé est indisponible', async () => {
  const onGenerate = vi.fn()
  await act(async () => root.render(<PasswordGenerator onGenerate={onGenerate} />))
  await mode('pin')
  vi.spyOn(crypto, 'getRandomValues').mockImplementation(() => { throw new Error('fixture') })
  await generate()
  expect(onGenerate).not.toHaveBeenCalled()
  expect(generator().querySelector('[role=alert]')).not.toBeNull()
})
