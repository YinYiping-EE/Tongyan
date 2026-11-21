import assert from 'node:assert/strict'
import { randomBytes } from 'node:crypto'
import { createTongyanClient, TongyanApiError } from '../../dist/tongyan-client/client.js'

const origin = process.argv[2] ?? 'http://127.0.0.1:8006'
const target = new URL(origin)
if (!['127.0.0.1','localhost','[::1]'].includes(target.hostname)) {
  throw new Error('Use a local API and an isolated database for this write test.')
}
const basePath = process.env.TONGYAN_CLIENT_BASE_PATH ?? '/tongyan/api/v1'

// Node fetch has no browser cookie jar. Emulate it for these same-origin integration calls.
function isolatedClient() {
  let cookie = ''
  return createTongyanClient({basePath, fetch: async (path,init) => {
    const headers = new Headers(init.headers)
    headers.set('Origin',target.origin)
    if (cookie) headers.set('Cookie',cookie)
    const response = await fetch(new URL(path,target), {...init,headers})
    const changed = response.headers.getSetCookie().find(value => value.startsWith('tongyan_session='))
    if (changed) cookie = changed.startsWith('tongyan_session=;') ? '' : changed.split(';')[0]
    return response
  }})
}

async function signUp(client, invite, prefix) {
  assert(invite, 'Each test account needs a fresh invite code.')
  const credentials = {username:prefix+randomBytes(5).toString('hex'),
    password:randomBytes(16).toString('hex')+'a1'}
  const registered = await client.auth.register(credentials,invite)
  const next = await client.auth.login(credentials)
  assert.equal(next.username,registered.username)
  assert.equal('csrf' in next,false)
  assert.equal((await client.auth.restoreSession()).username,next.username)
}

const owner = isolatedClient(), student = isolatedClient()
assert.throws(() => createTongyanClient({basePath:'//example.org/api'}), TypeError)
assert.equal(await student.auth.restoreSession(),null)

const gateway = createTongyanClient({fetch:async () => new Response('<html>gateway error</html>', {status:502})})
await assert.rejects(gateway.projects.list(), e => e instanceof TongyanApiError && e.code === 'HTTP_502')

await signUp(owner,process.env.TONGYAN_CLIENT_OWNER_CODE,'sdkowner')
await signUp(student,process.env.TONGYAN_CLIENT_STUDENT_CODE,'sdkstudent')
const title = '前端联调图像练习 ' + randomBytes(3).toString('hex')
const at = days => new Date(Date.now()+days*86400000).toISOString()
const draft = await owner.projects.create({
  title,direction:'ai',category:'学生科研',goal:'熟悉校园图像标注流程',expected_output:'标注与复核清单',
  starts_at:at(3),ends_at:at(31),deadline:at(2),
  roles:[{name:'图像复核',capacity:1,min_hours:4,accepts_beginners:true,
    prerequisites:'会读懂 Python 循环',responsibilities:'核对标注编号',required_skills:['Python']}],
})
await assert.rejects(student.projects.details(draft.id),e => e instanceof TongyanApiError && e.status===404)
await owner.projects.publish(draft.id)
const published = await student.projects.list({q:title,direction:'ai',beginners:true,max_hours:4})
assert.equal(published.items[0]?.roles[0].id,draft.roles[0].id)
await student.profile.save({display_name:'前端联调学生',skills:['Python'],interest:'ai',weekly_hours:4})
const matches = await student.matching.recommend({beginners:true})
assert(matches.items.some(item => item.project_id===draft.id && item.matched_skills.includes('Python')))
await student.favorites.add(draft.id)
assert.equal((await student.favorites.list()).items[0].project_id,draft.id)

const submitted = await student.applications.submit(draft.id,{
  role_id:draft.roles[0].id,weekly_hours:4,intent:'我愿意每周投入四小时，从核对样本编号和标注记录开始。',
})
const ownerEntries = await owner.applications.forProject(draft.id)
assert(ownerEntries.items.some(item => item.id===submitted.id && item.status==='pending_review'))
const invitation = await owner.applications.invite(submitted.id)
const pending = (await student.applications.mine()).items.find(item => item.id===submitted.id)
assert.equal(pending.invitation_id,invitation.id)
const joined = await student.applications.accept(pending.invitation_id,pending.current_recruitment_revision)
assert.equal(joined.status,'joined')
assert.equal((await student.projects.details(draft.id)).roles[0].remaining_capacity,0)
assert.equal((await student.teams.details(draft.id)).members.length,2)
const coverage = await owner.matching.coverage(draft.id)
assert(coverage.covered_skills.includes('python'))

let task = await owner.tasks.create(draft.id,{title:'检查样本编号',deliverable:'核对清单',
  criteria:'编号完整',deadline:at(6),assignee_membership_id:joined.membership.id})
task = await student.tasks.start(task.id,task.version)
task = await student.tasks.submit(task.id,task.version,'https://example.com/report')
task = await owner.tasks.review(task.id,task.version,'approve','编号已核对')
assert.equal(task.status,'completed')
assert.equal((await student.tasks.history(task.id)).items.at(-1).after_state.status,'completed')
const resource = await student.resources.add(draft.id,{name:'编号规范',description:'联调用材料',
  url:'https://example.com/spec'})
assert.equal((await owner.resources.list(draft.id)).items[0].id,resource.id)
await student.auth.logout()
assert.equal(student.auth.account(),null)
await assert.rejects(student.teams.details(draft.id),e => e instanceof TongyanApiError && e.status===401)
assert.equal(await student.auth.restoreSession(),null)
console.log('PASS: TypeScript client against live API, including two-account team formation and task review')
