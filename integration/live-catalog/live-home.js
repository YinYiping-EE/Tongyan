import { api, beijingDate, directions, escape, i18n, isUnauthorized, linkTo, pageLink,
  projectCategories, projectStatus, queueExperienceQuestion, readId, t, takeExperienceQuestion } from './live-ui.js'
import { guideTopics } from './guide-content.js'
import { weeklyAvailability } from './availability.js'
import { mentionedSkills } from './skill-tags.js'

const directionLabel = (value) => Object.hasOwn(directions, value) ? t(...directions[value]) : value
const coverImages = {
  ai: { file: 'plant', subject: /植物|plant/i },
  web: { file: 'campus', subject: /活动|event/i },
  hardware: { file: 'sensor', subject: /传感|sensor/i },
}
const icon = (name) => `<span data-icon="${name}" aria-hidden="true"></span>`
let favorites = new Set()
const pendingFavorites = new Set()
let toastTimer
let projectGroups = []
const homeDay = Math.floor((Date.now() + 8 * 3600000) / 86400000)
const requestedBatch = Number(new URLSearchParams(location.search).get('batch'))
let batch = Number.isInteger(requestedBatch) && requestedBatch >= 0 && requestedBatch <= 100000 ? requestedBatch : 0

function favoriteButton(project) {
  return `<button class="bookmark" type="button" data-home-favorite="${project.id}"
    aria-pressed="${favorites.has(project.id)}" aria-disabled="${pendingFavorites.has(project.id)}"
    aria-label="${t('收藏项目', 'Save project')} · ${escape(project.title)}">${icon('bookmark')}</button>`
}

function syncFavoriteButtons() {
  for (const button of document.querySelectorAll('[data-home-favorite]')) {
    const id = Number(button.dataset.homeFavorite)
    button.setAttribute('aria-pressed', String(favorites.has(id)))
    button.setAttribute('aria-disabled', String(pendingFavorites.has(id)))
  }
}

function projectCard(project) {
  const minimum = Math.min(...project.roles.map((role) => role.min_hours))
  const title = escape(project.title)
  const cover = coverImages[project.direction].file
  const url = escape(linkTo('projects.html', { project: project.id }))
  const topic = Object.hasOwn(projectCategories, project.category) ? t(...projectCategories[project.category]) : project.category
  const skills = new Map()
  for (const skill of project.roles.flatMap((role) => role.required_skills)) {
    const key = skill.trim().toLowerCase()
    if (key && !skills.has(key)) skills.set(key, skill.trim())
  }
  const beginner = project.roles.some((role) => role.accepts_beginners)
  const demo = project.summary?.startsWith('【演示项目】')
  return `<article class="project-card">
    <a class="project-cover" href="${url}" aria-label="${t('查看项目', 'View project')} · ${title}">
      <img src="./assets/projects/${cover}.webp" alt="" width="640" height="480" decoding="async">
    </a>
    <div class="recommendation-info">
      <div class="recommendation-title"><h3>${title}</h3>${favoriteButton(project)}</div>
      <p class="club-name">${icon('people')}${escape(directionLabel(project.direction))} · ${escape(topic)}</p>
      <p class="recommendation-deadline">${icon('clock')}${escape(beijingDate(project.deadline))} ${t('截止', 'deadline')}${demo ? t(' · 演示', ' · Demo') : ''}</p>
      ${beginner || skills.size ? `<div class="project-topics" aria-label="${t('岗位要求', 'Role requirements')}">
        ${beginner ? `<span class="chip chip-ok">${t('接收新手', 'Beginners welcome')}</span>` : ''}
        ${[...skills.values()].slice(0, 3).map((skill) => `<span class="chip">${escape(skill)}</span>`).join('')}
        ${skills.size > 3 ? `<span class="chip chip-more" title="${escape([...skills.values()].slice(3).join(' / '))}">+${skills.size - 3}</span>` : ''}
      </div>` : ''}
      <details class="recommendation-detail"><summary>${t('项目简介', 'Project summary')}</summary>
        <p>${escape(project.summary?.replace(/^【演示项目】/, '') || project.goal)}</p>
      </details>
      <div class="recommendation-footer">
        <span>${t(`每周最低 ${minimum} 小时`, `From ${minimum} hours a week`)}</span>
        <a class="text-button" href="${url}">${t('查看项目', 'View project')}${icon('arrow-up-right')}</a>
      </div>
    </div>
  </article>`
}

function clubCard(club) {
  return `<a class="club-preview" href="${escape(linkTo('clubs.html', { id: club.id }))}">
    <span class="club-mark" data-icon="people" aria-hidden="true"></span>
    <div><span class="tag">${escape(directionLabel(club.direction))}</span>
      <h3>${escape(club.name)}</h3><p>${escape(club.description)}</p></div>${icon('arrow-up-right')}
  </a>`
}

function articleCard(article) {
  return `<article class="article-preview">
    <div class="article-preview-content">
      <span class="article-topic">${escape(directionLabel(article.direction))} · ${escape(article.stage)}</span>
      <h3><a href="${escape(linkTo('library.html', { id: article.id }))}">${escape(article.title)}</a></h3>
      <div class="article-meta">${escape(article.author_name)} · v${article.revision} · ${beijingDate(article.updated_at)}</div>
    </div>
    ${pageLink('library.html', t('阅读全文', 'Read article') + icon('arrow-up-right'), { id: article.id })}
  </article>`
}

function guideCard() {
  return `<article class="article-preview"><div class="article-preview-content">
    <span class="article-topic">${t('同研 · 使用指南', 'Tongyan · Getting started')}</span>
    <h3><a href="${escape(linkTo('guide.html'))}">${t('新手试用指南', 'Pilot guide for new members')}</a></h3>
    <p>${t('了解如何填写个人资料、筛选新手岗位、申请加入并开始团队任务。', 'Learn how to complete your profile, find beginner roles, apply and start working with a team.')}</p>
  </div>${pageLink('guide.html', t('查看指南', 'Open guide') + icon('arrow-up-right'))}</article>`
}

async function recommendedProjects() {
  const groups = await Promise.all(Object.entries(coverImages).map(async ([direction, cover]) => {
    const { items } = await api.projects.list({ direction })
    return items.filter((project) => project.roles.length).sort((left, right) =>
      Number(cover.subject.test(right.title)) - Number(cover.subject.test(left.title)))
  }))
  projectGroups = groups.filter((group) => group.length)
  return currentProjects()
}

function currentProjects() {
  return projectGroups.map((group) => group[(homeDay + batch) % group.length])
}

function nextProjects() {
  batch = (batch + 1) % 100001
  const url = new URL(location.href)
  url.searchParams.set('batch', String(batch))
  history.replaceState(history.state, '', url)
  sections.projects.items = currentProjects()
  render('projects')
  document.getElementById('home-project-update').textContent = t('推荐项目已更换。', 'Showing a new set of recommended projects.')
}

const sections = {
  projects: {
    root: 'project-grid', load: recommendedProjects, card: projectCard,
    empty: () => `<p class="home-status work-note">${t('当前没有开放招募的项目。', 'No projects are recruiting right now.')}</p>`,
  },
  clubs: {
    root: 'live-home-clubs', load: async () => (await api.clubs.list()).items.slice(0, 1), card: clubCard,
  },
  articles: {
    root: 'live-home-articles', load: async () => (await api.articles.list()).items.slice(0, 1),
    card: articleCard, empty: guideCard,
  },
}

function render(key) {
  const section = sections[key]
  const root = document.getElementById(section.root)
  if (key === 'projects') {
    const count = document.getElementById('project-count')
    const next = document.getElementById('home-next-projects')
    const total = section.items?.length
    count.hidden = !total || section.error
    count.textContent = total ? t(`${total} 个项目`, `${total} ${total === 1 ? 'project' : 'projects'}`) : ''
    next.hidden = !total || section.error || !projectGroups.some((group) => group.length > 1)
    next.firstChild.textContent = t('换一批', 'Show more')
  }
  if (section.error) {
    root.innerHTML = `<div class="home-status"><p class="work-note" role="status">${t('暂时无法读取。', 'Could not load.')}</p>
      <button type="button" class="secondary-button" data-home-retry="${key}">${t('重试', 'Retry')}</button></div>`
  } else if (!section.items) {
    root.innerHTML = `<p class="home-status work-note" role="status">${t('正在读取…', 'Loading…')}</p>`
  } else if (section.items.length) {
    root.innerHTML = section.items.map(section.card).join('')
  } else {
    root.innerHTML = section.empty?.() ?? ''
  }
  document.dispatchEvent(new CustomEvent('tongyan:home-render', { detail: root }))
}

async function load(key) {
  const section = sections[key]
  section.error = false
  render(key)
  try {
    section.items = await section.load()
  } catch {
    section.error = true
  }
  render(key)
}

function notify(message) {
  const toast = document.getElementById('toast')
  toast.textContent = message
  toast.hidden = false
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { toast.hidden = true }, 3200)
}

function goToSignIn() {
  const homepage = new URL('./index.html', location.href).pathname
  location.assign(linkTo('workspace.html', { return: homepage + location.search }))
}

const accountPanel = document.getElementById('home-ai-account')
const accountEntry = document.querySelector('.header-status .workspace-link')
let accountQuota
let quotaVersion = 0
let accountLoading = true

function renderAccount() {
  const account = api.auth.account()
  accountEntry.hidden = Boolean(account)
  const label = accountLoading ? t('正在检查登录状态', 'Checking sign-in') : t('登录 / 注册', 'Sign in')
  accountEntry.querySelector('span').textContent = label
  accountEntry.setAttribute('aria-label', label)
  const homePath = new URL('./index.html', location.href).pathname
  accountEntry.href = linkTo('workspace.html', { return: homePath + location.search })
  accountPanel.hidden = !account
  if (!account) {
    accountPanel.replaceChildren()
    return
  }
  const wasOpen = accountPanel.querySelector('details')?.open
  const reset = accountQuota
    ? t('北京时间每天 00:00 重置', 'Resets daily at 00:00 China time') : ''
  const quota = accountQuota ? `<div class="home-ai-quota">
    <span>${t('今日 AI', 'AI today')} ${accountQuota.used}/${accountQuota.limit}</span>
    <progress aria-label="${t('今日 AI 额度使用量', 'AI allowance used today')}" max="${accountQuota.limit}"
      value="${accountQuota.used}"></progress>
  </div>` : ''
  accountPanel.innerHTML = `${quota}<details class="home-account-menu" ${wasOpen ? 'open' : ''}>
    <summary title="${escape(account.username)}">${escape(account.username)}</summary>
    <div class="home-account-actions">
      ${accountQuota ? `<p>${t(`剩余 ${accountQuota.remaining} 次`, `${accountQuota.remaining} remaining`)} · ${reset}</p>`
        : `<p>${t('正在读取今日额度，或暂时无法读取。', 'Daily allowance is loading or temporarily unavailable.')}</p>`}
      ${pageLink('workspace.html', t('打开工作台', 'Open workspace'), {}, 'text-button')}
      <button type="button" class="text-button" data-home-sign-out>${t('退出登录', 'Sign out')}</button>
    </div>
  </details>`
}

async function refreshQuota() {
  if (!api.auth.account()) return
  const version = ++quotaVersion
  try {
    const quota = await api.auth.aiQuota()
    if (version === quotaVersion) accountQuota = quota
  } catch {
    if (version === quotaVersion) accountQuota = undefined
  } finally {
    if (version === quotaVersion) renderAccount()
  }
}

const focusTerms = {
  ai: /人工智能|机器学习|计算机视觉|\b(?:ai|machine learning|computer vision)\b/i,
  web: /网页|网站|前端|后端|软件开发|\b(?:web|frontend|backend)\b/i,
  hardware: /硬件|嵌入式|单片机|传感器|\b(?:hardware|embedded|stm32|esp32)\b/i,
}

const recruitmentQuestions = [
  /(?:每周|一周)(?:至少|最低|需要|要|投入|工作|\s)*(?:多少|几)(?:个)?(?:小时|时间)/,
  /(?:还有|还剩|剩余)\s*(?:多少|几)(?:个|名)?(?:名额|空位)|(?:名额|空位)(?:还剩|还有|剩余)?(?:多少|几个)/,
  /(?:什么时候|何时|哪天)(?:停止招募|结束报名|截止)|截止(?:时间|日期)?(?:是)?(?:什么时候|何时|哪天)/,
  /\bhow many\s+(?:hours|slots|places|spots|openings|vacancies)\b/i,
  /\bwhen\s+(?:is\s+(?:the\s+|its\s+)?(?:(?:application|recruitment)\s+)?deadline|does\s+(?:recruitment|registration)\s+close)\b/i,
  /\bwhat(?:\s+is|'s)\s+(?:the\s+|its\s+)?(?:(?:application|recruitment)\s+)?deadline\b/i,
]

document.addEventListener('tongyan:find-projects', (event) => {
  event.preventDefault()
  if (askButton.disabled) return
  const question = event.detail.normalize('NFKC')
  if (recruitmentQuestions.some((pattern) => pattern.test(question))) {
    document.querySelector('[data-mode="knowledge"]').click()
    if (currentContext?.kind === 'article') clearExperienceContext()
    searchExperience(event.detail, null, true)
    return
  }
  const skills = mentionedSkills(question)
  const availability = weeklyAvailability(question)
  const hours = availability?.low
  if (hours !== undefined && (hours < 0.5 || hours > 40)) {
    notify(t('每周投入时间请输入 0.5 到 40 小时。', 'Enter between 0.5 and 40 hours per week.'))
    document.getElementById('ai-input').focus()
    return
  }
  const focuses = Object.keys(focusTerms).filter((focus) => focusTerms[focus].test(question))
  const input = new URLSearchParams({ skills: skills.join(','), directions: focuses.join(',') })
  if (hours !== undefined) input.set('hours', hours)
  if (availability?.high > hours) input.set('hours_max', availability.high)
  if (availability?.limited) input.set('limit_hours', '1')
  if (/(?:只看|只找|只推荐|只考虑|必须接收).{0,12}(?:新手|零基础)|\bbeginners?\s+only\b/i.test(question)
    && !/不接收新手|拒绝新手|\bno beginners\b/i.test(question)) input.set('beginners', '1')
  try { sessionStorage.setItem('tongyan-match-description', question.slice(0, 500)) } catch { /* filters still work */ }
  location.assign(linkTo('match.html', { from: 'home' }) + '#' + input)
})

const experienceOutput = document.getElementById('ai-response')
experienceOutput.classList.add('experience-panel')
const experienceInput = document.getElementById('ai-input')
const askButton = document.getElementById('ask-button')
const sourceParams = new URLSearchParams(location.search)
const libraryOnly = sourceParams.get('library_only') === '1'
const projectContext = readId(sourceParams.get('about'))
const articleContext = readId(sourceParams.get('about_article'))
const articleRevision = readId(sourceParams.get('about_revision'))
const contextRow = document.createElement('div')
contextRow.className = 'experience-context'
contextRow.hidden = true
experienceInput.before(contextRow)
let currentContext = null
let experience

function renderContext() {
  contextRow.hidden = !currentContext
  if (!currentContext) {
    contextRow.replaceChildren()
    return
  }
  const label = currentContext.kind === 'article' ? t('当前文章', 'Current article') : t('当前项目', 'Current project')
  contextRow.innerHTML = `<span>${label}
    ${currentContext.title ? ` · <strong>${escape(currentContext.title)}</strong>` : ''}
    ${currentContext.revision ? ` · v${currentContext.revision}` : ''}
    ${currentContext.role ? `<br>${t('当前岗位', 'Current role')} · ${escape(currentContext.role.name)}` : ''}
    ${currentContext.articleUpdated ? `<br><span role="status">${t('文章已更新，追问使用当前公开版本。',
      'The article was updated. Questions use the current public version.')}</span>` : ''}</span>
    <button class="text-button" type="button" data-clear-context ${askButton.disabled ? 'disabled' : ''}>
      ${t('结束追问', 'Clear context')}
    </button>`
}

function useArticleContext(article, previousRevision) {
  currentContext = { kind: 'article', id: article.id, title: article.title, revision: article.revision,
    articleUpdated: Boolean(previousRevision && article.revision !== previousRevision) }
}

async function openArticleContext() {
  const scope = { kind: 'article', id: articleContext, revision: articleRevision }
  currentContext = scope
  renderContext()
  experienceInput.focus()
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 8000)
  try {
    const article = await api.articles.details(scope.id, controller.signal)
    if (currentContext === scope) {
      useArticleContext(article, scope.revision)
      renderContext()
    }
  } catch (error) {
    if (error.status === 404 && currentContext === scope && !askButton.disabled) {
      currentContext = null
      experience = { question: '', articleId: scope.id, result: { kind: 'unavailable', article_context_unavailable: true } }
      renderContext()
      experienceOutput.hidden = false
      renderExperience()
    }
  } finally {
    clearTimeout(timeout)
  }
}

function recruitmentFacts(project, question, roleIds = []) {
  const scopedRoles = project.roles.filter((role) => roleIds.includes(role.id))
  const relevantRoles = scopedRoles.length ? scopedRoles : project.roles
  const roles = relevantRoles.slice(0, 4)
  const showPlaces = ['published', 'full'].includes(project.recruitment_status)
  const available = project.recruitment_status === 'published'
    ? relevantRoles.filter((role) => role.is_open && role.remaining_capacity > 0) : []
  const totalPlaces = available.reduce((count, role) => count + role.remaining_capacity, 0)
  const capacity = /名额|空位|\b(?:slots|places|spots|openings|vacancies)\b/i.test(question)
    ? `<p>${t(`当前可申请名额 ${totalPlaces} 个`, `${totalPlaces} available places`)}</p>` : ''
  const beginner = /新手|\bbeginners?\b/i.test(question)
    ? `<p>${available.some((role) => role.accepts_beginners)
      ? t('有可申请的新手岗位。', 'Beginners can apply for an open role.')
      : t('当前没有可申请的新手岗位。', 'No roles open to beginners right now.')}</p>` : ''
  const selectedRole = scopedRoles.length === 1 ? scopedRoles[0] : null
  const source = selectedRole ? t('查看该岗位详情', 'View this role')
    : t('查看项目详情和全部岗位', 'View project and all roles')
  return `<div class="experience-results"><h3>${escape(project.title)}</h3>
    <p>${projectStatus(project.recruitment_status)} · ${t('招募截止（北京时间）', 'Deadline (China time)')} ${beijingDate(project.deadline)}</p>
    ${capacity}${beginner}<p>${escape(project.goal)}</p>
    <ul class="experience-results">${roles.map((role) => {
      const availability = showPlaces && role.is_open
        ? t(`剩余 ${role.remaining_capacity} 个名额`, `${role.remaining_capacity} places left`)
        : t('当前不可申请', 'Applications closed')
      return `<li><h3>${escape(role.name)}</h3>
        <p>${availability} · ${t(`每周至少 ${role.min_hours} 小时`, `At least ${role.min_hours} hours a week`)} ·
          ${role.accepts_beginners ? t('接收新手', 'Beginners welcome') : t('要求相关基础', 'Relevant experience required')}</p>
        <p>${t('所需基础', 'Prerequisites')} · ${escape(role.prerequisites)}</p></li>`
    }).join('')}</ul>
    <p class="article-meta">${t('招募版本', 'Recruitment version')} v${project.recruitment_revision}
      ${project.terms_updated_at ? ` · ${t('更新于', 'Updated')} ${beijingDate(project.terms_updated_at)}` : ''}
      · ${t('查询于', 'Checked')} ${beijingDate(project.checked_at)}</p>
  </div>${pageLink('projects.html', source, { project: project.id, ...(selectedRole && { role: selectedRole.id }) })}`
}

function guideAnswer(question) {
  const matches = guideTopics.flatMap((topic) => {
    const steps = topic.steps.filter(([pattern]) => pattern.test(question))
    return steps.length ? [{ ...topic, steps }] : []
  }).slice(0, 2)
  if (!matches.length) return ''
  return `<ul class="experience-results">${matches.map(({ id, title, steps }) => `<li>
      <h3><a class="experience-title" href="${escape(linkTo('guide.html'))}#${id}">${t(...title)}</a></h3>
      ${steps.map(([, zh, en]) => `<p>${t(zh, en)}</p>`).join('')}
      <p class="article-meta">${t('来源 · 同研试用指南', 'Source · Tongyan pilot guide')}</p>
    </li>`).join('')}</ul>`
}

function experienceExcerpts(items, canFollowUp = true, verified = false) {
  return `<ul class="experience-results">${items.map((item) => `<li>
    <h3><a class="experience-title" href="${escape(experienceSource(item, verified))}">${escape(item.title)}</a></h3>
    <p>${escape(item.excerpt)}</p>
    <p class="article-meta">${escape(item.source)} · v${item.revision} · ${beijingDate(item.updated_at)}</p>
    ${canFollowUp && !(currentContext?.kind === 'article' && currentContext.id === item.id)
      ? `<button type="button" class="text-button" data-followup-article="${item.id}"
        aria-label="${t('就这篇文章追问', 'Ask about this article')} · ${escape(item.title)}">
        ${t('就这篇文章追问', 'Ask about this article')}</button>` : ''}
  </li>`).join('')}</ul>`
}

function experienceSource(item, verified = true) {
  return linkTo('library.html', { id: item.id, revision: item.revision })
    + (verified ? '#' + new URLSearchParams({ quote: item.excerpt }) : '')
}

function modelExtracts(state) {
  if (!state.result.model_available) return ''
  if (!api.auth.account()) return `<button type="button" class="text-button" data-sign-in-to-answer>
    ${t('登录后回答这个问题', 'Sign in to get an answer')}</button>`
  const itemList = (items, canFollowUp) => `<h3 data-model-heading tabindex="-1">${t('已核对的原文引文', 'Verified excerpts')}</h3>
      ${experienceExcerpts(items, canFollowUp, true)}`
  if (state.generalAnswer) {
    return `<h3 data-model-heading tabindex="-1">${t('AI 通用解答', 'General AI answer')}</h3>
      <p class="experience-general-answer">${escape(state.generalAnswer)}</p>
      <p class="experience-source-note">${t('此回答未引用经验库文章。', 'This answer has no library citation.')}</p>`
  }
  if (state.modelItems?.length) {
    const summaries = state.modelItems.filter((item) => item.summary)
    if (!summaries.length) return `<p>${t('暂时无法整理出直接回答，可查看核对过的引文。',
      'An answer could not be composed. The verified excerpts are available below.')}</p>${itemList(state.modelItems)}`
    return `<h3 data-model-heading tabindex="-1">${t('同研回答', 'Tongyan answer')}</h3>
      <ol class="experience-answer${summaries.length === 1 ? ' experience-answer-single' : ''}">${summaries.map((item, index) => `<li><div class="experience-answer-row">
        <p>${escape(item.summary)}</p>
        <a class="experience-citation" href="${escape(experienceSource(item))}">${t(`原文 ${index + 1}`, `Source ${index + 1}`)}</a>
      </div></li>`).join('')}</ol>
      <details class="experience-disclosure"><summary>${t('查看引文与版本', 'View excerpts and versions')}</summary>
        ${experienceExcerpts(state.modelItems, true, true)}</details>`
  }
  const official = /报名|截止|官方通知|registrat|deadline/i.test(state.question)
  const empty = state.articleId
    ? t('这篇文章中没有找到能回答此问题的原文。可结束追问后搜索全部经验。',
      'No passage in this article answers the question. Clear the article scope to search the library.')
    : t('经验库中没有找到能回答此问题的原文。可补充具体任务，或查看相关资料。',
      'No passage in the library answers the question. Add a specific task or browse related articles.')
  const status = state.modelError && state.stopped
    ? t('已停止生成，可以重新回答。', 'Stopped. You can ask for the answer again.')
    : state.modelError === 'AI_DAILY_LIMIT'
    ? t('今日 AI 额度已用完，北京时间零点重置。', 'Today’s AI allowance is used up. It resets at midnight China time.')
    : state.modelError === 'HTTP_429'
    ? t('AI 请求较多，请稍后重试。', 'AI is busy. Please try again shortly.')
    : state.modelError ? t('回答未完成，可以重试。', 'The answer was interrupted. You can try again.')
      : state.modelItems ? empty : ''
  const busy = state.modelStage === 'answering' ? t('正在组织通用解答…', 'Preparing general guidance…')
    : state.modelStage === 'extracting' ? t('正在核验引用…', 'Verifying excerpts…')
    : t('正在检索经验库…', 'Searching the library…')
  const action = t('重新回答', 'Try answering again')
  if (state.modelController) return `<div class="experience-progress">
      <p role="status"><span class="experience-spinner" aria-hidden="true"></span>${busy}</p>
      <button type="button" class="text-button" data-stop-experience>${t('停止生成', 'Stop')}</button></div>
    ${state.modelPending?.length ? itemList(state.modelPending, false) : ''}`
  return `${status ? `<p role="status">${status}</p>` : ''}
    ${state.modelItems && official ? `<p>${t('校内报名和截止时间以学校发布的正式通知为准。',
      'Check official university notices for registration and deadlines.')}</p>` : ''}
    ${state.modelError === 'AI_DAILY_LIMIT' ? '' : `<button type="button" class="text-button" data-extract-experience>${action}</button>`}`
}

function previousAnswer(state) {
  return state.generalAnswer || state.modelItems?.map((item) => item.summary).filter(Boolean).join('\n')
}

function followupForm() {
  const ideas = [t('第一步具体怎么做？', 'What exactly is the first step?'),
    t('有哪些常见的坑？', 'What are the common mistakes?'), t('能举个例子吗？', 'Can you give an example?')]
  return `<form class="experience-followup" data-followup-form>
    <label for="experience-followup-input">${t('继续追问', 'Ask a follow-up')}</label>
    <div class="experience-followup-ideas">${ideas.map((idea) => `<button type="button" class="chip chip-action"
      data-followup-idea="${escape(idea)}">${escape(idea)}</button>`).join('')}</div>
    <div class="experience-followup-controls">
      <textarea id="experience-followup-input" rows="2" maxlength="500" required aria-describedby="experience-followup-hint"
        placeholder="${t('接着这条回答，你还想了解什么？', 'What would you like to explore in this answer?')}"></textarea>
      <button type="submit" class="primary-button">${t('发送追问', 'Send follow-up')}${icon('arrow-up-right')}</button>
    </div>
    <small class="experience-followup-hint" id="experience-followup-hint">${t('Enter 发送，Shift + Enter 换行。每次回答最多计 1 次今日 AI 额度。',
      'Press Enter to send and Shift + Enter for a new line. Each answer counts at most once toward today’s AI allowance.')}</small></form>`
}

function renderExperience() {
  if (!experience) return
  const { result, failed, question } = experience
  const guide = !libraryOnly && !experience.articleId && (failed || result?.kind === 'articles') ? guideAnswer(question) : ''
  const title = result?.kind === 'recruitment' ? t('项目招募信息', 'Recruitment details')
    : question && (!result || result.kind === 'articles') ? question
      : result?.kind === 'articles' ? t('经验库入门建议', 'Starter advice from the library') : t('查询结果', 'Search results')
  const libraryLink = pageLink('library.html', t('浏览经验库', 'Browse the library') + icon('arrow-right'), {}, 'text-button experience-library-link')
  let content = `<p>${t('正在查询…', 'Searching…')}</p>`
  if (failed) {
    content = `<p>${t('暂时无法查询。', 'Search is temporarily unavailable.')}</p>
      <button class="text-button" type="button" data-retry-experience>${t('重试查询', 'Retry search')}</button>${libraryLink}`
  } else if (result?.kind === 'recruitment') {
    content = recruitmentFacts(result.project, question, result.role_ids)
  } else if (result?.kind === 'projects') {
    content = `<p>${t('找到多个项目，请选择要查询的项目。', 'Several projects matched. Choose the one you mean.')}</p>
      <ul class="experience-results">${result.items.map((item) => `<li>${pageLink('index.html', escape(item.title),
        { mode: 'knowledge', about: item.id }, 'experience-title')}</li>`).join('')}</ul>`
  } else if (result?.kind === 'unavailable' && result.article_context_unavailable) {
    content = `<p>${t('这篇文章已无法公开查看，可从经验库选择其他资料。', 'This article is no longer public. Choose another article from the library.')}</p>${libraryLink}`
  } else if (result?.kind === 'unavailable') {
    const message = result.context_unavailable
      ? t('刚才的项目已无法公开查看。可从项目库选择其他项目。', 'The previous project is no longer public. Choose another project from the catalog.')
      : t('没有找到可公开查看的招募信息。请补充项目全名，或先在项目库中查找。',
        'No public recruitment record matched. Enter the full project name or browse the catalog.')
    content = `<p>${message}</p>
      ${pageLink('projects.html', t('浏览项目库', 'Browse projects'), { status: 'all' })}`
  } else if (result?.items.length) {
    const keywords = experienceExcerpts(result.items, !experience.modelController)
    const label = t('关键词检索片段', 'Keyword search excerpts')
    const candidates = experience.modelItems !== undefined || experience.modelController
      ? `<details class="experience-disclosure"><summary>${label}</summary>${keywords}</details>` : `<p>${label}</p>${keywords}`
    content = `${modelExtracts(experience)}${candidates}`
  } else if (result) {
    content = `${modelExtracts(experience)}
      ${experience.modelItems !== undefined || experience.modelError || experience.modelController ? '' : `<p>${t('没有找到相关片段。试试补充项目方向或任务关键词。',
      'No relevant articles found. Try a project topic or a specific task.')}</p>`}`
  }
  if (guide) content += `<details class="experience-disclosure"${!result?.model_available ? ' open' : ''}>
    <summary>${t('相关试用指南', 'Related pilot guide')}</summary>${guide}</details>`
  if (result?.kind === 'articles') content += libraryLink
  const prior = experience.previousTurn
  const priorDisclosure = prior ? `<details class="experience-disclosure experience-previous"><summary>${t('查看上一轮问答', 'Previous exchange')}</summary>
    <strong>${escape(prior.question || t('经验库入门建议', 'Starter advice'))}</strong><p>${escape(prior.answer)}</p></details>` : ''
  const followupMarkup = previousAnswer(experience) && !experience.modelController ? followupForm() : ''
  experienceOutput.setAttribute('aria-label', title)
  const keepHeadingFocus = document.activeElement === experienceOutput.querySelector('.response-title h2')
  const keepStopFocus = document.activeElement?.matches('[data-stop-experience]')
  experienceOutput.innerHTML = `<header class="response-title"><h2 tabindex="-1">${escape(title)}</h2>
    <button class="text-button" type="button" data-action="dismiss-response" aria-label="${t('收起结果', 'Hide results')}">${icon('close')}</button>
    </header>${content}${priorDisclosure}${followupMarkup}`
  const followup = experienceOutput.querySelector('#experience-followup-input')
  if (followup) followup.value = experience.followupDraft || ''
  if (keepHeadingFocus) experienceOutput.querySelector('h2').focus({ preventScroll: true })
  if (keepStopFocus) {
    const next = experienceOutput.querySelector('[data-stop-experience], [data-extract-experience], [data-model-heading]')
      || experienceOutput.querySelector('h2')
    next.focus({ preventScroll: true })
  }
  document.dispatchEvent(new CustomEvent('tongyan:home-render', { detail: experienceOutput }))
}

async function extractExperience(focusButton = false) {
  const state = experience
  if (state.modelController) return
  const controller = new AbortController()
  state.modelController = controller
  state.modelItems = undefined
  state.generalAnswer = undefined
  state.modelError = undefined
  state.modelStage = undefined
  state.stopped = false
  state.modelPending = []
  renderExperience()
  if (focusButton) experienceOutput.querySelector('h2')?.focus({ preventScroll: true })
  const timeout = setTimeout(() => controller.abort(), 32000)
  try {
    const { items, general_answer } = await api.knowledge.streamAnswer(state.question, (update) => {
      if (experience !== state || experienceOutput.hidden) return
      if (update.kind === 'progress') state.modelStage = update.stage
      else state.modelPending.push(update.item)
      renderExperience()
    }, controller.signal, state.articleId, libraryOnly || Boolean(state.previousTurn), i18n.language, state.previousTurn)
    controller.signal.throwIfAborted()
    state.modelItems = items
    state.generalAnswer = general_answer
  } catch (error) {
    if (focusButton && isUnauthorized(error) && experience === state && !experienceOutput.hidden) goToSignIn()
    else state.modelError = error?.code || 'ANSWER_INCOMPLETE'
  } finally {
    clearTimeout(timeout)
    refreshQuota()
    state.modelController = null
    state.modelPending = []
    if (experience === state && !experienceOutput.hidden) {
      const keepFocus = focusButton && document.activeElement === experienceOutput.querySelector('h2')
      renderExperience()
      if (keepFocus) {
        experienceOutput.querySelector('[data-model-heading], [data-extract-experience]')?.focus({ preventScroll: true })
      }
    }
  }
}

async function searchExperience(question, projectId = null, recruitmentOnly = false, previousTurn = undefined) {
  if (askButton.disabled) return
  experience?.modelController?.abort()
  if (!question && currentContext?.kind === 'project') currentContext = null
  const articleId = currentContext?.kind === 'article' ? currentContext.id : undefined
  const previousRevision = articleId ? currentContext.revision : undefined
  experience = { question, articleId, projectId, recruitmentOnly, previousTurn }
  askButton.disabled = true
  askButton.setAttribute('aria-busy', 'true')
  renderContext()
  experienceOutput.hidden = false
  renderExperience()
  experienceOutput.scrollIntoView({ block: 'nearest' })
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 8000)
  try {
    const previousProject = currentContext?.kind === 'project' ? currentContext.id : undefined
    const result = await api.knowledge.search(question, projectId, controller.signal, previousProject, articleId,
      currentContext?.role?.id, Boolean(previousTurn) || (libraryOnly && !recruitmentOnly), !projectId && !recruitmentOnly)
    experience.result = recruitmentOnly && result.kind === 'articles' ? { kind: 'unavailable' } : result
    if (result.kind === 'recruitment') {
      const role = result.role_ids?.length === 1
        ? result.project.roles.find((item) => item.id === result.role_ids[0]) : undefined
      currentContext = { kind: 'project', id: result.project.id, title: result.project.title, role }
    } else if (result.article_context) {
      useArticleContext(result.article_context, previousRevision)
    } else if (result.context_unavailable || result.article_context_unavailable || result.kind === 'projects') {
      currentContext = null
    }
  } catch {
    experience.failed = true
  } finally {
    clearTimeout(timeout)
    askButton.disabled = false
    askButton.removeAttribute('aria-busy')
    renderContext()
    renderExperience()
  }
  const state = experience
  if (!projectId && !recruitmentOnly && state.result?.kind === 'articles' && state.result.model_available) {
    if ((api.auth.account() || await accountReady) && experience === state && !experienceOutput.hidden
        && state.modelItems === undefined && !state.modelError) extractExperience()
  }
}

document.addEventListener('tongyan:search-experience', (event) => {
  event.preventDefault()
  searchExperience(event.detail)
})

experienceOutput.addEventListener('input', (event) => {
  if (event.target.id === 'experience-followup-input') experience.followupDraft = event.target.value
})
experienceOutput.addEventListener('submit', (event) => {
  if (!event.target.matches('[data-followup-form]')) return
  event.preventDefault()
  const field = event.target.querySelector('textarea')
  const question = field.value.trim()
  const answer = previousAnswer(experience)
  if (!question || !answer || askButton.disabled || experience.modelController) { field.focus(); return }
  experienceInput.value = question
  searchExperience(question, null, false, { question: experience.question, answer })
  experienceOutput.querySelector('h2')?.focus({ preventScroll: true })
})

experienceOutput.addEventListener('keydown', (event) => {
  if (event.target.id !== 'experience-followup-input' || event.key !== 'Enter') return
  // Enter confirms IME candidates (keyCode 229); only a plain Enter sends the follow-up.
  if (event.shiftKey || event.ctrlKey || event.altKey || event.metaKey || event.isComposing || event.keyCode === 229) return
  event.preventDefault()
  event.target.form.requestSubmit()
})

experienceOutput.addEventListener('click', (event) => {
  if (event.target.closest('[data-stop-experience]')) {
    if (experience?.modelController) {
      experience.stopped = true
      experience.modelController.abort()
    }
    return
  }
  const idea = event.target.closest('[data-followup-idea]')
  if (idea) {
    const field = experienceOutput.querySelector('#experience-followup-input')
    field.value = idea.dataset.followupIdea
    experience.followupDraft = field.value
    field.focus()
    return
  }
  if (event.target.closest('[data-sign-in-to-answer]')) {
    const target = new URL(linkTo('index.html', { mode: 'knowledge' }), location.href)
    if (libraryOnly) target.searchParams.set('library_only', '1')
    if (experience.articleId) target.searchParams.set('about_article', experience.articleId)
    if (!experience.question) target.searchParams.set('ask', 'starter')
    else if (queueExperienceQuestion(experience.question)) target.searchParams.set('ask', '1')
    location.assign(linkTo('workspace.html', { return: target.pathname + target.search }))
    return
  }
  if (event.target.closest('[data-retry-experience]') && experience?.failed) {
    experienceInput.value = experience.question
    experienceInput.focus()
    searchExperience(experience.question, experience.projectId, experience.recruitmentOnly, experience.previousTurn)
    return
  }
  if (event.target.closest('[data-extract-experience]')) extractExperience(true)
  if (event.target.closest('[data-action="dismiss-response"]')) experience?.modelController?.abort()
  const followUp = event.target.closest('[data-followup-article]')
  if (!followUp || askButton.disabled || experience?.modelController || experience?.result?.kind !== 'articles') return
  const items = [...experience.result.items, ...(experience.modelItems ?? [])]
  const article = items.find((item) => item.id === readId(followUp.dataset.followupArticle))
  if (!article) return
  useArticleContext(article)
  renderContext()
  renderExperience()
  experienceInput.focus()
  experienceInput.select()
})

function clearExperienceContext() {
  experience?.modelController?.abort()
  currentContext = null
  const url = new URL(location.href)
  url.searchParams.delete('about')
  url.searchParams.delete('about_article')
  url.searchParams.delete('about_revision')
  history.replaceState(history.state, '', url)
  renderContext()
  experienceOutput.hidden = true
}

contextRow.addEventListener('click', (event) => {
  if (event.target.closest('[data-clear-context]')) {
    clearExperienceContext()
    experienceInput.focus()
  }
})

const accountReady = (async () => {
  const account = await api.auth.restoreSession()
  accountLoading = false
  renderAccount()
  if (!account) return false
  refreshQuota()
  if (experience?.result?.model_available && !experienceOutput.hidden) renderExperience()
  const { items } = await api.favorites.list()
  favorites = new Set(items.map((item) => item.project_id))
  syncFavoriteButtons()
  return true
})().catch((error) => {
  accountLoading = false
  renderAccount()
  return isUnauthorized(error) ? false : null
})

accountPanel.addEventListener('click', async (event) => {
  const button = event.target.closest('[data-home-sign-out]')
  if (!button) return
  button.disabled = true
  try {
    await api.auth.logout()
    location.reload()
  } catch {
    button.disabled = false
    notify(t('暂时无法退出登录，请重试。', 'Could not sign out. Try again.'))
  }
})
document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshQuota() })
renderAccount()

async function toggleFavorite(id) {
  if (pendingFavorites.has(id)) return
  pendingFavorites.add(id)
  syncFavoriteButtons()
  try {
    const signedIn = await accountReady
    if (signedIn === null) throw new Error('Could not read favorites')
    if (!signedIn) { goToSignIn(); return }
    if (favorites.has(id)) {
      await api.favorites.remove(id)
      favorites.delete(id)
      notify(t('已取消收藏。', 'Removed from saved projects.'))
    } else {
      await api.favorites.add(id)
      favorites.add(id)
      notify(t('已收藏，可在工作台查看。', 'Saved. You can find it in your workspace.'))
    }
  } catch (error) {
    if (isUnauthorized(error)) goToSignIn()
    else notify(t('暂时无法更新收藏，请刷新后重试。', 'Could not update saved projects. Reload and try again.'))
  } finally {
    pendingFavorites.delete(id)
    syncFavoriteButtons()
  }
}

const keys = Object.keys(sections)
document.getElementById('home-next-projects').addEventListener('click', nextProjects)
document.addEventListener('tongyan:languagechange', () => { keys.forEach(render); renderContext(); renderExperience(); renderAccount() })
document.addEventListener('click', (event) => {
  const button = event.target.closest('[data-home-retry]')
  if (button) load(button.dataset.homeRetry)
  const favorite = event.target.closest('[data-home-favorite]')
  if (favorite) toggleFavorite(Number(favorite.dataset.homeFavorite))
})
window.addEventListener('pageshow', (event) => { if (event.persisted) location.reload() })
keys.forEach(load)
if (articleContext) openArticleContext()
const starterQuestion = sourceParams.get('ask') === 'starter'
const pendingQuestion = starterQuestion ? '' : sourceParams.get('ask') === '1' && takeExperienceQuestion()
if (starterQuestion || pendingQuestion) {
  const target = new URL(location.href)
  target.searchParams.delete('ask')
  history.replaceState(history.state, '', target)
  experienceInput.value = pendingQuestion
  searchExperience(pendingQuestion)
} else if (projectContext && !articleContext) {
  const question = t('这个项目的岗位、名额和截止时间是什么？', 'What are the roles, remaining places and deadline for this project?')
  experienceInput.value = question
  searchExperience(question, projectContext)
}
