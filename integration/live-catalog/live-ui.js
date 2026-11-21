import { createTongyanClient, TongyanApiError } from './catalog-client.js'

export const api = createTongyanClient()
export const i18n = window.TongyanI18n
export const t = (zh, en) => i18n.language === 'en' ? en : zh
export const directions = {
  ai: ['人工智能', 'Artificial intelligence'],
  web: ['软件与 Web', 'Software & Web'],
  hardware: ['嵌入式与硬件', 'Embedded systems'],
}

export function escape(value) {
  return String(value ?? '').replace(/[&<>"']/g, (character) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[character])
}

export function linkTo(page, params = {}) {
  return './' + page + '?' + new URLSearchParams({ ...params, lang: i18n.language })
}

export function showMessage(element, text, error = false) {
  element.setAttribute('role', error ? 'alert' : 'status')
  element.classList.toggle('error', error)
  element.textContent = text
}

export function isUnauthorized(error) {
  return error instanceof TongyanApiError && error.status === 401
}

export function requestError(error, fallback) {
  if (!(error instanceof TongyanApiError) || error.status >= 500 || i18n.language === 'en') return fallback
  return error.message
}
