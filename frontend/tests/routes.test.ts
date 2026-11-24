import { describe, expect, it } from 'vitest'

import { parseHash, routeKey, scholarshipHref } from '../src/routing/routes'

describe('hash routes', () => {
  it('treats an empty hash, #home, or legacy #explore as the home page', () => {
    expect(parseHash('')).toEqual({ name: 'home' })
    expect(parseHash('#home')).toEqual({ name: 'home' })
    expect(parseHash('#explore')).toEqual({ name: 'home' })
    expect(parseHash('#explore?c=Canada')).toEqual({ name: 'home' })
  })

  it('treats any other hash as a record id', () => {
    expect(parseHash('#cgsd-doctoral')).toEqual({ name: 'scholarship', id: 'cgsd-doctoral' })
    expect(parseHash('#usyd-rtp-stipend')).toEqual({ name: 'scholarship', id: 'usyd-rtp-stipend' })
  })
})

describe('link building', () => {
  it('builds shareable scholarship links and route keys', () => {
    expect(scholarshipHref('rmit-research-stipend')).toBe('#rmit-research-stipend')
    expect(routeKey({ name: 'home' })).toBe('home')
    expect(routeKey({ name: 'scholarship', id: 'cgsd-doctoral' })).toBe('scholarship|cgsd-doctoral')
  })
})
