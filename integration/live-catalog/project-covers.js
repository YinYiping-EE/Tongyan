const coversByDirection = {
  ai: {
    'ai-plant': ['植物识别', '叶片分类', '植物图像', 'plant identification'],
    'ai-sign-language': ['手语', '手势识别', 'sign language'],
    'ai-seat-occupancy': ['座位占用', '空座检测', '自习区视觉检测', 'seat occupancy'],
    'ai-food-recognition': ['菜品识别', '食堂识别', '菜品计价', 'food recognition'],
    'ai-image-restoration': ['旧照片修复', '照片去划痕', 'photo restoration'],
  },
  web: {
    'web-accessibility-map': ['无障碍导览', '无障碍地图', '设施核查', 'accessibility map'],
    'web-campus-events': ['活动报名', '校园活动', '活动聚合', 'campus events'],
    'web-equipment-loan': ['设备借用', '器材借还', '设备借还', 'equipment loan'],
    'web-repair-tickets': ['宿舍报修', '报修工单', 'repair tickets'],
    'web-room-booking': ['教室预约', '场地预约', 'room booking'],
  },
  hardware: {
    'hardware-environment-sensor': ['温湿度采集', '教室环境监测', '环境传感', 'environmental sensor'],
    'hardware-signal-conditioning': ['小信号', '信号调理', '模拟前端', 'signal conditioning'],
    'hardware-power-monitor': ['用电监测', '用电安全监测', '功率监测', '智能插座', 'power monitoring'],
    'hardware-noise-monitor': ['噪声监测', '声级检测', '分贝提示', 'noise monitoring'],
    'hardware-smartcar': ['循迹小车', '智能小车', 'line-following robot'],
    'hardware-low-power': ['低功耗采集', '电池续航测试', 'low-power data logging'],
  },
}

const campusCover = './assets/projects/campus.webp'
const defaults = {
  ai: './assets/projects/covers/ai-default.webp',
  web: './assets/projects/covers/web-default.webp',
  hardware: './assets/projects/covers/hardware-default.webp',
}

function matchingCovers(themes, text) {
  const normalized = text.normalize('NFKC').toLowerCase()
  return Object.keys(themes).filter((key) => themes[key].some((keyword) => normalized.includes(keyword)))
}

export function projectCoverImage(project, { lazy = false } = {}) {
  const { direction, title, summary, goal } = project
  const themes = Object.hasOwn(coversByDirection, direction) ? coversByDirection[direction] : {}
  const titleMatches = matchingCovers(themes, title ?? '')
  const matches = titleMatches.length ? titleMatches : matchingCovers(themes, [summary, goal].join('\n'))
  const fallback = Object.hasOwn(defaults, direction) ? defaults[direction] : campusCover
  const src = matches.length === 1 ? `./assets/projects/covers/${matches[0]}.webp` : fallback
  return `<img src="${src}" alt=""${lazy ? ' loading="lazy"' : ''} decoding="async">`
}
