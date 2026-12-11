import { TongyanApiError } from './catalog-client.js'
import { api, directions, escape, i18n, isUnauthorized, linkTo, originalLanguageNote, originalText, pageLink,
  projectCategories, recruitmentText,
  projectStatus, readId, readWeeklyHours, reportLink, requestError, showMessage, t } from './live-ui.js'
import { skillOptions } from './skill-tags.js'
import { projectCoverImage } from './project-covers.js'

const root = document.querySelector('#work-root')
const params = new URLSearchParams(location.search)
const direction = (value) => Object.hasOwn(directions, value) ? t(...directions[value]) : value
const hours = ['4', '6', '8', '12']
const requestedHours = Number(params.get('max_hours'))
const projectId = params.get('project')
const requestedRole = readId(params.get('role'))
const availableHours = readWeeklyHours(params.get('available_hours'))
const page = Number(params.get('page')) || 1
const pageNumber = Number.isInteger(page) && page >= 1 && page <= 100000 ? page : 1
const statusFilters = ['published', 'paused', 'ended', 'closed', 'full', 'all']
const shortFilter = (key) => (params.get(key) ?? '').trim().slice(0, 100)
const filter = {
  q: shortFilter('q'),
  category: shortFilter('category'),
  skill: shortFilter('skill'),
  status: statusFilters.includes(params.get('status')) ? params.get('status') : 'published',
  direction: Object.hasOwn(directions, params.get('direction')) ? params.get('direction') : '',
  max_hours: requestedHours >= 0.5 && requestedHours <= 40 ? String(requestedHours) : '',
  beginners: params.get('beginners') === '1',
}
let result
let failure
let favorites = new Set()
let favoritesLoading = true
let favoritesUnavailable = false
let saving = false
let notice = null

function directoryLink(changes = {}) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries({
    ...filter, beginners: filter.beginners ? '1' : '', page: pageNumber, ...changes, lang: i18n.language,
  })) {
    if (value && !(key === 'page' && value === 1) && !(key === 'status' && value === 'published')) query.set(key, value)
  }
  return escape('./projects.html?' + query)
}

function date(value) {
  return escape(new Intl.DateTimeFormat(t('zh-CN', 'en-GB'), {
    timeZone: 'Asia/Shanghai', dateStyle: 'medium', timeStyle: 'short',
  }).format(new Date(value)))
}

function roleAvailability(role, status) {
  if (status === 'published' || status === 'full') {
    return role.is_open
      ? t(`剩余 ${role.remaining_capacity} 个名额`, `${role.remaining_capacity} ${role.remaining_capacity === 1 ? 'place' : 'places'} left`)
      : t('岗位已关闭', 'Role closed')
  }
  return t('当前不可申请', 'Applications closed')
}

function roleChips(role, status) {
  const open = (status === 'published' || status === 'full') && role.is_open && role.remaining_capacity > 0
  return `<span class="chip">${role.min_hours} ${t('小时 / 周', 'h / week')}</span>`
    + (role.accepts_beginners ? `<span class="chip chip-ok">${t('接收新手', 'Beginners welcome')}</span>`
      : `<span class="chip">${t('要求相关基础', 'Prior knowledge required')}</span>`)
    + `<span class="chip ${open ? 'chip-ok' : 'chip-off'}">${roleAvailability(role, status)}</span>`
}

const roleIsOpen = (role) => role.is_open && role.remaining_capacity > 0

function matchesRoleFilters(role) {
  const skill = filter.skill.toLowerCase()
  return (!filter.beginners || role.accepts_beginners)
    && (!filter.max_hours || role.min_hours <= Number(filter.max_hours))
    && (!skill || role.required_skills.some((value) => value.toLowerCase() === skill))
}

function listCard(project) {
  const category = categoryLabel(project.category)
  const status = project.recruitment_status ?? project.status
  return `<article class="project-card catalog-project-card"><div class="catalog-project-content">
    <div class="project-cover catalog-project-cover">${projectCoverImage(project, { lazy: true })}</div>
    <p class="project-category">${originalText(direction(project.direction))} · ${category} · ${projectStatus(status)}</p>
    <h2>${originalText(project.title)}</h2>
    ${originalLanguageNote(project.title, project.goal, project.roles.map((role) => [role.name, role.required_skills]))}
    <p class="project-description">${originalText(project.goal)}</p>
    <ul class="role-list">${project.roles.map((role) => `<li><strong>${originalText(role.name)}</strong>
      <div class="chip-row">${roleChips(role, status)}</div>
      ${role.required_skills.length ? `<div class="chip-row chip-row-skills" aria-label="${t('所需技能', 'Skills')}">${role.required_skills.slice(0, 4).map((skill) => `<span class="chip chip-skill">${originalText(skill)}</span>`).join('')}${role.required_skills.length > 4 ? `<span class="chip chip-more">+${role.required_skills.length - 4}</span>` : ''}</div>` : ''}
    </li>`).join('')}</ul>
    <p class="work-muted">${t('招募截止', 'Application deadline')} · ${date(project.deadline)}</p></div>
    <div class="form-actions catalog-project-actions"><a class="primary-button" href="${directoryLink({ project: project.id })}"
      aria-label="${t('查看项目详情', 'View project details')} · ${escape(project.title)}">${t('查看项目详情', 'View project details')}</a>
      ${favoriteAction(project, true)}</div>
  </article>`
}

function renderFilters(draft, expanded) {
  const categories = Object.entries(projectCategories)
  if (draft.category && !Object.hasOwn(projectCategories, draft.category)) categories.push([draft.category, [draft.category, draft.category]])
  const hourOptions = filter.max_hours && !hours.includes(filter.max_hours)
    ? [...hours, filter.max_hours].sort((left, right) => Number(left) - Number(right)) : hours
  return `<form class="work-panel work-form" id="catalog-filters" method="get" action="./projects.html" role="search">
    <input type="hidden" name="lang" value="${i18n.language}">
    <div class="form-grid">
    <label class="field wide"><span class="sr-only">${t('搜索项目', 'Search projects')}</span>
      <input type="search" name="q" value="${escape(draft.q)}" maxlength="100" placeholder="${t('搜索项目名称、简介或目标', 'Search by name, summary or goal')}">
    </label>
    <label class="field"><span class="sr-only">${t('项目方向', 'Project focus')}</span>
      <select name="direction">
        <option value="">${t('全部方向', 'All focuses')}</option>
        ${Object.entries(directions).map(([value, label]) => `<option value="${value}" ${draft.direction === value ? 'selected' : ''}>${t(...label)}</option>`).join('')}
      </select>
    </label>
    <label class="field"><span class="sr-only">${t('每周可投入时间', 'Weekly availability')}</span>
      <select name="max_hours">
        <option value="">${t('不限投入时间', 'Any time commitment')}</option>
        ${hourOptions.map((value) => `<option value="${value}" ${draft.max_hours === value ? 'selected' : ''}>${t(`不超过 ${value} 小时`, `Up to ${value} hours`)}</option>`).join('')}
      </select>
    </label>
    <label class="check-option wide"><input type="checkbox" name="beginners" value="1" ${draft.beginners ? 'checked' : ''}>
      ${t('只看接收新手的岗位', 'Beginners welcome only')}
    </label>
    </div>
    <details ${expanded ? 'open' : ''} data-advanced-filters>
      <summary>${t('更多筛选', 'More filters')}</summary>
      <div class="form-grid">
        <label class="field">${t('项目类别', 'Project category')}<select name="category">
          <option value="">${t('全部类别', 'All categories')}</option>
          ${categories.map(([value, label]) => `<option value="${escape(value)}" ${draft.category === value ? 'selected' : ''}>${escape(t(...label))}</option>`).join('')}
        </select></label>
        <label class="field">${t('招募状态', 'Recruitment status')}<select name="status">
          ${statusFilters.map((value) => `<option value="${value}" ${draft.status === value ? 'selected' : ''}>${value === 'all'
            ? t('全部公开状态', 'All public statuses') : projectStatus(value)}</option>`).join('')}
        </select></label>
        <label class="field wide">${t('技能标签', 'Skill tag')}
          <input name="skill" list="catalog-skill-options" maxlength="100" value="${escape(draft.skill)}" placeholder="${t('例如 Python', 'For example, Python')}">
          <datalist id="catalog-skill-options">${skillOptions}</datalist>
        </label>
      </div>
    </details>
    <div class="form-actions">
      <button class="primary-button" type="submit">${t('筛选', 'Filter')}</button>
      ${pageLink('projects.html', t('清空筛选', 'Clear filters'), {}, 'text-button')}
      ${pageLink('guide.html', t('试用指南', 'Pilot guide'), {}, 'text-button')}
    </div>
  </form>`
}

function renderList(draft, expanded) {
  const filters = renderFilters(draft, expanded)
  if (!result) return filters + renderStatus()
  const items = result.items
  const pagination = pageNumber > 1 || result.has_more ? `<nav class="work-shortcuts" aria-label="${t('项目分页', 'Project pages')}">
    ${pageNumber > 1 ? `<a class="secondary-button" href="${directoryLink({ page: pageNumber - 1 })}">${t('上一页', 'Previous page')}</a>` : ''}
    <span class="work-note">${t(`第 ${pageNumber} 页`, `Page ${pageNumber}`)}</span>
    ${result.has_more && pageNumber < 100000 ? `<a class="secondary-button" href="${directoryLink({ page: pageNumber + 1 })}">${t('下一页', 'Next page')}</a>` : ''}
  </nav>` : ''
  const content = items.length
    ? `<div class="project-grid">${items.map(listCard).join('')}</div>`
    : `<section class="work-panel work-empty"><h2>${t('没有符合条件的项目', 'No matching projects')}</h2>
      ${filter.q ? `<p>${t('可缩短搜索关键词。要查询岗位工时、名额或截止日期，请到「问经验」输入项目全名。',
        'Try a shorter keyword. For hours, openings, or deadlines, enter the full project name in Ask Experience.')}</p>
        ${pageLink('index.html', t('问经验', 'Ask Experience'), { mode: 'knowledge' }, 'text-button')}` : ''}
    </section>`
  return filters + content + pagination
}

function categoryLabel(category) {
  return Object.hasOwn(projectCategories, category) ? escape(t(...projectCategories[category])) : originalText(category)
}

function renderDetail() {
  const back = `<a class="secondary-button" href="${directoryLink()}">${t('返回项目库', 'Back to projects')}</a>`
  if (!result) return back + renderStatus()
  const project = result
  const status = project.recruitment_status ?? project.status
  const stillRecruiting = status === 'published' && project.roles.some(roleIsOpen)
  const focused = project.roles.find((role) => role.id === requestedRole)
  const hasRoleFilters = filter.beginners || filter.max_hours || filter.skill
  const filtered = new Set(stillRecruiting && hasRoleFilters
    ? project.roles.filter((role) => roleIsOpen(role) && matchesRoleFilters(role)).map((role) => role.id) : [])
  const priority = (role) => role === focused ? 2 : Number(filtered.has(role.id))
  const displayed = [...project.roles].sort((left, right) => priority(right) - priority(left))
  const selectedUnavailable = requestedRole && (!stillRecruiting || !focused || !roleIsOpen(focused))
  return `<section class="work-panel">
    <header>
      <p class="work-note">${originalText(direction(project.direction))} · ${categoryLabel(project.category)}</p>
      <span class="work-status ${stillRecruiting ? 'published' : 'ended'}">${projectStatus(status)}</span>
    </header>
    ${originalLanguageNote(recruitmentText(project))}
    ${project.summary ? `<h2>${t('项目简介', 'Project summary')}</h2><p class="project-summary">${originalText(project.summary)}</p>` : ''}
    <h2>${t('项目目标', 'Project goal')}</h2><p>${originalText(project.goal)}</p>
    <h2>${t('预期成果', 'Expected outcome')}</h2><p>${originalText(project.expected_output)}</p>
    <p class="work-note">${t('项目周期', 'Project dates')} · ${date(project.starts_at)} – ${date(project.ends_at)}</p>
    <p class="work-note">${t('招募截止（北京时间）', 'Application deadline (China time)')} · ${date(project.deadline)}</p>
  </section>
  <h2>${t('招募岗位', 'Recruiting roles')}</h2>
  ${selectedUnavailable ? `<p class="work-note">${t('所选岗位当前不可申请。', 'The selected role is currently unavailable.')}</p>` : ''}
  <div class="project-grid">
    ${displayed.map((role) => `<section class="work-panel catalog-role-card" aria-labelledby="role-${role.id}">
      <div>
        <h3 id="role-${role.id}">${originalText(role.name)}</h3>
        ${role === focused ? `<span class="work-status">${t('所选岗位', 'Selected role')}</span>` : ''}
        ${filtered.has(role.id) ? `<span class="work-status published">${t('符合筛选条件', 'Matches your filters')}</span>` : ''}
        <div class="chip-row">${roleChips(role, status)}</div>
        <p><strong>${t('所需基础', 'Prerequisites')}</strong> · ${originalText(role.prerequisites)}</p>
        <p><strong>${t('岗位职责', 'Responsibilities')}</strong> · ${originalText(role.responsibilities)}</p>
        ${role.required_skills.length ? `<div class="chip-row chip-row-skills" aria-label="${t('所需技能', 'Skills')}">${role.required_skills.map((skill) => `<span class="chip chip-skill">${originalText(skill)}</span>`).join('')}</div>` : ''}
      </div>
      ${stillRecruiting && roleIsOpen(role) ? `<div class="form-actions catalog-project-actions">
        <a class="primary-button" href="${escape(linkTo('apply.html', { project: project.id, role: role.id,
          ...(availableHours && { available_hours: availableHours }) }))}"
          aria-label="${t('申请加入', 'Apply to join')} · ${escape(role.name)}">${t('申请加入', 'Apply to join')}</a>
      </div>` : ''}
    </section>`).join('')}
  </div><div class="work-shortcuts">
    ${pageLink('index.html', t('查询招募信息', 'Ask about recruitment'), { mode: 'knowledge', about: project.id })}
    ${back}${favoriteAction(project)}${reportLink('project', project.id)}</div>`
}

function favoriteAction(project, compact = false) {
  const save = t('收藏', 'Save')
  if (favoritesLoading || favoritesUnavailable) return compact
    ? `<button type="button" class="secondary-button" disabled>${save}</button>` : ''
  if (!api.auth.account()) {
    const address = linkTo('workspace.html', { return: location.pathname + location.search })
    const label = t('登录后收藏', 'Sign in to save')
    return `<a class="secondary-button" href="${escape(address)}" aria-label="${label} · ${escape(project.title)}">${compact ? save : label}</a>`
  }
  const saved = favorites.has(project.id)
  const label = saved ? t('取消收藏', 'Remove saved project') : t('收藏', 'Save project')
  const buttonText = compact ? (saved ? t('取消收藏', 'Unsave') : save) : label
  return `<button type="button" class="secondary-button" data-favorite="${project.id}" ${saving ? 'disabled' : ''}
    aria-label="${label} · ${escape(project.title)}">${buttonText}</button>`
}

function renderStatus() {
  if (!failure) return `<p class="work-note" role="status">${t('正在读取项目…', 'Loading projects…')}</p>`
  if (failure === 'not-found') {
    return `<p class="work-feedback error" role="alert">${t('找不到这个项目。', 'This project is unavailable.')}</p>`
  }
  return `<p class="work-feedback error" role="alert">${t('暂时无法读取项目，请重试。', 'Projects are temporarily unavailable. Try again.')}</p>
    <button class="secondary-button" type="button" data-retry>${t('重试', 'Retry')}</button>`
}

function render() {
  const form = root.querySelector('#catalog-filters')
  const draft = form ? Object.fromEntries(new FormData(form)) : filter
  const expanded = form?.querySelector('[data-advanced-filters]').open
    ?? (Boolean(filter.category || filter.skill) || filter.status !== 'published')
  const active = form?.contains(document.activeElement) ? document.activeElement : null
  const heading = projectId !== null
    ? result?.title ?? t('项目详情', 'Project details')
    : t('项目库', 'Project directory')
  document.title = `${heading} · 同研 Tongyan`
  root.innerHTML = `<div class="work-heading"><h1>${projectId && result ? originalText(heading) : escape(heading)}</h1>
    ${projectId === null ? `<div class="work-shortcuts">
      ${pageLink('match.html', t('按条件匹配', 'Match by criteria'))}
      ${pageLink('publish.html', t('发布招募', 'Create a project'), {}, 'primary-button')}</div>` : ''}</div>
    <div class="work-feedback" id="catalog-feedback" role="status"></div>
    ${favoritesUnavailable ? `<p class="work-note">${t('暂时无法读取收藏。', 'Saved projects are temporarily unavailable.')}
      <button type="button" class="text-button" data-retry-favorites>${t('重试读取收藏', 'Retry saved projects')}</button></p>` : ''}`
    + (projectId !== null ? renderDetail() : renderList(draft, expanded))
  if (notice) showMessage(root.querySelector('#catalog-feedback'), notice.text, notice.error)
  const control = active && root.querySelector('#catalog-filters')?.elements[active.name]
  if (control) {
    control.focus({ preventScroll: true })
    if (active.type === 'search') control.setSelectionRange(active.selectionStart, active.selectionEnd)
  }
}

async function loadFavorites() {
  favoritesLoading = true
  favoritesUnavailable = false
  favorites = new Set()
  render()
  try {
    if (await api.auth.restoreSession()) {
      const { items } = await api.favorites.list()
      favorites = new Set(items.map((item) => item.project_id))
    }
  } catch (error) {
    favoritesUnavailable = !isUnauthorized(error)
  } finally {
    favoritesLoading = false
    render()
  }
}

async function toggleFavorite(id) {
  if (saving || !api.auth.account()) return
  const saved = favorites.has(id)
  saving = true
  notice = null
  render()
  try {
    if (saved) {
      await api.favorites.remove(id)
      favorites.delete(id)
      notice = { text: t('已取消收藏。', 'Removed from saved projects.') }
    } else {
      await api.favorites.add(id)
      favorites.add(id)
      notice = { text: t('已收藏，可在工作台查看。', 'Saved. You can find it in your workspace.') }
    }
  } catch (error) {
    if (isUnauthorized(error)) {
      favorites.clear()
      notice = { text: t('登录已失效，请重新登录。', 'Your session ended. Sign in again.'), error: true }
    } else {
      const fallback = t('无法更新收藏，请重试。', 'Could not update saved projects. Try again.')
      notice = { text: requestError(error, fallback), error: true }
    }
  } finally {
    saving = false
    render()
    root.querySelector(`[data-favorite="${id}"]`)?.focus()
  }
}

async function load() {
  failure = null
  render()
  try {
    if (projectId === null) {
      result = await api.projects.list({
        ...filter, max_hours: filter.max_hours ? Number(filter.max_hours) : undefined, page: pageNumber,
      })
    } else if (/^\d{1,15}$/.test(projectId) && Number(projectId) > 0) {
      result = await api.projects.details(Number(projectId))
    } else {
      failure = 'not-found'
    }
  } catch (error) {
    failure = error instanceof TongyanApiError && error.status === 404 && projectId !== null
      ? 'not-found' : 'unavailable'
  }
  render()
}

i18n.init()
root.style.overflowWrap = 'anywhere'
document.addEventListener('tongyan:languagechange', render)
window.addEventListener('pageshow', (event) => { if (event.persisted) location.reload() })
root.addEventListener('click', (event) => {
  if (event.target.closest('[data-retry]')) load()
  if (event.target.closest('[data-retry-favorites]')) loadFavorites()
  const favorite = event.target.closest('[data-favorite]')
  if (favorite) toggleFavorite(Number(favorite.dataset.favorite))
})
load()
loadFavorites()
