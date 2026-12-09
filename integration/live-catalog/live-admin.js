import {
  api, beijingDate, directions, escape, isUnauthorized, linkTo, pageLink, projectStatus,
  requestError, setupPage, showMessage, signInLink, t,
} from './live-ui.js'
import { editors, roleEditor } from './admin-editors.js'

const root = document.querySelector('#work-root')
const params = new URLSearchParams(location.search)
const labels = {
  all: ['全部状态', 'All statuses'], active: ['正常', 'Active'], suspended: ['已停用', 'Suspended'],
  admin: ['管理员', 'Administrator'], hidden: ['已下架', 'Hidden'], draft: ['草稿', 'Draft'],
  in_review: ['待审核', 'In review'], published: ['已发布', 'Published'], returned: ['已退回', 'Returned'],
  superseded: ['历史版本', 'Superseded'],
}
const lists = {
  users: {
    label: ['用户', 'Users'], search: ['用户名、显示名称或 ID', 'Username, display name or ID'],
    states: ['active', 'suspended', 'admin'], detail: (item) => api.admin.user(item.id),
    columns: [
      { label: ['账号', 'Account'], value: (item) => recordName(item.username, item.id, item.display_name) },
      { label: ['身份', 'Role'], value: (item) => item.is_admin ? t(...labels.admin) : t('成员', 'Member') },
      { label: ['账号状态', 'Status'], value: (item) => badge(item.suspended_at ? 'suspended' : 'active') },
      { label: ['AI 今日已用 / 上限', 'AI used / limit'], value: (item) => `${item.ai_used} / ${item.ai_limit}` },
    ],
  },
  projects: {
    label: ['项目', 'Projects'], search: ['项目标题、发起人或 ID', 'Project title, owner or ID'],
    states: ['published', 'draft', 'paused', 'ended', 'closed', 'full', 'hidden'],
    detail: async (item) => {
      const [project, clubs] = await Promise.all([api.admin.project(item.id), api.admin.clubs()])
      return { ...project, clubs: clubs.items }
    },
    columns: [
      { label: ['项目名称', 'Project'], value: (item) => recordName(item.title, item.id, direction(item)) },
      { label: ['发起人', 'Owner'], value: (item) => escape(item.owner_name) },
      { label: ['招募状态', 'Recruitment'], value: (item) => badge(item.state) },
      { label: ['招募截止', 'Deadline'], value: (item) => date(item.deadline), date: true },
    ],
  },
  articles: {
    label: ['经验库文章', 'Library articles'], search: ['文章标题、作者或 ID', 'Article title, author or ID'],
    states: ['in_review', 'published', 'draft', 'returned', 'hidden'],
    detail: (item) => api.admin.article(item.id),
    columns: [
      { label: ['文章标题', 'Article'], value: (item) => recordName(title(item), item.id, direction(item)) },
      { label: ['作者', 'Author'], value: (item) => escape(item.author_name) },
      { label: ['文章状态', 'Status'], value: (item) => badge(item.state) },
      { label: ['更新于', 'Updated'], value: (item) => date(item.updated_at), date: true },
    ],
  },
}
const view = Object.hasOwn(lists, params.get('view')) ? params.get('view') : 'users'
const list = lists[view]
const status = list.states.includes(params.get('status')) ? params.get('status') : 'all'
const q = (params.get('q') ?? '').trim().slice(0, 100)
const page = Math.max(1, Math.min(100000, Math.floor(Number(params.get('page')) || 1)))
const state = { access: 'loading', result: null, problem: null, detail: null, saving: false }

function date(value) {
  return `<time datetime="${escape(value)}">${escape(beijingDate(value))}</time>`
}

function title(item) {
  return item.username ?? item.title ?? t('未命名文章', 'Untitled article')
}

function direction(item) {
  return Object.hasOwn(directions, item.direction) ? t(...directions[item.direction]) : item.direction
}

function statusLabel(value) {
  if (view === 'projects' && value !== 'all' && value !== 'hidden') return projectStatus(value)
  return Object.hasOwn(labels, value) ? t(...labels[value]) : value
}

function badge(value) {
  return `<span class="admin-badge" data-state="${escape(value)}">${escape(statusLabel(value))}</span>`
}

function recordName(name, id, context) {
  return `<span class="admin-record-title">${escape(name)}</span>
    <span class="admin-record-meta">#${id}${context ? ' · ' + escape(context) : ''}</span>`
}

function adminLink(label, options, style = 'secondary-button') {
  return pageLink('admin.html', label, options, style)
}

function navigation() {
  return `<nav class="admin-tabs" aria-label="${t('管理分类', 'Management sections')}">
    ${Object.entries(lists).map(([key, item]) => `<a href="${escape(linkTo('admin.html', { view: key }))}"
      ${key === view ? 'aria-current="page"' : ''}>${t(...item.label)}</a>`).join('')}
    </nav>`
}

function toolbar() {
  return `<form class="admin-filters" method="get" action="./admin.html">
    <input type="hidden" name="view" value="${view}">
    <input type="hidden" name="lang" value="${escape(document.documentElement.lang.startsWith('en') ? 'en' : 'zh')}">
    <label class="field admin-search">${t('搜索', 'Search')}
      <input type="search" name="q" maxlength="100" value="${escape(q)}" placeholder="${t(...list.search)}">
    </label>
    <label class="field">${t('状态', 'Status')}<select name="status">
      ${['all', ...list.states].map((value) => `<option value="${value}" ${status === value ? 'selected' : ''}>
        ${escape(statusLabel(value))}</option>`).join('')}
    </select></label>
    <button class="primary-button" type="submit">${t('查询', 'Search records')}</button>
    ${q || status !== 'all' ? adminLink(t('清除筛选', 'Clear filters'), { view }, 'text-button') : ''}
  </form>`
}

function table() {
  const { items, has_more: more } = state.result
  const columns = list.columns.map((column) => ({ ...column, heading: t(...column.label) }))
  const row = (item) => `<tr role="row">
    ${columns.map((column, index) => {
      const cell = column.value(item)
      return index === 0 ? `<th scope="row" role="rowheader">${cell}</th>`
        : `<td role="cell" class="${column.date ? 'admin-date' : ''}"><span class="admin-mobile-label" aria-hidden="true">${column.heading}</span>${cell}</td>`
    }).join('')}
    <td role="cell"><button class="text-button" type="button" data-open="${item.id}"
      aria-label="${escape(t('查看 ' + title(item), 'View ' + title(item)))}">${t('查看', 'View')}</button></td>
    </tr>`
  const options = { view, status, q }
  const countLabel = items.length === 1 ? '1 record' : `${items.length} records`
  const pager = `<nav class="admin-pager" aria-label="${t('列表分页', 'List pages')}">
    <span>${t(`第 ${page} 页 · 本页 ${items.length} 条`, `Page ${page} · ${countLabel}`)}</span>
    <div>${page > 1 ? adminLink(t('上一页', 'Previous'), { ...options, page: page - 1 }) : ''}
      ${more && page < 100000 ? adminLink(t('下一页', 'Next'), { ...options, page: page + 1 }) : ''}</div>
  </nav>`
  if (!items.length) return `<p class="admin-empty">${t('没有符合条件的记录。', 'No records match your filters.')}</p>${pager}`
  return `<table class="admin-table" role="table" aria-label="${t(...list.label)}">
    <thead role="rowgroup"><tr role="row">
    ${columns.map(({ heading }) => `<th scope="col">${heading}</th>`).join('')}
    <th scope="col">${t('操作', 'Action')}</th></tr></thead>
    <tbody role="rowgroup">${items.map(row).join('')}</tbody></table>${pager}`
}

function drawList() {
  const panel = root.querySelector('[data-list]')
  if (!panel) return
  panel.setAttribute('aria-busy', String(!state.result && !state.problem))
  if (state.problem) {
    panel.innerHTML = `<div class="admin-empty"><p role="alert">${escape(state.problem)}</p>
      <button class="secondary-button" type="button" data-retry>${t('重试', 'Retry')}</button></div>`
  } else if (state.result) {
    panel.innerHTML = table()
  } else {
    panel.innerHTML = `<p class="admin-empty" role="status">${t('正在加载列表…', 'Loading records…')}</p>`
  }
}

function draw() {
  const heading = t('管理员面板', 'Admin console')
  document.title = heading + ' · 同研 Tongyan'
  root.innerHTML = `<div class="admin-heading">
    <div>${pageLink('workspace.html', t('工作台', 'Workspace'), {}, 'text-button admin-back')}<h1>${heading}</h1></div>
    ${state.access === 'allowed' ? `<div class="admin-links">
    ${pageLink('feedback.html', t('内容举报', 'Content reports'), { view: 'queue' }, 'text-button')}
    ${pageLink('feedback.html', t('操作记录', 'Audit log'), { view: 'audit' }, 'text-button')}
    </div>` : ''}
  </div><div class="work-feedback" role="status" data-notice></div>`
  if (state.access !== 'allowed') {
    const message = {
      loading: [t('正在核对管理员身份…', 'Checking administrator access…'), ''],
      guest: [t('请使用管理员账号登录。', 'Sign in with an administrator account.'), signInLink()],
      denied: [t('当前账号无权访问管理员面板。', 'This account cannot access the admin console.'),
        pageLink('workspace.html', t('返回工作台', 'Back to workspace'))],
      error: [t('暂时无法核对登录状态。', 'Could not verify your session.'),
        `<button class="secondary-button" type="button" data-retry>${t('重试', 'Retry')}</button>`],
    }[state.access]
    root.insertAdjacentHTML('beforeend', `<section class="work-panel work-single admin-gate"><p role="status">${message[0]}</p>${message[1]}</section>`)
    return
  }
  root.insertAdjacentHTML('beforeend', `${navigation()}<section class="admin-list" aria-label="${t(...list.label)}">
    <div class="admin-list-heading"><h2>${t(...list.label)}</h2>
      ${view === 'articles' ? pageLink('library.html', t('撰写文章', 'Write an article'), { view: 'mine' }, 'text-button') : ''}
    </div>${toolbar()}<div data-list></div></section>
    <dialog class="admin-drawer" aria-labelledby="admin-detail-title"></dialog>`)
  drawList()
}

function accessError(error) {
  if (!isUnauthorized(error) && error.code !== 'ADMIN_REQUIRED') return false
  state.access = isUnauthorized(error) ? 'guest' : 'denied'
  state.result = state.detail = null
  draw()
  return true
}

async function loadList() {
  state.problem = null
  drawList()
  try {
    state.result = await api.admin[view]({ page, status, q })
  } catch (error) {
    if (accessError(error)) return
    state.result = null
    state.problem = requestError(error, t('列表加载失败，请重试。', 'Could not load the list. Try again.'))
  }
  drawList()
}

async function start() {
  state.access = 'loading'
  draw()
  try {
    const account = await api.auth.restoreSession()
    state.access = account?.is_admin ? 'allowed' : account ? 'denied' : 'guest'
  } catch {
    state.access = 'error'
  }
  draw()
  if (state.access === 'allowed') await loadList()
}

function fields(entries) {
  return `<dl class="admin-fields">${entries.map(([term, value]) =>
    `<div><dt>${term}</dt><dd>${value}</dd></div>`).join('')}</dl>`
}

function projectDetail(item) {
  const section = (heading, value) => value ? `<section class="admin-detail-section">
    <h3>${heading}</h3><p class="admin-prose">${escape(value)}</p></section>` : ''
  return fields([
    [t('发起人', 'Owner'), escape(item.owner_name)], [t('分类', 'Category'), escape(item.category)],
    [t('招募截止', 'Deadline'), date(item.deadline)], [t('招募状态', 'Recruitment'), badge(item.recruitment_state)],
  ]) + section(t('简介', 'Summary'), item.summary) + section(t('项目目标', 'Goal'), item.goal)
    + section(t('预期产出', 'Expected outcome'), item.expected_output)
    + `<section class="admin-detail-section"><h3>${t('招募岗位', 'Roles')}</h3>
    <ul class="admin-roles">${item.roles.map((role) => `<li><strong>${escape(role.name)}</strong>
      <span>${t(`${role.capacity} 人 · 每周 ${role.min_hours} 小时`, `${role.capacity} places · ${role.min_hours} h/week`)}</span></li>`).join('')}</ul>
    </section>`
}

function articleDetail(item) {
  const version = item.versions.find((candidate) => candidate.id === state.detail.version)
  if (!version) return `<p class="admin-empty">${t('这篇文章暂无可预览的版本。', 'No version is available to preview.')}</p>`
  return `<label class="field admin-version">${t('预览版本', 'Preview version')}<select data-version>
    ${item.versions.map((entry) => `<option value="${entry.id}" ${entry.id === version.id ? 'selected' : ''}>
      ${escape(`v${entry.revision} · ${statusLabel(entry.status)}`)}</option>`).join('')}
    </select></label>${fields([
      [t('作者', 'Author'), escape(item.author_name)], [t('来源', 'Source'), escape(version.source)],
      [t('授权说明', 'Permission'), escape(version.authorization)], [t('标题', 'Title'), escape(version.title)],
    ])}
    <section class="admin-detail-section"><h3>${t('文章正文', 'Article text')}</h3>
    <p class="admin-prose">${escape(version.body)}</p></section>
    ${version.review_note ? `<section class="admin-detail-section"><h3>${t('上次审核意见', 'Previous review note')}</h3>
    <p class="admin-prose">${escape(version.review_note)}</p></section>` : ''}`
}

function userDetail(item) {
  return fields([
    [t('用户名', 'Username'), escape(item.username)],
    [t('显示名称', 'Display name'), escape(item.display_name || t('未填写', 'Not set'))],
    [t('账号状态', 'Account status'), badge(item.suspended_at ? 'suspended' : 'active')],
    [t('身份', 'Role'), item.is_admin ? t(...labels.admin) : t('成员', 'Member')],
    [t('AI 今日已用', 'AI used today'), escape(item.ai_used)],
    [t('AI 每日上限', 'Daily AI limit'), escape(item.ai_daily_limit === null
      ? t(`${item.ai_limit} 次（系统默认）`, `${item.ai_limit} (system default)`) : item.ai_limit)],
  ])
}

function editorButtons(entry) {
  const keys = { users: ['account', 'quota'], projects: ['project'], articles: entry.version ? ['article'] : [] }[view]
  return keys.map((key, index) => `<button type="button" data-editor="${key}"
    class="${index === 0 ? 'primary-button' : 'secondary-button'}">${t(...editors[key].label)}</button>`).join('')
}

function editorFooter(key, item, version) {
  const publish = key === 'article' && (!item.pending_version_id || item.pending_version_id === version.id)
  return `<div class="work-feedback" role="status" data-action-notice></div>
    <button type="button" class="secondary-button" data-cancel-editor>${t('取消', 'Cancel')}</button>
    <button type="submit" form="admin-edit-form" value="draft" class="${publish ? 'secondary-button' : 'primary-button'}">
      ${key === 'article' ? t('保存为草稿', 'Save as draft') : t('保存修改', 'Save changes')}</button>
    ${publish ? `<button type="submit" form="admin-edit-form" value="publish" class="primary-button">
      ${t('发布修订', 'Publish revision')}</button>` : ''}`
}

function actions(item) {
  const action = (key, label, describe, run, caution = false, review = false) => ({
    key, label: t(...label), describe: t(...describe), run, caution, review,
  })
  if (view === 'users') {
    if (item.is_admin) return []
    return item.suspended_at ? [action('activate', ['恢复账号', 'Reactivate account'],
      ['恢复后，该用户可以重新登录。', 'The user will be able to sign in again.'], () => api.admin.accountStatus(item.id, false))]
      : [action('suspend', ['停用账号', 'Suspend account'],
        ['该用户的现有会话会立即失效。恢复账号后可重新登录。', 'This ends the user’s current sessions. They can sign in after reactivation.'],
        () => api.admin.accountStatus(item.id, true), true)]
  }
  const project = view === 'projects'
  const result = []
  if (item.hidden_at) {
    result.push(action('restore', ['恢复展示', 'Restore visibility'],
      ['将按当前发布状态恢复展示。未发布的草稿仍留在草稿中。', 'Visibility resumes according to the current publication state. Drafts stay private.'],
      () => project ? api.admin.restoreProject(item.id) : api.admin.restoreArticle(item.id)))
  } else if (project ? item.state !== 'draft' : item.published_version_id !== null) {
    result.push(action('hide', ['下架', 'Hide'],
      ['下架后，公开页面和搜索将不再展示这条记录。', 'This record will be removed from public pages and search.'],
      () => project ? api.admin.hideProject(item.id) : api.admin.hideArticle(item.id), true))
  }
  if (!project && item.pending_version_id && item.pending_version_id === state.detail.version) {
    const id = item.pending_version_id
    result.push(action('publish', ['审核通过并发布', 'Approve and publish'],
      ['该版本将成为公开版本，并在经验库中展示。', 'This version will become public in the experience library.'],
      (note) => api.admin.reviewArticle(id, 'publish', note), false, true))
    result.push(action('return', ['退回修改', 'Return for edits'],
      ['审核意见会提供给作者。已有公开版本保持当前状态。', 'The author will receive your note. Any current public version keeps its status.'],
      (note) => api.admin.reviewArticle(id, 'return', note), false, true))
  }
  return result
}

function actionForm(options) {
  const selected = options.find(({ key }) => key === state.detail.action)
  if (!selected) return options.map((option) => `<button type="button" data-action="${option.key}"
    class="secondary-button${option.caution ? ' danger-button' : ''}">${option.label}</button>`).join('')
  return `<form class="admin-confirm" method="post" data-confirm>
    <h3>${selected.label}</h3><p>${selected.describe}</p>
    ${selected.review ? `<label class="field">${t('审核意见', 'Review note')}
      <textarea name="note" maxlength="2000" required></textarea></label>` : ''}
    <div class="admin-confirm-buttons">
      <button type="button" class="secondary-button" data-cancel>${t('取消', 'Cancel')}</button>
      <button type="submit" class="primary-button${selected.caution ? ' admin-danger' : ''}">${t('确认', 'Confirm')}</button>
    </div></form>`
}

function drawDetail(focusSelector) {
  const dialog = root.querySelector('.admin-drawer')
  const entry = state.detail
  if (!entry || !dialog) return
  const item = entry.item
  const editor = entry.editor && editors[entry.editor]
  const version = item?.versions?.find((candidate) => candidate.id === entry.version)
  const details = item ? { users: userDetail, projects: projectDetail, articles: articleDetail }[view](item)
    : `<p role="${entry.error ? 'alert' : 'status'}" class="admin-empty">${escape(entry.error ??
      t('正在加载详情…', 'Loading record…'))}</p>`
  const available = item ? actions(item) : []
  const publicLink = item && !item.hidden_at ? (view === 'projects' && item.state !== 'draft'
    ? pageLink('projects.html', t('查看公开页', 'Open public page'), { project: item.id }, 'text-button')
    : view === 'articles' && item.published_version_id !== null
      ? pageLink('library.html', t('查看公开页', 'Open public page'), { id: item.id }, 'text-button') : '') : ''
  dialog.innerHTML = `<header class="admin-drawer-heading">
    <div><span class="admin-record-meta">${t(...list.label)} · #${entry.row.id}</span>
      <h2 id="admin-detail-title">${editor ? t(...editor.label) : escape(title(item ?? entry.row))}</h2>
      ${editor ? `<p class="admin-record-meta">${escape(version?.title ?? title(item))}
        ${version ? ' · v' + version.revision : ''}</p>` : ''}</div>
    <button class="text-button" type="button" data-close autofocus>${t('关闭', 'Close')}</button>
  </header><div class="admin-drawer-body">
    ${editor ? `<form class="admin-edit-form" method="post" id="admin-edit-form">${editor.body(item, version)}</form>` : details}
  </div>
  ${item ? `<footer class="admin-drawer-actions">
    ${editor ? editorFooter(entry.editor, item, version) : `<div class="work-feedback" role="status" data-action-notice></div>
      ${!entry.action ? editorButtons(entry) : ''}${actionForm(available)}${!entry.action ? publicLink : ''}`}</footer>` : ''}`
  if (!dialog.open) dialog.showModal()
  if (focusSelector) dialog.querySelector(focusSelector)?.focus()
}

async function openDetail(row) {
  const entry = { row, item: null, action: null }
  state.detail = entry
  drawDetail()
  try {
    entry.item = await list.detail(row)
    entry.version = entry.item.pending_version_id ?? entry.item.latest_version_id ?? entry.item.published_version_id
  } catch (error) {
    if (state.detail !== entry || accessError(error)) return
    entry.error = requestError(error, t('详情加载失败。请关闭后重试。', 'Could not load the record. Close and try again.'))
  }
  if (state.detail === entry) drawDetail('[data-close]')
}

async function confirmAction(form) {
  const detail = state.detail
  if (!detail?.item || state.saving) return
  const chosen = actions(detail.item).find(({ key }) => key === detail.action)
  if (!chosen) return
  const note = new FormData(form).get('note')?.trim()
  const notice = root.querySelector('[data-action-notice]')
  if (chosen.review && !note) {
    showMessage(notice, t('请填写审核意见。', 'Enter a review note.'), true)
    form.elements.note.focus()
    return
  }
  await saveMutation(() => chosen.run(note), detail, notice)
}

async function saveMutation(run, detail, notice) {
  const dialog = root.querySelector('.admin-drawer')
  const buttons = [...dialog.querySelectorAll('button')].filter((button) => !button.disabled)
  const body = dialog.querySelector('.admin-drawer-body')
  state.saving = true
  showMessage(notice, t('正在保存…', 'Saving…'))
  try {
    const pending = run()
    buttons.forEach((button) => { button.disabled = true })
    body.inert = true
    await pending
    if (detail.editor === 'account' && detail.item.username === api.auth.account()?.username) {
      await api.auth.restoreSession().catch(() => {})
    }
    dialog.close()
    await loadList()
    if (state.access === 'allowed') {
      showMessage(root.querySelector('[data-notice]'), t('操作已保存。', 'Change saved.'))
      const nextFocus = root.querySelector(`[data-open="${detail.row.id}"]`) ?? root.querySelector('input[type="search"]')
      nextFocus.focus()
    }
  } catch (error) {
    if (!accessError(error)) showMessage(notice, requestError(error,
      t('操作失败，请重试或重新打开该记录核对状态。', 'Could not save. Retry or reopen the record to check its status.')), true)
  } finally {
    state.saving = false
    body.inert = false
    buttons.forEach((button) => { button.disabled = false })
  }
}

root.addEventListener('click', (event) => {
  const button = event.target.closest('button')
  if (!button || state.saving) return
  const { open, action, cancel, close, retry, editor, cancelEditor, addRole, removeRole } = button.dataset
  if (open) {
    const row = state.result?.items.find((item) => item.id === Number(open))
    if (row) void openDetail(row)
  } else if (close !== undefined) {
    root.querySelector('.admin-drawer').close()
  } else if (retry !== undefined) {
    if (state.access === 'allowed') void loadList()
    else void start()
  } else if (editor || cancelEditor !== undefined) {
    const previous = state.detail.editor
    state.detail.editor = editor ?? null
    drawDetail(editor ? '#admin-edit-form :is(input,textarea,select)' : `[data-editor="${previous}"]`)
  } else if (addRole !== undefined || removeRole !== undefined) {
    const list = root.querySelector('[data-role-list]')
    if (addRole !== undefined && list.children.length < 50) {
      list.insertAdjacentHTML('beforeend', roleEditor())
      list.lastElementChild.querySelector('[name="role_name"]').focus()
    } else if (removeRole !== undefined) {
      button.closest('[data-role]').remove()
      root.querySelector('[data-add-role]').focus()
    }
    root.querySelector('[data-add-role]').disabled = list.children.length >= 50
  } else if (action || cancel !== undefined) {
    const previous = state.detail.action
    state.detail.action = action ?? null
    drawDetail(action ? '[data-confirm] textarea, [data-cancel]' : `[data-action="${previous}"]`)
  }
})

root.addEventListener('change', (event) => {
  if (event.target.matches('[data-profile-toggle]')) {
    const fields = root.querySelector('[data-profile-fields]')
    fields.hidden = fields.disabled = !event.target.checked
  }
  if (!event.target.matches('[data-version]')) return
  state.detail.version = Number(event.target.value)
  state.detail.action = null
  drawDetail('[data-version]')
})

root.addEventListener('submit', (event) => {
  if (event.target.matches('#admin-edit-form')) {
    event.preventDefault()
    const detail = state.detail
    if (state.saving || !detail?.editor) return
    const version = detail.item.versions?.find((candidate) => candidate.id === detail.version)
    const run = () => editors[detail.editor].save(detail.item, event.target, version, event.submitter?.value ?? 'draft')
    void saveMutation(run, detail, root.querySelector('[data-action-notice]'))
    return
  }
  if (!event.target.matches('[data-confirm]')) return
  event.preventDefault()
  void confirmAction(event.target)
})

root.addEventListener('invalid', (event) => {
  const role = event.target.closest('[data-role]')
  if (role) role.open = true
}, true)

root.addEventListener('cancel', (event) => {
  if (state.saving) event.preventDefault()
}, true)

root.addEventListener('close', (event) => {
  if (!event.target.matches('.admin-drawer')) return
  const item = state.detail?.row
  state.detail = null
  event.target.replaceChildren()
  if (item) root.querySelector(`[data-open="${item.id}"]`)?.focus()
}, true)

setupPage(root, draw)
void start()
