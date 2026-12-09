import assert from 'node:assert/strict'
import { test } from 'node:test'
import { weeklyAvailability } from '../live-catalog/availability.js'

const schedules = [
  ['每周三次，每次一小时', 3], ['我每周能抽出两天，每天90分钟', 3],
  ['每天一小时', 7], ['每晚半小时', 3.5], ['周末两天各两小时', 4],
  ['周六和周日各一个半小时', 3], ['工作日每天半小时', 2.5],
  ['工作日每天半小时，周末每天两小时', 6.5],
  ['每周一小时半', 1.5], ['一周一个半小时', 1.5], ['每星期九十分钟', 1.5],
  ['每周1小时30分钟', 1.5], ['每天1小时20分钟', 9.333333],
  ['每周３到５小时', 3, 5], ['每周30分钟到2小时', 0.5, 2],
  ['每周三次，每次30到60分钟', 1.5, 3], ['最多每周三小时', 3, undefined, true],
  ['我只有周末有空，每周三到五小时', 3, 5],
  ['I can spend half an hour a week', 0.5], ['up to four hours per week', 4, undefined, true],
  ['I know Python and have 4 hours per week. I prefer computer vision, but data collection is also fine.', 4, undefined, true],
  ['我每周可用四小时，首选计算机视觉，数据采集也可以。', 4, undefined, true],
  ['I have about 4 hours per week', 4], ['每周四小时', 4],
  ['30 minutes per day', 3.5], ['weekly: 3 hours to 5 hours', 3, 5],
]
for (const [description, low, high, limited = false] of schedules) {
  test(description, () => assert.deepEqual(weeklyAvailability(description),
    { low, ...(high === undefined ? {} : { high }), limited }))
}

for (const description of [
  '想试试做硬件', '周末有空', '周末或者工作日都行', '每月有两小时',
  '每次能投入两小时', '工作日每天半小时或周末每天两小时', '每周三到四天，每天两小时',
  '每周要上课三小时', '每天两小时通勤', '不是每天两小时', '放假每天两小时',
  '不确定每周能用几小时', '每周五到三小时', '三小时后有课', 'I take a 2-hour class',
]) {
  test(description, () => assert.equal(weeklyAvailability(description), undefined))
}
