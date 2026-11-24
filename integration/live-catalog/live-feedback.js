import { api, beijingDate, drawPage, escape, isUnauthorized, linkTo, pageLink, readId, requestError,
  setupPage, showMessage, signInLink, t } from './live-ui.js'

const root = document.querySelector('#work-root')
const params = new URLSearchParams(location.search)
const views = {
  mine: ['我的反馈', 'My reports'], notices: ['处理通知', 'Moderation notices'],
  queue: ['反馈处理', 'Report queue'], audit: ['操作审计', 'Audit log'],
  report: ['反馈问题', 'Report an issue'],
}
const kinds = { project: ['项目', 'Project'], article: ['文章', 'Article'], resource: ['团队资料', 'Team resource'] }
const categories = {
  outdated: ['信息过时', 'Outdated information'], incorrect: ['信息有误', 'Incorrect information'],
  inappropriate: ['内容不当', 'Inappropriate content'], broken_link: ['链接失效', 'Broken link'], other: ['其他', 'Other'],
}
const actions = {
  close: ['结案', 'Close report'], request_changes: ['要求维护者修改', 'Request changes'],
  hide: ['下架公开内容', 'Hide public content'],
}
const view = Object.hasOwn(views, params.get('view')) ? params.get('view') : 'mine'
const kind = Object.hasOwn(kinds, params.get('kind')) ? params.get('kind') : null
const target = readId(params.get('id'))
const resourceVersion = readId(params.get('resource_version'))
const resourceProject = kind === 'resource' ? readId(params.get('project')) : null
const page = Math.max(1, Math.min(100000, Math.floor(Number(params.get('page')) || 1)))
const queueStatus = params.get('status') === 'resolved' ? 'resolved' : 'open'
const link = (text, options, style) => pageLink('feedback.html', text, options, style)
const needsAdmin = view === 'queue' || view === 'audit'
let state = 'loading'
let pending = false
let items = []
let hasMore = false
let notice
let submitted
const formDrafts = new Map()

function label(values, key) {
  return Object.hasOwn(values, key) ? t(...values[key]) : ''
}

function targetInfo(item) {
  if (item.project_id !== null) return { kind: 'project', id: item.project_id, title: item.project_title }
  if (item.article_id !== null) return { kind: 'article', id: item.article_id, title: item.article_title }
  return { kind: 'resource', id: item.resource_id, title: item.resource_name }
}

function targetLabel(info) {
  return `${label(kinds, info.kind)} #${info.id}${info.title ? ' · ' + info.title : ''}`
}

function viewResource(item) {
  if (!item.resource_id || !item.resource_project_id) return ''
  const target = linkTo('team.html', { project: item.resource_project_id, view: 'resources' })
  return `<a class="secondary-button" href="${escape(target + '#resource-' + item.resource_id)}">${t('查看团队资料', 'View team resource')}</a>`
}

function navigation() {
  const allowed = api.auth.account()?.is_admin ? ['mine', 'notices', 'queue', 'audit'] : ['mine', 'notices']
  return `<nav class="work-subnav" aria-label="${t('反馈导航', 'Feedback navigation')}">
    ${allowed.map((name) => `<a href="${escape(linkTo('feedback.html', { view: name }))}" ${name === view ? 'aria-current="page"' : ''}>${t(...views[name])}</a>`).join('')}
  </nav>`
}

function pager() {
  if ((page <= 1 && !hasMore) || view === 'notices') return ''
  const options = view === 'queue' ? { view, status: queueStatus } : { view }
  return `<nav class="work-shortcuts" aria-label="${t('反馈分页', 'Feedback pages')}">
    ${page > 1 ? link(t('上一页', 'Previous page'), { ...options, page: page - 1 }) : ''}
    <span class="work-note">${t(`第 ${page} 页`, `Page ${page}`)}</span>
    ${hasMore && page < 100000 ? link(t('下一页', 'Next page'), { ...options, page: page + 1 }) : ''}
  </nav>`
}

function reportForm() {
  if (!kind || !target) return `<p class="work-note">${t('请从项目、文章或团队资料页选择要反馈的内容。', 'Open a project, article or team resource to report it.')}</p>`
  const back = resourceProject ? pageLink('team.html', t('返回共享资料', 'Back to shared resources'),
    { project: resourceProject, view: 'resources' }) : ''
  if (submitted) return `<div class="work-shortcuts">${link(t('查看我的反馈', 'View my reports'), { view: 'mine' }, 'primary-button')}${back}</div>`
  const previous = formDrafts.get('report') ?? {}
  const selectedCategory = previous.category ?? (resourceProject ? 'broken_link' : 'outdated')
  return `<section class="work-panel work-single">
    <h2>${escape(targetLabel({ kind, id: target }))}</h2>
    <form method="post" class="work-form" data-form="report">
      <fieldset ${pending ? 'disabled' : ''}>
        <div class="form-grid">
          <label class="field">${t('问题类别', 'Issue category')}
            <select name="category">${Object.entries(categories).map(([value, labels]) => `<option value="${value}" ${selectedCategory === value ? 'selected' : ''}>${t(...labels)}</option>`).join('')}</select>
          </label>
          <label class="field wide">${t('问题说明', 'Describe the issue')}<textarea name="description" maxlength="2000" required>${escape(previous.description)}</textarea></label>
        </div>
        <div class="form-actions"><button class="primary-button" type="submit">${t('提交反馈', 'Submit report')}</button>${back}</div>
      </fieldset>
    </form>
  </section>`
}

function decisionForm(item, info) {
  const draft = formDrafts.get(String(item.id)) ?? {}
  const choices = Object.entries(actions).filter(([key]) => key !== 'hide' || info.kind !== 'resource')
  return `<form method="post" class="work-form" data-form="${item.id}">
    <fieldset ${pending ? 'disabled' : ''}>
      <div class="form-grid">
        <label class="field">${t('处理决定', 'Decision')}
          <select name="action">${choices.map(([key, labels]) => `<option value="${key}" ${draft.action === key ? 'selected' : ''}>${t(...labels)}</option>`).join('')}</select>
        </label>
        <label class="field wide">${t('处理说明', 'Resolution note')}<textarea name="resolution" maxlength="2000" required>${escape(draft.resolution)}</textarea></label>
      </div>
      <div class="form-actions"><button class="primary-button" type="submit">${t('保存处理结果', 'Save resolution')}</button></div>
    </fieldset>
  </form>`
}

function reportCard(item) {
  const info = targetInfo(item)
  const page = info.kind === 'project' ? 'projects.html' : 'library.html'
  const publicTarget = info.kind !== 'resource' && (view === 'mine' ? info.title : item.public_target_available)
  const details = publicTarget ? pageLink(page, t('查看公开内容', 'View public content'),
    info.kind === 'project' ? { project: info.id } : { id: info.id }) : view === 'mine' ? viewResource(item) : ''
  return `<article class="work-panel">
    <header><h2>${escape(targetLabel(info))}</h2><span class="work-status">
      ${item.status === 'open' ? t('待处理', 'Open') : t('已处理', 'Resolved')}</span></header>
    <p class="work-note">${label(categories, item.category)} · ${beijingDate(item.created_at)}</p>
    ${view === 'queue' && item.resource_project_title ? `<p class="work-note">${t('所属项目', 'Project')} #${item.resource_project_id} · ${escape(item.resource_project_title)}</p>` : ''}
    <p style="white-space:pre-wrap">${escape(item.description)}</p>
    ${item.resolution ? `<p><strong>${label(actions, item.resolution_action)}</strong> · ${beijingDate(item.handled_at)}</p>
      <p style="white-space:pre-wrap">${escape(item.resolution)}</p>` : ''}
    ${details ? `<div class="work-shortcuts">${details}</div>` : ''}
    ${view === 'queue' && item.status === 'open' ? decisionForm(item, info) : ''}
  </article>`
}

function noticeCard(item) {
  return `<article class="work-panel">
    <h2>${escape(targetLabel(targetInfo(item)))}</h2>
    <p class="work-note">${label(actions, item.resolution_action)} · ${beijingDate(item.handled_at)}</p>
    <p style="white-space:pre-wrap">${escape(item.resolution)}</p>
    ${viewResource(item)}
  </article>`
}

function auditCard(item) {
  return `<article class="work-row"><div class="row-content">
    <h2>${escape(item.object_type)} #${item.object_id}</h2>
    <p>${escape(item.stream)} · ${escape(item.action)} · ${escape(item.result)} · ${t('操作账号编号', 'Actor ID')} ${item.actor_id}</p>
    <p>${beijingDate(item.created_at)}</p>
  </div></article>`
}

function records() {
  const filters = view === 'queue' ? `<nav class="work-shortcuts" aria-label="${t('筛选处理状态', 'Filter report status')}">
    <a class="secondary-button" href="${escape(linkTo('feedback.html', { view: 'queue', status: 'open' }))}" ${queueStatus === 'open' ? 'aria-current="page"' : ''}>${t('待处理反馈', 'Open reports')}</a>
    <a class="secondary-button" href="${escape(linkTo('feedback.html', { view: 'queue', status: 'resolved' }))}" ${queueStatus === 'resolved' ? 'aria-current="page"' : ''}>${t('已处理反馈', 'Resolved reports')}</a>
  </nav>` : ''
  const card = view === 'notices' ? noticeCard : view === 'audit' ? auditCard : reportCard
  const body = items.length ? items.map(card).join('') : `<p class="work-note">${t('暂无记录。', 'No records yet.')}</p>`
  return filters + `<section class="work-list ${view === 'audit' ? 'work-panel' : ''}">${body}</section>` + pager()
}

function draw() {
  let body
  if (state === 'loading') body = `<p role="status" class="work-note">${t('正在读取…', 'Loading…')}</p>`
  else if (state === 'anonymous') body = signInLink()
  else if (state === 'failed') body = link(t('重新加载', 'Reload page'), Object.fromEntries(params))
  else if (state === 'forbidden') body = link(t('返回我的反馈', 'Back to my reports'), { view: 'mine' })
  else body = navigation() + (view === 'report' ? reportForm() : records())
  drawPage(root, t(...views[view]), body, notice)
}

async function read() {
  let result
  if (view === 'mine') result = await api.feedback.mine(page)
  if (view === 'notices') result = await api.feedback.notices()
  if (view === 'queue') result = await api.admin.feedback(queueStatus, page)
  if (view === 'audit') result = await api.admin.audit(page)
  items = result?.items ?? []
  hasMore = result?.has_more ?? false
}

async function load() {
  try {
    const account = await api.auth.restoreSession()
    if (!account) state = 'anonymous'
    else if (needsAdmin && !account.is_admin) {
      state = 'forbidden'
      notice = { text: t('此页面仅向管理员开放。', 'Only administrators can access this page.'), error: true }
    } else {
      await read()
      state = 'ready'
    }
  } catch (error) {
    state = isUnauthorized(error) ? 'anonymous' : 'failed'
    if (state === 'failed') notice = { text: t('暂时无法读取，请重试。', 'Could not load. Try again.'), error: true }
  } finally {
    draw()
  }
}

function store() {
  for (const form of root.querySelectorAll('form[data-form]')) {
    formDrafts.set(form.dataset.form, Object.fromEntries(
      Array.from(form.elements).filter((element) => element.name).map((element) => [element.name, element.value]),
    ))
  }
}

async function submit(form) {
  if (pending || state !== 'ready') return
  store()
  const action = form.dataset.form
  const data = formDrafts.get(action)
  if (data.action === 'hide' && !window.confirm(t('确认下架这条公开内容？', 'Hide this public content?'))) return
  pending = true
  notice = null
  draw()
  try {
    if (action === 'report') {
      submitted = await api.feedback.submit({
        target_type: kind, target_id: target, category: data.category, description: data.description.trim(),
        ...(kind === 'resource' && data.category === 'broken_link' && resourceVersion ? { resource_version: resourceVersion } : {}),
      })
      notice = { text: t('反馈已提交。', 'Report submitted.') }
    } else {
      const id = readId(action)
      const updated = await api.admin.resolveFeedback(id, data.action, data.resolution.trim())
      items = items.filter((entry) => entry.id !== updated.id)
      notice = { text: t('处理结果已保存。', 'Resolution saved.') }
      try {
        await read()
      } catch (error) {
        if (isUnauthorized(error)) throw error
        notice = { text: t('处理结果已保存，请重新加载列表。', 'Resolution saved. Reload to refresh the list.') }
      }
    }
    formDrafts.delete(action)
  } catch (error) {
    if (isUnauthorized(error)) {
      state = 'anonymous'
      items = []
      formDrafts.clear()
    }
    const failure = error.code === 'VERSION_CONFLICT' && resourceProject
      ? t('资料已更新。请返回共享资料，核对当前链接后再反馈。', 'This resource changed. Return to shared resources and check the current link.')
      : requestError(error, t('操作未完成，请核对后重试。', 'Could not save. Check your entries and try again.'))
    notice = { text: failure, error: true }
  } finally {
    pending = false
    draw()
    root.querySelector('[data-feedback]').focus()
  }
}

setupPage(root, () => { store(); draw() })
root.addEventListener('submit', (event) => {
  if (!event.target.hasAttribute('data-form')) return
  event.preventDefault()
  submit(event.target)
})
draw()
load()
