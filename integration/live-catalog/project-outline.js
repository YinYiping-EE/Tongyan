export const projectOutlineFields = {
  title: ['项目名称', 'Project name', '项目标题', 'title'],
  summary: ['项目简介', 'Project summary', '简介', 'summary'],
  goal: ['项目目标', 'Project goal', '目标', 'goal'],
  expected_output: ['预期成果', 'Expected outcome', '交付成果', 'deliverable'],
  starts_at: ['开始时间', 'Start date', 'starts_at'],
  ends_at: ['结束时间', 'End date', 'ends_at'],
  deadline: ['招募截止', 'Application deadline', 'deadline'],
}

export const roleOutlineFields = {
  name: ['岗位', 'Role', '岗位名称', 'role name'],
  capacity: ['招募名额', 'Places', '名额', 'capacity'],
  min_hours: ['每周最低投入（小时）', 'Minimum hours per week', '每周最低投入', '每周投入', 'weekly hours'],
  prerequisites: ['必要基础', 'Prerequisites', '所需基础'],
  responsibilities: ['主要职责', 'Responsibilities', '岗位职责', '职责'],
  required_skills: ['所需技能', 'Required skills', '技能', 'skills'],
}

const keyMap = (fields) => new Map(Object.entries(fields).flatMap(([key, aliases]) =>
  aliases.map((alias) => [alias.toLowerCase(), key])))
const projectKeys = keyMap(projectOutlineFields)
const roleKeys = keyMap(roleOutlineFields)
const dateKeys = new Set(['starts_at', 'ends_at', 'deadline'])

function outlineValue(key, value) {
  if (dateKeys.has(key)) {
    const date = value.normalize('NFKC').replace(' ', 'T')
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(date)) return null
    const timestamp = Date.parse(date + 'Z')
    return Number.isFinite(timestamp) && new Date(timestamp).toISOString().slice(0, 16) === date ? date : null
  }
  if (key === 'capacity' || key === 'min_hours') {
    const isCapacity = key === 'capacity'
    const pattern = isCapacity ? /^\d+(?:\s*(?:人|places?))?$/i : /^\d+(?:\.\d+)?(?:\s*(?:小时|hours?))?$/i
    const scalar = value.normalize('NFKC')
    const number = Number.parseFloat(scalar)
    return pattern.test(scalar) && number >= (isCapacity ? 1 : 0.5) && number <= (isCapacity ? 20 : 40) ? number : null
  }
  const max = key === 'title' ? 60 : key === 'name' ? 30 : 2000
  return value.length <= max ? value : null
}

export function parseProjectOutline(notes) {
  const fields = {}
  const roles = []
  const skipped = []
  let role
  let recognized = false
  for (const [index, line] of notes.split(/\r?\n/).entries()) {
    if (!line.trim()) continue
    const pair = line.match(/^\s*(?:[-*]\s+)?([^:：]+)[:：]\s*(.*)$/)
    const label = pair?.[1].trim().toLowerCase()
    const projectKey = projectKeys.get(label)
    const roleKey = roleKeys.get(label)
    const key = projectKey ?? roleKey
    if (key) recognized = true
    const value = outlineValue(key, pair?.[2].trim() ?? '')
    if (roleKey === 'name') role = null
    if (!key || !value || (roleKey && roleKey !== 'name' && !role) || (roleKey === 'name' && roles.length >= 50)) {
      skipped.push(index + 1)
      continue
    }
    if (roleKey === 'name') {
      role = { name: value }
      roles.push(role)
    } else {
      const target = projectKey ? fields : role
      if (Object.hasOwn(target, key)) skipped.push(index + 1)
      else target[key] = value
    }
  }
  if (!recognized && notes.trim() && notes.trim().length <= 2000) {
    return { fields: { summary: notes.trim() }, roles: [], skipped: [] }
  }
  return { fields, roles, skipped }
}
