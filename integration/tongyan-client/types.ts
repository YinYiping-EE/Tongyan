export interface ItemList<T> { items: T[] }
export interface Page<T> extends ItemList<T> { has_more: boolean }

export interface Account {
  username: string
  is_admin: boolean
}

export interface AiQuota {
  used: number
  limit: number
  remaining: number
  resets_at: string
}

export interface ActionItems {
  invitations: { id:number; title:string; role_name:string; expires_at:string; confirmation_deadline?:string }[]
  reviews: { project_id:number; title:string; pending_count:number; first_application_id:number }[]
  tasks: { id:number; project_id:number; title:string; project_title:string|null; deadline:string;
    action:'work' | 'review' | 'assign' }[]
}

export interface Credentials { username: string; password: string }

interface ProfileDetails {
  display_name: string
  skills: string[]
  interest: string
  weekly_hours: number
  preferred_roles?: string[]
  experience?: string
}
export interface ProfileInput extends ProfileDetails {
  contact?: string | null
  share_contact?: boolean
}
export interface Profile extends Required<ProfileDetails> {
  contact: string | null
  share_contact: boolean
  user_id: number
  updated_at: string
}

export type ProjectStatus = 'draft' | 'published' | 'paused' | 'ended'
export type ProjectFilterStatus = Exclude<ProjectStatus,'draft'> | 'closed' | 'full' | 'all'
export interface ProjectFilters {
  direction?: string
  category?: string
  q?: string
  skill?: string
  beginners?: boolean
  max_hours?: number
  status?: ProjectFilterStatus
  page?: number
}

export interface RoleInput {
  name: string
  capacity: number
  min_hours: number
  accepts_beginners: boolean
  prerequisites: string
  responsibilities: string
  required_skills?: string[]
}
export interface ManagedRoleInput extends RoleInput {
  id?: number
  is_open: boolean
}
export interface Role extends Required<ManagedRoleInput> {
  project_id: number
  remaining_capacity: number
}

export interface ProjectDates {
  starts_at: string
  ends_at: string
  deadline: string
  club_id?: number | null
}
export interface ProjectInput extends ProjectDates {
  title: string
  direction: string
  category: string
  summary?: string
  goal: string
  expected_output: string
  roles: RoleInput[]
}
export interface ProjectOutline {
  fields: Partial<Pick<ProjectInput, 'title' | 'summary' | 'goal' | 'expected_output'>>
  roles: (Pick<RoleInput, 'name'> & Partial<Pick<RoleInput, 'prerequisites' | 'responsibilities' | 'required_skills'>>)[]
  stages: {title:string; deliverable:string}[]
}
export interface RecruitmentRevisionInput extends Omit<ProjectInput,'roles'> {
  revision: number
  roles: ManagedRoleInput[]
}
export interface Project extends Omit<ProjectInput,'roles'|'club_id'|'summary'> {
  id: number
  owner_id: number
  club_id: number | null
  summary: string | null
  status: ProjectStatus
  hidden_at: string | null
  recruitment_revision: number
  draft_token?: string
  roles: Role[]
}
export interface ProjectState { id: number; status: ProjectStatus }
export interface RecruitmentVersion {
  project_id: number
  revision: number
  actor_id: number
  terms: Omit<Project,'status'|'hidden_at'|'roles'|'summary'> & {
    summary?: string | null
    roles: Omit<Role,'remaining_capacity'>[]
  }
  created_at: string
}
export interface RecruitmentEvent {
  id: number
  actor_id: number
  application_id: number | null
  action: string
  created_at: string
}
export interface RecruitmentEventPage extends ItemList<RecruitmentEvent> {
  next_before: number | null
}

export interface Favorite {
  project_id: number
  title: string | null
  created_at: string
  status: Exclude<ProjectStatus,'draft'> | 'closed' | 'full' | 'unavailable'
}

export interface ApplicationInput { role_id: number; intent: string; weekly_hours: number }
export type ApplicationStatus =
  'pending_review' | 'awaiting_confirmation' | 'joined' | 'rejected' | 'withdrawn' | 'expired'
export interface Application extends ApplicationInput {
  id: number
  project_id: number
  project_title: string | null
  role_name: string
  applicant_id: number
  profile_snapshot: ProfileDetails
  status: ApplicationStatus
  reason: string | null
  created_at: string
  updated_at: string
  recruitment_revision: number
  current_recruitment_revision: number
  invitation_id: number | null
  invitation_expires_at: string | null
  confirmation_deadline?: string | null
  invitation_recruitment_revision: number | null
  recruitment_changed: boolean
  membership_active: boolean
}
export interface ApplicationState { id: number; status: ApplicationStatus }
export interface Invitation {
  id: number
  application_id: number
  sender_id: number
  recruitment_revision: number
  created_at: string
  expires_at: string
  confirmation_deadline?: string
  responded_at: string | null
  status: 'awaiting_confirmation'
}
export interface Membership {
  id: number
  project_id: number
  user_id: number
  role_id: number | null
  application_id: number | null
  invitation_id: number | null
  accepted_recruitment_revision: number | null
  joined_at: string
  left_at: string | null
}
export interface TeamSummary {
  membership_id: number
  project_id: number
  role_id: number | null
  status: ProjectStatus
  title: string | null
  is_owner: boolean
}
export interface Team {
  project_id: number
  members: (Pick<Membership,'id'|'user_id'|'role_id'|'joined_at'> & { display_name: string; contact: string | null })[]
}

export type TaskStatus = 'todo' | 'in_progress' | 'awaiting_review' | 'completed'
export interface TaskInput {
  title: string
  deliverable: string
  criteria: string
  deadline: string
  assignee_membership_id: number
  prerequisite_ids?: number[]
}
export interface BatchTaskInput extends TaskInput {
  draft_id: number
  draft_prerequisites: number[]
}
export interface TaskSuggestion extends Omit<BatchTaskInput, 'assignee_membership_id' | 'deadline'> {
  assignee_membership_id: number | null
  deadline: string | null
}
export interface TaskSnapshot extends Omit<Required<TaskInput>,'assignee_membership_id'> {
  id: number
  project_id: number
  assignee_membership_id: number | null
  status: TaskStatus
  output_url: string | null
  version: number
  created_at: string
  updated_at: string
}
export interface TeamTask extends TaskSnapshot {
  overdue: boolean
  needs_reassignment: boolean
  unfinished_prerequisite_ids: number[]
}
export interface TaskRiskExplanation {
  task_id: number
  version: number
  recommendations: {
    task_id: number
    action: 'review_submission' | 'assign_owner' | 'confirm_progress' | 'split_deliverable'
      | 'review_prerequisite' | 'advance_prerequisite'
  }[]
}
export interface TaskEvent {
  id: number
  task_id: number
  actor_id: number
  action: string
  before_state: TaskSnapshot | null
  after_state: TaskSnapshot
  note: string | null
  created_at: string
}
export interface ResourceInput { name: string; url: string; description: string }
export type ResourceLinkStatus = 'unchecked' | 'reported' | 'working' | 'broken'
export interface Resource extends ResourceInput {
  id: number
  project_id: number
  author_id: number
  version: number
  link_status: ResourceLinkStatus
  updated_at: string
}

export interface MatchInput {
  skills?: string[]
  directions?: string[]
  weekly_hours?: number | null
  beginners?: boolean
  limit_directions?: boolean
  flexible?: boolean
  limit_hours?: boolean
  description?: string
}
export type MatchPreviewInput = MatchInput
export interface MatchIntent {
  skills: string[]
  directions: ('ai' | 'web' | 'hardware')[]
  interests: string[]
  beginners: boolean
}
export interface SourceArticle {
  id: number
  title: string
  direction: string
  stage: string
  revision: number
  source: string
  source_url: string | null
  updated_at: string
}
export interface MatchResult {
  method: string
  weekly_hours: number | null
  model_available?: true
  low_confidence?: boolean
  items: {
    project_id: number
    title: string
    direction: string
    deadline: string
    recruitment_revision: number
    terms_updated_at: string | null
    role_id: number
    role_name: string
    min_hours: number
    accepts_beginners: boolean
    remaining_capacity: number
    prerequisites: string
    responsibilities: string
    matched_skills: string[]
    training_skills: string[]
    missing_skills: string[]
    coverage: number
    direction_overlap: number
    score: number
    skill_points?: number
    direction_points?: number
    time_points?: number
    ranking_score?: number
    preference_rank?: 1 | 2
    matched_preference?: string
    semantic_similarity?: number
    semantic_score?: number
    preparation_articles: SourceArticle[]
  }[]
}
export interface TeamCoverage {
  method: string
  model_available?: boolean
  project_id: number
  recruitment_revision: number
  required_skills: string[]
  covered_skills: string[]
  missing_skills: string[]
  search_limited: boolean
  candidates_without_skills: number
  members: { id: number; role_id: number | null; user_id: number; display_name: string; skills: string[] }[]
  roles: Pick<Role,'id'|'name'|'is_open'|'min_hours'|'required_skills'|'remaining_capacity'>[]
  groups: {
    feasible: boolean
    covered_skills: string[]
    missing_skills: string[]
    candidates: {
      application_id: number
      user_id: number
      role_id: number
      weekly_hours: number
      display_name: string | null
      skills: string[]
      application_status: 'pending_review' | 'awaiting_confirmation'
    }[]
  }[]
}
export interface TeamCoverageExplanation {
  coverage: TeamCoverage
  changed: boolean
  explanations: {
    group_index: number
    highlights: {application_id:number; skill:string; unique_to_candidate:boolean; check:'sample'|'experience'}[]
    next_gap: string | null
    role_ids: number[]
  }[]
}

export interface ClubInput {
  name: string
  description: string
  direction: string
  activities?: { name: string; link: string; description?: string }[]
}
export interface PublicClub extends Required<ClubInput> {
  id: number
  updated_by: number
  updated_at: string
}
export interface Club extends PublicClub { active: boolean }
export interface ClubDetail extends Club {
  projects: Pick<Project,'id'|'title'|'direction'|'status'|'deadline'>[]
}
export interface AdminClub extends Club { managers: string[] }

export interface ArticleInput {
  title: string
  direction: string
  stage: string
  body: string
  source: string
  source_url?: string | null
  authorization: string
}
export interface ArticleSummary extends SourceArticle {
  author_id: number
  author_name: string
  authorization: string
}
export interface ArticleDetail extends ArticleSummary { body: string }
export interface ArticleExcerpt extends ArticleSummary { excerpt: string }
export type KnowledgeExcerpt = Pick<SourceArticle, 'id' | 'revision' | 'title' | 'source' | 'updated_at'>
  & { excerpt: string; summary?: string }
export interface KnowledgeAnswer extends ItemList<KnowledgeExcerpt> { general_answer?: string }
export type KnowledgeUpdate = {kind:'progress'; stage:'searching'|'extracting'|'answering'}
  | {kind:'item'; item:KnowledgeExcerpt}
export interface RecruitmentFacts {
  id: number
  direction: string
  title: string
  goal: string
  deadline: string
  recruitment_revision: number
  recruitment_status: Exclude<ProjectFilterStatus, 'all'>
  terms_updated_at: string | null
  checked_at: string
  roles: Pick<Role, 'id' | 'name' | 'min_hours' | 'is_open' | 'remaining_capacity' | 'accepts_beginners' | 'prerequisites' | 'responsibilities' | 'required_skills'>[]
}
export type KnowledgeResult = { kind: 'recruitment'; project: RecruitmentFacts; role_ids?: number[]; guidance?: { learning: boolean; fit: boolean } }
  | { kind: 'projects'; items: Pick<RecruitmentFacts, 'id' | 'title'>[] }
  | { kind: 'articles'; items: ArticleExcerpt[]; model_available?: true; article_context?: Pick<SourceArticle, 'id' | 'title' | 'revision'>;
      article_context_unavailable?: true; context_unavailable?: true }
  | { kind: 'unavailable'; context_unavailable?: true; article_context_unavailable?: true }
export type ArticleStatus = 'draft' | 'in_review' | 'published' | 'returned' | 'superseded'
export interface ArticleVersionStub {
  id: number
  article_id: number
  revision: number
  title: string
  status: ArticleStatus
  review_note: string | null
  updated_at: string
}
export interface ArticleVersion extends ArticleVersionStub, Required<ArticleInput> {
  reviewer_id: number | null
  created_at: string
}
export interface MyArticleVersion extends ArticleVersionStub {
  published_version_id: number | null
  hidden_at: string | null
}

export type AdminUserState = 'active' | 'suspended' | 'admin'
export type AdminProjectState = Exclude<ProjectFilterStatus, 'all'> | 'draft' | 'hidden'
export type AdminArticleState = 'draft' | 'in_review' | 'published' | 'returned' | 'hidden'
export interface AdminListFilter<State> { status?: State | 'all'; q?: string; page?: number }
export interface AdminUser {
  id: number
  username: string
  is_admin: boolean
  display_name: string | null
  suspended_at: string | null
  state: AdminUserState
  ai_daily_limit: number | null
  ai_used: number
  ai_limit: number
}
export interface AdminUserDetail extends AdminUser {
  profile: Profile | null
  ai_default: number
  usage_date: string
}
export interface AdminAccountEdit {
  username: string
  expected_username: string
  profile?: ProfileInput
  profile_updated_at: string | null
}
export interface AdminQuotaEdit {
  daily_limit: number | null
  expected_limit: number | null
  used?: number
  expected_used?: number
  usage_date?: string
}
export interface AdminProject {
  id: number
  title: string
  owner_id: number
  owner_name: string
  direction: string
  category: string
  deadline: string
  hidden_at: string | null
  state: AdminProjectState
  recruitment_state: Exclude<AdminProjectState, 'hidden'>
}
export interface AdminProjectDetail extends AdminProject {
  summary: string | null
  goal: string
  expected_output: string
  starts_at: string
  ends_at: string
  roles: Role[]
  club_id: number | null
  status: ProjectStatus
  recruitment_revision: number
  draft_token: string | null
}
export interface AdminProjectEdit extends Omit<RecruitmentRevisionInput, 'summary'> {
  summary: string | null
  status: ProjectStatus
  expected_status: ProjectStatus
  draft_token: string | null
}
export interface AdminArticle {
  id: number
  author_id: number
  author_name: string
  title: string | null
  direction: string | null
  hidden_at: string | null
  published_version_id: number | null
  pending_version_id: number | null
  latest_version_id: number | null
  updated_at: string
  state: AdminArticleState
}
export interface AdminArticleDetail extends AdminArticle {
  versions: (Omit<ArticleVersion, 'article_id' | 'reviewer_id' | 'created_at'> & { source_url: string | null })[]
}
export interface AdminArticleEdit {
  content: ArticleInput
  version_id: number
  latest_version_id: number
  published_version_id: number | null
  version_updated_at: string
  decision: 'draft' | 'publish'
}

export type FeedbackTarget = 'project' | 'article' | 'resource'
export type FeedbackCategory = 'outdated' | 'incorrect' | 'inappropriate' | 'broken_link' | 'other'
export type FeedbackAction = 'close' | 'request_changes' | 'hide'
export type FeedbackStatus = 'open' | 'resolved'
export interface FeedbackInput {
  target_type: FeedbackTarget
  target_id: number
  category: FeedbackCategory
  description: string
  resource_version?: number
}
export interface Feedback {
  id: number
  author_id: number
  project_id: number | null
  article_id: number | null
  resource_id: number | null
  category: FeedbackCategory
  description: string
  status: FeedbackStatus
  resolution_action: FeedbackAction | null
  resolution: string | null
  handled_by: number | null
  handled_at: string | null
  created_at: string
}
export interface FeedbackTargetNames {
  project_title: string | null
  article_title: string | null
  resource_name: string | null
}
export type MyFeedback = Feedback & FeedbackTargetNames
export type ModerationNotice = FeedbackTargetNames &
  Pick<Feedback,'id'|'project_id'|'article_id'|'resource_id'|'resolution_action'|'resolution'|'handled_at'>
export interface AuditRecord {
  stream: 'moderation' | 'recruitment' | 'task'
  id: number
  actor_id: number
  object_type: string
  object_id: number
  action: string
  result: string
  created_at: string
}
