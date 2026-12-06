export type QuestionType = 'text' | 'single_choice' | 'multiple_choice' | 'rating'
export type FormStatus = 'draft' | 'published' | 'archived'
export type CollectionStatus = 'open' | 'closed'

export type Option = {
  id: string
  label: string
}

export type Question = {
  id: string
  type: QuestionType
  title: string
  required: boolean
  position: number
  options: Option[]
  rating_min: number | null
  rating_max: number | null
}

export type QuestionInput = Omit<Question, 'position'>

export type FlowRule = {
  id: string
  kind: 'option' | 'rating_eq' | 'rating_gte' | 'rating_lte'
  target: string | 'end'
  option_id?: string | null
  rating_value?: number | null
}

export type FlowStep = {
  source: string
  default_target?: string | 'end' | null
  rules: FlowRule[]
}

export type FormFlow = {
  steps: FlowStep[]
  layout: Record<string, { x: number; y: number }>
}

export type Form = {
  id: string
  title: string
  description: string
  status: FormStatus
  collection_status: CollectionStatus
  one_response_per_browser: boolean
  revision: number
  slug: string | null
  public_path: string | null
  created_at: string
  updated_at: string
  published_at: string | null
  archived_at: string | null
  published_version: number | null
  draft_version: number | null
  editing_version_id: string | null
  questions: Question[]
  flow: FormFlow
}

export type FormListItem = {
  id: string
  title: string
  status: FormStatus
  collection_status: CollectionStatus
  one_response_per_browser: boolean
  revision: number
  created_at: string
  updated_at: string
  published_at: string | null
  archived_at: string | null
  published_version: number | null
  draft_version: number | null
  public_path: string | null
}

export type FormListResponse = {
  items: FormListItem[]
  total: number
  limit: number
  offset: number
}

export type FormUpdateRequest = {
  revision: number
  title: string
  description: string
  one_response_per_browser: boolean
  questions: QuestionInput[]
  flow: FormFlow
}

export type PublicForm = Pick<Form, 'id' | 'title' | 'description' | 'questions'> & {
  collection_status?: CollectionStatus
  flow: FormFlow
  one_response_per_browser: boolean
  already_submitted: boolean
}

export type AnswerInput =
  | { question_id: string; text_value: string }
  | { question_id: string; option_ids: string[] }
  | { question_id: string; rating_value: number }

export type SummaryOption = {
  option_id: string
  label: string
  count: number
}

export type RatingDistributionItem = {
  value: number
  count: number
}

export type SummaryQuestion = {
  question_id: string
  type: QuestionType
  title: string
  answered_count: number
  skipped_count: number
  options: SummaryOption[] | null
  average: number | null
  distribution: RatingDistributionItem[] | null
}

export type Summary = {
  total_submissions: number
  questions: SummaryQuestion[]
}

export type Submission = {
  id: string
  submitted_at: string
  respondent_name: string | null
  text_preview: string | null
}

export type SubmissionListResponse = {
  items: Submission[]
  total: number
  limit: number
  offset: number
}

export type SubmissionDetailAnswer = {
  question_id: string
  question_title: string
  question_type: QuestionType
  text_value: string | null
  rating_value: number | null
  options: Option[]
}

export type SubmissionDetail = {
  id: string
  submitted_at: string
  respondent_name: string | null
  answers: SubmissionDetailAnswer[]
}

export type PublishResponse = {
  id: string
  status: 'published'
  collection_status: CollectionStatus
  revision: number
  version_number: number
  slug: string
  public_path: string
  published_at: string
}

export type FormVersion = {
  id: string
  form_id: string
  version_number: number
  state: 'draft' | 'published'
  title: string
  description: string
  created_at: string
  published_at: string | null
  questions: Question[]
  flow: FormFlow
}

export type FormVersionListResponse = {
  items: FormVersion[]
}

export type AuthProfile = {
  author_id: string | null
  authenticated: boolean
  mode: 'anonymous' | 'account'
  username: string | null
  display_name: string | null
  created_at: string | null
  active_sessions: number
}

export type AuthSession = {
  id: string
  created_at: string
  expires_at: string
  user_agent: string | null
  current: boolean
}

export type AuthSessionListResponse = {
  items: AuthSession[]
}

export type ApiErrorDetail = {
  path?: string
  code: string
}
