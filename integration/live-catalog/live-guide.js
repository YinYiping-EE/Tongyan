import { drawPage, pageLink, setupPage, t } from './live-ui.js'
import { guideTopics } from './guide-content.js'

const root = document.querySelector('#work-root')

function section({ id, title, steps, links }) {
  return `<section class="work-panel" id="${id}">
    <h2>${t(...title)}</h2>
    <ol class="plain-list guide-steps">${steps.map(([, zh, en]) => `<li>${t(zh, en)}</li>`).join('')}</ol>
    <div class="work-shortcuts">${links.map(([page, zh, en, params]) => pageLink(page, t(zh, en), params)).join('')}</div>
  </section>`
}

function draw() {
  drawPage(root, t('试用指南', 'Pilot guide'), `<div class="work-single">${guideTopics.map(section).join('')}</div>`)
}

setupPage(root, draw)
draw()
document.getElementById(location.hash.slice(1))?.scrollIntoView()
