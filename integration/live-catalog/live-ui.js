import { createTongyanClient, TongyanApiError } from './catalog-client.js'

export const api = createTongyanClient({ basePath: new URL('./api/v1', import.meta.url).pathname })
export const i18n = window.TongyanI18n
export const t = (zh, en) => i18n.language === 'en' ? en : zh
export const directions = {
  ai: ['人工智能', 'Artificial intelligence'],
  web: ['软件与 Web', 'Software & Web'],
  hardware: ['嵌入式与硬件', 'Embedded systems'],
}
export const projectCategories = {
  学生科研: ['学生科研', 'Student research'],
  学科竞赛: ['学科竞赛', 'Competition'],
  大创: ['大创', 'Student innovation project'],
  课程项目: ['课程项目', 'Course project'],
}

export function escape(value) {
  return String(value ?? '').replace(/[&<>"']/g, (character) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[character])
}

function originalLanguage(value) {
  if (/\p{Script=Han}/u.test(value)) return 'zh-CN'
  return /[A-Za-z]{2}/.test(value) ? 'en' : ''
}

export function originalTextAttrs(value) {
  const lang = originalLanguage(value ?? '')
  return lang ? `data-original-text lang="${lang}"` : 'data-original-text'
}

export function originalText(value) {
  return value ? `<span ${originalTextAttrs(value)}>${escape(value)}</span>` : ''
}

export function originalLanguageNote(...values) {
  return i18n.language === 'en' && values.flat(Infinity).some((value) => originalLanguage(value ?? '') === 'zh-CN')
    ? '<p class="original-language-note">Includes original content in Chinese.</p>' : ''
}

export function recruitmentText(project, roles = project.roles ?? []) {
  return [project.title, project.goal, project.summary, project.expected_output,
    roles.map((role) => [role.name, role.prerequisites, role.responsibilities, role.required_skills])]
}

export function linkTo(page, params = {}) {
  return './' + page + '?' + new URLSearchParams({ ...params, lang: i18n.language })
}

export function queueExperienceQuestion(question) {
  try {
    sessionStorage.setItem('tongyan-experience-question', question)
    return true
  } catch {
    return false
  }
}

export function takeExperienceQuestion() {
  try {
    const question = sessionStorage.getItem('tongyan-experience-question')
    sessionStorage.removeItem('tongyan-experience-question')
    return question?.trim().slice(0, 500)
  } catch {
    return undefined
  }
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

export function readId(value) {
  return /^\d{1,15}$/.test(value ?? '') && Number(value) > 0 ? Number(value) : null
}

export function readWeeklyHours(value) {
  if (!/^(?:\d+(?:\.\d+)?|\.\d+)$/.test(value ?? '')) return null
  const hours = Number(value)
  return hours >= 0.5 && hours <= 40 ? hours : null
}

export function pageLink(page, text, params = {}, style = 'secondary-button') {
  return `<a href="${escape(linkTo(page, params))}" class="${style}">${text}</a>`
}

export function guestSearchHint(limited = false) {
  if (limited) return t('访客搜索已达上限，请登录后继续，或稍后再试。', 'Guest search limit reached. Sign in to continue or try again later.')
  return t('访客仅显示基础结果，登录后可用完整 AI 推荐与问答。每台设备每 30 分钟限搜 10 次。',
    'Guests see basic results. Sign in for full AI recommendations and answers. 10 guest searches per device every 30 minutes.')
}

export function signInLink() {
  return pageLink('workspace.html', t('登录同研', 'Sign in to Tongyan'),
    { return: location.pathname + location.search + location.hash }, 'primary-button')
}

export function reportLink(kind, id, context = {}) {
  return pageLink('feedback.html', t('反馈问题', 'Report an issue'), { view: 'report', kind, id, ...context }, 'text-button')
}

export function projectStatus(status) {
  switch (status) {
    case 'draft': return t('草稿', 'Draft')
    case 'published': return t('招募中', 'Recruiting')
    case 'paused': return t('暂停招募', 'Recruitment paused')
    case 'ended': return t('已结束', 'Recruitment ended')
    case 'closed': return t('已截止', 'Deadline passed')
    case 'full': return t('无可申请岗位', 'No open roles')
    case 'unavailable': return t('已失效', 'Unavailable')
    default: return t('项目不可用', 'Project unavailable')
  }
}

export function applicationStatus(status, membershipActive = true) {
  switch (status) {
    case 'pending_review': return t('待审核', 'In review')
    case 'awaiting_confirmation': return t('等待确认', 'Awaiting confirmation')
    case 'joined': return membershipActive ? t('已加入', 'Joined') : t('成员关系已结束', 'Membership ended')
    case 'withdrawn': return t('已撤回', 'Withdrawn')
    case 'expired': return t('邀请已过期', 'Invitation expired')
    default: return t('已拒绝', 'Declined')
  }
}

export function beijingDate(value) {
  return new Intl.DateTimeFormat(t('zh-CN', 'en-GB'), {
    timeZone: 'Asia/Shanghai', dateStyle: 'medium', timeStyle: 'short',
  }).format(new Date(value))
}

export function invitationTiming(expiresAt, confirmationDeadline) {
  const deadline = beijingDate(confirmationDeadline ?? expiresAt)
  return confirmationDeadline
    ? t(`入队最晚确认时间（北京时间） · ${deadline}。请在邀请到期和招募截止两者中较早的时间前确认加入。`, `Confirm membership by ${deadline} (China time), before either the invitation expires or recruitment closes.`)
    : t(`邀请有效至 ${deadline}（北京时间）。请在招募截止前确认。`,
      `Invitation expires on ${deadline} (China time). Confirm before recruitment closes.`)
}

export function setupPage(root, draw) {
  i18n.init()
  root.style.overflowWrap = 'anywhere'
  document.addEventListener('tongyan:languagechange', draw)
  window.addEventListener('pageshow', (event) => { if (event.persisted) location.reload() })
}

export function drawPage(root, title, body, notice, { originalTitle = false } = {}) {
  document.title = `${title} · 同研 Tongyan`
  root.innerHTML = `<div class="work-heading"><h1>${originalTitle ? originalText(title) : escape(title)}</h1></div>
    <div class="work-feedback" data-feedback tabindex="-1" role="status"></div>${body}`
  if (notice) showMessage(root.querySelector('[data-feedback]'), notice.text, notice.error)
}
