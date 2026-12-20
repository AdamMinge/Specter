// Qt's numbers for the keys one is likely to press (Qt.Key), by what they are called.
const SPECIAL: [string, number][] = [
  ['Enter', 0x01000004],
  ['Enter on the number pad', 0x01000005],
  ['Escape', 0x01000000],
  ['Tab', 0x01000001],
  ['Backtab', 0x01000002],
  ['Space', 0x20],
  ['Backspace', 0x01000003],
  ['Delete', 0x01000007],
  ['Insert', 0x01000006],
  ['Home', 0x01000010],
  ['End', 0x01000011],
  ['Left', 0x01000012],
  ['Up', 0x01000013],
  ['Right', 0x01000014],
  ['Down', 0x01000015],
  ['Page up', 0x01000016],
  ['Page down', 0x01000017],
  ['Menu', 0x01000055],
]
const FUNCTION = Array.from({ length: 12 }, (_, i): [string, number] => [`F${i + 1}`, 0x01000030 + i])
const PLAIN = [...'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'].map((key): [string, number] => [key, key.charCodeAt(0)])

export const QT_KEYS: readonly [string, number][] = [...SPECIAL, ...FUNCTION, ...PLAIN]

/** What a key writes; empty when it writes nothing. */
export function textOfKey(key: number, modifiers: string): string {
  if (key < 0x20 || key > 0x7e || /ctrl|alt|meta/.test(modifiers)) return ''
  const text = String.fromCharCode(key)
  return modifiers.includes('shift') ? text : text.toLowerCase()
}
