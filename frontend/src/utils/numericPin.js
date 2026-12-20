export const PIN_LENGTH = Object.freeze({ min: 4, max: 32, standard: 8 })

export function generateNumericPin(length = PIN_LENGTH.standard) {
  if (!Number.isInteger(length) || length < PIN_LENGTH.min || length > PIN_LENGTH.max) {
    throw new RangeError('Longueur du PIN invalide')
  }

  const bytes = new Uint8Array(length)
  let pin = ''
  while (pin.length < length) {
    globalThis.crypto.getRandomValues(bytes)
    for (const byte of bytes) {
      // 0 à 249 : 25 valeurs équiprobables par chiffre. Rejeter 250 à 255.
      if (byte >= 250) continue
      pin += String(byte % 10)
      if (pin.length === length) break
    }
  }
  return pin
}
