import { escape, t } from './live-ui.js'

const commonSkills = [
  'Arduino', 'C', 'C++', 'CSS', 'Docker', 'Excel', 'Figma', 'Git', 'HTML',
  'Java', 'JavaScript', 'Linux', 'MATLAB', 'Node.js', 'OpenCV', 'Python', 'PyTorch',
  'React', 'SQL', 'STM32', 'TypeScript', 'Verilog', 'Vue',
]
const standardSpelling = new Map(commonSkills.map((skill) => [skill.toLowerCase(), skill]))
const skillWords = commonSkills.map((skill) => skill.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')
const mentionedSkill = new RegExp(`(?<![a-z0-9_+#])(?:${skillWords})(?![a-z0-9_+#]|\\.[a-z0-9_])`, 'gi')
const preference = /(?:偏好|倾向于?|更喜欢|喜欢|想做|希望做|想参加|\b(?:prefer|would prefer|interested in|looking for)\b)/i
const skillContext = new RegExp(`${preference.source}|不太会|不太熟悉|不会|不懂|不熟悉|没有学过|没学过|未学过|没有用过|没用过|没有|零基础|想学|想入门|想找|想用|正在学|\\b(?:do not know|don['’]t know|never learned|no experience|no|want to learn|not familiar with)\\b|会|熟悉|学过|了解|掌握|用过|\\b(?:know|familiar with|learned|experienced in)\\b`, 'gi')
const unfamiliar = /^(?:不|没|未|零基础|想|正在学)|^(?:do not|don['’]t|never|no\b|want to learn|not familiar)/i

export const skillOptions = commonSkills.map((skill) => `<option value="${escape(skill)}">${escape(skill)}</option>`).join('')

export function mentionedSkills(question) {
  const detected = new Set()
  const clauses = question.normalize('NFKC').split(/[。；;!?！？\n]|\.(?=\s|$)|但是|不过|但|\bbut\b/i)
  for (const clause of clauses) {
    for (const match of clause.matchAll(mentionedSkill)) {
      const skill = standardSpelling.get(match[0].toLowerCase())
      const markers = Array.from(clause.slice(0, match.index).matchAll(skillContext))
      const context = markers.at(-1)?.[0] ?? ''
      if (preference.test(context)) continue
      if (unfamiliar.test(context)) detected.delete(skill)
      else detected.add(skill)
    }
  }
  return [...detected]
}

export function skillTags(value, existing) {
  if (existing && existing.join(', ') === value) return existing
  const tags = new Map()
  for (const item of value.split(/[,，]/)) {
    const skill = item.trim()
    const key = skill.toLowerCase()
    if (skill && !tags.has(key)) tags.set(key, standardSpelling.get(key) ?? skill)
  }
  return [...tags.values()]
}

export function skillField(name, label, value, { required = false, limit = 30 } = {}) {
  return `<div class="field wide" data-skill-field="${limit}">
    <div class="skill-inputs">
      <label class="field">${label}
        <input name="${name}" value="${escape(value)}" ${required ? 'required' : ''}>
      </label>
      <label class="field">${t('常用技能', 'Common skills')}
        <select data-skill-choice>
          <option value="">${t('选择后加入', 'Select to add')}</option>
          ${skillOptions}
        </select>
      </label>
    </div>
    <small>${t('用逗号分隔自定义技能。', 'Separate custom skills with commas.')}</small>
    <small class="skill-message" role="status" data-skill-message></small>
  </div>`
}

export function bindSkillFields(root) {
  root.addEventListener('input', (event) => {
    if (event.target.tagName !== 'INPUT') return
    const message = event.target.closest('[data-skill-field]')?.querySelector('[data-skill-message]')
    if (message) message.textContent = ''
  })
  root.addEventListener('change', (event) => {
    const select = event.target.closest('[data-skill-choice]')
    if (!select?.value) return
    const group = select.closest('[data-skill-field]')
    const input = group.querySelector('input')
    const message = group.querySelector('[data-skill-message]')
    const choice = select.value
    select.value = ''
    const tags = skillTags(input.value)
    const limit = Number(group.dataset.skillField)
    if (tags.includes(choice)) {
      message.textContent = t(`已添加 ${choice}。`, `${choice} is already added.`)
      return
    }
    if (tags.length >= limit) {
      message.textContent = t(`最多可添加 ${limit} 项技能。`, `You can add up to ${limit} skills.`)
      return
    }
    const previous = input.value.trim().replace(/[,，\s]+$/, '')
    input.value = previous ? `${previous}, ${choice}` : choice
    input.dispatchEvent(new Event('input', { bubbles: true }))
    message.textContent = t(`已加入 ${choice}。`, `Added ${choice}.`)
  })
}
