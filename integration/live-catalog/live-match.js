import { guestSearchHint, api, beijingDate, directions, drawPage, escape, isUnauthorized, originalLanguageNote, originalText, pageLink,
  requestError, setupPage, showMessage, signInLink, t } from './live-ui.js'
import { bindSkillFields, skillField, skillTags } from './skill-tags.js'
import { mentionedSkills } from './skill-fit.js'

const root = document.querySelector('#work-root')
const fromHome = new URLSearchParams(location.search).get('from') === 'home'
const promptInput = new URLSearchParams(location.hash.slice(1))
const promptHours = Number(promptInput.get('hours'))
const promptMaxHours = Number(promptInput.get('hours_max'))
let state = 'loading'
let busy = false
let notice
let profile
let result
let submittedCriteria
let semanticResult
let semanticController
let showSemantic = false
let semanticUnavailable = false
let criteria = fromHome ? {
  skills: skillTags((promptInput.get('skills') ?? '').slice(0, 1000)).slice(0, 50).join(', '),
  directions: (promptInput.get('directions') ?? '').split(',').filter((item) => Object.hasOwn(directions, item)),
  hours: promptHours >= 0.5 && promptHours <= 40 ? String(promptHours) : '',
  limitHours: promptInput.get('limit_hours') === '1',
  beginners: promptInput.get('beginners') === '1',
} : { skills: '', directions: [], hours: '', beginners: false }
criteria.description = ''

function takeDescription() {
  try {
    const description = sessionStorage.getItem('tongyan-match-description')
    sessionStorage.removeItem('tongyan-match-description')
    return description
  } catch {
    return null
  }
}

const join = (items) => items.map(originalText).join(' / ')
const percent = (value) => Math.round(value * 100) + '%'
function choices() {
  const list = Object.entries(directions)
  if (profile?.interest && !Object.hasOwn(directions, profile.interest)) list.push([profile.interest, [profile.interest, profile.interest]])
  return list
}

function criteriaForm() {
  const form = `
    <form method="post" class="work-form" data-match-form>
      <fieldset ${busy ? 'disabled' : ''}>
        <div class="form-grid">
          ${skillField('skills', t('已有技能', 'Current skills'), criteria.skills, { limit: 50 })}
          <label class="field">${t('每周可投入时间（选填，小时）', 'Available hours per week (optional)')}
            <input type="number" name="hours" min="0.5" max="40" step="any" value="${escape(criteria.hours)}">
          </label>
          ${api.auth.account() || fromHome ? `<label class="field wide">${t('想做的工作（可选）', 'Work interests (optional)')}
            <textarea name="description" rows="2" maxlength="500">${escape(criteria.description)}</textarea>
            <small>${t('用自己的话描述任务，登录后可用于 AI 语义排序。', 'Describe the work in your own words. Sign in to use it for AI ranking.')}</small>
          </label>` : ''}
        </div>
        <label class="check-option"><input type="checkbox" name="limit_hours" ${criteria.limitHours ? 'checked' : ''}>
          ${t('只看时间符合的岗位', 'Only show roles within my availability')}</label>
        <fieldset><legend>${t('偏好的项目方向', 'Preferred project areas')}</legend>
          <div class="check-options">${choices().map(([key, names]) => `<label class="check-option">
            <input type="checkbox" name="directions" value="${escape(key)}" ${criteria.directions.includes(key) ? 'checked' : ''}>
            ${escape(t(...names))}</label>`).join('')}</div>
        </fieldset>
        <label class="check-option"><input type="checkbox" name="beginners" ${criteria.beginners ? 'checked' : ''}>
          ${t('只看接收新手的岗位', 'Beginners welcome only')}</label>
        <div class="form-actions"><button type="submit" class="primary-button">${t('查看匹配项目', 'Find matches')}</button>
          ${fromHome ? pageLink('projects.html', t('浏览项目库', 'Browse projects'), {
            ...(criteria.directions.length === 1 ? { direction: criteria.directions[0] } : {}),
            ...(criteria.hours ? { max_hours: criteria.hours } : {}),
            ...(criteria.beginners ? { beginners: '1' } : {}),
          }) : ''}</div>
      </fieldset>
    </form>`
  return fromHome && result
    ? `<details class="work-panel work-single"><summary>${t('修改筛选条件', 'Edit filters')}</summary>${form}</details>`
    : `<section class="work-panel work-single">${form}</section>`
}

function matchCard(item, hours) {
  const hasSkills = item.matched_skills.length + item.missing_skills.length > 0
  const places = item.remaining_capacity
  const points = item.ranking_score !== undefined
  const score = points ? t(`推荐 ${Math.round(item.ranking_score * 100)} 分`,
    `Recommendation score: ${Math.round(item.ranking_score * 100)}`) : item.semantic_score === undefined
    ? `${t('规则分数', 'Rule score')} ${percent(item.score)}`
    : `${t('综合分数', 'Combined score')} ${percent(item.semantic_score)}`
  const gap = hours != null && item.min_hours > hours ? +(item.min_hours - hours).toFixed(2) : 0
  const matched = item.matched_skills.length
  return `<article class="work-panel match-card">
    <header class="match-card-head">
      <div><h3>${originalText(item.title)}</h3><p class="work-note"><strong>${originalText(item.role_name)}</strong></p></div>
      ${points ? `<span class="match-score" role="img" aria-label="${score}">${Math.round(item.ranking_score * 100)}<small>${t('分', 'pts')}</small></span>` : ''}
    </header>
    ${originalLanguageNote(item.title, item.role_name, item.prerequisites, item.responsibilities, item.matched_skills, item.missing_skills,
      item.preparation_articles.map((article) => [article.title, article.stage, article.source]))}
    <div class="chip-row">
      <span class="chip ${item.accepts_beginners ? 'chip-ok' : ''}">${item.accepts_beginners ? t('接收新手', 'Beginners welcome') : t('需要相关基础', 'Prior knowledge required')}</span>
      <span class="chip">${t('岗位最低', 'Minimum')} ${item.min_hours} ${t('小时 / 周', 'h / week')}</span>
      <span class="chip">${t(`剩余 ${places} 个名额`, `${places} ${places === 1 ? 'place' : 'places'} left`)}</span>
      ${matched ? `<span class="chip chip-ok">${t(`匹配 ${matched} 项技能`, `${matched} ${matched === 1 ? 'skill' : 'skills'} matched`)}</span>` : ''}
      ${item.matched_preference ? `<span class="chip chip-skill">${item.preference_rank === 2 ? t('首选', 'First choice')
        : t('备选', 'Alternative')} · ${originalText(item.matched_preference)}</span>` : ''}
      ${gap ? `<span class="chip chip-warn">${t(`每周还差 ${gap} 小时`, `${gap} h/week short`)}</span>` : ''}
    </div>
    ${gap ? `<p class="work-note">${t('申请前请确认能否安排这部分时间。', 'Check that you can make time for this before applying.')}</p>` : ''}
    <p class="work-muted">${hours == null ? '' : `${t('你的时间', 'Your availability')} ${hours} ${t('小时 / 周', 'hours / week')} · `}${t('招募截止（北京时间）', 'Application deadline (China time)')} · ${beijingDate(item.deadline)}</p>
    <p><strong>${t('所需基础', 'Prerequisites')}</strong> · ${originalText(item.prerequisites)}</p>
    <p><strong>${t('岗位职责', 'Responsibilities')}</strong> · ${originalText(item.responsibilities)}</p>
    ${item.training_skills?.length ? `<p><strong>${t('入组后培训', 'Training provided')}</strong> · ${join(item.training_skills)}</p>` : ''}
    <details>
      <summary>${t('查看排序依据', 'View ranking details')}</summary>
      <p><span class="work-status">${score}</span></p>
      ${hasSkills ? `<p><strong>${t('已匹配技能', 'Matched skills')}</strong> · ${join(item.matched_skills) || t('无', 'None')} (${percent(item.coverage)})</p>
        <p><strong>${t('可补充的技能', 'Skills to develop')}</strong> · ${join(item.missing_skills) || t('无', 'None')}</p>`
        : `<p>${t('该岗位未列出需提前掌握的技能。', 'No prior skill tags listed.')}</p>`}
      <p><strong>${t('方向匹配度', 'Focus overlap')}</strong> · ${percent(item.direction_overlap)}</p>
      ${points ? `<p>${t('技能', 'Skills')} ${signedPoints(item.skill_points)} · ${t('方向', 'Focus')} ${signedPoints(item.direction_points)}
        ${item.time_points === undefined ? '' : ` · ${t('时间', 'Availability')} ${signedPoints(item.time_points)}`}
        ${item.semantic_similarity === undefined ? '' : ` · ${t('语义关联', 'Related work')} ${signedPoints(item.semantic_similarity * 25)}`}</p>`
        : item.semantic_similarity === undefined ? '' : `<p><strong>${t('岗位文本相似度', 'Role text similarity')}</strong>
          · ${percent(item.semantic_similarity)} · ${t('规则分数', 'Rule score')} ${percent(item.score)}</p>`}
    </details>
    ${item.preparation_articles.length ? `<h4>${t('入门资料', 'Preparation articles')}</h4>
      <ul class="plain-list">${item.preparation_articles.map((article) => `<li>
        ${pageLink('library.html', originalText(article.title), { id: article.id }, 'text-button')}
        <span class="work-note">${originalText(article.stage)} · v${article.revision} · ${originalText(article.source)}</span></li>`).join('')}</ul>` : ''}
    <div class="work-shortcuts">${pageLink('projects.html', t('核对岗位详情', 'Check role details'), {
      project: item.project_id, role: item.role_id, ...(hours == null ? {} : { available_hours: hours }),
    }, 'primary-button')}</div>
  </article>`
}

function signedPoints(value) {
  const amount = Math.round(value * 10) / 10
  return (amount > 0 ? '+' : '') + amount
}

function semanticControls() {
  if (!api.auth.account()) {
    if (!submittedCriteria?.description) return signInLink()
    const { skills, directions: areas, weekly_hours: hours, limit_hours: limit, beginners } = submittedCriteria
    const input = new URLSearchParams({ skills: skills.join(','), directions: areas.join(',') })
    if (hours != null) input.set('hours', hours)
    if (hours === promptHours && promptMaxHours > hours) input.set('hours_max', promptMaxHours)
    if (limit) input.set('limit_hours', '1')
    if (beginners) input.set('beginners', '1')
    return pageLink('workspace.html', t('登录后按描述匹配', 'Sign in to match by description'),
      { return: location.pathname + location.search + '#' + input }, 'text-button match-sign-in')
  }
  if (!result.model_available && !semanticResult && !submittedCriteria?.description) return ''
  if (semanticResult) {
    const label = showSemantic ? t('查看规则排序', 'View rule-based ranking') : t('查看 AI 语义排序', 'View AI ranking')
    return `<button type="button" class="text-button" data-semantic-toggle>${label}</button>`
  }
  const label = semanticController ? t('正在比较岗位…', 'Comparing roles…') : t('用 AI 比较岗位', 'Compare roles with AI')
  return `<button type="button" class="text-button" data-semantic-match aria-disabled="${Boolean(semanticController)}">${label}</button>
    ${semanticUnavailable ? `<p class="work-note" role="status">${t('语义排序暂不可用，当前显示规则结果。',
      'AI ranking is currently unavailable. Showing rule-based results.')}</p>` : ''}`
}

function resultBody() {
  if (!result) return submittedCriteria && !api.auth.account() ? semanticControls() : ''
  const hours = result.weekly_hours
  const range = promptHours >= 0.5 && promptMaxHours > promptHours && promptMaxHours <= 40
  const showUpper = fromHome && range && hours === promptHours
  const activeFilters = fromHome ? `
    ${api.auth.account() ? '' : `<p class="work-note">${guestSearchHint()}</p>`}
    <p class="work-note">${[
      hours == null ? t('时间不限', 'Any weekly availability')
        : submittedCriteria.limit_hours ? t(`每周最多 ${hours} 小时`, `Up to ${hours} hours per week`)
        : t(`每周可投入 ${hours} 小时`, `Available ${hours} hours per week`),
      ...submittedCriteria.directions.map((key) => escape(t(...directions[key]))),
      ...(submittedCriteria.beginners ? [t('接收新手', 'Beginners welcome')] : []),
    ].join(' · ')}</p>
    ${showUpper ? `<p class="work-note">${t(`你填写了每周 ${promptHours} 至 ${promptMaxHours} 小时，当前按每周 ${promptHours} 小时匹配。`,
      `You entered ${promptHours}–${promptMaxHours} hours. Results use ${promptHours} hours per week.`)}</p>
      <button type="button" class="text-button" data-use-upper-hours>${t(`按每周 ${promptMaxHours} 小时重新匹配`,
        `Match using ${promptMaxHours} hours per week`)}</button>` : ''}` : ''
  if (!result.items.length) return `<section class="work-panel work-empty">
    <h2>${t('当前条件下没有可推荐的岗位', 'No matching roles under these criteria')}</h2>
    ${activeFilters}
    ${api.auth.account() ? '' : semanticControls()}
    <p>${t('可调整投入时间或新手筛选，再查看匹配。', 'Adjust availability or the beginner filter and try again.')}</p>
  </section>`
  const ranked = showSemantic ? semanticResult : result
  const title = showSemantic ? t('AI 语义排序', 'AI ranking') : t('匹配结果', 'Matching results')
  const method = ranked.method.startsWith('recommendation-points-') ? (hours == null
    ? (showSemantic ? t('按技能、方向和语义关联排序。', 'Ranked by skills, focus and related work.')
      : t('按技能和方向排序。', 'Ranked by skills and focus.')) : showSemantic
    ? t('技能最高 30 分，方向最高 20 分，时间符合加 25 分，语义关联最高 25 分。时间超出时扣分。',
      'Skills add up to 30 points, focus up to 20, availability up to 25 and related work up to 25. Extra hours reduce the score.')
    : t('技能最高 30 分，方向最高 20 分，时间符合加 25 分。时间超出时扣分，规则项按 75 分折算。',
      'Skills add up to 30 points, focus up to 20 and availability up to 25. Extra hours reduce the score. Rule scores are scaled from 75 points.'))
    : showSemantic
    ? t('综合分由规则分数（65%）和文字相似度（35%）组成。文字比较使用技能、方向和你想做的工作。',
      'The combined score uses 65% rules and 35% text similarity based on skills, areas of interest and the work you want to do.')
    : t('排序依据为技能覆盖占 70%，方向重合占 30%。', 'Ranking uses 70% skill coverage and 30% focus overlap.')
  return `<section aria-labelledby="match-result-title">
    <h2 id="match-result-title">${title}</h2>
    ${activeFilters}
    ${ranked.items.some((item) => item.matched_preference) ? `<p class="work-note">${t(
      '首选岗位排在备选岗位之前，同组内按分数排序。',
      'First-choice roles appear before alternatives. Scores order roles within each group.',
    )}</p>` : ''}
    ${ranked.low_confidence ? `<p class="work-note" role="status">${t('当前岗位整体匹配度偏低，下面是分数最高的岗位。可查看每项的差距，或调整偏好。',
      'Overall fit is low. These are the highest-scoring roles. Check the gaps or adjust your preferences.')}</p>` : ''}
    <details><summary>${t('排序方式', 'Ranking method')}</summary><p class="work-note">${method}</p></details>
    ${semanticControls()}
    ${ranked.items.map((item) => matchCard(item, ranked.weekly_hours)).join('')}
  </section>`
}

function refreshResults(focusOn) {
  const results = root.querySelector('#match-results')
  results.innerHTML = resultBody()
  const focus = focusOn ? results.querySelector(focusOn) : null
  if (focus) {
    if (!focus.matches('button')) focus.tabIndex = -1
    focus.focus({ preventScroll: true })
  }
}

function clearResults() {
  semanticController?.abort()
  semanticController = undefined
  semanticUnavailable = false
  semanticResult = undefined
  showSemantic = false
  submittedCriteria = undefined
  result = undefined
}

function draw() {
  let body
  if (state === 'loading') body = `<p class="work-note" role="status">${t('正在读取…', 'Loading…')}</p>`
  else if (state === 'anonymous') body = signInLink()
  else if (state === 'failed') body = pageLink('match.html', t('重新加载', 'Reload page'))
  else body = criteriaForm() + `<div id="match-results">${resultBody()}</div>`
  drawPage(root, t('按条件匹配项目', 'Match projects by criteria'), body, notice)
}

function store() {
  const form = root.querySelector('[data-match-form]')
  if (!form || busy) return
  const values = new FormData(form)
  criteria = {
    skills: values.get('skills'), directions: values.getAll('directions'), hours: values.get('hours'),
    limitHours: values.has('limit_hours'),
    beginners: values.has('beginners'), description: values.get('description') ?? '',
  }
}

async function load() {
  if (fromHome) {
    criteria.description = new URLSearchParams(location.search).has('alternative') ? '' : takeDescription() ?? ''
    // The homepage only loads featured projects. Resolve the full open-role
    // vocabulary once, before the first match, without replacing later edits.
    if (criteria.description) {
      const controller = new AbortController()
      const timer = setTimeout(() => controller.abort(), 1800)
      try {
        const tags = await api.matching.skills(controller.signal)
        criteria.skills = mentionedSkills(criteria.description, tags).slice(0, 50).join(', ')
      } catch { /* Keep the locally extracted tags if the catalog is unavailable. */ }
      finally { clearTimeout(timer) }
    }
  }
  try {
    const account = await api.auth.restoreSession()
    if (fromHome) {
      state = 'ready'
    } else if (!account) state = 'anonymous'
    else {
      profile = await api.profile.get()
      criteria = {
        skills: profile?.skills.join(', ') ?? '', directions: profile?.interest ? [profile.interest] : [],
        hours: profile?.weekly_hours ?? '', beginners: false, description: '',
      }
      state = 'ready'
    }
  } catch (error) {
    state = fromHome ? 'ready' : isUnauthorized(error) ? 'anonymous' : 'failed'
    if (state === 'failed') notice = { text: t('暂时无法读取资料，请重试。', 'Could not load your profile. Try again.'), error: true }
  } finally {
    draw()
  }
  if (fromHome || (profile && new URLSearchParams(location.search).get('from') === 'profile')) match()
}

async function match() {
  if (busy || state !== 'ready') return
  store()
  const skills = skillTags(criteria.skills, profile?.skills)
  const description = criteria.description.trim()
  if (skills.length > 50 || skills.some((skill) => skill.length > 100)) {
    const message = t('最多填写 50 项技能，每项不超过 100 字。', 'Enter up to 50 skills, with up to 100 characters each.')
    notice = { text: message, error: true }
    showMessage(root.querySelector('[data-feedback]'), message, true)
    root.querySelector('[data-feedback]').focus()
    return
  }
  busy = true
  notice = { text: t('正在匹配岗位…', 'Finding matching roles…') }
  clearResults()
  const query = {
    skills, directions: criteria.directions, weekly_hours: criteria.hours ? Number(criteria.hours) : null,
    beginners: criteria.beginners, flexible: true, limit_hours: Boolean(criteria.hours && criteria.limitHours),
    ...(description ? { description } : {}),
  }
  draw()
  try {
    const recommend = api.auth.account() ? api.matching.recommend : api.matching.preview
    result = await recommend(query)
    submittedCriteria = query
    notice = null
  } catch (error) {
    if (isUnauthorized(error) && !fromHome) state = 'anonymous'
    if (error.code === 'GUEST_SEARCH_LIMIT') {
      submittedCriteria = query
      notice = { text: guestSearchHint(true), error: true }
    } else notice = { text: requestError(error, t('无法获取匹配结果，请重试。', 'Could not load matching results. Try again.')), error: true }
  } finally {
    busy = false
    draw()
    const focus = root.querySelector(result ? '#match-result-title, .work-empty h2' : '[data-feedback]')
    if (focus) { focus.tabIndex = -1; focus.focus() }
  }
  if (result?.items.length && api.auth.account() && (description || (fromHome && result.model_available))) {
    compareSemantically()
  }
}

async function compareSemantically(focusButton = false) {
  if (!submittedCriteria || semanticController) return
  const controller = new AbortController()
  semanticController = controller
  semanticUnavailable = false
  refreshResults(focusButton ? '[data-semantic-match]' : '')
  const timeout = setTimeout(() => controller.abort(), 10000)
  try {
    const ranked = await api.matching.semantic(submittedCriteria, controller.signal)
    if (semanticController !== controller) return
    if (ranked.items.some((item) => item.semantic_score !== undefined)) {
      semanticResult = ranked
      showSemantic = true
    } else {
      result = { ...ranked, model_available: result.model_available }
      semanticUnavailable = true
    }
  } catch {
    if (semanticController === controller) semanticUnavailable = true
  } finally {
    clearTimeout(timeout)
    if (semanticController === controller) {
      const keepFocus = document.activeElement?.matches('[data-semantic-match]')
      semanticController = undefined
      refreshResults(keepFocus ? '#match-result-title, .work-empty h2' : '')
    }
  }
}

bindSkillFields(root)
setupPage(root, () => { store(); draw() })
root.addEventListener('input', (event) => {
  if (!event.target.form?.hasAttribute('data-match-form')) return
  clearResults()
  root.querySelector('#match-results')?.replaceChildren()
})
root.addEventListener('click', (event) => {
  if (event.target.closest('.match-sign-in') && submittedCriteria?.description) {
    try { sessionStorage.setItem('tongyan-match-description', submittedCriteria.description) } catch { /* sign-in still works */ }
  }
  if (event.target.closest('[data-use-upper-hours]')) {
    root.querySelector('[name="hours"]').value = String(promptMaxHours)
    match()
  }
  if (event.target.closest('[data-semantic-match]')) compareSemantically(true)
  if (event.target.closest('[data-semantic-toggle]')) {
    showSemantic = !showSemantic
    refreshResults('#match-result-title')
  }
})
root.addEventListener('submit', (event) => {
  if (!event.target.hasAttribute('data-match-form')) return
  event.preventDefault()
  match()
})
draw()
load()
