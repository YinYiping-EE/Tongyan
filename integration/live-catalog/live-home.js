import { api, beijingDate, directions, escape, linkTo, pageLink, t } from './live-ui.js'

const directionLabel = (value) => Object.hasOwn(directions, value) ? t(...directions[value]) : value

function projectCard(project) {
  const open = project.roles.filter((role) => role.is_open && role.remaining_capacity > 0)
  const minimum = Math.min(...open.map((role) => role.min_hours))
  const title = escape(project.title)
  return `<article class="project-card">
    <p class="project-category">${escape(directionLabel(project.direction))} · ${escape(project.category)}</p>
    <h3>${title}</h3>
    <p class="project-description">${escape(project.goal)}</p>
    <p class="work-note">${t(`每周最低 ${minimum} 小时`, `From ${minimum} hours per week`)}
      ${open.some((role) => role.accepts_beginners) ? ' · ' + t('有新手岗位', 'Beginner roles available') : ''}</p>
    <p class="work-muted">${t('招募截止（北京时间）', 'Application deadline (China time)')} · ${beijingDate(project.deadline)}</p>
    <div class="form-actions">${pageLink('projects.html', t('查看项目详情', 'View project details'), { project: project.id }, 'primary-button')}</div>
  </article>`
}

function clubCard(club) {
  return `<a class="club-preview" href="${escape(linkTo('clubs.html', { id: club.id }))}">
    <div><p class="work-note">${escape(directionLabel(club.direction))}</p>
      <h3>${escape(club.name)}</h3><p>${escape(club.description)}</p></div>
  </a>`
}

function articleCard(article) {
  return `<article class="article-preview">
    <div class="article-preview-content">
      <p class="article-topic">${escape(directionLabel(article.direction))} · ${escape(article.stage)}</p>
      <h3><a href="${escape(linkTo('library.html', { id: article.id }))}">${escape(article.title)}</a></h3>
      <p class="article-meta">${escape(article.author_name)} · v${article.revision} · ${beijingDate(article.updated_at)}</p>
    </div>
    ${pageLink('library.html', t('阅读全文', 'Read article'), { id: article.id })}
  </article>`
}

const sections = {
  projects: {
    heading: 'projects-title', labels: ['开放招募', 'Open recruitment'],
    load: async () => (await api.projects.list()).items
      .filter((project) => project.roles.some((role) => role.is_open && role.remaining_capacity > 0)).slice(0, 3),
    card: projectCard, empty: ['当前没有开放招募的项目。', 'No projects are recruiting right now.'],
  },
  clubs: {
    heading: 'recommended-clubs-title', labels: ['社团与合作', 'Clubs and partners'],
    load: async () => (await api.clubs.list()).items.slice(0, 1),
    card: clubCard,
  },
  articles: {
    heading: 'recommended-articles-title', labels: ['最新经验', 'Recent experience articles'],
    load: async () => (await api.articles.list()).items.slice(0, 2),
    card: articleCard, empty: ['暂无已发布的经验文章。', 'No experience articles have been published yet.'],
  },
}

function render(key) {
  const section = sections[key]
  const root = document.querySelector(`#live-home-${key}`)
  document.getElementById(section.heading).textContent = t(...section.labels)
  if (section.error) {
    root.innerHTML = `<p class="work-note" role="status">${t('暂时无法读取。', 'Could not load.')}</p>
      <button type="button" class="secondary-button" data-home-retry="${key}">${t('重试', 'Retry')}</button>`
  } else if (!section.items) {
    root.innerHTML = `<p class="work-note" role="status">${t('正在读取…', 'Loading…')}</p>`
  } else if (section.items.length) {
    root.innerHTML = section.items.map(section.card).join('')
  } else {
    root.innerHTML = section.empty ? `<p class="work-note">${t(...section.empty)}</p>` : ''
  }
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

const keys = Object.keys(sections)
document.addEventListener('tongyan:languagechange', () => keys.forEach(render))
document.addEventListener('click', (event) => {
  const button = event.target.closest('[data-home-retry]')
  if (button) load(button.dataset.homeRetry)
})
window.addEventListener('pageshow', (event) => { if (event.persisted) location.reload() })
keys.forEach(load)
