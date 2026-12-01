import { describe, expect, it } from 'vitest'
import en from './en.json'
import ptBR from './pt-BR.json'

function keys(obj: object, prefix = ''): string[] {
  return Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === 'object' ? keys(v, `${prefix}${k}.`) : [`${prefix}${k}`]
  )
}

describe('translations', () => {
  it('pt-BR and en define the same keys', () => {
    expect(keys(en).sort()).toEqual(keys(ptBR).sort())
  })
})
