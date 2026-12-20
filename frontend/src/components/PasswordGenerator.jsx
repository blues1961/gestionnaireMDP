import React, { useState } from 'react'
import { generateNumericPin, PIN_LENGTH } from '../utils/numericPin'

function randomChar(pool){ return pool[Math.floor(Math.random() * pool.length)] }

export default function PasswordGenerator({ onGenerate }){
  const [mode, setMode] = useState('password')
  const [pinLength, setPinLength] = useState(String(PIN_LENGTH.standard))
  const [pinError, setPinError] = useState(false)
  const requestedLength = Number(pinLength)
  const validPinLength = Number.isInteger(requestedLength)
    && requestedLength >= PIN_LENGTH.min && requestedLength <= PIN_LENGTH.max
  const [length, setLength] = useState(20)
  const [useSymbols, setUseSymbols] = useState(true)
  const [useDigits, setUseDigits] = useState(true)
  const [useUpper, setUseUpper] = useState(true)

  const generate = () => {
    const lowers = 'abcdefghijklmnopqrstuvwxyz'
    const uppers = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    const digits = '0123456789'
    const symbols = '!@#$%^&*()-_=+[]{};:,.?/'
    let pool = lowers
    if (useUpper) pool += uppers
    if (useDigits) pool += digits
    if (useSymbols) pool += symbols
    let out = ''
    for (let i=0;i<length;i++) out += randomChar(pool)
    onGenerate?.(out)
  }

  return (
    <div className="password-generator">
      <h3 className="password-generator__title">Générateur</h3>
      <label className="password-generator__field">
        Mode : <select value={mode} onChange={e => { setMode(e.target.value); setPinError(false) }}>
          <option value="password">Mot de passe</option>
          <option value="pin">PIN numérique</option>
        </select>
      </label>
      {mode === 'pin' ? (
        <>
          <label className="password-generator__field">
            Longueur du PIN : <input type="number" min={PIN_LENGTH.min} max={PIN_LENGTH.max}
              step="1" value={pinLength} onChange={e => { setPinLength(e.target.value); setPinError(false) }} />
          </label>
          <button type="button" className="btn" disabled={!validPinLength} onClick={() => {
            let pin
            try { pin = generateNumericPin(requestedLength) } catch {
              setPinError(true)
              return
            }
            setPinError(false)
            onGenerate?.(pin)
          }}>Générer</button>
          {pinError && <p className="error" role="alert">Génération sécurisée indisponible dans ce navigateur.</p>}
        </>
      ) : (
        <>
          <label className="password-generator__field">Longueur: <input type="number" min="8" max="128" value={length} onChange={e=>setLength(parseInt(e.target.value))} /></label>
          <label className="password-generator__field"><input type="checkbox" checked={useUpper} onChange={e=>setUseUpper(e.target.checked)} /> Majuscules</label>
          <label className="password-generator__field"><input type="checkbox" checked={useDigits} onChange={e=>setUseDigits(e.target.checked)} /> Chiffres</label>
          <label className="password-generator__field"><input type="checkbox" checked={useSymbols} onChange={e=>setUseSymbols(e.target.checked)} /> Symboles</label>
          <button type="button" className="btn" onClick={generate}>Générer</button>
        </>
      )}
    </div>
  )
}
