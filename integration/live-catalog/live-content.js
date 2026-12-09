import { api, beijingDate, directions, drawPage, escape, isUnauthorized, linkTo, originalLanguageNote, originalText,
  pageLink, projectStatus,
  queueExperienceQuestion, readId, reportLink, requestError, setupPage, signInLink, t } from './live-ui.js'
import { articleSource, createArticleDesk, plainBody } from './article-desk.js'

const root = document.querySelector('#work-root')
const partner = document.querySelector('#smartcar')
const clubDirectory = document.body.dataset.page === 'clubs'
const pageName = clubDirectory ? 'clubs.html' : 'library.html'
const params = new URLSearchParams(location.search)
const view = !clubDirectory && params.get('view')
const admin = view === 'review'
const desk = admin || view === 'mine' ? createArticleDesk(params, admin) : null
const id = readId(params.get('id'))
const citedRevision = clubDirectory ? null : readId(params.get('revision'))
const page = Math.max(1, Math.min(100000, Math.floor(Number(params.get('page')) || 1)))
const filters = {
  q: (params.get('q') ?? '').trim().slice(0, 100),
  direction: (params.get('direction') ?? '').trim().slice(0, 100),
}
if (!clubDirectory) filters.stage = (params.get('stage') ?? '').trim().slice(0, 100)
let loading = true
let busy = false
let response
let notice
let failed = false
let draft = filters

function heading() {
  if (desk) return admin ? t('文章审核', 'Article review') : t('我的文章', 'My articles')
  if (id && response) return clubDirectory ? response.name : response.title
  return clubDirectory ? t('社团与合作', 'Clubs and partners') : t('经验库', 'Experience library')
}

function directionLabel(key) {
  return Object.hasOwn(directions, key) ? t(...directions[key]) : key
}

function directoryForm() {
  const search = clubDirectory ? t('搜索社团名称或简介', 'Search club names or descriptions')
    : t('搜索文章标题', 'Search article titles')
  const options = [...new Set([...Object.keys(directions), draft.direction].filter(Boolean))]
  return `<form class="directory-filters" method="get" action="./${pageName}" data-filters role="search">
    <input type="hidden" name="lang" value="${document.documentElement.lang === 'en' ? 'en' : 'zh'}">
    <label class="directory-search"><span class="sr-only">${search}</span>
      <input type="search" name="q" maxlength="100" value="${escape(draft.q)}" placeholder="${search}"></label>
    <label class="field"><span class="sr-only">${t('筛选方向', 'Filter by focus')}</span>
      <select name="direction"><option value="">${t('全部方向', 'All focuses')}</option>
        ${options.map((key) => `<option value="${escape(key)}" ${key === draft.direction ? 'selected' : ''}>${escape(directionLabel(key))}</option>`).join('')}
      </select></label>
    ${clubDirectory ? '' : `<label class="field"><span class="sr-only">${t('筛选适用阶段', 'Filter by stage')}</span>
      <input name="stage" maxlength="100" value="${escape(draft.stage)}" placeholder="${t('适用阶段', 'Stage')}"></label>`}
    <button class="primary-button" type="submit">${t('筛选', 'Filter')}</button>
  </form>`
}

function clubCard(item) {
  return `<article class="directory-club">
    <p class="article-topic">${originalText(directionLabel(item.direction))}</p><h2>${originalText(item.name)}</h2>
    ${originalLanguageNote(item.name, item.description)}<p>${originalText(item.description)}</p>
    ${pageLink(pageName, t('查看社团', 'View club'), { ...filters, page, id: item.id })}
  </article>`
}

function byline(item) {
  return `<p class="article-meta">${originalText(item.author_name)} · v${item.revision} · ${beijingDate(item.updated_at)}</p>`
}

function articleCard(item) {
  return `<article class="article-preview">
    <div class="article-preview-content">
      <p class="article-topic">${originalText(directionLabel(item.direction))} · ${originalText(item.stage)}</p>
      <h2>${pageLink(pageName, originalText(item.title), { ...filters, page, id: item.id }, 'text-button')}</h2>
      ${originalLanguageNote(item.title, item.stage, item.author_name)}
      ${byline(item)}
    </div>
  </article>`
}

function emptyDirectory() {
  if (page === 1 && !Object.values(filters).some(Boolean)) {
    if (clubDirectory) {
      return `<section class="work-panel work-empty">
        <h2>${t('暂无其他公开社团记录', 'No additional public clubs listed yet')}</h2>
        <p>${t('可查看下方合作单位详情，或由授权维护者建立并公开校内社团主页。', 'Explore our featured partner below, or sign in as an authorized maintainer to publish a club page.')}</p>
      </section>`
    }
    return `<section class="work-panel work-empty">
      <h2>${t('暂无已发布的经验文章', 'No articles have been published yet')}</h2>
      ${pageLink('guide.html', t('查看试用指南', 'Read the pilot guide'))}
    </section>`
  }
  return `<section class="work-panel work-empty"><h2>${clubDirectory ? t('找不到匹配的社团', 'No matching clubs')
    : t('找不到匹配的文章', 'No matching articles')}</h2>
    ${pageLink(pageName, t('清除筛选', 'Clear filters'))}</section>`
}

function list() {
  const items = response.items
  const content = items.length ? `<div class="${clubDirectory ? 'club-directory' : 'work-list'}">
      ${items.map(clubDirectory ? clubCard : articleCard).join('')}</div>`
    : emptyDirectory()
  return directoryForm() + content + `<nav class="work-shortcuts" aria-label="${t('目录分页', 'Directory pages')}">
    ${page > 1 ? pageLink(pageName, t('上一页', 'Previous page'), { ...filters, page: page - 1 }) : ''}
    ${response.has_more && page < 100000 ? pageLink(pageName, t('下一页', 'Next page'), { ...filters, page: page + 1 }) : ''}
  </nav>`
}

function askLibrary() {
  return `<form class="work-panel work-form" data-library-question>
    <label class="field">${t('向经验库提问', 'Ask the experience library')}
      <input name="question" maxlength="500" placeholder="${t('例如：第一次提交前端 PR，先检查什么？',
        'For example: What should I check before my first frontend PR?')}">
      <small>${t('留空提交可获取入门建议。', 'Leave blank to get starter advice.')}</small>
    </label>
    <div class="work-shortcuts"><button class="primary-button" type="submit">${t('提问', 'Ask')}</button></div>
  </form>`
}

function clubDetail(club) {
  return `<section class="work-panel"><p class="work-note">${originalText(directionLabel(club.direction))}</p>
    ${originalLanguageNote(club.name, club.description, club.activities.map(({ name, description }) => [name, description]),
      club.projects.map(({ title }) => title))}
    ${plainBody(club.description)}</section>
    <section class="work-panel"><h2>${t('活动与培训', 'Activities and training')}</h2>
      ${club.activities.length ? `<ul class="plain-list">${club.activities.map((activity) => `<li>
        ${/^https?:\/\//i.test(activity.link)
          ? `<a href="${escape(activity.link)}" target="_blank" rel="noopener noreferrer">${originalText(activity.name)}</a>`
          : originalText(activity.name)}
        ${activity.description ? `<p>${originalText(activity.description)}</p>` : ''}</li>`).join('')}</ul>`
        : `<p class="work-note">${t('暂无公开活动。', 'No public activities yet.')}</p>`}
    </section>
    <section class="work-panel"><h2>${t('公开项目', 'Public projects')}</h2>
      ${club.projects.length ? `<ul class="plain-list">${club.projects.map((project) => `<li>
        ${pageLink('projects.html', originalText(project.title), { project: project.id }, 'text-button')}
        <span class="work-status">${project.status === 'published' && Date.parse(project.deadline) <= Date.now()
          ? t('已截止', 'Deadline passed') : projectStatus(project.status)}</span></li>`).join('')}</ul>`
        : `<p class="work-note">${t('暂无公开项目。', 'No public projects yet.')}</p>`}
    </section>`
}

function detail() {
  const item = response
  const quote = citedRevision === item.revision
    ? (new URLSearchParams(location.hash.slice(1)).get('quote') ?? '').trim() : ''
  const revised = citedRevision && item.revision !== citedRevision
    ? `<p class="work-note" role="status">${t('引用后文章已更新。以下为当前公开版本。', 'This article was updated after it was cited. The current version is shown below.')}</p>`
    : ''
  const body = clubDirectory ? clubDetail(item) : `<article class="article-reader">
    ${revised}
    <p class="article-topic">${originalText(directionLabel(item.direction))} · ${originalText(item.stage)}</p>
    ${originalLanguageNote(item.title, item.stage, item.author_name, item.body, item.source, item.authorization)}
    ${byline(item)}${articleSource(item)}${plainBody(item.body, quote.length <= 240 ? quote : '')}
    <div class="work-shortcuts">${pageLink('index.html', t('就这篇文章提问', 'Ask about this article'),
      { mode: 'knowledge', about_article: item.id, about_revision: item.revision }, 'primary-button')}</div>
  </article>`
  return body + `<div class="work-shortcuts">${pageLink(pageName,
    clubDirectory ? t('返回社团名录', 'Back to clubs') : t('返回经验库', 'Back to experience library'), { ...filters, page })}
    ${clubDirectory ? '' : reportLink('article', item.id)}</div>`
}

function store() {
  const form = root.querySelector('[data-filters]')
  if (form) draft = Object.fromEntries(new FormData(form))
  desk?.store(root)
}

function draw() {
  const account = api.auth.account()
  let body
  if (loading) body = `<p class="work-note" role="status">${t('正在读取…', 'Loading…')}</p>`
  else if (failed) body = pageLink(pageName, t('返回目录', 'Back to directory'))
  else if (desk) body = account ? desk.render(busy) : signInLink()
  else body = id ? detail() : list()
  if (clubDirectory && !id) {
    body = `<div class="work-shortcuts">${pageLink('manage.html', t('社团维护', 'Club maintenance'), {}, 'text-button')}</div>` + body
  } else if (!clubDirectory) {
    body = `<nav class="work-subnav" aria-label="${t('经验库导航', 'Experience library navigation')}">
      ${pageLink(pageName, t('浏览经验', 'Browse articles'), {}, 'text-button')}
      ${pageLink(pageName, t('我的文章', 'My articles'), { view: 'mine' }, 'text-button')}
      ${account?.is_admin ? pageLink(pageName, t('文章审核', 'Article review'), { view: 'review' }, 'text-button') : ''}
    </nav>` + (!desk && !id ? askLibrary() : '') + body
  }
  if (partner) partner.hidden = !!id
  drawPage(root, heading(), body, notice, { originalTitle: Boolean(!desk && id && response) })
}

async function load() {
  try {
    if (desk) {
      const account = await api.auth.restoreSession()
      if (admin && account && !account.is_admin) {
        failed = true
        notice = { text: t('此页面仅向管理员开放。', 'Only administrators can access this page.'), error: true }
      } else if (account) await desk.load()
    } else {
      if (params.has('id') && !id) {
        failed = true
        notice = { text: t('找不到这条记录。', 'This entry is unavailable.'), error: true }
        return
      }
      const service = clubDirectory ? api.clubs : api.articles
      const entries = id ? service.details(id) : service.list({ ...filters, page })
      const session = clubDirectory ? null : api.auth.restoreSession().catch(() => null)
      const [result] = await Promise.all([entries, session])
      response = result
    }
  } catch (error) {
    failed = !desk || !isUnauthorized(error)
    if (failed) notice = { text: error.status === 404 ? t('找不到这条记录。', 'This entry is unavailable.')
      : t('暂时无法读取，请刷新后重试。', 'Could not load. Reload and try again.'), error: true }
  } finally {
    loading = false
    draw()
    showCitedPassage()
  }
}

function showCitedPassage() {
  const passage = root.querySelector('[data-cited-passage]')
  if (!passage) return
  passage.focus({ preventScroll: true })
  passage.scrollIntoView({ block: 'center' })
}

async function save(action, form) {
  if (busy || !desk || !api.auth.account()) return
  desk.store(root)
  busy = true
  const button = form?.querySelector('[type="submit"]') ?? root.querySelector('[data-submit-version]')
  if (button) button.disabled = true
  try {
    const target = await desk.save(action, form)
    if (target) location.assign(target)
  } catch (error) {
    notice = { text: requestError(error, t('操作未完成，请核对后重试。', 'Could not save. Check your entries and try again.')), error: true }
    if (isUnauthorized(error)) draw()
    else {
      const feedback = root.querySelector('[data-feedback]')
      feedback.setAttribute('role', 'alert')
      feedback.classList.add('error')
      feedback.textContent = notice.text
      feedback.focus()
    }
  } finally {
    busy = false
    if (button) button.disabled = false
  }
}

document.querySelector(`[data-nav="${document.body.dataset.page}"]`)?.setAttribute('aria-current', 'page')
setupPage(root, () => { store(); draw() })
if (!clubDirectory && !desk && id) {
  window.addEventListener('hashchange', () => { draw(); showCitedPassage() })
}
root.addEventListener('input', (event) => desk?.update(root, event.target.form))
root.addEventListener('click', (event) => {
  if (event.target.closest('[data-submit-version]')) save('submit')
})
root.addEventListener('submit', (event) => {
  if (event.target.hasAttribute('data-library-question')) {
    event.preventDefault()
    const field = event.target.elements.question
    const question = field.value.trim()
    if (question && !queueExperienceQuestion(question)) {
      field.setCustomValidity(t('暂时无法带着问题打开答疑。', 'Could not carry the question to the answer page.'))
      field.reportValidity()
      return
    }
    location.assign(linkTo('index.html', { mode: 'knowledge', library_only: '1', ask: question ? '1' : 'starter' }))
    return
  }
  const action = event.target.dataset.deskAction
  if (!action) return
  event.preventDefault()
  save(action, event.target)
})
root.addEventListener('input', (event) => {
  if (event.target.form?.hasAttribute('data-library-question')) event.target.setCustomValidity('')
})
draw()
load()
