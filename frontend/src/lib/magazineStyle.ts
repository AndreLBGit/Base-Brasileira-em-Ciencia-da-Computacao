import type { Magazine } from '../types'

/** O site da revista e o endereco do OAI-PMH sem o final /oai. */
export function magazineSite(magazine: Magazine): string {
  return magazine.url_oai_pmh.replace(/\/oai\/?$/, '')
}
