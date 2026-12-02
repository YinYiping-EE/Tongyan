const week = '(?:每(?:个)?(?:周|星期|礼拜)|一(?:周|星期)|这周|本周)'
const weeklyEnglish = '(?:per week|a week|each week|every week|weekly)'
const perDay = '(?:每天|每日|每晚|一天|各)'
const words = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve']
const chinese = '[零一二两三四五六七八九十百]+'
const number = `(?:-?\\d+(?:\\.\\d+)?|${chinese}|half|半|${words.join('|')})`
const unit = '(?:小时|钟头|分钟|hours?\\b|hrs?\\b|h\\b|minutes?\\b|mins?\\b)'
const amount = `(${number})\\s*(个?半)?\\s*(?:个|an\\s+)?\\s*`
const amounts = new RegExp(`(?<![a-z0-9.])${amount}(?:(${unit})?\\s*(?:[-–~至到]|to)\\s*${amount})?(${unit})(半)?`, 'gi')
const modifiers = '(?:(?:我|至少|最多|不超过|不多于|至多|只有|只剩|只能|大约|大概|约|可以|能够|能|可|想|投入|参与|安排|拿出|腾出|抽出|空闲|有|合计|总共|一共|总计|共计|总|共)\\s*)*'
const periodEnd = `\\s*[:：]?\\s*${modifiers}$`
const weeklyPrefix = new RegExp(`${week}${periodEnd}|\\b${weeklyEnglish}\\s*(?:availability\\s*)?[:：]?\\s*$`, 'i')
const weeklySuffix = new RegExp(`^\\s*(?:/\\s*(?:周|week\\b|wk\\b)|${weeklyEnglish}\\b)`, 'i')
const sessions = new RegExp(`${week}\\s*${modifiers}(${number})\\s*(?:次|天)\\s*[,，、]?\\s*(?:每次|一次|每天|每日|各)${periodEnd}`, 'i')
const weekend = '(?:周末(?:两天|两日)?|(?:周六|星期六)(?:和|与|、|及|到|至)(?:周日|周天|星期日|星期天))'
const weekdays = '(?:工作日|周一(?:至|到)周五)'
const dayPrefix = new RegExp(`(?:(${weekend}|${weekdays})\\s*[,，]?\\s*)?(${perDay})${periodEnd}`)
const weekdayScope = new RegExp(weekdays)
const dailySuffix = /^\s*(?:\/\s*[天日]|(?:per day|a day|daily)\b)/i
const scheduleHint = new RegExp(`${week}|${weekend}|${weekdays}|每天|每日|每晚|每月|/\\s*[周日天月]|\\b(?:${weeklyEnglish}|daily|monthly|per day|a day|per month|a month)\\b|/\\s*(?:week|wk)\\b`, 'i')
const hardLimit = /只有|只能|最多|不超过|不多于|至多|上限|\b(?:only|at most|up to)\b/i

export function mentionsSchedule(description) {
  return scheduleHint.test(description)
}

function numeric(word) {
  if (word === '半' || word === 'half') return 0.5
  if (/^-?\d/.test(word)) return Number(word)
  if (words.includes(word)) return words.indexOf(word)
  const digits = '零一二三四五六七八九'
  let value = 0
  let current = 0
  for (const char of word.replaceAll('两', '二')) {
    if (char === '十' || char === '百') {
      value += (current || 1) * (char === '十' ? 10 : 100)
      current = 0
    } else current = digits.indexOf(char)
  }
  return value + current
}

function asHours(word, half, unitName, multiplier) {
  const value = numeric(word) + (half ? 0.5 : 0)
  return Number((value * multiplier / (/^(?:分钟|min)/i.test(unitName) ? 60 : 1)).toFixed(6))
}

function frequency(before, after) {
  const repeated = sessions.exec(before)
  if (repeated) {
    const count = numeric(repeated[1])
    return Number.isInteger(count) && count > 0 ? { count, prefix: repeated[0] } : null
  }
  const daily = dayPrefix.exec(before)
  if (daily) {
    if (daily[1]) {
      const workdays = weekdayScope.test(daily[1])
      return { count: workdays ? 5 : 2, scope: workdays ? 'weekdays' : 'weekend', prefix: daily[0] }
    }
    if (daily[2] === '各' || daily[2] === '一天') return null
    // A bare daily rate cannot resolve a preceding, unrecognised day schedule.
    if (/(?:周[一二三四五六日天末]|星期[一二三四五六日天]|[天次日][,，、]?|假期|寒假|暑假|放假|有空时)\s*$/.test(before.slice(0, daily.index))) return null
    return { count: 7, prefix: daily[0] }
  }
  const weekly = weeklyPrefix.exec(before)
  if (weekly || weeklySuffix.test(after)) return { count: 1, prefix: weekly?.[0] ?? '' }
  if (dailySuffix.test(after)) return { count: 7, prefix: '' }
  return null
}

function scheduledTime(description, match) {
  const [phrase, first, halfFirst, firstUnit, last, halfLast, endUnit, trailingHalf] = match
  const before = description.slice(0, match.index)
  const after = description.slice(match.index + phrase.length)
  if (/^\s*的?(?:课|通勤|路程|睡眠|睡觉|车程)/.test(after)) return undefined
  const period = frequency(before, after)
  if (!period) return undefined
  const lead = before.slice(0, before.length - period.prefix.length)
  if (/(?:不是|并非|无法|不能|没法)\s*$/.test(lead)) return undefined
  const low = asHours(first, halfFirst || (!last && trailingHalf), firstUnit ?? endUnit, period.count)
  const high = last ? asHours(last, halfLast || trailingHalf, endUnit, period.count) : undefined
  if (high !== undefined && (high < low || high > 40)) return undefined
  const limited = hardLimit.test(period.prefix) || /(?:only|at most|up to)\s*$/i.test(before)
    || /(?:只有|只能|最多|不超过|不多于|至多)\s*$/.test(lead)
    || /^\s*(?:以内|封顶|为上限)/.test(after)
  return { low, ...(high === undefined ? {} : { high }), limited, days: period.count, scope: period.scope }
}

export function weeklyAvailability(input) {
  const description = input.normalize('NFKC').toLowerCase()
  if (/不能投入|没有时间|不确定|\b(?:cannot|can't|not sure)\b/i.test(description)) return undefined
  const times = [...description.matchAll(amounts)]
  if (times.length < 1 || times.length > 2) return undefined
  const first = scheduledTime(description, times[0])
  if (!first) return undefined
  const { low, high, limited } = first
  if (times.length === 1) return { low, ...(high === undefined ? {} : { high }), limited }
  const second = times[1]
  const between = description.slice(times[0].index + times[0][0].length, second.index)
  // Adjacent hours and minutes describe one duration with the same frequency.
  const [, minuteAmount, , , minuteEnd, , minuteUnit] = second
  if (/^(?:小时|钟头|h)/.test(times[0][6]) && /^(?:分钟|min)/.test(minuteUnit)
      && high === undefined && !minuteEnd && /^\s*(?:零|又|and)?\s*$/.test(between)) {
    const minutes = numeric(minuteAmount)
    if (minutes >= 0 && minutes < 60) return { low: low + asHours(minuteAmount, false, minuteUnit, first.days), limited }
  }
  // Add disjoint weekday and weekend schedules only when both are explicit.
  const next = scheduledTime(description, second)
  if (!next || /或者|或是|还是|或|\bor\b/.test(between)) return undefined
  if (!first.scope || !next.scope || first.scope === next.scope) return undefined
  const upper = (high ?? low) + (next.high ?? next.low)
  const total = low + next.low
  return { low: total, ...(upper > total ? { high: upper } : {}), limited: limited && next.limited }
}
