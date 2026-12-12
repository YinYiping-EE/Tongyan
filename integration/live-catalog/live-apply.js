import { api, applicationStatus, beijingDate, drawPage, escape, invitationTiming, isUnauthorized,
  linkTo, originalLanguageNote, originalText, originalTextAttrs, pageLink, projectStatus, readId, readWeeklyHours,
  requestError, setupPage, signInLink, t } from './live-ui.js'

const root = document.querySelector('#work-root')
const params = new URLSearchParams(location.search)
const isInvitation = params.has('invitation')
const invitationId = readId(params.get('invitation'))
const projectId = readId(params.get('project'))
const requestedRole = readId(params.get('role'))
const availableHours = readWeeklyHours(params.get('available_hours'))
const draftKey = `tongyan:application:${location.pathname}:${projectId}`
const draftLifetime = 30 * 60 * 1000
let loading = true
let pending = false
let notice
let missing = false
let project
let profile
let application
let member
let draft = { role_id: requestedRole }

function workspace(label = t('查看我的申请', 'My applications')) {
  const address = linkTo('workspace.html', { tab: 'applications' })
  const anchor = application ? `#application-${application.id}` : ''
  return `<a class="secondary-button" href="${escape(address + anchor)}">${label}</a>`
}

const teamLink = () => pageLink('team.html', t('进入团队', 'Open team'), { project: project?.id ?? application.project_id }, 'primary-button')

function roleDetails(role) {
  return `<section class="work-panel">
    <h2>${originalText(role.name)}</h2>
    ${originalLanguageNote(role.name, role.prerequisites, role.responsibilities)}
    <p><strong>${t('所需基础', 'Prerequisites')}</strong> · ${originalText(role.prerequisites)}</p>
    <p><strong>${t('岗位职责', 'Responsibilities')}</strong> · ${originalText(role.responsibilities)}</p>
    <p>${role.min_hours} ${t('小时 / 周', 'hours / week')} · ${role.accepts_beginners
      ? t('接收新手', 'Beginners welcome') : t('要求相关基础', 'Prior knowledge required')}</p>
    <p>${t('招募截止（北京时间）', 'Application deadline (China time)')} · ${beijingDate(project.deadline)}</p>
  </section>`
}

function activeRoles() {
  return (project.recruitment_status ?? project.status) === 'published'
    ? project.roles.filter((role) => role.is_open && role.remaining_capacity > 0) : []
}

function applyForm() {
  if (member) return teamLink()
  if (application) return `<p class="work-note">${applicationStatus(application.status)}</p>${workspace()}`
  const roles = activeRoles()
  if (!roles.length) {
    const status = project.recruitment_status ?? project.status
    return `<p class="work-note">${projectStatus(status === 'published' ? 'full' : status)}</p>
      ${pageLink('projects.html', t('返回项目详情', 'Back to project details'), { project: project.id })}`
  }
  if (!profile) {
    return `<p class="work-note">${t('提交申请前请先填写个人资料。', 'Complete your profile before applying.')}</p>
      ${pageLink('workspace.html', t('完善个人资料', 'Complete my profile'), {
        tab: 'profile', return: location.pathname + location.search,
      }, 'primary-button')}`
  }
  const wanted = readId(draft.role_id) ?? requestedRole
  const changed = wanted && !roles.some((role) => role.id === wanted)
  const selected = changed ? null : roles.find((role) => role.id === wanted) ?? roles[0]
  const showHoursSource = draft.weekly_hours == null && availableHours !== null && availableHours !== profile.weekly_hours
  return `<div class="work-split">
    <form class="work-panel work-form" method="post" data-action="apply">
      ${changed ? `<p class="work-note">${t('原选岗位已不可申请，请核对其他岗位。', 'The originally selected role is unavailable. Review the other roles.')}</p>` : ''}
      <fieldset ${pending ? 'disabled' : ''}>
        <label class="field">${t('申请岗位', 'Role')}
          <select name="role_id" required>${changed ? `<option value="" selected disabled>${t('请选择岗位', 'Select a role')}</option>` : ''}
            ${roles.map((role) => `<option value="${role.id}" ${originalTextAttrs(role.name)} ${role.id === selected?.id ? 'selected' : ''}>${escape(role.name)}</option>`).join('')}</select>
        </label>
        <label class="field">${t('每周可投入时间（小时）', 'Available hours per week')}
          <input type="number" name="weekly_hours" min="0.5" max="40" step="any" required value="${escape(draft.weekly_hours ?? availableHours ?? profile.weekly_hours)}">
          ${showHoursSource ? `<small>${t('沿用本次匹配填写的时间，你可以在这里调整。', 'This is the time you entered for matching. You can adjust it here.')}</small>` : ''}
        </label>
        <label class="field">${t('申请意向', 'Application statement')}
          <textarea name="intent" ${originalTextAttrs(draft.intent)} minlength="20" maxlength="1000" required>${escape(draft.intent)}</textarea>
          <small>${t('写明为什么想参加，以及你可以从什么工作开始。至少 20 个字。', 'Describe why you want to join and what you can contribute. Use at least 20 characters.')}</small>
        </label>
        <div class="form-actions"><button type="submit" class="primary-button">${t('提交申请', 'Submit application')}</button>
          ${pageLink('projects.html', t('返回项目详情', 'Back to project details'), {
            project: project.id, ...(selected && { role: selected.id }), ...(availableHours && { available_hours: availableHours }),
          })}</div>
      </fieldset>
    </form>
    <div data-role-details>${selected ? roleDetails(selected) : ''}</div>
  </div>`
}

function invitationForm() {
  if (application.membership_active) return teamLink()
  if (application.status !== 'awaiting_confirmation') {
    return `<p class="work-note">${applicationStatus(application.status, application.membership_active)}</p>${workspace()}`
  }
  const role = project?.roles.find((item) => item.id === application.role_id)
  const changed = project && project.recruitment_revision !== application.invitation_recruitment_revision
  const roleOpen = role && activeRoles().some((item) => item.id === role.id)
  const hoursTooLow = roleOpen && application.weekly_hours < role.min_hours
  const expiresAt = application.invitation_expires_at
  let confirmationDeadline = application.confirmation_deadline
  if (project) {
    confirmationDeadline = Date.parse(project.deadline) < Date.parse(expiresAt) ? project.deadline : expiresAt
  }
  return `${changed && !notice?.termsReloaded ? `<p class="work-note">${t('邀请发出后招募条件有变化，请核对下方最新条件。',
    'The terms changed after this invitation was sent. Review the current terms below.')}</p>` : ''}
  ${role ? roleDetails(role) : ''}
  <p class="work-note">${t('申请时承诺的每周投入', 'Weekly hours in your application')} · ${application.weekly_hours}
    ${t('小时 / 周', 'hours / week')}</p>
  <p class="work-note">${invitationTiming(expiresAt, confirmationDeadline)}</p>
  ${hoursTooLow ? `<section class="work-panel">
    <p>${t('这份申请的每周投入低于岗位当前要求。如果能满足新要求，可撤回后重新申请。',
      'The hours in this application are below the current minimum. If you can meet the new requirement, withdraw and apply again.')}</p>
    ${workspace(t('管理这份申请', 'Manage this application'))}
  </section>` : roleOpen ? `<form class="work-panel work-form" method="post" data-action="accept">
    <fieldset ${pending ? 'disabled' : ''}>
      <label class="consent"><input name="consent" type="checkbox" required ${draft.consent ? 'checked' : ''}>
        ${t('我已核对目前的招募条件，确认加入团队。', 'I have reviewed the current requirements and agree to join the team.')}</label>
      <div class="form-actions"><button class="primary-button" type="submit">${t('确认加入', 'Confirm and join')}</button></div>
    </fieldset>
  </form>` : `<p class="work-note">${t('该岗位当前不可加入。', 'This role is currently unavailable.')}</p>`}
  <details class="work-panel" data-decline-invitation ${draft.declineOpen ? 'open' : ''}>
    <summary>${t('拒绝邀请', 'Decline invitation')}</summary>
    <form class="work-form" method="post" data-action="decline">
      <fieldset ${pending ? 'disabled' : ''}>
        <label class="field">${t('拒绝原因', 'Reason for declining')}<textarea name="reason"
          ${originalTextAttrs(draft.reason)} required maxlength="500">${escape(draft.reason)}</textarea></label>
        <div class="form-actions"><button type="submit" class="secondary-button">${t('确认拒绝', 'Confirm decline')}</button></div>
      </fieldset>
    </form>
  </details>${workspace()}`
}

function storeDraft() {
  const decline = root.querySelector('[data-decline-invitation]')
  if (decline) draft.declineOpen = decline.open
  for (const input of root.querySelectorAll('form [name]')) {
    draft[input.name] = input.type === 'checkbox' ? input.checked : input.value
  }
}

function saveDraftForSignIn(username) {
  try {
    sessionStorage.setItem(draftKey, JSON.stringify({ username, expires: Date.now() + draftLifetime, ...draft }))
    return true
  } catch {
    return false
  }
}

function restoreDraftAfterSignIn(username) {
  let saved
  try {
    saved = JSON.parse(sessionStorage.getItem(draftKey))
    sessionStorage.removeItem(draftKey)
  } catch {
    return
  }
  if (saved?.username !== username || saved.expires <= Date.now() || !profile || application || member) return
  draft = { role_id: readId(saved.role_id), weekly_hours: readWeeklyHours(saved.weekly_hours),
    intent: typeof saved.intent === 'string' ? saved.intent.slice(0, 1000) : '' }
  notice = { text: t('已恢复上次填写的申请，请核对后提交。', 'Your application draft was restored. Review it before submitting.') }
}

function draw() {
  const title = isInvitation ? t('确认团队邀请', 'Review team invitation') : t('申请加入', 'Apply to join')
  let body = `<p class="work-note" role="status">${t('正在加载…', 'Loading…')}</p>`
  if (!loading) {
    if (missing) body = `<p class="work-note">${t('项目或邀请不可访问。', 'This project or invitation is not available.')}</p>${workspace()}`
    else if (!api.auth.account()) body = signInLink()
    else if (isInvitation && application) {
      const projectTitle = project?.title ?? application.project_title
      body = `<h2>${projectTitle ? originalText(projectTitle) : t('项目已下架', 'Project removed')}</h2>
        ${originalLanguageNote(projectTitle)}` + invitationForm()
    } else if (project) {
      body = `<h2>${originalText(project.title)}</h2>${originalLanguageNote(project.title)}` + applyForm()
    }
  }
  drawPage(root, title, body, notice)
}

async function read() {
  if (isInvitation) {
    if (!invitationId) { missing = true; return }
    application = (await api.applications.mine()).items.find((item) => item.invitation_id === invitationId)
    if (!application) { missing = true; return }
    project = application.status === 'awaiting_confirmation' ? await api.projects.details(application.project_id).catch((error) => {
      if (error.status !== 404) throw error
      return null
    }) : null
  } else {
    if (!projectId) { missing = true; return }
    const [details, basics, entries, teams] = await Promise.all([
      api.projects.details(projectId), api.profile.get(), api.applications.mine(), api.teams.mine(),
    ])
    project = details
    profile = basics
    application = entries.items.find((item) => item.project_id === project.id &&
      ['pending_review', 'awaiting_confirmation'].includes(item.status))
    member = teams.items.some((item) => item.project_id === project.id)
  }
}

async function load() {
  try {
    const account = await api.auth.restoreSession()
    if (account) {
      await read()
      if (!isInvitation && projectId) restoreDraftAfterSignIn(account.username)
    }
  } catch (error) {
    missing = !isUnauthorized(error)
    if (missing && error.status !== 404) notice = { text: t('加载失败，请刷新后重试。', 'Could not load. Reload and try again.'), error: true }
  } finally {
    loading = false
    draw()
  }
}

async function submit(action) {
  const account = api.auth.account()
  if (pending || !account) return
  storeDraft()
  pending = true
  notice = null
  draw()
  try {
    if (action === 'apply') {
      application = await api.applications.submit(project.id, {
        role_id: Number(draft.role_id), weekly_hours: Number(draft.weekly_hours), intent: draft.intent.trim(),
      })
      notice = { text: t('申请已提交。请在“我的申请”查看审核结果，收到邀请后还需确认加入。', 'Application submitted. Check My applications for a decision and confirm your place if invited.') }
    } else if (action === 'accept') {
      await api.applications.accept(invitationId, project.recruitment_revision)
      application = { ...application, status: 'joined', membership_active: true }
      notice = { text: t('已加入团队。进入团队后，打开任务看板查看分配给你的任务。', 'You joined the team. Open the task board to see your assignments.') }
    } else {
      await api.applications.decline(invitationId, draft.reason.trim())
      application = { ...application, status: 'rejected' }
      notice = { text: t('已拒绝邀请。', 'Invitation declined.') }
    }
    draft = {}
  } catch (error) {
    const termsChanged = action === 'accept' && error.code === 'RECRUITMENT_CHANGED'
    const hoursChanged = action === 'accept' && error.code === 'HOURS_TOO_LOW'
    const availabilityChanged = action !== 'decline' &&
      ['RECRUITMENT_CLOSED', 'ROLE_CLOSED', 'ROLE_FULL', 'ROLE_NOT_FOUND'].includes(error.code)
    const invitationChanged = isInvitation && ['APPLICATION_STATE', 'INVITATION_EXPIRED', 'MEMBERSHIP_ENDED'].includes(error.code)
    if (action === 'apply' && isUnauthorized(error)) {
      const saved = saveDraftForSignIn(account.username)
      notice = { text: saved
        ? t('登录已过期。请重新登录后继续填写申请。', 'Your session expired. Sign in again to continue your application.')
        : t('登录已过期。请重新登录。', 'Your session expired. Sign in again.'), error: true }
    } else if (termsChanged || hoursChanged || availabilityChanged || invitationChanged) {
      draft.consent = false
      try {
        await read()
        let message = t('原岗位暂时无法申请或确认，已刷新当前招募状态。', 'The role is unavailable. Recruitment status has been refreshed.')
        if (termsChanged) message = t('招募条件已更新，请核对后重新确认。', 'The terms changed. Review them and confirm again.')
        if (hoursChanged) message = t('岗位最低工时已更新，请核对最新要求。', 'The minimum hours changed. Review the current requirement.')
        if (invitationChanged) message = t('邀请状态已更新，请查看最新进展。', 'The invitation has changed. Check its current status.')
        notice = { text: message, error: true, termsReloaded: termsChanged || hoursChanged }
      } catch (refreshError) {
        missing = refreshError.status === 404
        notice = { text: t('无法刷新招募状态，请重新打开页面。', 'Could not refresh recruitment. Reopen the page.'), error: true }
      }
    } else {
      const fallback = t('操作未完成，请核对当前招募状态与填写内容。', 'Could not complete the action. Check current recruitment and your details.')
      notice = { text: requestError(error, fallback), error: true }
    }
  } finally {
    pending = false
    draw()
    if (notice) root.querySelector('[data-feedback]').focus()
  }
}

setupPage(root, () => { storeDraft(); draw() })
root.addEventListener('submit', (event) => {
  event.preventDefault()
  submit(event.target.dataset.action)
})
root.addEventListener('change', (event) => {
  if (event.target.name === 'role_id') {
    const role = activeRoles().find((item) => item.id === Number(event.target.value))
    if (role) root.querySelector('[data-role-details]').innerHTML = roleDetails(role)
  }
})
draw()
load()
