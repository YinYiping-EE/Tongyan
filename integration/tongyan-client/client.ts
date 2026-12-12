import type * as T from './types.js'
export type * from './types.js'

type Method = 'GET' | 'POST' | 'PUT' | 'DELETE'
type AuthSession = T.Account & { csrf: string }
type RecordId = number
type Transport = (input: string, options: RequestInit) => Promise<Response>

export class TongyanApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly requestId: string | null,
  ) {
    super(message)
    this.name = 'TongyanApiError'
  }
}

function withQuery(path: string, query: object): string {
  const params = new URLSearchParams()
  for (const [key,value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== '') params.set(key,String(value))
  }
  return params.size ? path+'?'+params : path
}

export interface ClientOptions {
  basePath?: string
  fetch?: Transport
}

export function createTongyanClient(options: ClientOptions = {}) {
  const basePath = (options.basePath ?? '/tongyan/api/v1').replace(/\/$/,'')
  const segments = basePath.split('/')
  if (segments.shift() !== '' || !segments.length ||
      segments.some(s => !/^[A-Za-z0-9_-]+$/.test(s))) {
    throw new TypeError('basePath requires a same-origin path.')
  }
  const transport = options.fetch ?? ((url,init) => globalThis.fetch(url,init))
  let session: AuthSession | null = null
  let sessionVersion = 0

  function setSession(next: AuthSession | null) {
    session = next
    sessionVersion++
  }
  function account(): T.Account | null {
    return session ? { username:session.username,is_admin:session.is_admin } : null
  }

  async function receive(method: Method, path: string, body: unknown, signal?: AbortSignal,
    clearOn401 = true, accept = 'application/json') {
    const version = sessionVersion
    const headers: Record<string,string> = { Accept:accept }
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    if (method !== 'GET' && session) headers['X-CSRF-Token'] = session.csrf
    const response = await transport(basePath+path,{
      method,headers,signal,credentials:'same-origin',
      body:body===undefined ? undefined : JSON.stringify(body),
    })
    if (response.status===401 && clearOn401 && version===sessionVersion) setSession(null)
    return response
  }

  async function readJson<Result>(response: Response): Promise<Result> {
    const requestId = response.headers.get('x-request-id')
    if (response.status===204) return undefined as Result

    let payload: unknown
    try {
      payload = await response.json()
    } catch {
      throw new TongyanApiError(response.status,
        response.ok ? 'INVALID_RESPONSE' : 'HTTP_'+response.status,
        response.ok ? '服务返回了无法识别的内容。' : '请求失败，请稍后重试。',requestId)
    }
    if (!response.ok) {
      const error = payload && typeof payload==='object'
        ? payload as Record<string,unknown> : {}
      throw new TongyanApiError(response.status,
        typeof error.code==='string' ? error.code : 'HTTP_'+response.status,
        typeof error.message==='string' ? error.message : '请求失败，请稍后重试。',
        typeof error.request_id==='string' ? error.request_id : requestId)
    }
    return payload as Result
  }

  async function send<Result>(method: Method, path: string, body?: unknown, signal?: AbortSignal, clearOn401 = true) {
    return readJson<Result>(await receive(method,path,body,signal,clearOn401))
  }

  async function streamAnswer(question:string, onUpdate:(event:T.KnowledgeUpdate)=>void, signal?:AbortSignal,
                              articleId?:number, libraryOnly=false, lang='zh', previousTurn?:{question:string;answer:string}) {
    const response = await receive('POST','/knowledge/answer',{
      question, context_article_id:articleId, compose:true, library_only:libraryOnly || undefined,
      allow_general:true, lang, previous_turn:previousTurn,
    },signal,true,'text/event-stream')
    if (!response.ok || !response.headers.get('content-type')?.startsWith('text/event-stream')) {
      return readJson<T.KnowledgeAnswer>(response)
    }

    const requestId = response.headers.get('x-request-id')
    const incomplete = () => new TongyanApiError(502,'ANSWER_INCOMPLETE','回答未完成，请重试。',requestId)
    if (!response.body) throw incomplete()
    const reader = response.body.getReader()
    const decoder = new TextDecoder('utf-8',{fatal:true})
    const items: T.KnowledgeExcerpt[] = []
    let generalAnswer: string | undefined
    let source: Omit<T.KnowledgeExcerpt, 'excerpt'> | null = null
    let pending = ''
    try {
      while (true) {
        const {value,done} = await reader.read()
        if (done) throw incomplete()
        pending += decoder.decode(value,{stream:true})
        let boundary
        while ((boundary = pending.indexOf('\n\n')) !== -1) {
          const frame = pending.slice(0,boundary)
          pending = pending.slice(boundary+2)
          if (frame.startsWith(':')) continue
          const match = /^event: (\w+)\ndata: (.+)$/.exec(frame)
          if (!match || frame.length > 8192) throw incomplete()
          const [, event, raw] = match
          const data = JSON.parse(raw)
          if (!data || typeof data !== 'object') throw incomplete()

          if (event === 'progress' && (data.stage === 'searching' || data.stage === 'extracting' || data.stage === 'answering')) {
            onUpdate({kind:'progress',stage:data.stage})
          } else if (event === 'source' && !source
              && Number.isSafeInteger(data.id) && data.id > 0
              && Number.isSafeInteger(data.revision) && data.revision > 0
              && ['title','source','updated_at'].every(key => typeof data[key] === 'string')
              && Number.isFinite(Date.parse(data.updated_at))) {
            source = data
          } else if (event === 'delta' && source && typeof data.excerpt === 'string' && data.excerpt && items.length < 2) {
            const item = {...source,excerpt:data.excerpt,
              ...(typeof data.summary === 'string' && data.summary.trim() && data.summary.length <= 240 ? {summary:data.summary} : {})}
            items.push(item)
            source = null
            onUpdate({kind:'item',item})
          } else if (event === 'general' && !source && generalAnswer === undefined
              && typeof data.text === 'string' && data.text.trim() && data.text.length <= 600) {
            generalAnswer = data.text
          } else if (event === 'done' && !source) {
            return {items, ...(generalAnswer === undefined ? {} : {general_answer:generalAnswer})}
          } else if (event === 'error') {
            const code = typeof data.code === 'string' ? data.code : 'ANSWER_FAILED'
            throw new TongyanApiError(code === 'HTTP_429' ? 429 : 502,code,'回答未完成，请重试。',requestId)
          } else {
            throw incomplete()
          }
        }
        if (pending.length > 8192) throw incomplete()
      }
    } catch (error) {
      if (error instanceof TongyanApiError || signal?.aborted) throw error
      throw incomplete()
    } finally {
      await reader.cancel().catch(() => {})
      reader.releaseLock()
    }
  }

  async function restoreSession(): Promise<T.Account | null> {
    const version = sessionVersion
    try {
      const restored = await send<AuthSession>('GET','/auth/me')
      if (sessionVersion===version) setSession(restored)
    } catch (e) {
      if (!(e instanceof TongyanApiError && e.status===401)) throw e
    }
    return account()
  }

  return {
    auth: {
      account, restoreSession,
      aiQuota: () => send<T.AiQuota>('GET','/auth/ai-quota'),
      register: (credentials:T.Credentials,invite_code:string) =>
        send<{id:number;username:string}>('POST','/auth/register',{...credentials,invite_code},undefined,false),
      async login(credentials:T.Credentials) {
        const result = await send<AuthSession>('POST','/auth/login',credentials,undefined,false)
        setSession(result)
        return { username:result.username,is_admin:result.is_admin }
      },
      async logout() {
        await send<void>('POST','/auth/logout')
        setSession(null)
      },
      async changePassword(current_password:string, new_password:string) {
        await send<void>('POST','/auth/password',{current_password,new_password})
        setSession(null)
      },
    },
    profile: {
      get: () => send<T.Profile|null>('GET','/me/profile'),
      save: (profile:T.ProfileInput) => send<T.Profile>('PUT','/me/profile',profile),
    },
    actionItems: () => send<T.ActionItems>('GET','/me/action-items'),
    projects: {
      list: (filters:T.ProjectFilters={},signal?:AbortSignal) =>
        send<T.Page<T.Project>>('GET',withQuery('/projects',filters),undefined,signal),
      details: (id:RecordId) => send<T.Project>('GET',`/projects/${id}`),
      mine: () => send<T.Project[]>('GET','/projects/mine'),
      outlineAvailable: () => send<{available:boolean}>('GET','/project-outline/capabilities'),
      generateOutline: (notes:string, declaredRoles:string[], signal?:AbortSignal) =>
        send<T.ProjectOutline>('POST','/project-outline',{notes,declared_roles:declaredRoles},signal),
      create: (project:T.ProjectInput) => send<T.Project>('POST','/projects',project),
      editDraft: (id:RecordId,project:T.ProjectInput,draftToken?:string) =>
        send<T.Project>('PUT',`/projects/${id}`,{...project,draft_token:draftToken}),
      publish: (id:RecordId,draftToken?:string) =>
        send<T.ProjectState>('POST',`/projects/${id}/publish`,draftToken ? {draft_token:draftToken} : undefined),
      revise: (id:RecordId,revision:T.RecruitmentRevisionInput) =>
        send<T.Project>('PUT',`/projects/${id}/recruitment`,revision),
      history: (id:RecordId,page=1) =>
        send<T.Page<T.RecruitmentVersion>>('GET',withQuery(`/projects/${id}/recruitment/history`,{page})),
      recruitmentEvents: (id:RecordId,before?:number) =>
        send<T.RecruitmentEventPage>('GET',withQuery(`/projects/${id}/recruitment/events`,{before})),
      copy: (id:RecordId,dates:T.ProjectDates) => send<T.Project>('POST',`/projects/${id}/copy`,dates),
      status: (id:RecordId,status:Exclude<T.ProjectStatus,'draft'>) =>
        send<T.ProjectState>('POST',`/projects/${id}/recruitment-status`,{status}),
    },
    favorites: {
      list: () => send<T.ItemList<T.Favorite>>('GET','/me/favorites'),
      add: (id:RecordId) => send<void>('PUT',`/me/favorites/${id}`),
      remove: (id:RecordId) => send<void>('DELETE',`/me/favorites/${id}`),
    },
    applications: {
      mine: () => send<T.ItemList<T.Application>>('GET','/me/applications'),
      forProject: (id:RecordId) => send<T.ItemList<T.Application>>('GET',`/projects/${id}/applications`),
      submit: (projectId:RecordId,input:T.ApplicationInput) =>
        send<T.Application>('POST',`/projects/${projectId}/applications`,input),
      withdraw: (id:RecordId) => send<T.ApplicationState>('POST',`/applications/${id}/withdraw`),
      reject: (id:RecordId,reason:string) => send<T.ApplicationState>('POST',`/applications/${id}/reject`,{reason}),
      invite: (id:RecordId) => send<T.Invitation>('POST',`/applications/${id}/invite`),
      accept: (invitationId:RecordId,recruitment_revision:number) =>
        send<{status:'joined';membership:T.Membership}>('POST',`/invitations/${invitationId}/accept`,{recruitment_revision}),
      decline: (invitationId:RecordId,reason:string) =>
        send<T.ApplicationState>('POST',`/invitations/${invitationId}/decline`,{reason}),
    },
    teams: {
      mine: () => send<T.ItemList<T.TeamSummary>>('GET','/me/teams'),
      details: (id:RecordId) => send<T.Team>('GET',`/projects/${id}/team`),
      leave: (id:RecordId) => send<{membership_id:number;status:'ended'}>('POST',`/projects/${id}/team/leave`),
      removeMember: (id:RecordId,membershipId:RecordId) =>
        send<{membership_id:number;status:'ended'}>('POST',`/projects/${id}/team/members/${membershipId}/remove`),
    },
    tasks: {
      list: (projectId:RecordId) =>
        send<T.ItemList<T.TeamTask> & {model_available?:true; risk_explanation_available?:true}>('GET',`/projects/${projectId}/tasks`),
      history: (id:RecordId) => send<T.ItemList<T.TaskEvent>>('GET',`/tasks/${id}/history`),
      explainRisk: (id:RecordId,signal?:AbortSignal) =>
        send<T.TaskRiskExplanation>('POST',`/tasks/${id}/risk-explanation`,undefined,signal),
      create: (projectId:RecordId,task:T.TaskInput) => send<T.TeamTask>('POST',`/projects/${projectId}/tasks`,task),
      createBatch: (projectId:RecordId,requestId:string,tasks:T.BatchTaskInput[]) =>
        send<{task_ids:number[]}>('POST',`/projects/${projectId}/tasks/batch`,{ request_id:requestId, tasks }),
      suggest: (projectId:RecordId,stageGoal:string,signal?:AbortSignal) =>
        send<T.ItemList<T.TaskSuggestion>>('POST',`/projects/${projectId}/tasks/suggest`,{stage_goal:stageGoal},signal),
      edit: (id:RecordId,task:T.TaskInput & {version:number}) => send<T.TeamTask>('PUT',`/tasks/${id}`,task),
      start: (id:RecordId,version:number) => send<T.TeamTask>('POST',`/tasks/${id}/start`,{version}),
      submit: (id:RecordId,version:number,output_url:string) =>
        send<T.TeamTask>('POST',`/tasks/${id}/submit`,{version,output_url}),
      review: (id:RecordId,version:number,decision:'approve'|'return',note:string) =>
        send<T.TeamTask>('POST',`/tasks/${id}/review`,{version,decision,note}),
    },
    resources: {
      list: (projectId:RecordId) => send<T.ItemList<T.Resource>>('GET',`/projects/${projectId}/resources`),
      add: (projectId:RecordId,resource:T.ResourceInput) =>
        send<T.Resource>('POST',`/projects/${projectId}/resources`,resource),
      edit: (id:RecordId,resource:T.ResourceInput & {version:number}) =>
        send<T.Resource>('PUT',`/resources/${id}`,resource),
      reviewLink: (id:RecordId,version:number,status:'working'|'broken') =>
        send<T.Resource>('PUT',`/resources/${id}/link-status`,{version,status}),
    },
    matching: {
      skills: (signal?:AbortSignal) => send<string[]>('GET','/recommendations/skills',undefined,signal),
      recommend: (input:T.MatchInput={},signal?:AbortSignal) =>
        send<T.MatchResult>('POST','/recommendations/rules',input,signal),
      interpret: (description:string, signal?:AbortSignal) =>
        send<T.MatchIntent>('POST','/recommendations/interpret',{description},signal),
      semantic: (input:T.MatchInput & {interests?:string[]}, signal?:AbortSignal) =>
        send<T.MatchResult>('POST','/recommendations/semantic',input,signal),
      preview: (input:T.MatchPreviewInput, signal?:AbortSignal) =>
        send<T.MatchResult>('POST','/recommendations/preview',input,signal),
      coverage: (id:RecordId) => send<T.TeamCoverage>('GET',`/projects/${id}/coverage`),
      explainCoverage: (id:RecordId, signal?:AbortSignal) =>
        send<T.TeamCoverageExplanation>('POST',`/projects/${id}/coverage/explanation`,undefined,signal),
    },
    clubs: {
      list: (filters:{direction?:string;q?:string;page?:number}={}) =>
        send<T.Page<T.PublicClub>>('GET',withQuery('/clubs',filters)),
      details: (id:RecordId) => send<T.ClubDetail>('GET',`/clubs/${id}`),
      mine: () => send<T.ItemList<T.Club>>('GET','/me/clubs'),
      edit: (id:RecordId,club:T.ClubInput) => send<T.Club>('PUT',`/clubs/${id}`,club),
    },
    knowledge: {
      search: (question: string, projectId: number | null, signal?: AbortSignal,
               contextProjectId?: number, articleId?: number, contextRoleId?: number, libraryOnly=false, allowGeneral=false) =>
        send<T.KnowledgeResult>('POST','/knowledge/search',{
          question, project_id: projectId, context_project_id: contextProjectId, context_article_id: articleId,
          context_role_id: contextRoleId, library_only: libraryOnly || undefined, allow_general: allowGeneral || undefined,
        },signal),
      answer: (question: string, signal?: AbortSignal, articleId?: number) =>
        send<T.ItemList<T.KnowledgeExcerpt>>('POST','/knowledge/answer',{question,context_article_id:articleId},signal),
      streamAnswer,
    },
    articles: {
      list: (filters:{direction?:string;stage?:string;q?:string;page?:number}={}) =>
        send<T.Page<T.ArticleSummary>>('GET',withQuery('/articles',filters)),
      details: (id:RecordId, signal?: AbortSignal) => send<T.ArticleDetail>('GET',`/articles/${id}`,undefined,signal),
      search: (question: string, signal?: AbortSignal) =>
        send<T.ItemList<T.ArticleExcerpt>>('POST','/articles/search',{question},signal),
      create: (article:T.ArticleInput) => send<T.ArticleVersion>('POST','/articles',article),
      newVersion: (id:RecordId,article:T.ArticleInput) =>
        send<T.ArticleVersion>('POST',`/articles/${id}/versions`,article),
      mine: () => send<T.ItemList<T.MyArticleVersion>>('GET','/me/articles'),
      myVersion: (id:RecordId) => send<T.ArticleVersion>('GET',`/me/article-versions/${id}`),
      editVersion: (id:RecordId,article:T.ArticleInput) =>
        send<T.ArticleVersion>('PUT',`/article-versions/${id}`,article),
      submitVersion: (id:RecordId) => send<T.ArticleVersion>('POST',`/article-versions/${id}/submit`),
    },
    feedback: {
      submit: (feedback:T.FeedbackInput) => send<T.Feedback>('POST','/feedback',feedback),
      mine: (page=1) => send<T.Page<T.MyFeedback>>('GET',withQuery('/me/feedback',{page})),
      notices: () => send<T.ItemList<T.ModerationNotice>>('GET','/me/moderation-notices'),
    },
    admin: {
      users: (filters: T.AdminListFilter<T.AdminUserState> = {}) =>
        send<T.Page<T.AdminUser>>('GET',withQuery('/admin/users',filters)),
      user: (id: RecordId) => send<T.AdminUserDetail>('GET',`/admin/users/${id}`),
      editUser: (id: RecordId, data: T.AdminAccountEdit) =>
        send<void>('PUT',`/admin/users/${id}`,data),
      editQuota: (id: RecordId, data: T.AdminQuotaEdit) =>
        send<void>('PUT',`/admin/users/${id}/ai-quota`,data),
      accountStatus: (id: RecordId, suspended: boolean) =>
        send<void>('PUT',`/admin/users/${id}/status`,{suspended}),
      projects: (filters: T.AdminListFilter<T.AdminProjectState> = {}) =>
        send<T.Page<T.AdminProject>>('GET',withQuery('/admin/projects',filters)),
      project: (id: RecordId) => send<T.AdminProjectDetail>('GET',`/admin/projects/${id}`),
      editProject: (id: RecordId, data: T.AdminProjectEdit) =>
        send<void>('PUT',`/admin/projects/${id}`,data),
      articles: (filters: T.AdminListFilter<T.AdminArticleState> = {}) =>
        send<T.Page<T.AdminArticle>>('GET',withQuery('/admin/articles',filters)),
      article: (id: RecordId) => send<T.AdminArticleDetail>('GET',`/admin/articles/${id}`),
      editArticle: (id: RecordId, data: T.AdminArticleEdit) =>
        send<void>('PUT',`/admin/articles/${id}`,data),
      clubs: () => send<T.ItemList<T.AdminClub>>('GET','/admin/clubs'),
      createClub: (club:T.ClubInput) => send<T.Club>('POST','/admin/clubs',club),
      clubStatus: (id:RecordId,active:boolean) =>
        send<{id:number;active:boolean}>('PUT',`/admin/clubs/${id}/status`,{active}),
      addManager: (id:RecordId,username:string) =>
        send<void>('PUT',`/admin/clubs/${id}/managers`,{username}),
      removeManager: (id:RecordId,username:string) =>
        send<void>('DELETE',`/admin/clubs/${id}/managers/${encodeURIComponent(username)}`),
      reviewQueue: (page=1) =>
        send<T.Page<T.ArticleVersion & {author_id:number}>>('GET',withQuery('/admin/article-versions',{page})),
      reviewArticle: (id:RecordId,decision:'publish'|'return',note:string) =>
        send<T.ArticleVersion>('POST',`/article-versions/${id}/review`,{decision,note}),
      feedback: (status:T.FeedbackStatus='open',page=1) =>
        send<T.Page<T.Feedback & {project_title:string|null;article_title:string|null}>>(
          'GET',withQuery('/admin/feedback',{status,page})),
      resolveFeedback: (id:RecordId,action:T.FeedbackAction,resolution:string) =>
        send<T.Feedback>('POST',`/admin/feedback/${id}/resolve`,{action,resolution}),
      hideProject: (id:RecordId) => send<void>('POST',`/admin/projects/${id}/hide`),
      hideArticle: (id:RecordId) => send<void>('POST',`/admin/articles/${id}/hide`),
      restoreProject: (id:RecordId) => send<void>('POST',`/admin/projects/${id}/restore`),
      restoreArticle: (id:RecordId) => send<void>('POST',`/admin/articles/${id}/restore`),
      audit: (page=1) => send<T.Page<T.AuditRecord>>('GET',withQuery('/admin/audit',{page})),
      issueInvite: () => send<{invite_code:string}>('POST','/admin/signup-codes'),
    },
  }
}
