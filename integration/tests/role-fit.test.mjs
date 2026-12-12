import assert from 'node:assert/strict'
import { test } from 'node:test'
import { mentionedSkills, skillFit } from '../live-catalog/skill-fit.js'

const bus = ['C', 'I2C', 'UART']
const board = ['MQTT', 'JavaScript', 'ECharts']
const tags = [...bus, ...board, '示波器', '万用表读数', '图像标注', 'C语言']

test('public bus and dashboard questions use actual role tags', () => {
  assert.deepEqual(mentionedSkills('我会 C、I2C 和 UART，每周能投入 8 小时，适合总线驱动联调吗？', tags), bus)
  assert.deepEqual(mentionedSkills('我会 MQTT、JavaScript 和 ECharts，每周有 4 小时，适合 MQTT 看板验证吗？', tags), board)
  assert.deepEqual(mentionedSkills('C 我还不会，每周能投入 8 小时，适合总线驱动联调吗？', tags), [])
})

test('do not claim negated, aspirational, or question-only skills', () => {
  for (const q of ['我还不会 C', 'C 不太熟悉', 'C 和 I2C 我都没用过', 'C 正在学', '我想学 C', 'C 是必需的吗？',
    'I2C is new to me', 'I want to learn C', '我不会 MQTT，适合 MQTT 看板验证吗？', '我没用过示波器']) {
    assert.deepEqual(mentionedSkills(q, tags), [], q)
  }
  assert.deepEqual(mentionedSkills('我会 C，但不会 I2C 和 UART，正在学 MQTT', tags), ['C'])
  assert.deepEqual(mentionedSkills('I know C and UART but not I2C', tags), ['C', 'UART'])
  assert.deepEqual(mentionedSkills('我会 C，I2C 我不会，熟悉 UART', tags), ['C','UART'])
  assert.deepEqual(mentionedSkills('我不会C，不过我会用示波器和万用表读数', tags), ['示波器', '万用表读数'])
})

test('a dynamically supplied tag is literal, bounded and case insensitive', () => {
  assert.deepEqual(mentionedSkills('我会 C++、eCHarts 和 图像标注，不会 JavaScript', tags), ['C++','ECharts','图像标注'])
  assert.deepEqual(mentionedSkills('我会 X[0] 和 Rust', ['X[0]', 'Rust', '.*']), ['X[0]', 'Rust'])
  assert.deepEqual(mentionedSkills('SCADA XUART2 CI2C TypeScript C#', tags), ['TypeScript'])
})

test('scope a suffix across a group, stop at a change in experience', () => {
  const list = ['STM32或ESP32', 'JavaScript基础', 'PyTorch入门', '图像标注', ...bus]
  for (const tag of list) {
    assert.deepEqual(mentionedSkills(tag + '我还不会，适合这个岗位吗？', list), [], tag)
  }
  assert.deepEqual(mentionedSkills('C 还没学过，I2C和UART都用过', list), ['I2C','UART'])
  assert.deepEqual(mentionedSkills('想试试图像标注，不会Python', list), [])
})

test('aliases, alternatives, joint requirements and training stay distinct', () => {
  const requirements = ['C语言', 'STM32或ESP32', 'HTML/CSS', 'JavaScript基础', 'ECharts（入组培训）']
  const fit = skillFit(['C','ESP32','HTML','JavaScript'], requirements)
  assert.deepEqual(fit.matched, ['C语言','STM32或ESP32','JavaScript基础'])
  assert.deepEqual(fit.missing, ['HTML/CSS'])
  assert.deepEqual(fit.training, ['ECharts（入组培训）'])
  assert.deepEqual(skillFit(['C++'], ['C语言']).matched, [])
  assert.deepEqual(skillFit(['HTML','CSS'], ['HTML/CSS']).matched, ['HTML/CSS'])
  assert.deepEqual(skillFit(['C语言'], ['C']).matched, ['C'])
})
