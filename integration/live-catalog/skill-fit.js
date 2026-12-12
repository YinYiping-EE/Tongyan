export const commonSkills = [
  'Arduino', 'C', 'C++', 'CSS', 'Docker', 'Excel', 'Figma', 'Git', 'HTML',
  'Java', 'JavaScript', 'Linux', 'MATLAB', 'Node.js', 'OpenCV', 'Python', 'PyTorch',
  'React', 'SQL', 'STM32', 'TypeScript', 'Verilog', 'Vue',
]

const aliases = new Map([['c语言','c'], ['c language','c'], ['js','javascript'], ['nodejs','node.js']])
const training = /[（(]\s*(?:入组培训|入组后培训|training provided)\s*[)）]$/i
const bare = tag => tag.normalize('NFKC').trim().replace(training, '').replace(/([a-z0-9+#])(?:基础|入门)$/i, '$1').trim()
const key = tag => {
  const value = bare(tag).toLowerCase()
  return aliases.get(value) ?? value
}
const alternatives = tag => bare(tag).split(/或(?:者)?|\s+or\s+/i).map(part => part.split('/').map(bare).filter(Boolean))

export function skillFit(skills, requirements) {
  const known = new Set(skills.flatMap(tag => [key(tag), ...(!/或|\sor\s/i.test(tag) ? tag.split('/').map(key) : [])]))
  const result = {matched: [], missing: [], training: []}
  for (const tag of requirements) {
    const matches = known.has(key(tag)) || alternatives(tag).some(group => group.length && group.every(item => known.has(key(item))))
    if (training.test(tag.trim())) result.training.push(tag)
    else (matches ? result.matched : result.missing).push(tag)
  }
  return result
}

// Search only literal tags. Prefer the longest label so C never consumes C++.
const escapePattern = word => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const markers = /不(?:太|怎么|曾|很)?(?:会|懂|熟悉|熟练|了解|掌握)|(?:没(?:有)?|未)(?:学过|用过|接触过|掌握|学会)|没有|零基础|想(?:学|入门|找|用|做|参加|试试|试一下)|想要学习|计划学|打算学|想参与|正在学|在学|偏好|倾向于?|更喜欢|喜欢|希望做|适合|胜任|是否需要|需要学|会|熟悉|学过|了解|掌握|用过|\b(?:do not know|don['’]t know|can['’]t use|cannot use|never (?:learned|used)|no experience|not familiar with|not|no|want to learn|learning|prefer|interested in|looking for|know|familiar with|learned|experienced in|used)\b/gi
const positive = /^(?:会|熟悉|学过|了解|掌握|用过|know|familiar with|learned|experienced in|used)$/i
const afterPositive = /^\s*(?:我|都|已|已经|也)*(?:会|用过|学过|掌握|熟悉)/
const afterNegative = /^\s*(?:(?:基础|入门)\s*)?(?:(?:我|还|也|都|暂时|目前|并|完全|只|正在)*\s*(?:不(?:太|怎么|很)?(?:会|懂|熟悉|熟练|了解|掌握)|没(?:有)?(?:用过|学过|接触过|学会)|零基础|想学|在学|正在学|是必需|需要学)|(?:is new to me|I (?:don't|do not) know)\b)/i

export function mentionedSkills(question, requirements = []) {
  const words = new Map()
  for (const word of [...commonSkills, ...aliases.keys(), ...requirements.flatMap(tag => alternatives(tag).flat())]) {
    const normalized = word.normalize('NFKC').trim()
    if (normalized && normalized.length <= 100 && !/[,，\r\n]/.test(normalized) && !words.has(normalized.toLowerCase())) {
      words.set(normalized.toLowerCase(), normalized)
    }
  }
  const options = [...words.values()].sort((a,b) => b.length-a.length).map(escapePattern).join('|')
  const pattern = new RegExp('(?<![a-z0-9_+#])(?:' + options + ')(?![a-z0-9_+#]|\\.[a-z0-9_])', 'gi')
  const found = new Map()
  for (const clause of question.normalize('NFKC').split(/[。；;!?！？\n]|\.(?=\s|$)|但是|不过|但|\bbut\b/i)) {
    const hits = [...clause.matchAll(pattern)]
    let previous = 0
    let context = ''
    let group = []
    for (const hit of hits) {
      const between = clause.slice(previous, hit.index)
      const marker = [...between.matchAll(markers)].at(-1)?.[0]
      if (marker || !/^[\s、,/和与及或]*(?:(?:and|or)\s*)?$/i.test(between)) group = []
      if (marker) context = marker
      const name = words.get(hit[0].toLowerCase())
      const canonical = key(name)
      previous = hit.index + hit[0].length
      const after = clause.slice(previous)
      if (afterNegative.test(after)) {
        if (!between.includes(',')) for (const id of group) found.delete(id)
        found.delete(canonical)
        group = []
        context = '不会'
        continue
      }
      if (afterPositive.test(after)) {
        for (const id of [...group, canonical]) found.set(id, words.get(id) ?? id)
        context = '会'
      } else if (!context || positive.test(context)) {
        if (!/^\s*(?:需要|要求|是必需|可以学|要学|要会)/.test(after)) {
          found.set(canonical, words.get(canonical) ?? name)
        }
      }
      group.push(canonical)
    }
  }
  return [...found.values()]
}
