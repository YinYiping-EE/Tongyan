const form = document.getElementById('contest-filters')
const results = document.getElementById('contest-results')
const status = document.getElementById('contest-status')
const sourceDate = document.getElementById('contest-source-date')
const detailRoot = document.getElementById('contest-detail-root')
const i18n = window.TongyanI18n
const t = (zh, en) => i18n.language === 'en' ? en : zh
const locale = () => t('zh-CN', 'en-GB')
const copy = {
  title: ['竞赛日历', 'Competition calendar'],
  intro: ['查看大学生竞赛的报名与比赛时间，按方向筛选，并从原始公告核对最新安排。',
    'Browse university competitions, check registration and event dates, and verify details in the original announcements.'],
  year: ['年份', 'Year'], month: ['月份', 'Month'], search: ['搜索竞赛', 'Search competitions'],
  audience: ['参赛对象', 'Eligibility'], type: ['竞赛类型', 'Competition type'],
  level: ['竞赛级别', 'Level'], track: ['学科方向', 'Discipline'],
  reset: ['查看全部竞赛', 'Show all competitions'], source: ['查看来源日历', 'View source calendar'],
}
const filters = {
  audience: ['targetGroup', {
    vocational: ['大专高职', 'Vocational college'], undergraduate: ['本科', 'Undergraduate'], all: ['不限', 'Open to all'],
  }],
  type: ['competitionType', {
    innovation: ['创新创业', 'Innovation and entrepreneurship'], skill: ['职业技能', 'Vocational skills'],
    academic: ['学科竞赛', 'Academic'], culture: ['文体艺术', 'Culture, sports and arts'],
    career: ['职业规划', 'Career planning'], other: ['其他', 'Other'],
  }],
  level: ['level', {
    'national-a': ['A类·国家级', 'National · Class A'], 'national-b': ['B类·国家级', 'National · Class B'],
    national: ['国家级', 'National'], international: ['国际级', 'International'],
    provincial: ['省级', 'Provincial'], other: ['其他', 'Other'],
  }],
  track: ['track', {
    comprehensive: ['综合类', 'Multidisciplinary'], computer: ['计算机类', 'Computing'],
    electronics: ['电子信息类', 'Electronics'], robotics: ['机器人类', 'Robotics'],
    art: ['艺术类', 'Arts'], science: ['理学类', 'Science'], economics: ['经管类', 'Business and economics'],
    language: ['语言类', 'Languages'], engineering: ['其他工学类', 'Other engineering'],
    'vocational-skill': ['职业技能类', 'Vocational skills'], agriculture: ['农学类', 'Agriculture'],
    medicine: ['医学类', 'Medicine'], surveying: ['测绘类', 'Surveying'], other: ['其他', 'Other'],
  }],
}
const fields = ['year', 'month', 'q', ...Object.keys(filters)]
const pending = 'pending'
const today = new Date().toLocaleDateString('sv-SE', {timeZone: 'Asia/Shanghai'})
const isoDate = /^\d{4}-\d{2}-\d{2}$/
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[c])
const original = value => '<span lang="zh-CN" data-original-text>' + esc(value) + '</span>'
const dateKey = value => isoDate.test(value ?? '') ? value : ''
const option = (value, label) => new Option(label, value)
const selected = name => form.elements.namedItem(name)
const unknown = () => t('源站未收录', 'Not listed by source')
const titleFor = (key, code) => filters[key][1][code] ? t(...filters[key][1][code]) : ''
let snapshot
let error = false
const incoming = new URLSearchParams(location.search)
const contestId = incoming.get('id')

function dateLabel(value) {
  return new Intl.DateTimeFormat(locale(), { timeZone: 'UTC', year: 'numeric', month: 'short', day: 'numeric' })
    .format(new Date(value + 'T00:00:00Z'))
}

function monthLabel(key) {
  return new Intl.DateTimeFormat(locale(), { timeZone: 'UTC', year: 'numeric', month: 'long' })
    .format(new Date(key + '-01T00:00:00Z'))
}

function monthsBetween(start, end) {
  const first = dateKey(start) || dateKey(end)
  const last = dateKey(end) || first
  if (!first) return []
  const months = []
  const cursor = new Date(first.slice(0, 7) + '-01T00:00:00Z')
  while (cursor.toISOString().slice(0, 7) <= last.slice(0, 7)) {
    months.push(cursor.toISOString().slice(0, 7))
    cursor.setUTCMonth(cursor.getUTCMonth() + 1)
  }
  return months
}

function timeline(item) {
  const competition = monthsBetween(item.competitionStart, item.competitionEnd)
  const months = item.registrationMonths.length ? item.registrationMonths : competition
  return months.length ? months : [pending]
}

function inPeriod(key, year, month) {
  if (key === pending) return month === pending || (!month && !year)
  return month !== pending && (!year || key.slice(0, 4) === year) && (!month || key.slice(5) === month)
}

function orderedMonths(groups) {
  const months = Array.from(groups.keys()).filter(key => key !== pending).sort()
  const currentMonth = today.slice(0, 7)
  return [
    ...months.filter(key => key >= currentMonth),
    ...months.filter(key => key < currentMonth).reverse(),
    ...(groups.has(pending) ? [pending] : []),
  ]
}

function readFilters() {
  return Object.fromEntries(fields.map(name => [name, selected(name).value]))
}

function reflectFilters(values) {
  const url = new URL(location.href)
  for (const name of fields) {
    if (values[name] || name === 'year' || name === 'month') url.searchParams.set(name, values[name])
    else url.searchParams.delete(name)
  }
  history.replaceState(null, '', url)
}

function rebuildControls(values) {
  document.title = t(...copy.title) + ' · 同研 Tongyan'
  form.setAttribute('aria-label', t('筛选竞赛', 'Filter competitions'))
  for (const node of document.querySelectorAll('[data-copy]')) {
    node.textContent = t(...copy[node.dataset.copy])
  }
  selected('q').placeholder = t('竞赛名称、简称或主办单位', 'Competition name, acronym or organiser')
  const currentYear = Number(today.slice(0, 4))
  const years = new Set(Array.from({length: 7}, (_, i) => currentYear + i - 3))
  for (const item of snapshot?.items ?? []) {
    for (const month of item.months) if (month !== pending) years.add(Number(month.slice(0, 4)))
  }
  selected('year').replaceChildren(option('', t('全部年份', 'All years')),
    ...Array.from(years).sort((a, b) => b - a).map(year => option(year, t(year + '年', String(year)))))
  const monthFormat = new Intl.DateTimeFormat(locale(), {timeZone: 'UTC', month: 'long'})
  selected('month').replaceChildren(option('', t('全部月份', 'All months')),
    ...Array.from({length: 12}, (_, i) => option(String(i + 1).padStart(2, '0'), monthFormat.format(new Date(Date.UTC(2026, i))))),
    option(pending, t('时间待定', 'Dates pending')))
  for (const [name, [, entries]] of Object.entries(filters)) {
    selected(name).replaceChildren(option('', t('全部', 'All')),
      ...Object.entries(entries).map(([value, label]) => option(value, t(...label))))
  }
  for (const name of fields) {
    selected(name).value = values[name] ?? ''
    if (selected(name).selectedIndex === -1) selected(name).value = ''
  }
}

function link(url, label) {
  try {
    const parsed = new URL(url)
    if (!['http:', 'https:'].includes(parsed.protocol)) return ''
    return '<a href="' + esc(parsed.href) + '" target="_blank" rel="noopener noreferrer">' + esc(label || parsed.href) + '</a>'
  } catch {
    return ''
  }
}

function dateRange(start, end) {
  const from = dateKey(start)
  const to = dateKey(end)
  if (!from && !to) return esc(unknown())
  if (from && to && from !== to) return dateLabel(from) + ' – ' + dateLabel(to)
  if (from === to) return dateLabel(from)
  return from ? t('自 ', 'From ') + dateLabel(from) : t('截至 ', 'Until ') + dateLabel(to)
}

function contestState(item) {
  const open = dateKey(item.registrationStart)
  const close = dateKey(item.registrationEnd)
  const end = dateKey(item.competitionEnd)
  if (end && end < today) return ['chip-off', t('已结束', 'Ended')]
  if (open && open > today) return ['chip-skill', t('即将报名', 'Registration upcoming')]
  if (open && close && open <= today && today <= close) return ['chip-ok', t('报名中', 'Registration open')]
  if (close && close < today) return ['chip-off', t('报名已截止', 'Registration closed')]
  return ['chip-off', t('报名状态未确认', 'Registration status unknown')]
}

function statusTag(item) {
  const [stateClass, stateLabel] = contestState(item)
  return '<span class="chip contest-state ' + stateClass + '">' + stateLabel + '</span>'
}

function tagGroup(item) {
  const tags = ['level', 'audience', 'type', 'track'].flatMap(name => {
    const label = titleFor(name, item[filters[name][0]])
    return label ? ['<span class="chip contest-tag-' + name + '">' + esc(label) + '</span>'] : []
  })
  if (item.isKey) tags.push('<span class="chip contest-tag-featured">' + t('重点赛事', 'Featured competition') + '</span>')
  return tags.length ? '<div class="contest-tags">' + tags.join('') + '</div>' : ''
}

function itemHtml(item, month, values) {
  const cardId = 'entry-' + month + '-' + item.id
  const params = new URLSearchParams({...values, id: item.id, group: month, lang: i18n.language})
  return '<li class="contest-item" id="' + esc(cardId) + '"><a class="contest-card" href="./competition.html?' + esc(params) +
    '" aria-labelledby="' + esc(cardId) + '-title"><div class="contest-card-heading"><h3 id="' + esc(cardId) + '-title">' + original(item.name) + '</h3>' +
    statusTag(item) + '</div>' +
    (item.organizer ? '<p>' + original(item.organizer) + '</p>' : '') +
    tagGroup(item) +
    '<dl class="contest-dates"><dt>' + t('报名时间', 'Registration') + '</dt><dd>' + dateRange(item.registrationStart, item.registrationEnd) +
    '</dd><dt>' + t('比赛时间', 'Competition') + '</dt><dd>' + dateRange(item.competitionStart, item.competitionEnd) + '</dd></dl>' +
    '<div class="contest-actions">' +
    (item.sourceName ? '<p class="contest-source">' + t('来源', 'Source') + ' · ' + original(item.sourceName) + '</p>' : '') +
    '<span class="contest-card-action">' + t('查看详情', 'View details') + icon('arrow-right') + '</span></div></a></li>'
}

const iconPaths = {
  'arrow-left': '<path d="M20 12H4m6-6-6 6 6 6"/>',
  'arrow-right': '<path d="M4 12h16m-6-6 6 6-6 6"/>',
  building: '<path d="M4 21h16M6 21V7l6-4v18m6 0V11l-6-4M9 10v1m0 3v1m6-2v1m0 3v1"/>',
  people: '<circle cx="9" cy="8" r="3"/><path d="M3 21v-3a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v3m2-16a3 3 0 0 1 0 6m1 3a4 4 0 0 1 3 4v3"/>',
  tag: '<path d="M20 13 13 20l-9-9V4h7l9 9Z"/><circle cx="8.5" cy="8.5" r="1"/>',
  clock: '<circle cx="12" cy="12" r="8"/><path d="M12 7v5l3 2"/>',
  calendar: '<rect x="4" y="5" width="16" height="16" rx="2"/><path d="M8 3v4m8-4v4M4 10h16"/>',
  file: '<path d="M7 3h7l5 5v13H5V3h2zm7 0v6h5M8 13h8m-8 4h6"/>',
}

function icon(name) {
  return '<svg class="contest-icon" aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">' +
    iconPaths[name] + '</svg>'
}

function detailField(label, value, glyph) {
  return '<div class="contest-detail-field"><dt>' + (glyph ? '<span class="contest-field-icon">' + icon(glyph) + '</span>' : '') +
    label + '</dt><dd>' + (value || unknown()) + '</dd></div>'
}

function detailHtml(item) {
  const info = [
    detailField(t('主办单位', 'Organiser'), item.organizer && original(item.organizer), 'building'),
    detailField(t('参赛对象', 'Eligibility'), titleFor('audience', item.targetGroup), 'people'),
    detailField(t('竞赛类型', 'Competition type'), titleFor('type', item.competitionType), 'tag'),
    detailField(t('竞赛级别', 'Level'), titleFor('level', item.level), 'tag'),
    detailField(t('学科方向', 'Discipline'), titleFor('track', item.track), 'tag'),
    detailField(t('主管部门', 'Supervising body'), item.dept && original(item.dept), 'building'),
    detailField(t('报名时间', 'Registration'), dateRange(item.registrationStart, item.registrationEnd), 'clock'),
    detailField(t('比赛时间', 'Competition'), dateRange(item.competitionStart, item.competitionEnd), 'calendar'),
    detailField(t('报名方式', 'How to register'), item.registrationMethod && original(item.registrationMethod), 'file'),
  ]
  const official = link(item.officialUrl)
  const source = link(item.sourceUrl, item.sourceName) || (item.sourceName && original(item.sourceName))
  const links = [
    official && detailField(t('官方网站', 'Official website'), official),
    source && detailField(t('信息来源', 'Source'), source),
  ].filter(Boolean)
  return '<header class="contest-detail-panel contest-detail-title"><div class="contest-card-heading"><h1>' + original(item.name) +
    '</h1>' + statusTag(item) + '</div>' + (item.organizer ? '<p>' + original(item.organizer) + '</p>' : '') + tagGroup(item) +
    '</header><section class="contest-detail-panel"><h2>' + t('基本信息', 'Basic information') + '</h2>' +
    '<dl class="contest-detail-fields">' + info.join('') + '</dl></section>' +
    (links.length ? '<section class="contest-detail-panel"><h2>' + t('相关链接', 'Useful links') + '</h2><dl class="contest-detail-links">' +
      links.join('') + '</dl></section>' : '') +
    (item.description ? '<section class="contest-detail-panel"><h2>' + t('比赛介绍', 'About the competition') + '</h2><p class="contest-description">' +
      original(item.description) + '</p></section>' : '')
}

function drawDetail() {
  const back = document.getElementById('contest-back')
  const params = new URLSearchParams({lang: i18n.language})
  for (const field of fields) if (incoming.has(field)) params.set(field, incoming.get(field))
  const group = incoming.get('group')
  const fragment = group && contestId ? '#entry-' + encodeURIComponent(group + '-' + contestId) : ''
  back.href = './competitions.html?' + params + fragment
  back.innerHTML = icon('arrow-left') + t('返回竞赛日历', 'Back to competition calendar')
  detailRoot.setAttribute('aria-busy', String(!snapshot && !error))
  const item = snapshot?.items.find(entry => entry.id === contestId)
  document.title = (item ? item.name : t('竞赛详情', 'Competition details')) + ' · 同研 Tongyan'
  if (item) {
    detailRoot.innerHTML = detailHtml(item)
  } else {
    const message = snapshot ? t('找不到这项竞赛。', 'This competition could not be found.')
      : error ? t('竞赛详情读取失败。', 'Could not load the competition details.')
        : t('正在读取竞赛详情…', 'Loading competition details…')
    detailRoot.innerHTML = '<p class="contest-status" role="status">' + message + '</p>' +
      (error ? '<button type="button" class="secondary-button" id="contest-retry">' + t('重试', 'Try again') + '</button>' : '')
    document.getElementById('contest-retry')?.addEventListener('click', load)
  }
}

function draw() {
  if (detailRoot) {
    drawDetail()
    return
  }
  if (!snapshot) {
    status.textContent = error ? t('竞赛日历读取失败。', 'Could not load the competition calendar.') : t('正在读取竞赛日历…', 'Loading the competition calendar…')
    results.setAttribute('aria-busy', String(!error))
    results.innerHTML = error ? '<button class="secondary-button" type="button" id="contest-retry">' + t('重试', 'Try again') + '</button>' : ''
    document.getElementById('contest-retry')?.addEventListener('click', load)
    return
  }
  const values = readFilters()
  const terms = values.q.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean)
  const groups = new Map()
  const selectedMonth = values.year && /^\d{2}$/.test(values.month) ? values.year + '-' + values.month : ''
  let count = 0
  for (const item of snapshot.items) {
    if (!terms.every(term => item.search.includes(term))) continue
    if (!Object.entries(filters).every(([name, [field]]) => !values[name] || item[field] === values[name])) continue
    // The source's monthly view selects by registration and shows the full registration span.
    const months = selectedMonth
      ? (item.registrationMonths.includes(selectedMonth) ? item.registrationMonths : [])
      : item.months.filter(key => inPeriod(key, values.year, values.month))
    if (!months.length) continue
    count++
    for (const key of months) {
      if (!groups.has(key)) groups.set(key, [])
      groups.get(key).push(item)
    }
  }
  status.textContent = t('显示 ' + count + ' 项竞赛，共 ' + snapshot.items.length + ' 项',
    count + ' of ' + snapshot.items.length + ' competitions')
  if (selectedMonth && count) status.textContent += t(' · 按完整报名期分组', ' · Grouped by full registration period')
  results.setAttribute('aria-busy', 'false')
  const keys = selectedMonth ? Array.from(groups.keys()).sort() : orderedMonths(groups)
  results.innerHTML = keys.length ? keys.map(key => {
    const label = key === pending ? t('时间待定', 'Dates pending') : monthLabel(key)
    const entries = groups.get(key)
    const countLabel = t(entries.length + ' 场', entries.length + (entries.length === 1 ? ' event' : ' events'))
    return '<section class="contest-month" aria-labelledby="contest-' + key + '"><header class="contest-month-heading"><h2 id="contest-' + key + '">' +
      esc(label) + '</h2><span>' + countLabel + '</span></header><ul class="contest-grid">' +
      entries.map(item => itemHtml(item, key, values)).join('') + '</ul></section>'
  }).join('') : '<p class="contest-empty">' + t('没有符合条件的竞赛。试试更换月份、关键词或筛选项。', 'No competitions match. Try another month, search term or filter.') + '</p>'
  const collected = new Date(snapshot.retrievedAt)
  sourceDate.textContent = t('来源数据采集于 ', 'Source snapshot collected on ') +
    new Intl.DateTimeFormat(locale(), {timeZone: 'Asia/Shanghai', dateStyle: 'medium'}).format(collected) +
    t('。具体安排以赛事公告为准。', '. Check the original announcements for current dates.')
}

async function load() {
  error = false
  draw()
  try {
    const response = await fetch('./competitions-data.json')
    if (!response.ok) throw new Error('Competition data could not be loaded')
    const data = await response.json()
    if (!Array.isArray(data.items) || !Number.isFinite(Date.parse(data.retrievedAt))) throw new Error('Invalid competition snapshot')
    snapshot = detailRoot ? data : {...data, items: data.items.map(item => {
      const registrationMonths = monthsBetween(item.registrationStart, item.registrationEnd)
      return {...item, registrationMonths, months: timeline({...item, registrationMonths}),
        search: [item.name, item.organizer, item.description, item.dept, item.sourceName].filter(Boolean).join(' ').toLocaleLowerCase()}
    })}
    if (form) rebuildControls(readFilters())
  } catch {
    error = true
  }
  draw()
  if (form && location.hash) {
    const entry = document.getElementById(location.hash.slice(1))
    if (entry?.classList.contains('contest-item')) entry.querySelector('.contest-card').focus()
  }
}

if (form) {
  const initial = Object.fromEntries(fields.map(field => [field, incoming.get(field) ?? '']))
  if (!incoming.has('year') && !incoming.has('month')) [initial.year, initial.month] = today.split('-')
  rebuildControls(initial)
  form.addEventListener('submit', event => event.preventDefault())
  form.addEventListener('input', () => {
    reflectFilters(readFilters())
    draw()
  })
  form.addEventListener('reset', event => {
    event.preventDefault()
    rebuildControls({})
    reflectFilters(readFilters())
    draw()
  })
}
document.addEventListener('tongyan:languagechange', () => {
  if (form) rebuildControls(readFilters())
  draw()
})
i18n.init()
load()
