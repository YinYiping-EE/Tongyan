import { api, beijingDate, directions, drawPage, escape, isUnauthorized, pageLink,
  requestError, setupPage, showMessage, signInLink, t } from './live-ui.js'
import { bindSkillFields, skillField, skillTags } from './skill-tags.js'

const root = document.querySelector('#work-root')
const fromHome = new URLSearchParams(location.search).get('from') === 'home'
const promptInput = new URLSearchParams(location.hash.slice(1))
const promptHours = Number(promptInput.get('hours'))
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
let interpreted = false
let criteria = fromHome ? {
  skills: skillTags((promptInput.get('skills') ?? '').slice(0, 1000)).slice(0, 50).join(', '),
  directions: (promptInput.get('directions') ?? '').split(',').filter((item) => Object.hasOwn(directions, item)),
  hours: promptHours >= 0.5 && promptHours <= 40 ? String(promptHours) : '',
  beginners: promptInput.get('beginners') === '1',
} : { skills: '', directions: [], hours: '', beginners: false }
criteria.interests = ''

function takeDescription() {
  try {
    const description = sessionStorage.getItem('tongyan-match-description')
    sessionStorage.removeItem('tongyan-match-description')
    return description
  } catch {
    return null
  }
}

const join = (items) => escape(items.join(' / '))
const percent = (value) => Math.round(value * 100) + '%'
function choices() {
  const list = Object.entries(directions)
  if (profile?.interest && !Object.hasOwn(directions, profile.interest)) list.push([profile.interest, [profile.interest, profile.interest]])
  return list
}

function criteriaForm() {
  return `<section class="work-panel work-single">
    <form method="post" class="work-form" data-match-form>
      <fieldset ${busy ? 'disabled' : ''}>
        <div class="form-grid">
          ${skillField('skills', t('已有技能', 'Current skills'), criteria.skills, { limit: 50 })}
          <label class="field">${t('每周可投入时间（小时）', 'Available hours per week')}
            <input type="number" name="hours" min="0.5" max="40" step="any" value="${escape(criteria.hours)}" required>
          </label>
          ${interpreted ? `<label class="field wide">${t('想做的工作（可选）', 'Work interests (optional)')}
            <textarea name="interests" rows="2" maxlength="403">${escape(criteria.interests)}</textarea>
            <small>${t('每行填写一项，用于 AI 语义排序。', 'One interest per line, used for AI ranking.')}</small>
          </label>` : ''}
        </div>
        <fieldset><legend>${fromHome ? t('筛选项目方向', 'Filter by project focus') : t('感兴趣的方向', 'Areas of interest')}</legend>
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
    </form>
  </section>`
}

function matchCard(item, hours) {
  const hasSkills = item.matched_skills.length + item.missing_skills.length > 0
  const places = item.remaining_capacity
  const score = item.semantic_score === undefined
    ? `${t('规则分数', 'Rule score')} ${percent(item.score)}`
    : `${t('综合分数', 'Combined score')} ${percent(item.semantic_score)}`
  return `<article class="work-panel">
    <header><h3>${escape(item.title)}</h3><span class="work-status">${score}</span></header>
    <p class="work-note"><strong>${escape(item.role_name)}</strong> · ${item.accepts_beginners ? t('接收新手', 'Beginners welcome') : t('需要相关基础', 'Prior knowledge required')}</p>
    <p>${t('你的时间', 'Your availability')} ${hours} ${t('小时 / 周', 'hours / week')} · ${t('岗位最低', 'Role minimum')} ${item.min_hours}
      ${t('小时 / 周', 'hours / week')} · ${t(`剩余 ${places} 个名额`, `${places} ${places === 1 ? 'place' : 'places'} left`)}</p>
    <p>${t('招募截止（北京时间）', 'Application deadline (China time)')} · ${beijingDate(item.deadline)}</p>
    ${hasSkills ? `<p><strong>${t('已匹配技能', 'Matched skills')}</strong> · ${join(item.matched_skills) || t('无', 'None')} (${percent(item.coverage)})</p>
      <p><strong>${t('可补充的技能', 'Skills to develop')}</strong> · ${join(item.missing_skills) || t('无', 'None')}</p>`
      : `<p>${t('该岗位未填写技能标签。', 'This role has no skill tags.')}</p>`}
    <p><strong>${t('方向匹配度', 'Focus overlap')}</strong> · ${percent(item.direction_overlap)}</p>
    ${item.semantic_similarity === undefined ? '' : `<p><strong>${t('岗位文本相似度', 'Role text similarity')}</strong>
      · ${percent(item.semantic_similarity)} · ${t('规则分数', 'Rule score')} ${percent(item.score)}</p>`}
    <p><strong>${t('所需基础', 'Prerequisites')}</strong> · ${escape(item.prerequisites)}</p>
    <p><strong>${t('岗位职责', 'Responsibilities')}</strong> · ${escape(item.responsibilities)}</p>
    ${item.preparation_articles.length ? `<h4>${t('入门资料', 'Preparation articles')}</h4>
      <ul class="plain-list">${item.preparation_articles.map((article) => `<li>
        ${pageLink('library.html', escape(article.title), { id: article.id }, 'text-button')}
        <span class="work-note">${escape(article.stage)} · v${article.revision} · ${escape(article.source)}</span></li>`).join('')}</ul>` : ''}
    <div class="work-shortcuts">${pageLink('projects.html', t('核对岗位详情', 'Check role details'), {
      project: item.project_id, role: item.role_id, available_hours: hours,
    }, 'primary-button')}</div>
  </article>`
}

function semanticControls() {
  if (!result.model_available && !semanticResult && !submittedCriteria?.interests?.length) return ''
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
  if (!result) return ''
  if (!result.items.length) return `<section class="work-panel work-empty">
    <h2>${t('当前条件下没有可推荐的岗位', 'No matching roles under these criteria')}</h2>
    <p>${t('可调整投入时间或新手筛选，再查看匹配。', 'Adjust availability or the beginner filter and try again.')}</p>
  </section>`
  const ranked = showSemantic ? semanticResult : result
  const title = showSemantic ? t('AI 语义排序', 'AI ranking') : t('匹配结果', 'Matching results')
  const method = showSemantic
    ? t('综合分由规则分数（65%）和文字相似度（35%）组成。文字比较使用技能、方向和你想做的工作。',
      'The combined score uses 65% rules and 35% text similarity based on skills, areas of interest and the work you want to do.')
    : t('排序依据为技能覆盖占 70%，方向重合占 30%。', 'Ranking uses 70% skill coverage and 30% focus overlap.')
  return `<section aria-labelledby="match-result-title">
    <h2 id="match-result-title">${title}</h2>
    <p class="work-note">${method}</p>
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
    beginners: values.has('beginners'), interests: values.get('interests') ?? '',
  }
}

async function suggestCriteria(description) {
  notice = { text: t('正在提取匹配条件…', 'Reading your description…') }
  draw()
  try {
    const proposed = await api.matching.interpret(description, AbortSignal.timeout(30000))
    if (!proposed.skills.length && !proposed.directions.length && !proposed.interests.length && !proposed.beginners) {
      notice = { text: t('请补充匹配条件，再查看项目。', 'Add matching criteria before finding projects.') }
      return
    }
    criteria.skills = skillTags(proposed.skills.join(', ')).join(', ')
    criteria.directions = proposed.directions
    criteria.beginners = proposed.beginners
    criteria.interests = proposed.interests.join('\n')
    interpreted = true
    notice = { text: criteria.hours
      ? t('请核对提取的条件，再查看匹配项目。', 'Review the suggested criteria before finding matches.')
      : t('请核对提取的条件，并补充每周可投入时间。', 'Review the suggested criteria and add your available hours per week.') }
  } catch {
    notice = { text: t('AI 提取暂不可用，可核对或手动填写条件后继续。', 'AI suggestions are unavailable. Review or enter criteria to continue.') }
  }
}

async function load() {
  const description = fromHome ? takeDescription() : null
  let reviewPrompt = false
  try {
    const account = await api.auth.restoreSession()
    if (fromHome) {
      reviewPrompt = Boolean(account && description)
      if (reviewPrompt) await suggestCriteria(description)
      else if (!criteria.hours) notice = { text: t('填写每周可投入时间后即可查看匹配。', 'Enter your available hours per week to see matches.') }
      state = 'ready'
    } else if (!account) state = 'anonymous'
    else {
      profile = await api.profile.get()
      criteria = {
        skills: profile?.skills.join(', ') ?? '', directions: profile?.interest ? [profile.interest] : [],
        hours: profile?.weekly_hours ?? '', beginners: false, interests: '',
      }
      state = 'ready'
    }
  } catch (error) {
    state = fromHome ? 'ready' : isUnauthorized(error) ? 'anonymous' : 'failed'
    if (state === 'failed') notice = { text: t('暂时无法读取资料，请重试。', 'Could not load your profile. Try again.'), error: true }
  } finally {
    draw()
  }
  if (fromHome && criteria.hours && !reviewPrompt) match()
}

async function match() {
  if (busy || state !== 'ready') return
  store()
  const skills = skillTags(criteria.skills, profile?.skills)
  const interests = criteria.interests.split(/\r?\n/).map((line) => line.trim()).filter(Boolean)
  const skillsInvalid = skills.length > 50 || skills.some((skill) => skill.length > 100)
  if (skillsInvalid || interests.length > 4 || interests.some((interest) => interest.length > 100)) {
    const message = skillsInvalid ? t('最多填写 50 项技能，每项不超过 100 字。', 'Enter up to 50 skills, with up to 100 characters each.')
      : t('最多填写 4 项想做的工作，每项独占一行且不超过 100 字。', 'Enter up to four work interests, one per line and up to 100 characters each.')
    notice = { text: message, error: true }
    showMessage(root.querySelector('[data-feedback]'), message, true)
    root.querySelector('[data-feedback]').focus()
    return
  }
  busy = true
  notice = { text: t('正在匹配岗位…', 'Finding matching roles…') }
  clearResults()
  const query = {
    skills, directions: criteria.directions, weekly_hours: Number(criteria.hours), beginners: criteria.beginners,
    ...(fromHome ? { limit_directions: true } : {}),
  }
  draw()
  try {
    const recommend = api.auth.account() ? api.matching.recommend : api.matching.preview
    result = await recommend(query)
    submittedCriteria = { ...query, ...(interests.length ? { interests } : {}) }
    notice = null
  } catch (error) {
    if (isUnauthorized(error) && !fromHome) state = 'anonymous'
    notice = { text: requestError(error, t('无法获取匹配结果，请重试。', 'Could not load matching results. Try again.')), error: true }
  } finally {
    busy = false
    draw()
    const focus = root.querySelector(result ? '#match-result-title, .work-empty h2' : '[data-feedback]')
    if (focus) { focus.tabIndex = -1; focus.focus() }
  }
  if (interpreted && result?.items.length && (result.model_available || interests.length)) compareSemantically()
}

async function compareSemantically() {
  if (!submittedCriteria || semanticController) return
  const controller = new AbortController()
  semanticController = controller
  semanticUnavailable = false
  refreshResults('[data-semantic-match]')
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
  if (event.target.closest('[data-semantic-match]')) compareSemantically()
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
