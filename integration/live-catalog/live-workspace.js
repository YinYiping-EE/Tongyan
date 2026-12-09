import { api, applicationStatus, beijingDate, directions, escape, i18n, invitationTiming, isUnauthorized, linkTo,
  originalLanguageNote, originalText, pageLink,
  projectStatus, requestError, showMessage, t } from './live-ui.js'
import { bindSkillFields, skillField, skillTags } from './skill-tags.js'
import { createRoleComparison } from './role-comparison.js'

const root = document.querySelector('#work-root')
const params = new URLSearchParams(location.search)
const tabs = {
  actions: ['待处理', 'To do'],
  saved: ['我的收藏', 'Saved projects'],
  profile: ['个人资料', 'My profile'],
  applications: ['我的申请', 'My applications'],
  teams: ['我的团队', 'My teams'],
  manage: ['我发起的项目', 'My projects'],
  security: ['账号安全', 'Account security'],
}
const requestedTab = document.body.dataset.page === 'profile' ? 'profile' : params.get('tab')
const tab = Object.hasOwn(tabs, requestedTab) ? requestedTab : 'actions'
const roleComparison = tab === 'saved' && params.has('compare') ? createRoleComparison(root, render) : null
let mode = params.get('mode') === 'register' ? 'register' : 'login'
let ready = false
let loadFailed = false
let saving = false
let profile = null
let favorites = []
let applications = []
let teams = []
let projects = []
let actionItems = null
let notice = null

function returnAddress() {
  const value = params.get('return')
  if (!value) return null
  try {
    const address = new URL(value, location.href)
    const pages = ['index.html', 'projects.html', 'publish.html', 'apply.html', 'team.html', 'library.html', 'feedback.html', 'manage.html', 'match.html', 'admin.html']
    const allowed = pages.some((page) => address.pathname === new URL('./' + page, location.href).pathname)
    if (address.origin !== location.origin || address.username || address.password ||
        !allowed) return null
    address.searchParams.set('lang', i18n.language)
    return address.pathname + address.search + address.hash
  } catch {
    return null
  }
}

function workspaceLink(options) {
  const back = returnAddress()
  return escape(linkTo('workspace.html', back ? { ...options, return: back } : options))
}

function authForm(draft) {
  const register = mode === 'register'
  const action = register ? t('注册账号', 'Create account') : t('登录', 'Sign in')
  const alternate = register ? t('已有账号，去登录', 'Already have an account? Sign in') : t('使用邀请码注册', 'Register with an invitation')
  return `<form class="work-panel work-form work-single" method="post" data-form="${mode}">
    <fieldset ${saving ? 'disabled' : ''}>
      <div class="form-grid">
        <label class="field wide">${t('用户名', 'Username')}
          <input name="username" required minlength="6" maxlength="24" pattern="[A-Za-z0-9_]{6,24}"
            value="${escape(draft.username)}" autocomplete="username" autocapitalize="none">
          ${register ? `<small>${t('6–24 个字母、数字或下划线。', 'Use 6–24 letters, digits, or underscores.')}</small>` : ''}
        </label>
        <label class="field wide">${t('密码', 'Password')}
          <input type="password" name="password" required minlength="8" maxlength="64"
            autocomplete="${register ? 'new-password' : 'current-password'}">
          ${register ? `<small>${t('8–64 个字符，至少包含字母和数字。', 'Use 8–64 characters, including letters and digits.')}</small>` : ''}
        </label>
        ${register ? `<label class="field wide">${t('邀请码', 'Invitation code')}
          <input name="invite_code" required minlength="8" maxlength="128" autocapitalize="none" spellcheck="false">
        </label>` : ''}
      </div>
      <div class="form-actions">
        <button class="primary-button" type="submit">${saving ? t('正在提交…', 'Submitting…') : action}</button>
        <a class="secondary-button" href="${workspaceLink({ tab, mode: register ? 'login' : 'register' })}">${alternate}</a>
        ${pageLink('guide.html', t('试用指南', 'Pilot guide'), {}, 'text-button')}
      </div>
    </fieldset>
  </form>`
}

function profileForm(draft) {
  const interest = draft.interest ?? profile?.interest ?? ''
  const directionOptions = Object.entries(directions)
  if (interest && !Object.hasOwn(directions, interest)) directionOptions.push([interest, [interest, interest]])
  return `<form class="work-panel work-form" method="post" data-form="profile">
    <fieldset ${saving ? 'disabled' : ''}>
      <div class="form-grid">
        <label class="field">${t('称呼', 'Display name')}
          <input name="display_name" required maxlength="30" value="${escape(draft.display_name ?? profile?.display_name)}">
        </label>
        <label class="field">${t('项目方向', 'Project focus')}
          <select name="interest" required>
            <option value="">${t('选择方向', 'Choose a focus')}</option>
            ${directionOptions.map(([value, label]) => `<option value="${escape(value)}" ${interest === value ? 'selected' : ''}>
              ${escape(t(...label))}</option>`).join('')}
          </select>
        </label>
        <label class="field">${t('每周可投入时间（小时）', 'Available hours per week')}
          <input type="number" name="weekly_hours" required min="0.5" max="40" step="any" value="${escape(draft.weekly_hours ?? profile?.weekly_hours)}">
        </label>
        ${skillField('skills', t('已有技能', 'Skills'), draft.skills ?? profile?.skills.join(', '), { required: true })}
        <label class="field wide">${t('感兴趣的岗位', 'Preferred roles')}
          <input name="preferred_roles" value="${escape(draft.preferred_roles ?? profile?.preferred_roles.join(', '))}">
          <small>${t('选填，最多 12 项，以逗号分隔。', 'Optional. Enter up to 12 roles separated by commas.')}</small>
        </label>
        <label class="field wide">${t('相关经历', 'Relevant experience')}
          <textarea name="experience" maxlength="2000">${escape(draft.experience ?? profile?.experience)}</textarea>
        </label>
        <label class="field wide">${t('联系方式（选填）', 'Contact information (optional)')}
          <input name="contact" maxlength="200" value="${escape(draft.contact ?? profile?.contact)}">
        </label>
        <label class="check-option wide"><input name="share_contact" type="checkbox" value="1"
          ${(draft.share_contact ?? profile?.share_contact) ? 'checked' : ''}>
          ${t('向我已加入团队的当前成员共享联系方式', 'Share my contact information with current teammates')}
        </label>
      </div>
      <div class="form-actions">
        <button class="primary-button" type="submit">${saving ? t('正在保存…', 'Saving…') : t('保存资料', 'Save profile')}</button>
        ${returnAddress() ? `<a class="secondary-button" href="${escape(returnAddress())}">${t('返回上一页', 'Return to previous page')}</a>` : ''}
      </div>
    </fieldset>
  </form>`
}

function passwordForm() {
  const passwordFields = [
    ['current_password', '当前密码', 'Current password', 'current-password'],
    ['new_password', '新密码', 'New password', 'new-password'],
    ['confirm_password', '确认新密码', 'Confirm new password', 'new-password'],
  ]
  return `<form class="work-panel work-form work-single" method="post" data-form="password">
    <fieldset ${saving ? 'disabled' : ''}>
      <p class="work-note">${t('修改密码后，所有设备都需要重新登录。', 'After you change your password, all devices must sign in again.')}</p>
      <div class="form-grid">
        ${passwordFields.map(([name, zh, en, autocomplete]) => `<label class="field wide">${t(zh, en)}
          <input type="password" name="${name}" required minlength="8" maxlength="64" autocomplete="${autocomplete}">
          ${name === 'new_password' ? `<small>${t('8–64 个字符，至少包含字母和数字。', 'Use 8–64 characters, including letters and digits.')}</small>` : ''}
        </label>`).join('')}
      </div>
      <div class="form-actions"><button type="submit" class="primary-button">${t('修改密码', 'Change password')}</button></div>
    </fieldset>
  </form>`
}

function savedProjects() {
  if (roleComparison) return roleComparison.html()
  if (!favorites.length) return `<section class="work-panel work-empty">
    <h2>${t('还没有收藏的项目', 'No saved projects yet')}</h2>
    <a href="${escape(linkTo('projects.html'))}" class="secondary-button">${t('浏览项目库', 'Browse projects')}</a>
  </section>`

  return `<div class="work-shortcuts saved-project-tools">
    ${pageLink('workspace.html', t('比较岗位', 'Compare roles'), {tab: 'saved', compare: ''}, 'primary-button')}
  </div><section class="work-panel work-list" aria-label="${t('收藏列表', 'Saved projects list')}">
    ${favorites.map((item) => `<article class="work-row">
      <div class="row-content">
        <h3>${item.title ? originalText(item.title) : t('项目已下架', 'Project removed')}</h3>
        ${originalLanguageNote(item.title)}
        <span class="work-status ${item.status === 'published' ? 'published' : ''}">${projectStatus(item.status)}</span>
      </div>
      <div class="row-actions">
        ${item.status !== 'unavailable' ? `<a href="${escape(linkTo('projects.html', { project: item.project_id }))}" class="secondary-button">${t('查看详情', 'View details')}</a>` : ''}
        <button class="text-button" type="button" data-remove="${item.project_id}" ${saving ? 'disabled' : ''}>
          ${t('取消收藏', 'Remove saved project')}</button>
      </div>
    </article>`).join('')}
  </section>`
}

function myApplications() {
  if (!applications.length) return `<section class="work-panel work-empty">
    <h2>${t('还没有申请', 'No applications yet')}</h2>
    ${pageLink('projects.html', t('浏览项目库', 'Browse projects'))}
  </section>`
  const ordered = [...applications].sort((left, right) =>
    Number(right.status === 'awaiting_confirmation') - Number(left.status === 'awaiting_confirmation'))
  return `<section class="work-panel work-list">
    ${ordered.map((entry) => `<article class="work-row" id="application-${entry.id}" tabindex="-1">
      <div class="row-content">
        <h3>${entry.project_title ? originalText(entry.project_title) : t('项目已下架', 'Project removed')}</h3>
        ${originalLanguageNote(entry.project_title, entry.role_name, entry.intent, entry.reason)}
        <span class="work-status ${entry.membership_active ? 'joined' : ''}">${applicationStatus(entry.status, entry.membership_active)}</span>
        <p>${originalText(entry.role_name)} · ${entry.weekly_hours} ${t('小时 / 周', 'hours / week')}</p>
        <p>${originalText(entry.intent)}</p>
        ${entry.reason ? `<p>${originalText(entry.reason)}</p>` : ''}
        ${entry.status === 'awaiting_confirmation' && entry.invitation_expires_at && entry.project_title
          ? `<p>${invitationTiming(entry.invitation_expires_at, entry.confirmation_deadline)}</p>` : ''}
      </div>
      <div class="row-actions">
        ${['pending_review', 'awaiting_confirmation'].includes(entry.status) ? `<button type="button" class="text-button"
          data-withdraw="${entry.id}" ${saving ? 'disabled' : ''}>${t('撤回申请', 'Withdraw application')}</button>` : ''}
        ${entry.status === 'awaiting_confirmation' && entry.project_title
          ? pageLink('apply.html', t('查看邀请', 'Review invitation'), { invitation: entry.invitation_id }, 'primary-button') : ''}
        ${entry.membership_active
          ? pageLink('team.html', t('进入团队', 'Open team'), { project: entry.project_id }) : ''}
      </div>
    </article>`).join('')}
  </section>`
}

function myTeams() {
  if (!teams.length) return `<section class="work-panel work-empty">
    <h2>${t('还没有加入或发起团队', 'You have no active teams')}</h2>
    <div class="work-shortcuts">${pageLink('projects.html', t('浏览项目库', 'Browse projects'))}
      ${pageLink('workspace.html', t('查看我的申请', 'My applications'), { tab: 'applications' })}</div>
  </section>`
  return `<section class="work-panel work-list">
    ${teams.map((team) => {
      const project = team.project_id
      const title = team.title ?? t(`项目 #${project}（已下架）`, `Project #${project} (removed)`)
      const role = team.is_owner ? t('项目负责人', 'Project owner') : team.role_name ?? t('团队成员', 'Team member')
      return `<article class="work-row">
        <div class="row-content"><h2>${originalText(title)}</h2>
          ${originalLanguageNote(team.title, team.role_name)}<p>${originalText(role)}</p></div>
        <div class="row-actions">
          ${pageLink('team.html', t('进入团队', 'Open team'), { project }, 'primary-button')}
          ${pageLink('team.html', t('任务看板', 'Task board'), { project, view: 'tasks' }, 'text-button')}
          ${pageLink('team.html', t('共享资料', 'Shared resources'), { project, view: 'resources' }, 'text-button')}
        </div>
      </article>`
    }).join('')}
  </section>`
}

function myProjects() {
  return `<section class="work-panel work-list">
    <header><h2>${t('招募管理', 'Recruitment')}</h2>
      ${pageLink('publish.html', t('发布招募', 'Create a project'), {}, 'primary-button')}</header>
    ${projects.map((project) => `<article class="work-row">
      <div class="row-content"><h3>${originalText(project.title)}</h3>
        ${originalLanguageNote(project.title, project.goal)}
        <span class="work-status ${project.status === 'published' && !project.hidden_at ? 'published' : ''}">${project.hidden_at
          ? t('已下架', 'Removed') : projectStatus(project.status)}</span>
        <p>${originalText(project.goal)}</p>
      </div>
      <div class="row-actions">
        ${!project.hidden_at ? pageLink('publish.html', project.status === 'draft'
          ? t('编辑草稿', 'Edit draft') : t('管理招募', 'Manage recruitment'), { id: project.id }) : ''}
        ${project.status !== 'draft' && !project.hidden_at
          ? pageLink('team.html', t('审核与团队', 'Review and team'), { project: project.id }) : ''}
        ${project.status !== 'draft'
          ? pageLink('publish.html', t('招募版本', 'Recruitment history'), { id: project.id, view: 'history' }, 'text-button') : ''}
        ${project.status !== 'draft'
          ? pageLink('publish.html', t('招募操作记录', 'Recruitment activity'), { id: project.id, view: 'events' }, 'text-button') : ''}
      </div>
    </article>`).join('') || `<p class="work-note">${t('还没有发起项目。', 'You have not created any projects.')}</p>`}
  </section>`
}

function myActionItems() {
  const { invitations, reviews, tasks } = actionItems
  if (!invitations.length && !reviews.length && !tasks.length) return `<section class="work-panel work-empty">
    <h2>${t('暂无待处理事项', 'You’re all caught up')}</h2>
    <div class="work-shortcuts">${pageLink('projects.html', t('浏览项目库', 'Browse projects'))}
      ${pageLink('workspace.html', t('查看我的团队', 'My teams'), { tab: 'teams' })}</div>
  </section>`
  const group = (title, rows, more) => rows.length ? `<section class="work-panel work-list">
    <header><h2>${title}</h2>${more}</header>${rows.join('')}
  </section>` : ''
  const inviteRows = invitations.map((item) => `<article class="work-row">
    <div class="row-content"><h3>${escape(item.title)}</h3>
      <p>${escape(item.role_name)} · ${invitationTiming(item.expires_at, item.confirmation_deadline)}</p></div>
    <div class="row-actions">${pageLink('apply.html', t('查看邀请', 'Review invitation'), { invitation: item.id })}</div>
  </article>`)
  const reviewRows = reviews.map((item) => {
    const target = linkTo('team.html', { project: item.project_id }) + '#application-' + item.first_application_id
    return `<article class="work-row"><div class="row-content"><h3>${escape(item.title)}</h3>
      <p>${t(`${item.pending_count} 份申请待审核`, `${item.pending_count} awaiting review`)}</p></div>
      <div class="row-actions"><a class="secondary-button" href="${escape(target)}">${t('审核申请', 'Review applications')}</a></div>
    </article>`
  })
  const taskLabels = { work: ['处理任务', 'Open task'], review: ['验收任务', 'Review task'], assign: ['重新指派', 'Reassign task'] }
  const taskRows = tasks.map((item) => `<article class="work-row">
    <div class="row-content"><h3>${escape(item.title)}</h3>
      <p>${escape(item.project_title ?? t(`项目 #${item.project_id}`, `Project #${item.project_id}`))}
        · ${t('截止', 'Due')} ${beijingDate(item.deadline)}</p></div>
    <div class="row-actions">${pageLink('team.html', t(...taskLabels[item.action]),
      { project: item.project_id, view: 'tasks', task: item.id })}</div>
  </article>`)
  return group(t('待确认邀请', 'Invitations'), inviteRows,
    pageLink('workspace.html', t('我的申请', 'My applications'), { tab: 'applications' }, 'text-button'))
    + group(t('待审核申请', 'Applications to review'), reviewRows,
      pageLink('workspace.html', t('我发起的项目', 'My projects'), { tab: 'manage' }, 'text-button'))
    + group(t('待处理任务', 'Tasks'), taskRows,
      pageLink('workspace.html', t('我的团队', 'My teams'), { tab: 'teams' }, 'text-button'))
}

function workBody(draft) {
  const account = api.auth.account()
  if (loadFailed) return `<button type="button" class="secondary-button" data-retry>${t('重试', 'Retry')}</button>`
  if (!ready) return `<p class="work-note" role="status">${t('正在加载工作台…', 'Loading workspace…')}</p>`
  if (!account) return authForm(draft)
  return `<div class="work-layout">
    <nav class="work-nav" aria-label="${t('工作台导航', 'Workspace navigation')}">
      ${Object.entries(tabs).map(([key, label]) => `<a href="${workspaceLink({ tab: key })}"
        ${tab === key ? 'aria-current="page"' : ''}>${t(...label)}</a>`).join('')}
      ${pageLink('feedback.html', t('内容反馈', 'Content feedback'), {}, 'text-button')}
      ${pageLink('match.html', t('按条件匹配', 'Match by criteria'), {}, 'text-button')}
      ${pageLink('manage.html', t('社团维护', 'Club maintenance'), {}, 'text-button')}
      ${pageLink('guide.html', t('试用指南', 'Pilot guide'), {}, 'text-button')}
      ${account.is_admin ? pageLink('admin.html', t('管理员面板', 'Admin console'), {}, 'text-button') : ''}
    </nav>
    <div class="work-body">${({ actions: myActionItems, saved: savedProjects, profile: () => profileForm(draft),
      applications: myApplications, teams: myTeams, manage: myProjects, security: passwordForm }[tab])()}</div>
  </div>`
}

function render(keepDraft = true) {
  const form = root.querySelector('form')
  const draft = keepDraft && form && form.dataset.form !== 'password' ? Object.fromEntries(
    Array.from(form.elements).filter((control) => control.name)
      .map((control) => [control.name, control.type === 'checkbox' ? control.checked : control.value])
  ) : {}
  const account = ready ? api.auth.account() : null
  const heading = !ready ? t('我的工作台', 'My workspace')
    : account ? t(...tabs[tab])
      : (mode === 'register' ? t('注册同研账号', 'Create a Tongyan account') : t('登录同研', 'Sign in to Tongyan'))
  document.title = `${heading} · 同研 Tongyan`
  root.innerHTML = `<div class="work-heading">
    <div><h1>${heading}</h1>${account ? `<p class="work-note">${escape(account.username)}</p>` : ''}</div>
    ${account ? `<button type="button" class="secondary-button" data-logout ${saving ? 'disabled' : ''}>${t('退出登录', 'Sign out')}</button>` : ''}
  </div><div class="work-feedback" id="workspace-feedback" tabindex="-1" role="status"></div>${workBody(draft)}`
  if (notice) showMessage(root.querySelector('#workspace-feedback'), notice.text, notice.error)
  const newForm = root.querySelector('form')
  if (newForm && form?.dataset.form === newForm.dataset.form) {
    for (const field of ['password', 'invite_code']) {
      if (Object.hasOwn(draft, field) && newForm.elements[field]) newForm.elements[field].value = draft[field]
    }
  }
}

function clearPrivateData() {
  roleComparison?.clear()
  profile = null
  favorites = []
  applications = []
  teams = []
  projects = []
  actionItems = null
}

async function load() {
  ready = false
  loadFailed = false
  notice = null
  clearPrivateData()
  render(false)
  try {
    if (await api.auth.restoreSession()) {
      if (tab === 'actions') actionItems = await api.actionItems()
      else if (tab === 'profile') profile = await api.profile.get()
      else if (tab === 'applications') applications = (await api.applications.mine()).items
      else if (tab === 'teams') teams = (await api.teams.mine()).items
      else if (tab === 'manage') projects = await api.projects.mine()
      else if (tab === 'saved') {
        favorites = (await api.favorites.list()).items
        await roleComparison?.restore(favorites)
      }
    }
  } catch (error) {
    if (!isUnauthorized(error)) {
      loadFailed = true
      notice = { text: t('暂时无法加载工作台，请重试。', 'The workspace is temporarily unavailable. Try again.'), error: true }
    }
  } finally {
    ready = !loadFailed
    render(false)
    if (tab === 'applications' && /^#application-\d+$/.test(location.hash)) {
      const linkedApplication = document.getElementById(location.hash.slice(1))
      linkedApplication?.focus({ preventScroll: true })
      linkedApplication?.scrollIntoView({ block: 'center' })
    }
  }
}

function tags(value, existing) {
  if (existing && existing.join(', ') === value) return existing
  return [...new Set(value.split(/[,，]+/).map((item) => item.trim()).filter(Boolean))]
}

function profileInput(values) {
  const skills = skillTags(values.skills, profile?.skills)
  const preferred_roles = tags(values.preferred_roles, profile?.preferred_roles)
  if (!skills.length || skills.length > 30 || preferred_roles.length > 12 ||
      [...skills, ...preferred_roles].some((tag) => tag.length > 100)) return null
  return {
    display_name: values.display_name.trim(), interest: values.interest,
    skills, preferred_roles, weekly_hours: Number(values.weekly_hours), experience: values.experience.trim(),
    contact: values.contact.trim() || null, share_contact: values.share_contact === '1',
  }
}

function loginFailure(error) {
  if (error instanceof TypeError) {
    return t('未能连接登录服务。请检查网络后重试。', 'Could not connect to the sign-in service. Check your connection and try again.')
  }
  if (isUnauthorized(error)) {
    return t('登录未通过。请核对用户名和密码，或稍后重试。', 'Sign-in was denied. Check your username and password, or try again later.')
  }
  return requestError(error, t('暂时无法登录，请稍后重试。', 'Sign-in is temporarily unavailable. Try again later.'))
}

async function submitPassword(form) {
  if (saving) return
  const values = new FormData(form)
  const currentPassword = values.get('current_password')
  const newPassword = values.get('new_password')
  const feedback = root.querySelector('#workspace-feedback')
  if (newPassword !== values.get('confirm_password')) {
    showMessage(feedback, t('两次输入的新密码不同。', 'The new passwords do not match.'), true)
    feedback.focus()
    return
  }
  const username = api.auth.account()?.username
  saving = true
  form.querySelector('fieldset').disabled = true
  showMessage(feedback, t('正在修改密码…', 'Changing password…'))
  try {
    await api.auth.changePassword(currentPassword, newPassword)
    notice = { text: t('密码已修改，请用新密码重新登录。', 'Password changed. Sign in with your new password.') }
  } catch (error) {
    const messages = {
      400: t('当前密码不正确。', 'Your current password is incorrect.'),
      401: t('登录已失效，请重新登录。', 'Your session ended. Sign in again.'),
      403: t('操作校验失败，请刷新后重试。', 'Could not verify this request. Reload and try again.'),
      422: t('新密码需为 8–64 个字符，并包含字母和数字。', 'Use 8–64 characters, including letters and digits.'),
      429: t('尝试次数过多，请稍后再试。', 'Too many attempts. Try again later.'),
    }
    notice = { text: messages[error?.status] ?? t('暂时无法修改密码，请重试。', 'Could not change your password. Try again.'), error: true }
  } finally {
    saving = false
    if (!api.auth.account()) {
      clearPrivateData()
      mode = 'login'
    }
    render(false)
    if (!api.auth.account() && username) root.querySelector('[name="username"]').value = username
    root.querySelector('#workspace-feedback').focus()
  }
}

async function submit(form) {
  if (saving) return
  const values = Object.fromEntries(new FormData(form))
  const kind = form.dataset.form
  const input = kind === 'profile' ? profileInput(values) : { username: values.username.trim(), password: values.password }
  if (!input || (kind === 'profile' && !input.display_name)) {
    notice = { text: t('请检查称呼和标签，每项标签最多 100 个字符。', 'Check your display name and tags. Each tag can have up to 100 characters.'), error: true }
    render()
    root.querySelector('#workspace-feedback').focus()
    return
  }

  saving = true
  const fields = form.querySelector('fieldset')
  fields.disabled = true
  notice = null
  showMessage(root.querySelector('#workspace-feedback'), t('正在提交…', 'Submitting…'))
  let keepDraft = true
  try {
    if (kind === 'register') {
      await api.auth.register(input, values.invite_code.trim())
      mode = 'login'
      const address = new URL(location.href)
      address.searchParams.delete('mode')
      history.replaceState(null, '', address)
      keepDraft = false
      notice = { text: t('账号已注册，请登录。', 'Account created. Sign in to continue.') }
    } else if (kind === 'login') {
      await api.auth.login(input)
      const back = returnAddress()
      if (back) location.assign(back)
      else await load()
      return
    } else {
      profile = await api.profile.save(input)
      keepDraft = false
      notice = { text: t('资料已保存。', 'Profile saved.') }
    }
  } catch (error) {
    if (kind === 'profile' && isUnauthorized(error)) {
      clearPrivateData()
      mode = 'login'
      keepDraft = false
      notice = { text: t('登录已失效，请重新登录。', 'Your session ended. Sign in again.'), error: true }
    } else {
      const text = kind === 'login' ? loginFailure(error) : requestError(error,
        t('提交失败，请核对输入后重试。', 'Could not submit. Check your entries and try again.'))
      notice = { text, error: true }
    }
  } finally {
    saving = false
    fields.disabled = false
    if (notice || kind !== 'login') {
      render(keepDraft)
      if (kind === 'register' && !keepDraft) root.querySelector('[name="username"]').value = input.username
      root.querySelector('#workspace-feedback').focus()
    } else if (!returnAddress()) render(false)
  }
}

async function updateAccountData(action, id) {
  if (saving || !api.auth.account()) return
  if (action === 'withdraw' && applications.some((entry) => entry.id === id && entry.status === 'awaiting_confirmation')
    && !window.confirm(t('撤回申请后，当前邀请将失效。确认撤回？', 'Withdrawing closes the current invitation. Withdraw the application?'))) return
  saving = true
  notice = null
  render()
  try {
    if (action === 'logout') {
      await api.auth.logout()
      clearPrivateData()
      mode = 'login'
      notice = { text: t('已退出登录。', 'Signed out.') }
    } else if (action === 'withdraw') {
      const updated = await api.applications.withdraw(id)
      applications = applications.map((entry) => entry.id === id ? { ...entry, status: updated.status } : entry)
      notice = { text: t('已撤回申请。', 'Application withdrawn.') }
    } else {
      await api.favorites.remove(id)
      favorites = favorites.filter((item) => item.project_id !== id)
      notice = { text: t('已取消收藏。', 'Removed from saved projects.') }
    }
  } catch (error) {
    if (isUnauthorized(error)) {
      clearPrivateData()
      mode = 'login'
      notice = { text: t('登录已失效，请重新登录。', 'Your session ended. Sign in again.'), error: true }
    } else if (action === 'withdraw' && ['APPLICATION_STATE', 'INVITATION_EXPIRED'].includes(error.code)) {
      try {
        const [entries, activeTeams] = await Promise.all([api.applications.mine(), api.teams.mine()])
        applications = entries.items
        teams = activeTeams.items
        notice = { text: t('申请状态已更新，请查看最新进展。', 'The application has changed. Check its current status.'), error: true }
      } catch {
        notice = { text: t('无法刷新申请状态，请重新打开页面。', 'Could not refresh applications. Reopen the page.'), error: true }
      }
    } else {
      notice = { text: t('操作失败，请重试。', 'The action failed. Try again.'), error: true }
    }
  } finally {
    saving = false
    render()
    root.querySelector('#workspace-feedback').focus()
  }
}

i18n.init()
bindSkillFields(root)
root.style.overflowWrap = 'anywhere'
document.addEventListener('tongyan:languagechange', () => render())
window.addEventListener('pageshow', (event) => { if (event.persisted) location.reload() })
root.addEventListener('submit', (event) => {
  event.preventDefault()
  if (event.target.dataset.form === 'password') submitPassword(event.target)
  else submit(event.target)
})
root.addEventListener('click', (event) => {
  if (event.target.closest('[data-retry]')) load()
  if (event.target.closest('[data-logout]')) updateAccountData('logout')
  const remove = event.target.closest('[data-remove]')
  if (remove) updateAccountData('remove', Number(remove.dataset.remove))
  const withdraw = event.target.closest('[data-withdraw]')
  if (withdraw) updateAccountData('withdraw', Number(withdraw.dataset.withdraw))
})
load()
